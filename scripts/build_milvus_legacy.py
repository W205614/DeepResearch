"""Build the frozen Jammy Milvus input using Ubuntu's immutable package snapshot."""
from pathlib import Path
import hashlib
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LEGACY_RECIPE_SHA256 = '1d84d19b692bd043584c6792773eb2fd44f0c3effc682046b2cda24a1e3d2ee5'
SNAPSHOT = 'https://snapshot.ubuntu.com/ubuntu/20261122T000000Z/pool/main/c/cyrus-sasl2'
RUNTIME_SNAPSHOT = 'https://snapshot.ubuntu.com/ubuntu/20261202T000000Z/'
VERSION = '2.1.27%2Bdfsg2-3ubuntu1.2'
# Ubuntu Archive Automatic Signing Key (2018) verifies both pocket indexes for this snapshot.
PACKAGES = {
    'libsasl2-2': '391cb48d7e601d5bb590da8d426750acf6c987241ba280a36227873b94f20cee',
    'libsasl2-dev': '7776a9f3cf10387a6f0d00a6f500fb2df2f5fb1a0701b8cfd4e8e16f0b25c616',
    'libsasl2-modules-db': '0e222c26d70c2cfd132c8de035bcf9673067b6cbfea0a7421dced7b6256ae774',
}
LEGACY_APT = 'make libsasl2-dev=2.1.27+dfsg2-3ubuntu1.2 libzstd-dev'
RUNTIME_APT = 'FROM runtime-base AS runtime-security\nUSER root\n'


def snapshot_recipe():
    original = (ROOT / 'Dockerfile.milvus').read_bytes()
    if hashlib.sha256(original).hexdigest() != LEGACY_RECIPE_SHA256:
        raise ValueError('The frozen legacy Milvus build recipe changed')
    recipe = original.decode('utf-8')
    sasl_stage, suffix = recipe.split('FROM build AS rdkafka-build\n', maxsplit=1)
    before, after = suffix.split('RUN apt-get ', maxsplit=1)
    if after.count(LEGACY_APT) != 1:
        raise ValueError('The exact legacy SASL package installation changed')
    filenames = ' '.join(f'/{name}.deb' for name in PACKAGES)
    checksums = ' '.join(f"'{digest}  /tmp/{name}.deb'" for name, digest in PACKAGES.items())
    packages = ' '.join(f'/tmp/{name}.deb' for name in PACKAGES)
    recipe = (sasl_stage + 'FROM build AS rdkafka-build\n' + before
              + f'COPY --from=milvus-sasl-packages {filenames} /tmp/\n'
              + f"RUN printf '%s\\n' {checksums} | sha256sum -c -\n"
              + 'RUN apt-get ' + after.replace(LEGACY_APT, f'make libzstd-dev {packages}', 1))
    if recipe.count(RUNTIME_APT) != 1:
        raise ValueError('The frozen Jammy runtime security stage changed')
    sources = ' '.join(f"'deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] {RUNTIME_SNAPSHOT} {pocket} main universe'"
                       for pocket in ('jammy', 'jammy-updates', 'jammy-security'))
    return recipe.replace(RUNTIME_APT, RUNTIME_APT +
                          f"RUN printf '%s\\n' {sources} > /etc/apt/sources.list\n", 1)


def prepare_packages(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, digest in PACKAGES.items():
        package = directory / f'{name}.deb'
        if package.is_file() and hashlib.sha256(package.read_bytes()).hexdigest() == digest:
            continue
        pending = package.with_suffix('.download')
        subprocess.run(['curl', '--fail', '--location', '--proto', '=https', '--proto-redir', '=https',
                        '--retry', '2', '--retry-all-errors', '--connect-timeout', '20', '--max-time', '60',
                        '--silent', '--show-error', f'{SNAPSHOT}/{name}_{VERSION}_amd64.deb',
                        '--output', str(pending)], check=True)
        if hashlib.sha256(pending.read_bytes()).hexdigest() != digest:
            raise ValueError('Ubuntu snapshot package checksum differs: ' + name)
        pending.replace(package)


def main():
    output = ROOT / '.cache/eval/milvus-legacy-snapshot/Dockerfile'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(snapshot_recipe().encode('utf-8'))
    packages = output.parent / 'packages'
    prepare_packages(packages)
    subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '-f', str(output),
                    '--build-context', f'milvus-sasl-packages={packages}',
                    '-t', 'deepresearch-milvus-legacy:20261122', '.'], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
