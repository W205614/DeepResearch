"""Build the fixed Milvus inputs used by the Noble runtime recipe."""
import argparse
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LEGACY_RECIPE_SHA256 = 'a2576e0e32d2823d90247ffc375197d5a5f7db6b5fcc7817ca422be079e44eff'
SOURCE_LOCK = ROOT / 'deployment/vendors/milvus/source.lock.json'
NATIVE_LOCK = ROOT / 'deployment/vendors/milvus/runtime-20261205/source.lock.json'
NATIVE_RECIPE = ROOT / 'deployment/docker/Dockerfile.milvus-native-20261205'
NATIVE_IMAGE = 'deepresearch-milvus-native:20261205'
SOURCE_ARCHIVE = 'source.tar.gz'
VERSION = '2.1.27+dfsg2-3ubuntu1.2'
ENCODED_VERSION = VERSION.replace('+', '%2B')
SNAPSHOTS = (
    ('20261201T000000Z', VERSION), ('20261120T000000Z', VERSION),
    ('20261122T000000Z', ENCODED_VERSION), ('20261123T000000Z', ENCODED_VERSION),
)
# Ubuntu Archive Automatic Signing Key (2018) verifies both pocket indexes for this snapshot.
PACKAGES = {
    'libsasl2-2': '391cb48d7e601d5bb590da8d426750acf6c987241ba280a36227873b94f20cee',
    'libsasl2-dev': '7776a9f3cf10387a6f0d00a6f500fb2df2f5fb1a0701b8cfd4e8e16f0b25c616',
    'libsasl2-modules-db': '0e222c26d70c2cfd132c8de035bcf9673067b6cbfea0a7421dced7b6256ae774',
}
LEGACY_APT = 'make libsasl2-dev=2.1.27+dfsg2-3ubuntu1.2 libzstd-dev'
LEGACY_PERL = 'perl-base=5.34.0-3ubuntu1.10'
JAMMY_PERL = 'perl-base=5.34.0-3ubuntu1.13'
LEGACY_CURL = 'curl=7.81.0-1ubuntu1.30 libcurl4=7.81.0-1ubuntu1.30'
JAMMY_CURL = 'curl=7.81.0-1ubuntu1.32 libcurl4=7.81.0-1ubuntu1.32'
JAMMY_GLIBC_VERSION = '2.35-0ubuntu3.18'
JAMMY_GLIBC_PACKAGES = {
    'libc-bin': '85373cd2c5a73ff603b115cf35b4f48bcffe61077dae062934bc846b4663959b',
    'libc6': 'cbed4dfa159019c759edae73ece1af67817e163686ad8925a26c90849ba1660a',
}
UBUNTU_PUBLISHER_ARCHIVE = 'https://launchpad.net/ubuntu/+archive/primary/+files'


