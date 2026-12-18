"""Static runtime packaging guards; do not build images or claim TLS execution."""
import hashlib
import json
from pathlib import Path
import re
import shlex

import pytest

from scripts import build_milvus_legacy as legacy


ROOT = Path(__file__).resolve().parents[1]


def instructions():
    source = (ROOT / 'Dockerfile.milvus').read_text(encoding='utf-8')
    source = source.replace('\\\n', ' ')
    return [line.strip() for line in source.splitlines() if line.strip() and not line.lstrip().startswith('#')]


def test_legacy_recipe_uses_host_archive_and_keeps_frozen_checksum():
    source = json.loads(legacy.SOURCE_LOCK.read_bytes())['source']['source.json']
    recipe = legacy.snapshot_recipe(source)
    assert 'COPY --from=milvus-source /source.tar.gz /source/source.tar.gz' in recipe
    assert source['url'] not in recipe
    assert f"'{source['sha256']}  source.tar.gz' | sha256sum -c -" in recipe
    assert 'COPY --from=milvus-legacy-packages /libc-bin.deb /libc6.deb /tmp/' in recipe
    for name, digest in legacy.JAMMY_GLIBC_PACKAGES.items():
        assert f"'{digest}  /tmp/{name}.deb'" in recipe
        assert f'{name}={legacy.JAMMY_GLIBC_VERSION}' not in recipe
    assert ' && rm -f /tmp/libc-bin.deb /tmp/libc6.deb \\' in recipe
    with pytest.raises(ValueError, match='must match the frozen recipe'):
        legacy.snapshot_recipe({**source, 'sha256': '0' * 64})


@pytest.mark.parametrize('valid', [True, False])
def test_legacy_source_cache_accepts_only_complete_locked_bytes(tmp_path, monkeypatch, valid):
    body = b'locked Milvus archive'
    source = {'url': 'https://codeload.github.com/milvus-io/milvus/tar.gz/locked',
              'sha256': hashlib.sha256(body).hexdigest()}
    directory = tmp_path / 'source'
    calls = []

    def download(command, *, check):
        assert check and command[-1] == source['url']
        Path(command[command.index('--output') + 1]).write_bytes(body if valid else body[:-1])
        calls.append(command)

    monkeypatch.setattr(legacy.subprocess, 'run', download)
    if not valid:
        with pytest.raises(ValueError, match='SHA-256 differs'):
            legacy.prepare_source(directory, source)
        assert not (directory / legacy.SOURCE_ARCHIVE).exists()
        return
    legacy.prepare_source(directory, source)
    legacy.prepare_source(directory, source)
    assert (directory / legacy.SOURCE_ARCHIVE).read_bytes() == body and len(calls) == 1


@pytest.mark.parametrize('runner,os_name,prunes', [
    ('github-hosted', 'Linux', True), ('self-hosted', 'Linux', False), ('github-hosted', 'Windows', False),
])
def test_milvus_releases_build_cache_between_recipes_only_on_hosted_linux(tmp_path, monkeypatch,
                                                                          runner, os_name, prunes):
    calls = []
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    monkeypatch.setenv('RUNNER_ENVIRONMENT', runner)
    monkeypatch.setenv('RUNNER_OS', os_name)
    monkeypatch.setattr(legacy, 'ROOT', tmp_path)
    monkeypatch.setattr(legacy, 'snapshot_recipe', lambda source: '')
    monkeypatch.setattr(legacy, 'prepare_source', lambda directory, source: None)
    monkeypatch.setattr(legacy, 'prepare_packages', lambda directory: None)
    monkeypatch.setattr(legacy, 'build_native', lambda directory, source: calls.append('native'))

    def run(command, *, cwd, check):
        assert cwd == tmp_path and check
        if command[-1] == '--prune-only':
            assert Path(command[-2]).name == 'ci_compose_build.py'
            calls.append('prune')
        else:
            assert command[:2] == ['docker', 'build']
            calls.append('legacy')

    monkeypatch.setattr(legacy.subprocess, 'run', run)
    legacy.main()

    assert calls == (['prune', 'legacy', 'prune', 'native'] if prunes else ['legacy', 'native'])


