"""Build the Alpine MinIO runtime and verify the actual retained executables."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.error import HTTPError
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_backend_busybox_20261113 as busybox  # noqa: E402
from scripts import check_backend_runtime_20261121 as backend  # noqa: E402
from scripts import build_minio_otel_20261115 as go_recipe  # noqa: E402
from scripts import check_minio_otel_20261115 as minio  # noqa: E402
from scripts import go_lock_upgrade_20261122 as go_locks  # noqa: E402
from scripts import prefetch_minio_verified_20261115 as transport  # noqa: E402
from scripts.grafana_source_build_facts_20261110 import capture  # noqa: E402

IMAGE = 'deepresearch-minio-alpine:20261121'
PROFILE = 'minio-alpine-source-20261121'
DOCKERFILE = 'deployment/docker/Dockerfile.minio-alpine-20261121'
GO_IMAGE = 'deepresearch-minio-go-build:20261122'
ENTRYPOINT_SHA256 = '77bebe7e478412a9f54b1e02fa605764b8cb4e33818ec2efe82fee6c73f61fc0'
CURL_SHA256 = '87a27363c9be038b49b6121dea98b5b6c86b2cb36ee14d3f2185ff2a840481bb'
CURL_UPDATED_APKS = {
    'libcrypto3-3.5.10-r0.apk': (1981271, '4d83ddbbfb98473a7a203abcef0388a1ded210d9e08d9605cc3efb1f5904c817'),
    'libssl3-3.5.10-r0.apk': (383411, 'f854b75592662f5cf4057386deda2af70b88cf24c688ab516c45bb08039534a4'),
    'openssl-dev-3.5.10-r0.apk': (366038, '6f9fcaff7887ca5bb899b3007c2460a0f2dcc9bfd904a9d065a9a740f7ee32dd'),
    'openssl-libs-static-3.5.10-r0.apk': (14286476, 'd0acceefa665d3768f7d1628586c73d8f15391b9d062aeddebf150312beac433'),
    'zstd-1.6.0-r1.apk': (134428, 'e749f6f01fe4196e9f5ac2491e18e4623271743ca64a2119252d19433717ff4c'),
    'zstd-dev-1.6.0-r1.apk': (56963, '843c998d7db06681476fc2ec31d38c33789abaca3aa93a4e4428bed4ce4bf5e2'),
    'zstd-libs-1.6.0-r1.apk': (347838, '69243fd7b0633f20fee47ccf566ecfe2802a7a9d18700f10abc54aa8060774ab'),
    'zstd-static-1.6.0-r1.apk': (3361466, '24cea37ba49c1fa57309b2414d5f3eece279d38a244d81c121070e97f686d140'),
}

GRAPH_SHA256 = {
    'silo': '964bb8b8e1a0adce73b3e8fe923505fe97e8fb28eb0384fdc5323335c3bfa8ce',
    'mcli': 'e4d37fe8e4d04b563fc60b2f34bf64abc87a274b55d1a0169699ebdb11a171b0',
}
GO_PAYLOAD_SHA256 = {
    'usr/bin/silo': '7a95cd10a52f3071d20981e90c1a39d1f9fb26d87ef464433b65c3478e962ba1',
    'usr/bin/mcli': '00167d1b99f024bfc53354522e76540522a356e93876664050ddc467e7e0e844',
    'usr/share/deepresearch-build/silo-native.json': 'edc177f38d72e2dc195e40e829ab187d162d4d3cb9073832897d5df1606ff1ea',
    'usr/share/deepresearch-build/mcli-native.json': '2890766590f819d5b4d3cec0c11bb4b6291c62ca72f22740fe4558e88226e6f1',
}


def fetch_curl_input(row, directory, evidence):
    name = row['name']
    alpine_url = 'https://dl-cdn.alpinelinux.org/alpine' + transport.ALPINE_APK_PATH + name
    try:
        return transport.fetch_one(row, directory, evidence)
    except transport.NativeTransferExhausted:
        if not name.endswith('.apk') or row['url'] != alpine_url:
            raise
        return transport.resume_locked_alpine_apk(row, directory / name, evidence)
    except HTTPError as error:
        if error.code != 404 or row['url'] != alpine_url or not name.endswith('.apk'):
            raise ValueError(f'Locked curl input failed: {name} (HTTP {error.code})') from error

    for index, mirror in enumerate(transport.ALPINE_ARCHIVE_MIRRORS, start=1):
        mirror_evidence = evidence / f'alpine-mirror-{index}'
        mirror_evidence.mkdir(exist_ok=True)
        try:
            return transport.fetch_url(row, mirror + transport.ALPINE_APK_PATH + name,
                                       directory / name, mirror_evidence)
        except HTTPError as error:
            if error.code != 404 or index == len(transport.ALPINE_ARCHIVE_MIRRORS):
                raise ValueError(f'Locked Alpine curl input failed: {name} (HTTP {error.code})') from error
    raise AssertionError('No official Alpine mirrors configured')


def prepare_curl_inputs(output, input_dir):
    directory, evidence = output / 'curl-inputs', output / 'curl-input-receipts'
    directory.mkdir()
    evidence.mkdir()
    previous = minio.prior.read(transport.frozen.LOCK)
    rows = [row for row in previous['inputs'] if
            (row['name'].endswith('.apk') and row['name'] not in transport.FROZEN_OPENSSL_APKS
             and row['name'] not in {f'{name}-1.5.7-r2.apk' for name in ('zstd', 'zstd-dev', 'zstd-libs', 'zstd-static')})
            or row['name'] in {'curl-8.23.0.tar.xz', 'curl-8.23.0.tar.xz.asc', 'daniel-stenberg.asc'}]
    rows.extend({'name': name, 'bytes': size, 'sha256': digest,
                 'url': 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/' + name}
                for name, (size, digest) in CURL_UPDATED_APKS.items())
    if input_dir is not None:
        for row in rows:
            source = input_dir / row['name']
            if source.is_file():
                shutil.copyfile(source, directory / source.name)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda row: fetch_curl_input(row, directory, evidence), rows))
    transport.frozen.verify(directory, {'inputs': rows})
    return directory


def build_go_programs(args):
    transport_args = argparse.Namespace(artifact='minio', module_transport=args.module_transport,
                                        source_repository=args.source_repository)
    inputs = go_recipe.retained.baseline.prepare_contexts(transport_args, args.output_dir / 'go-source-inputs')
    build = ['docker', 'build', '--platform', 'linux/amd64', '--file', go_recipe.DOCKERFILE,
             '--target', 'go-repair-build', '--tag', GO_IMAGE]
    for name, path in inputs.items():
        build += ['--build-context', f'{name}={path.resolve()}']
    subprocess.run([*build, '.'], cwd=ROOT, check=True)


def receipt(output):
    go_locks.verify_locks(ROOT)
    busybox_profile = backend.BUSYBOX_R34.read_bytes()
    busybox.require(busybox.sha(busybox_profile) == backend.BUSYBOX_R34_SHA256,
                    'Reviewed BusyBox r34 proof differs')
    fixed_shell = json.loads(busybox_profile)['busybox']['sha256']
    expected = {**GO_PAYLOAD_SHA256,
                'usr/bin/curl': CURL_SHA256,
                'bin/busybox': fixed_shell, 'usr/bin/docker-entrypoint.sh': ENTRYPOINT_SHA256,
                'licenses/curl/COPYING': '82f2f4427d6545ee5aaac4f0b80428da6cc8ba41c2cf5da3a03680ec327b9681',
                'licenses/curl/build-packages.txt': '2eb2964a52981ae6a06cfe701922f56e23c8193661321d87ec947d30c67a9e7f'}
    facts = capture(IMAGE, output / 'actual-payload', save_config=True)
    paths = {row['path']: row for row in facts['runtime_manifest']}
    for name, digest in expected.items():
        current = paths.get(name, {})
        busybox.require(current.get('type') == 'file' and current.get('sha256') == digest,
                        'Alpine MinIO pinned payload differs: ' + name)
    for binary, digest in GRAPH_SHA256.items():
        graph = paths.get(f'usr/share/deepresearch-build/{binary}-graph.json', {})
        busybox.require(graph.get('type') == 'file' and graph.get('sha256') == digest,
                        'MinIO retained compiled import graph differs: ' + binary)

    inspection = facts['inspection']
    config = inspection['Config']
    busybox.require(inspection['Os'] == 'linux' and inspection['Architecture'] == 'amd64'
                    and len(facts['diff_ids']) == 1
                    and config['Entrypoint'] == ['/usr/bin/docker-entrypoint.sh'] and config['Cmd'] == ['silo']
                    and set(config['Volumes']) == {'/data'} and set(config['ExposedPorts']) == {'9000/tcp', '9001/tcp'}
                    and 'lib/ld-musl-x86_64.so.1' in paths and 'var/lib/rpm/rpmdb.sqlite' not in paths,
                    'MinIO runtime launch configuration or distro boundary differs')
    for name in paths:
        leaf = Path(name).name
        busybox.require(leaf not in {'libc.so.6', 'ld-linux-x86-64.so.2', 'libcrypto.so.3', 'libssl.so.3'},
                        'MinIO runtime contains a replaced native component: ' + name)
    result = {key: facts[key] for key in ('image_id', 'config_digest', 'diff_ids', 'runtime_manifest_sha256')}
    result.update(profile=PROFILE, image=IMAGE, payload_sha256=expected,
                  runtime_config=minio.prior.shared.runtime_config(config), binary_redistribution_approved=False)
    for name, value in [('build-receipt.json', result), ('image-inspect.json', inspection)]:
        (output / name).write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / '.cache/eval' / ('minio-alpine-' + uuid.uuid4().hex))
    parser.add_argument('--curl-input-dir', type=Path)
    parser.add_argument('--module-transport', type=Path)
    parser.add_argument('--source-repository', type=Path)
    parser.add_argument('--no-build', action='store_true')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    if not args.no_build:
        go_locks.verify_locks(ROOT)
        build_go_programs(args)
        curl_inputs = prepare_curl_inputs(args.output_dir, args.curl_input_dir)
        subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '--build-context',
                        f'curl-inputs={curl_inputs.resolve()}', '--file', DOCKERFILE, '--tag', IMAGE, '.'],
                       cwd=ROOT, check=True)
    result = receipt(args.output_dir)
    print(json.dumps({'profile': PROFILE, 'image_id': result['image_id'], 'config_digest': result['config_digest']}))


if __name__ == '__main__':
    main()
