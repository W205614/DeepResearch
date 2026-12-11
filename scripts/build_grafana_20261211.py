"""Rebuild the Grafana 13.2.8 security profile from pinned publisher inputs."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_grafana_20261122 import EMPTY_LAYER, MAIN, fetch_module  # noqa: E402
from scripts.check_grafana_source_build_20261114 import runtime_config  # noqa: E402
from scripts.go_stdlib_rebuild_20261112 import require  # noqa: E402
from scripts.grafana_source_build_facts_20261110 import capture  # noqa: E402
from scripts.verify_grafana_source_archive_20261122 import tree_fingerprint  # noqa: E402

PROFILE = 'grafana-source-20261211'
IMAGE = 'deepresearch-grafana-source:20261211'
DOCKERFILE = 'deployment/docker/Dockerfile.grafana-20261211'
VERSION = '13.2.8'
COMMIT = 'db943fe6f93c5dcb22699c02e4afa046369dd8cf'
SOURCE_URL = 'https://codeload.github.com/grafana/grafana/tar.gz/' + COMMIT
SOURCE_TREE = (26835, '7a07f71d5aff1d753a51180046cc6cae2fdd139584e3760a45d8593f6fab999c')
INPUTS = 'deployment/vendors/grafana-20261211'
EVIDENCE_PATH = 'usr/share/deepresearch/grafana-13.2.8-candidate/'
REVIEW = 'deployment/security/grafana-1328-20261211-security.json'

MODULES = [
    ('github.com/!azure/azure-sdk-for-go', 'v68.0.0+incompatible'),
    ('github.com/!yiling-!j/theine-go', 'v0.6.2'),
    ('github.com/apache/arrow-go/v18', 'v18.8.0'),
    ('github.com/blevesearch/bleve/v2', 'v2.5.7'),
    ('github.com/cloudflare/circl', 'v1.6.5'),
    ('github.com/emicklei/go-restful', 'v0.0.0-20170410110728-ff4f55a20633'),
    ('github.com/emirpasic/gods', 'v1.18.1'),
    ('github.com/go-openapi/strfmt', 'v0.27.4'),
    ('github.com/grafana/grafana-cloud-migration-snapshot', 'v1.11.0'),
    ('github.com/grafana/grafana-cloudmonitoring-datasource', 'v0.0.0-20261021111639-8ef6e781f032'),
    ('github.com/grafana/grafana-mysql-datasource', 'v0.0.0-20261008182016-453ec30a1245'),
    ('github.com/grafana/grafana-plugin-sdk-go', 'v0.296.3'),
    ('github.com/grafana/grafana-prometheus-datasource', 'v0.0.0-20261022085610-7d5bbc86bd38'),
    ('github.com/grafana/loki/v3', 'v3.7.7'),
    ('github.com/grafana/nanogit', 'v1.7.0'),
    ('github.com/grafana/schemads', 'v0.2.2'),
    ('github.com/hashicorp/go-msgpack', 'v0.5.5'),
    ('github.com/jmespath-community/go-jmespath', 'v1.1.1'),
    ('github.com/lib/pq', 'v1.12.3'),
    ('github.com/mithrandie/csvq', 'v1.18.1'),
    ('github.com/pierrec/lz4/v4', 'v4.1.29'),
    ('github.com/thomaspoignant/go-feature-flag', 'v1.42.0'),
    ('github.com/xrash/smetrics', 'v0.0.0-20240521201337-686a1a2994c1'),
    ('go.etcd.io/etcd/client/v3', 'v3.6.9'),
    ('golang.org/x/exp', 'v0.0.0-20260908205506-85c1c2202aba'),
    ('google.golang.org/api', 'v0.288.0'),
    ('google.golang.org/api', 'v0.293.0'),
    ('google.golang.org/genproto', 'v0.0.0-20210630183607-d20f26d13c79'),
    ('k8s.io/apimachinery', 'v0.0.0-20190809020650-423f5d784010'),
]


def prepare(output, source_archive, module_transport):
    source = output / 'source-input'
    source.mkdir()
    receipt = output / 'source-receipts'
    receipt.mkdir()
    archive = source / 'source.tar.gz'
    if source_archive is not None:
        shutil.copyfile(source_archive, archive)
    else:
        subprocess.run(['curl', '--fail', '--location', '--proto', '=https', '--proto-redir', '=https',
                        '--retry', '2', '--retry-all-errors', '--max-time', '180', '--max-filesize', '62914560',
                        '--silent', '--show-error', SOURCE_URL, '--output', str(archive)], check=True)
    require(tree_fingerprint(archive) == SOURCE_TREE, 'Grafana publisher source tree differs')
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (receipt / 'source.json').write_text(json.dumps({
        'official_source_url': SOURCE_URL, 'upstream_commit': COMMIT,
        'archive_sha256': digest, 'source_members': SOURCE_TREE[0], 'source_tree_sha256': SOURCE_TREE[1],
    }, indent=2) + '\n', encoding='utf-8')
    if module_transport is None:
        module_transport = output / 'module-transport'
        module_transport.mkdir()
        # The checked Go sums and default SumDB authenticate this transport.
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda item: fetch_module(module_transport, item), MODULES))
    return source, module_transport


def verify_image(output):
    proof = json.loads((ROOT / REVIEW).read_bytes())
    facts = capture(IMAGE, output / 'actual-payload', save_config=True)
    inspection = facts['inspection']
    config = inspection['Config']
    rows = {row['path']: row for row in facts['runtime_manifest']}
    require(facts['diff_ids'][1:] in ([], [EMPTY_LAYER]) and facts['diff_ids'][0] != EMPTY_LAYER
            and inspection['Architecture'] == 'amd64' and inspection['Os'] == 'linux'
            and config['Entrypoint'] == ['/run.sh'] and config['User'] == '472'
            and config['WorkingDir'] == '/usr/share/grafana' and set(config['ExposedPorts']) == {'3000/tcp'}
            and config['Labels']['org.opencontainers.image.version'] == VERSION + '-source-maintenance-20261211'
            and config['Labels']['org.deepresearch.upstream.grafana_revision'] == COMMIT
            and config['Labels']['org.deepresearch.binary-redistribution-approved'] == 'false',
            'Grafana platform, runtime contract or source revision differs')
    natives = {name: rows[name]['sha256'] for name in proof['native_sha256']}
    require(len(natives) == 14 and MAIN in natives and natives == proof['native_sha256']
            and rows['bin/busybox']['sha256'] == proof['busybox_sha256']
            and not any(row['type'] != 'directory' and Path(name).name in {'libssl.so.3', 'libcrypto.so.3', 'apk'}
                        for name, row in rows.items()),
            'The Grafana main, fixed BusyBox, or reviewed backend bytes differ')
    receipt = {key: facts[key] for key in ('image_id', 'config_digest', 'diff_ids', 'runtime_manifest_sha256')}
    receipt.update(profile=PROFILE, image=IMAGE, native_sha256=natives,
                   runtime_config=runtime_config(config), binary_redistribution_approved=False)
    for name, value in (('build-receipt.json', receipt), ('image-inspect.json', inspection)):
        (output / name).write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / '.cache/eval' / ('grafana-1328-' + uuid.uuid4().hex))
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
    print(json.dumps({key: result[key] for key in ('profile', 'image_id', 'config_digest')}))


if __name__ == '__main__':
    main()