def test_final_image_copies_filtered_runtime_without_inheriting_sample_key_layers():
    lines = instructions()
    assert [line for line in lines if line.startswith('FROM ')][-1] == 'FROM scratch'
    package = lines[lines.index('FROM runtime-security AS runtime-package'):lines.index('FROM scratch')]
    assert 'COPY --from=runtime-security / /runtime-root/' in package
    prune = next(line for line in package if line.startswith('RUN '))
    assert 'test -d /runtime-root/milvus/configs/cert' in prune
    assert 'test ! -L /runtime-root/milvus/configs/cert' in prune
    assert 'rm -r -- /runtime-root/milvus/configs/cert' in prune
    assert 'test ! -e /runtime-root/milvus/configs/cert' in prune
    assert 'test -f /runtime-root/milvus/configs/milvus.yaml' in prune
    final = lines[lines.index('FROM scratch') + 1:]
    copies = [line for line in final if line.startswith('COPY ')]
    assert copies[:5] == [
        'COPY --from=runtime-package /runtime-root/ /',
        'COPY --chmod=0755 --from=build /out/libmilvus-planparser.so /milvus/lib/libmilvus-planparser.so',
        'COPY --from=build /out/milvus /milvus/bin/milvus',
        'COPY --from=rdkafka-build /out/rdkafka/lib/librdkafka.so.1 /milvus/lib/librdkafka.so',
        'COPY --from=rdkafka-build /out/rdkafka/lib/librdkafka.so.1 /milvus/lib/librdkafka.so.1',
    ]
    assert len(copies) == 7
    assert copies[-1] == 'COPY --from=build /out/go-context/ /milvus/go-context/'
    assert shlex.split(copies[5]) == [
        'COPY', '--chmod=0644',
        *['deployment/vendors/milvus/rdkafka-20261115/' + name for name in (
            'librdkafka-v2.6.1.tar.gz', 'LICENSES.txt', 'source.lock.json', 'probe.c',
            'preserve-no-plugins.patch', 'tag.api-response.json', 'commit.api-response.json')],
        '/usr/share/deepresearch/milvus-rdkafka/',
    ]
    assert not any(line.startswith('ADD ') for line in final)
    assert [line for line in final if line.startswith('RUN ')] == [
        'RUN chmod 0755 /usr/share/deepresearch /usr/share/deepresearch/milvus-rdkafka']


def test_repackaged_runtime_retains_exact_fixed_image_startup_contract():
    final = instructions()[instructions().index('FROM scratch') + 1:]
    env = next(line for line in final if line.startswith('ENV '))
    assert dict(item.split('=', 1) for item in shlex.split(env[4:])) == {
        'PATH': '/milvus/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
        'LD_LIBRARY_PATH': '/milvus/lib::/usr/lib', 'LD_PRELOAD': ':/milvus/lib/libjemalloc.so',
        'MALLOC_CONF': 'background_thread:true', 'OPENSSL_MODULES': '/milvus/lib/ossl-modules',
        'ASAN_OPTIONS': 'detect_leaks=1:detect_container_overflow=0',
    }
    assert 'USER milvus:milvus' in final
    assert 'WORKDIR /milvus/' in final
    entrypoint = next(line for line in final if line.startswith('ENTRYPOINT '))
    assert json.loads(entrypoint.removeprefix('ENTRYPOINT ')) == ['/tini', '--']
    assert next(line for line in final if line.startswith('LABEL ')) == (
        'LABEL org.opencontainers.image.ref.name=ubuntu org.opencontainers.image.version=22.04')
    # These fields were absent from the pinned original Config. Do not invent defaults.
    assert not any(re.match(r'^(CMD|VOLUME|EXPOSE|HEALTHCHECK|STOPSIGNAL|SHELL)\s', line) for line in final)


def test_internal_tls_patch_is_hash_bound_and_tests_are_required_before_runtime_build():
    vendor = ROOT / 'deployment/vendors/milvus'
    locked = json.loads((vendor / 'source.lock.json').read_text(encoding='utf-8'))
    patch = locked['maintainer_internal_TLS_source_patch_20261027']
    lines = instructions()
    for name, hash_key in ((patch['patch_file'], 'patch_file_sha256'), (patch['test_file'], 'test_file_sha256')):
        assert hashlib.sha256((vendor / name).read_bytes()).hexdigest() == patch[hash_key]
        assert locked['files'][name] == patch[hash_key]
    application = next(line for line in lines if line.startswith('RUN echo ') and patch['original_file_sha256'] in line)
    assert patch['patch_file_sha256'] in application
    assert patch['test_file_sha256'] in application
    assert patch['patched_file_sha256'] in application
    assert 'patch --batch --forward --fuzz=0 -p1' in application
    assert application.index(patch['original_file_sha256']) < application.index('patch --batch')
    assert application.index('patch --batch') < application.index(patch['patched_file_sha256'])
    test = next(line for line in lines if patch['Go_test_command'] in line)
    main = next(line for line in lines if '-o /out/milvus ./cmd/main.go' in line)
    assert lines.index(test) < lines.index(main) < lines.index('FROM scratch')


@pytest.mark.parametrize('mode', ['produce', 'verified', 'corrupt'])
def test_hosted_milvus_native_job_handoff(tmp_path, monkeypatch, mode):
    calls = []
    for key, value in {'GITHUB_ACTIONS': 'true', 'RUNNER_ENVIRONMENT': 'github-hosted', 'RUNNER_OS': 'Linux'}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(legacy, 'ROOT', tmp_path)
    monkeypatch.setattr(legacy, 'prepare_source', lambda *args: None)
    monkeypatch.setattr(legacy, 'snapshot_recipe', lambda source: '')
    monkeypatch.setattr(legacy, 'prepare_packages', lambda directory: None)
    monkeypatch.setattr(legacy, 'build_native', lambda *args: calls.append('native'))
    monkeypatch.setattr(legacy.subprocess, 'run', lambda command, **kwargs: calls.append(command))
    archive = tmp_path / '.cache/eval/milvus-native.tar'
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b'ci-native-image')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if mode == 'produce':
        legacy.main(native_only=True)
        assert calls[-1] == 'native' and not any(cmd[0] == 'docker' for cmd in calls)
    elif mode == 'verified':
        legacy.main(native_archive_sha256=digest)
        assert 'native' not in calls
        assert [cmd[:3] for cmd in calls if cmd[0] == 'docker'] == [
            ['docker', 'image', 'load'], ['docker', 'image', 'inspect'], ['docker', 'build', '--platform']]
        assert calls[1][-1] == str(archive) and calls[2][-1] == legacy.NATIVE_IMAGE
    else:
        archive.write_bytes(b'changed')
        with pytest.raises(ValueError, match='exact native archive'):
            legacy.main(native_archive_sha256=digest)
        assert not any(cmd[0] == 'docker' for cmd in calls)


