"""Build Grafana 13.2.7 with the thirteen verified bundled backends."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import quote
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_grafana_source_build_20261114 as retained  # noqa: E402
from scripts.grafana_source_build_facts_20261110 import capture  # noqa: E402
from scripts.go_stdlib_rebuild_20261112 import require  # noqa: E402
from scripts.verify_grafana_source_archive_20261122 import verify as verify_source  # noqa: E402

IMAGE = 'deepresearch-grafana-source:20261122'
PROFILE = 'grafana-source-20261122'
DOCKERFILE = 'deployment/docker/Dockerfile.grafana-20261122'
VERSION = '13.2.7'
COMMIT = '19c0190bc45d13529e1a986a20247c832d469895'
SOURCE_URL = 'https://codeload.github.com/grafana/grafana/tar.gz/' + COMMIT
MODULES = {
    'github.com/!azure/azure-sdk-for-go': 'v68.0.0+incompatible',
    'github.com/!roaring!bitmap/roaring/v2': 'v2.14.5',
    'github.com/blevesearch/geo': 'v0.2.5',
    'github.com/blevesearch/zapx/v11': 'v11.4.3',
    'github.com/bwmarrin/snowflake': 'v0.3.0',
    'github.com/cloudflare/circl': 'v1.6.5',
    'github.com/dlmiddlecote/sqlstats': 'v1.0.2',
    'github.com/fullstorydev/grpchan': 'v1.1.2',
    'github.com/go-openapi/testify/enable/yaml/v2': 'v2.8.0',
    'github.com/grafana/alerting': 'v0.0.0-20261006175250-7f02604ca93b',
    'github.com/grafana/alerting/apps/historian': 'v0.0.0-20260729133334-340f1168af6c',
    'github.com/olekukonko/ll': 'v0.1.8',
    'github.com/pressly/goose/v3': 'v3.29.0',
    'github.com/prometheus/prometheus': 'v0.313.0',
    'github.com/thomaspoignant/go-feature-flag': 'v1.42.0',
    'github.com/ua-parser/uap-go': 'v0.0.0-20251207011819-db9adb27a0b8',
    'github.com/urfave/cli/v2': 'v2.27.7',
    'github.com/youmark/pkcs8': 'v0.0.0-20240726163527-a2c0da244d78',
    'go.opentelemetry.io/collector/pdata': 'v1.60.0',
    'gocloud.dev': 'v0.45.0',
    'google.golang.org/api': 'v0.288.0',
    'google.golang.org/genproto': 'v0.0.0-20260519071638-aa98bba5eb94',
    'google.golang.org/grpc': 'v1.84.0',
    'k8s.io/client-go': 'v0.36.2',
}
MAIN = 'usr/share/grafana/bin/grafana'
MAIN_SHA256 = 'e274db3f8d17ede787f577553b49eca799486de7265f3f526a431cb752ddf1d9'
EVIDENCE_PATH = 'usr/share/deepresearch/grafana-13.2.7-candidate/'
EMPTY_LAYER = 'sha256:5f70bf18a086007016e948b04aed3b82103a36bea41755b6cddfaf10ace3c6ef'


def fetch_module(context, item):
    module, version = item
    path = context / module / '@v'
    path.mkdir(parents=True, exist_ok=True)
    for ext in ('.info', '.mod', '.zip'):
        name = version + ext
        url = 'https://proxy.golang.org/' + quote(module, safe='/') + '/@v/' + name
        command = ['curl', '--fail', '--location', '--proto', '=https', '--proto-redir', '=https',
                   '--max-time', '180', '--silent', '--show-error']
        if ext != '.zip':
            subprocess.run([*command, '--retry', '2', '--retry-all-errors',
                            url, '--output', str(path / name)], check=True)
            continue
        # Large signed module transfers can close midstream. Retain the received
        # prefix for HTTP resume. The readonly Go build verifies the module h1.
        temporary = path / (name + '.partial')
        for attempt in range(5):
            result = subprocess.run([*command, '--continue-at', '-', url, '--output', str(temporary)], check=False)
            if result.returncode == 0:
                temporary.rename(path / name)
                break
            if attempt == 4 or result.returncode not in (18, 28, 35, 52, 56):
                result.check_returncode()


def prepare(output, source_archive, module_transport):
    directory = output / 'source-input'
    directory.mkdir()
    evidence = output / 'source-receipts'
    evidence.mkdir()
    path = directory / 'source.tar.gz'
    if source_archive is not None:
        shutil.copyfile(source_archive, path)
    else:
        subprocess.run(['curl', '--fail', '--location', '--proto', '=https', '--proto-redir', '=https',
                        '--retry', '2', '--retry-all-errors', '--max-time', '180', '--max-filesize', '62914560',
                        '--silent', '--show-error', SOURCE_URL, '--output', str(path)], check=True)
    receipt = {'official_source_url': SOURCE_URL, 'upstream_commit': COMMIT, **verify_source(path)}
    (evidence / 'source.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    if module_transport is None:
        module_transport = output / 'module-transport'
        module_transport.mkdir()
        # The original go.sum and readonly build verify these files after transport.
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda item: fetch_module(module_transport, item), MODULES.items()))
    return directory, module_transport


def verify_image(output):
    facts = capture(IMAGE, output / 'actual-payload', save_config=True)
    inspection = facts['inspection']
    config = inspection['Config']
    rows = {row['path']: row for row in facts['runtime_manifest']}
    require(facts['diff_ids'][1:] in ([], [EMPTY_LAYER]) and facts['diff_ids'][0] != EMPTY_LAYER
            and inspection['Architecture'] == 'amd64' and inspection['Os'] == 'linux'
            and config['Entrypoint'] == ['/run.sh'] and config['User'] == '472'
            and config['WorkingDir'] == '/usr/share/grafana' and set(config['ExposedPorts']) == {'3000/tcp'}
            and config['Labels']['org.opencontainers.image.version'] == VERSION + '-source-maintenance-20261122'
            and config['Labels']['org.deepresearch.upstream.grafana_revision'] == COMMIT
            and config['Labels']['org.deepresearch.binary-redistribution-approved'] == 'false',
            'Grafana platform, runtime contract or source revision differs')
    profile = retained.load_profile()
    plugins = {name: digest for name, digest in profile['expected']['native_sha256'].items() if name != MAIN}
    require(len(plugins) == 13 and all(rows[name]['sha256'] == digest for name, digest in plugins.items()),
            'One of the thirteen retained Grafana backends differs')
    require(rows[MAIN]['sha256'] == MAIN_SHA256
            and not any(row['type'] != 'directory' and Path(name).name in {'libssl.so.3', 'libcrypto.so.3', 'apk'}
                        for name, row in rows.items()),
            'The older Grafana main executable or removed native packages returned')
    receipt = {key: facts[key] for key in ('image_id', 'config_digest', 'diff_ids', 'runtime_manifest_sha256')}
    receipt.update(profile=PROFILE, image=IMAGE, native_sha256={MAIN: rows[MAIN]['sha256'], **plugins},
                   runtime_config=retained.runtime_config(config), binary_redistribution_approved=False)
    for name, value in (('build-receipt.json', receipt), ('image-inspect.json', inspection)):
        (output / name).write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / '.cache/eval' / ('grafana-1327-' + uuid.uuid4().hex))
    parser.add_argument('--source-archive', type=Path)
    parser.add_argument('--module-transport', type=Path)
    parser.add_argument('--no-build', action='store_true')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    if not args.no_build:
        source, modules = prepare(args.output_dir, args.source_archive, args.module_transport)
        subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '--file', DOCKERFILE,
                        '--build-context', f'grafana-source={source.resolve()}',
                        '--build-context', f'grafana-module-transport={modules.resolve()}',
                        '--tag', IMAGE, '.'], cwd=ROOT, check=True)
    result = verify_image(args.output_dir)
    print(json.dumps({'profile': PROFILE, 'image_id': result['image_id'], 'config_digest': result['config_digest']}))


if __name__ == '__main__':
    main()