def snapshot_recipe(source):
    original = (ROOT / 'Dockerfile.milvus').read_bytes()
    if hashlib.sha256(original).hexdigest() != LEGACY_RECIPE_SHA256:
        raise ValueError('The frozen legacy Milvus build recipe changed')
    recipe = original.decode('utf-8')
    source_add = f"ADD --checksum=sha256:{source['sha256']} {source['url']} /source/{SOURCE_ARCHIVE}\n"
    if recipe.count(source_add) != 1:
        raise ValueError('The locked Milvus source must match the frozen recipe')
    recipe = recipe.replace(source_add, f'COPY --from=milvus-source /{SOURCE_ARCHIVE} /source/{SOURCE_ARCHIVE}\n', 1)
    sasl_stage, suffix = recipe.split('FROM build AS rdkafka-build\n', maxsplit=1)
    before, after = suffix.split('RUN apt-get ', maxsplit=1)
    if after.count(LEGACY_APT) != 1:
        raise ValueError('The exact legacy SASL package installation changed')
    if after.count(LEGACY_PERL) != 1:
        raise ValueError('The exact Jammy Perl package installation changed')
    if after.count(LEGACY_CURL) != 1:
        raise ValueError('The exact Jammy curl package installation changed')
    filenames = ' '.join(f'/{name}.deb' for name in PACKAGES)
    checksums = ' '.join(f"'{digest}  /tmp/{name}.deb'" for name, digest in PACKAGES.items())
    packages = ' '.join(f'/tmp/{name}.deb' for name in PACKAGES)
    # The signed Jammy archive superseded Perl 1.10. The Noble image copies only the Milvus payload.
    after = after.replace(LEGACY_APT, f'make libzstd-dev {packages}', 1).replace(LEGACY_PERL, JAMMY_PERL, 1)
    after = after.replace(LEGACY_CURL, JAMMY_CURL, 1)
    # Jammy no longer indexes the exact glibc pair in this recipe.
    runtime_stage = 'FROM runtime-base AS runtime-security\nUSER root\n'
    apt_cleanup = ' && rm -rf /var/lib/apt/lists/*\nFROM runtime-security AS runtime-package\n'
    legacy_glibc = ' '.join(f'{name}={JAMMY_GLIBC_VERSION}' for name in JAMMY_GLIBC_PACKAGES)
    if after.count(runtime_stage) != 1 or after.count(legacy_glibc) != 1 or after.count(apt_cleanup) != 1:
        raise ValueError('The exact Jammy glibc installation changed')
    glibc_archives = ' '.join(f'/{name}.deb' for name in JAMMY_GLIBC_PACKAGES)
    glibc_checksums = ' '.join(f"'{digest}  /tmp/{name}.deb'" for name, digest in JAMMY_GLIBC_PACKAGES.items())
    paths = ' '.join(f'/tmp/{name}.deb' for name in JAMMY_GLIBC_PACKAGES)
    after = after.replace(runtime_stage, runtime_stage
                          + f'COPY --from=milvus-legacy-packages {glibc_archives} /tmp/\n'
                          + f"RUN printf '%s\\n' {glibc_checksums} | sha256sum -c -\n", 1)
    after = after.replace(legacy_glibc, paths, 1).replace(apt_cleanup, f' && rm -f {paths} \\\n' + apt_cleanup, 1)
    return (sasl_stage + 'FROM build AS rdkafka-build\n' + before
            + f'COPY --from=milvus-legacy-packages {filenames} /tmp/\n'
            + f"RUN printf '%s\\n' {checksums} | sha256sum -c -\n"
            + 'RUN apt-get ' + after)


def archive_matches(archive, digest):
    with archive.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest() == digest


def prepare_source(directory, source):
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / SOURCE_ARCHIVE
    if archive.is_file() and archive_matches(archive, source['sha256']):
        return
    # Download on the host so a transport retry does not restart the BuildKit build.
    with TemporaryDirectory(dir=directory.parent) as scratch:
        pending = Path(scratch) / SOURCE_ARCHIVE
        curl = 'curl.exe' if os.name == 'nt' else 'curl'
        subprocess.run([curl, '--fail', '--proto', '=https', '--retry', '2', '--retry-all-errors',
                        '--connect-timeout', '20', '--max-time', '120', '--retry-max-time', '240',
                        '--silent', '--show-error', '--output', str(pending), source['url']], check=True)
        if not archive_matches(pending, source['sha256']):
            raise ValueError('Downloaded Milvus source SHA-256 differs from the lock')
        pending.replace(archive)