def test_ci_and_security_share_verified_native_builds():
    import yaml

    jobs = yaml.safe_load((ROOT / '.github/workflows/ci.yml').read_bytes())['jobs']
    action = './.github/actions/milvus-native'
    producer = jobs['milvus-native']['steps']
    assert next(s['uses'] for s in producer if s.get('id') == 'pack') == action
    security = yaml.safe_load((ROOT / '.github/workflows/security.yml').read_bytes())['jobs']
    group = jobs['milvus-native']['concurrency']
    lock = security['application-image-scan']['concurrency']
    assert group == 'milvus-native-${{ github.event_name }}-${{ github.ref }}-${{ github.sha }}'
    assert "matrix.name == 'milvus'" in lock
    assert "format('milvus-native-{0}-{1}-{2}', github.event_name, github.ref, github.sha)" in lock
    scan = security['application-image-scan']['steps']
    assert next(s['uses'] for s in scan if s.get('id') == 'native') == action
    assert any('--native-archive-sha256 "${{ steps.native.outputs.sha256 }}"' in s.get('run', '') for s in scan)
    steps = yaml.safe_load((ROOT / action / 'action.yml').read_bytes())['runs']['steps']
    build = next(step for step in steps if '--native-only' in step.get('run', ''))
    assert build['if'] == "steps.restore.outputs.cache-matched-key == ''"
    assert legacy.NATIVE_IMAGE in build['run']
    for job in ('real-components', 'enterprise-compose-smoke'):
        assert jobs[job]['needs'] == 'milvus-native'
        steps = jobs[job]['steps']
        restore = next(s['with'] for s in steps if s.get('uses') == 'actions/cache/restore@v5')
        assert restore == {'path': '.cache/eval/milvus-native.tar',
                           'key': '${{ needs.milvus-native.outputs.cache_key }}', 'fail-on-cache-miss': True}
        assert any('--native-archive-sha256 "${{ needs.milvus-native.outputs.sha256 }}"' in s.get('run', '')
                   for s in steps)


def test_native_cache_rejects_wrong_inputs_or_changed_archive(tmp_path):
    import os
    import shutil
    import subprocess

    import yaml

    action = yaml.safe_load((ROOT / '.github/actions/milvus-native/action.yml').read_bytes())
    commands = {s['id']: s['run'] for s in action['runs']['steps'] if 'id' in s and 'run' in s}
    bash = Path(shutil.which('git')).parents[1] / 'bin/bash.exe' if os.name == 'nt' else 'bash'
    output = tmp_path / 'outputs'
    env = dict(os.environ, GITHUB_OUTPUT=str(output))

    def run(step, **variables):
        output.write_bytes(b'')
        return subprocess.run([bash, '-eo', 'pipefail', '-c', commands[step]], cwd=tmp_path,
                              env={**env, **variables}).returncode

    subprocess.run(['git', 'init', '-q'], cwd=tmp_path, check=True)
    recipe = tmp_path / legacy.NATIVE_RECIPE.relative_to(ROOT)
    recipe.parent.mkdir(parents=True)
    archive = tmp_path / '.cache/eval/milvus-native.tar'
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b'original')

    def prefix(content):
        recipe.write_bytes(content)
        subprocess.run(['git', 'add', str(recipe)], cwd=tmp_path, check=True)
        assert run('inputs') == 0
        return dict(line.split('=', 1) for line in output.read_text().splitlines())['prefix']

    first = prefix(b'first')
    assert run('verify', PREFIX=first, MATCH='', PREVIOUS='') == 0
    key = dict(line.split('=', 1) for line in output.read_text().splitlines())['cache_key']
    assert run('verify', PREFIX=first, MATCH=key, PREVIOUS='') == 0
    assert run('verify', PREFIX=prefix(b'changed'), MATCH=key, PREVIOUS='') != 0
    previous = re.search(r'previous=(milvus-native-v1-linux-amd64-[0-9a-f]{64}-[0-9a-f]{64})"', commands['inputs'])[1]
    assert run('verify', PREFIX=first, MATCH=previous, PREVIOUS=previous) != 0
    assert run('verify', PREFIX=first, MATCH=key, PREVIOUS=key) != 0
    archive.write_bytes(b'changed')
    assert run('verify', PREFIX=first, MATCH=key, PREVIOUS='') != 0