def prepare_packages(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, digest in (PACKAGES | JAMMY_GLIBC_PACKAGES).items():
        package = directory / f'{name}.deb'
        if package.is_file() and hashlib.sha256(package.read_bytes()).hexdigest() == digest:
            continue
        pending = package.with_suffix('.download')
        curl = ['curl', '--fail', '--location', '--proto', '=https', '--proto-redir', '=https',
                '--retry', '1', '--retry-all-errors', '--connect-timeout', '20', '--max-time', '60',
                '--silent', '--show-error', '--output', str(pending)]
        if name in JAMMY_GLIBC_PACKAGES:
            urls = [f'{UBUNTU_PUBLISHER_ARCHIVE}/{name}_{JAMMY_GLIBC_VERSION}_amd64.deb']
        else:
            urls = [f'{UBUNTU_PUBLISHER_ARCHIVE}/{name}_{VERSION}_amd64.deb']
            urls.extend(
                f'https://snapshot.ubuntu.com/ubuntu/{snapshot}/pool/main/c/cyrus-sasl2/{name}_{version}_amd64.deb'
                for snapshot, version in SNAPSHOTS
            )
        for url in urls:
            download = subprocess.run([*curl, url])
            if download.returncode == 0:
                break
        else:
            download.check_returncode()
        if hashlib.sha256(pending.read_bytes()).hexdigest() != digest:
            raise ValueError('Ubuntu publisher package checksum differs: ' + name)
        pending.replace(package)


def build_native(directory, source_directory):
    lock = json.loads(NATIVE_LOCK.read_bytes())
    for name, digest in lock['vendored_sha256'].items():
        if not archive_matches(NATIVE_LOCK.parent / name, digest):
            raise ValueError('Vendored Milvus compiler input differs from the lock: ' + name)
    directory.mkdir(parents=True, exist_ok=True)
    curl = 'curl.exe' if os.name == 'nt' else 'curl'
    for name, record in lock['downloads'].items():
        if Path(name).name != name or not record['url'].startswith('https://'):
            raise ValueError('Invalid Milvus native input: ' + name)
        archive = directory / name
        if archive.is_file() and archive_matches(archive, record['sha256']):
            continue
        with TemporaryDirectory(dir=directory.parent) as scratch:
            pending = Path(scratch) / name
            urls = [record['url']] * 3
            if name in {'gcc-14.4.0.tar.xz', 'gcc-14.4.0.tar.xz.sig'}:
                # Keep the original retry budget when the GCC host closes TLS early.
                urls[1] = 'https://mirrors.kernel.org/gnu/gcc/gcc-14.4.0/' + name
            for url in urls:
                result = subprocess.run([curl, '--fail', '--location', '--proto', '=https',
                                         '--proto-redir', '=https', '--continue-at', '-',
                                         '--connect-timeout', '20', '--max-time', '150',
                                         '--silent', '--show-error', '--output', str(pending), url])
                if pending.is_file() and archive_matches(pending, record['sha256']):
                    pending.replace(archive)
                    break
            else:
                result.check_returncode()
                raise ValueError('Downloaded Milvus native input SHA-256 differs: ' + name)
    subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '-f', str(NATIVE_RECIPE),
                    '--build-context', f'milvus-source={source_directory}',
                    '--build-context', f'milvus-native-inputs={directory}',
                    '-t', NATIVE_IMAGE, '.'], cwd=ROOT, check=True)


def main(*, native_only=False, native_archive_sha256=None):
    source = json.loads(SOURCE_LOCK.read_bytes())['source']['source.json']
    output = ROOT / '.cache/eval/milvus-legacy-snapshot/Dockerfile'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(snapshot_recipe(source).encode('utf-8'))
    source_directory = output.parent / 'source'
    prepare_source(source_directory, source)
    hosted_linux = (os.environ.get('GITHUB_ACTIONS') == 'true'
                    and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
                    and os.environ.get('RUNNER_OS') == 'Linux')
    prune = [sys.executable, str(ROOT / 'scripts/ci_compose_build.py'), '--prune-only']
    if hosted_linux:
        subprocess.run(prune, cwd=ROOT, check=True)
    if native_only:
        build_native(output.parent / 'native-inputs', source_directory)
        return
    if native_archive_sha256 is not None:
        archive = ROOT / '.cache/eval/milvus-native.tar'
        if not hosted_linux or not archive_matches(archive, native_archive_sha256):
            raise ValueError('Expected the exact native archive from the current hosted CI job')
        subprocess.run(['docker', 'image', 'load', '--input', str(archive)], cwd=ROOT, check=True)
        subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Id}}', NATIVE_IMAGE], cwd=ROOT, check=True)
    packages = output.parent / 'packages'
    prepare_packages(packages)
    subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '-f', str(output),
                    '--build-context', f'milvus-source={source_directory}',
                    '--build-context', f'milvus-legacy-packages={packages}',
                    '-t', 'deepresearch-milvus-legacy:20261122', '.'], cwd=ROOT, check=True)
    if hosted_linux:
        # The tagged legacy image is the only output consumed by the Noble build.
        subprocess.run(prune, cwd=ROOT, check=True)
    if native_archive_sha256 is None:
        build_native(output.parent / 'native-inputs', source_directory)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--native-only', action='store_true')
    modes.add_argument('--native-archive-sha256')
    main(**vars(parser.parse_args()))
