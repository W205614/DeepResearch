"""No network: reject unbound downloads and verify credential isolation."""

from copy import deepcopy
import hashlib
from io import BytesIO
import json
from urllib.error import HTTPError, URLError

import pytest

from scripts import fetch_approved_image as fetch
from scripts import runtime_ci_inventory as inventory


class Response(BytesIO):
    def __init__(self, data, declared=None):
        super().__init__(data)
        self.headers = {} if declared is None else {"Content-Length": str(declared)}


@pytest.fixture(autouse=True)
def transport_only_publication_stub(monkeypatch):
    # Live release checks have dedicated positive/cache-bypass tests in test_artifact_publication.
    monkeypatch.setattr(fetch, "verify_release_publication", lambda *args, **kwargs: {"published_verified_live": True})


def download_fixture():
    data = b"fixed-OCI-fixture-not-an-actual-archive"
    return (
        data,
        {"archive_bytes": len(data), "archive_sha256": hashlib.sha256(data).hexdigest()},
        {
            "repository": fetch.REPOSITORY,
            "asset_id": 678114320,
            "asset_name": "approved-minio-151cd83d.oci.tar",
            "asset_sha256": hashlib.sha256(data).hexdigest(),
            "api_url": "https://api.github.com/repos/" + fetch.REPOSITORY + "/releases/assets/678114320",
        },
    )


def test_redirect_drops_token_and_only_writes_complete_bound_bytes(tmp_path, monkeypatch):
    data, binding, transport = download_fixture()
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(request)
            if len(calls) == 1:
                raise HTTPError(
                    request.full_url,
                    302,
                    "redirect",
                    {"Location": "https://release-assets.githubusercontent.com/fixed?signed=fixture"},
                    None,
                )
            return Response(data, len(data))

    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-secret-never-forward")
    monkeypatch.setattr(fetch, "build_opener", lambda handler: Opener())
    target = tmp_path / "approved.tar"
    assert fetch.download_archive(target, binding, transport) == target
    assert target.read_bytes() == data
    assert calls[0].get_header("Authorization") == "Bearer synthetic-secret-never-forward"
    assert calls[1].get_header("Authorization") is None
    assert "api.github.com/repos/" in calls[0].full_url


def test_early_eof_resumes_exact_range_without_forwarding_token(tmp_path, monkeypatch):
    data, binding, transport = download_fixture()
    calls = []

    class Partial(Response):
        status = 200

        def geturl(self):
            return "https://release-assets.githubusercontent.com/fixed?signed=fixture"

    class Opener:
        def open(self, request, timeout):
            calls.append(request)
            if len(calls) == 1:
                return Partial(data[:10], len(data))
            assert request.get_header("Range") == f"bytes=10-{len(data)-1}"
            result = Partial(data[10:], len(data)-10)
            result.status = 206
            result.headers["Content-Range"] = f"bytes 10-{len(data)-1}/{len(data)}"
            return result

    monkeypatch.setenv("GITHUB_TOKEN", "synthetic-secret-never-forward")
    monkeypatch.setattr(fetch, "build_opener", lambda handler: Opener())
    target = tmp_path / "approved.tar"
    fetch.download_archive(target, binding, transport)
    assert target.read_bytes() == data
    assert len(calls) == 2
    assert calls[0].get_header("Authorization") == "Bearer synthetic-secret-never-forward"
    assert calls[1].get_header("Authorization") is None


@pytest.mark.parametrize("mode", ["ignored-range", "wrong-range", "changed-body", "untrusted-url", "repeated-eof"])
def test_resume_rejects_unproved_or_incomplete_bytes(tmp_path, monkeypatch, mode):
    data, binding, transport = download_fixture()
    calls = []
    received = 0

    class Partial(Response):
        status = 200

        def geturl(self):
            return "https://attacker.invalid/archive" if mode == "untrusted-url" else "https://objects.githubusercontent.com/fixed"

    class Opener:
        def open(self, request, timeout):
            nonlocal received
            calls.append(request)
            if len(calls) == 1:
                received = 10
                return Partial(data[:10], len(data))
            start = received
            payload = data[start:]
            if mode == "changed-body":
                payload = b"x" * len(payload)
            elif mode == "repeated-eof":
                payload = payload[:1]
            result = Partial(payload, len(data)-start)
            received += len(payload)
            result.status = 200 if mode == "ignored-range" else 206
            result.headers["Content-Range"] = "bytes 0-1/2" if mode == "wrong-range" else f"bytes {start}-{len(data)-1}/{len(data)}"
            return result

    monkeypatch.setattr(fetch, "build_opener", lambda handler: Opener())
    target = tmp_path / "approved.tar"
    with pytest.raises(fetch.DispositionError):
        fetch.download_archive(target, binding, transport)
    assert not target.exists()
    assert len(calls) <= 3
    if mode == "untrusted-url":
        assert len(calls) == 1


@pytest.mark.parametrize(
    "redirect",
    [
        "http://release-assets.githubusercontent.com/object",
        "https://release-assets.githubusercontent.com.attacker.invalid/object",
        "https://attacker.invalid/object",
        "https://user:password@release-assets.githubusercontent.com/object",
        "https://objects.githubusercontent.com:8443/object",
        "file:///tmp/artifact",
    ],
)
def test_untrusted_redirect_never_receives_token_or_second_request(tmp_path, monkeypatch, redirect):
    _, binding, transport = download_fixture()
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(request)
            raise HTTPError(request.full_url, 302, "redirect", {"Location": redirect}, None)

    monkeypatch.setattr(fetch, "build_opener", lambda handler: Opener())
    with pytest.raises(fetch.DispositionError, match="Unrecognized"):
        fetch.download_archive(tmp_path / "approved.tar", binding, transport)
    assert len(calls) == 1
    assert not (tmp_path / "approved.tar").exists()


@pytest.mark.parametrize("mode", ["truncated", "oversize", "different", "bad-length"])
def test_incomplete_or_changed_archive_is_never_promoted(tmp_path, monkeypatch, mode):
    data, binding, transport = download_fixture()
    content = {
        "truncated": data[:-1],
        "oversize": data + b"x",
        "different": b"x" * len(data),
        "bad-length": data,
    }[mode]

    class Opener:
        def open(self, request, timeout):
            return Response(content, len(data) + 1 if mode == "bad-length" else None)

    monkeypatch.setattr(fetch, "build_opener", lambda handler: Opener())
    with pytest.raises(fetch.DispositionError):
        fetch.download_archive(tmp_path / "approved.tar", binding, transport)
    assert not (tmp_path / "approved.tar").exists()


def test_wrong_repository_or_existing_archive_is_not_replaced(tmp_path, monkeypatch):
    _, binding, transport = download_fixture()
    monkeypatch.setattr(fetch, "build_opener", lambda *args: pytest.fail("must not send request"))
    wrong = dict(transport, repository="attacker/project")
    with pytest.raises(fetch.DispositionError):
        fetch.download_archive(tmp_path / "approved.tar", binding, wrong)
    target = tmp_path / "approved.tar"
    target.write_bytes(b"keep-for-investigation")
    with pytest.raises(fetch.DispositionError, match="Existing archive differs"):
        fetch.download_archive(target, binding, transport)
    assert target.read_bytes() == b"keep-for-investigation"


def test_signed_url_and_token_never_appear_in_main_failure_output(tmp_path, monkeypatch, capsys):
    _, binding, transport = download_fixture()
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"transport": transport}), encoding="utf-8")
    monkeypatch.setattr(fetch, "ROOT", tmp_path)
    monkeypatch.setattr(fetch, "POLICY", policy)
    monkeypatch.setattr(fetch, "load_binding", lambda: binding)
    monkeypatch.setattr(
        fetch,
        "download_archive",
        lambda *args: (_ for _ in ()).throw(
            URLError("https://objects.githubusercontent.com/?signed=SECRET;Bearer TOKEN")
        ),
    )
    output = tmp_path / "result.json"
    monkeypatch.setattr("sys.argv", ["fetch", "--output", str(output)])
    with pytest.raises(SystemExit) as error:
        fetch.main()
    assert error.value.code == 1
    text = capsys.readouterr().out + output.read_text(encoding="utf-8")
    assert "SECRET" not in text and "TOKEN" not in text and "objects.githubusercontent" not in text
    assert json.loads(output.read_text(encoding="utf-8"))["mode"] == "failed_closed"


def test_classic_engine_config_id_requires_exact_diffids_arch_and_os():
    binding = {
        "index_digest": "sha256:index",
        "platform_manifest_digest": "sha256:manifest",
        "config_digest": "sha256:config",
        "diff_ids": ["sha256:layer"],
    }
    actual = {
        "Id": "sha256:config",
        "RootFS": {"Layers": ["sha256:layer"]},
        "Os": "linux",
        "Architecture": "amd64",
    }
    assert fetch.exact_image(actual, binding)
    for key, value in [
        ("Id", "sha256:other"),
        ("RootFS", {"Layers": ["sha256:changed"]}),
        ("Os", "windows"),
        ("Architecture", "arm64"),
    ]:
        changed = dict(actual, **{key: value})
        assert not fetch.exact_image(changed, binding)


def test_minio_load_failure_cannot_retag_or_rebuild(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(fetch, "inspect", lambda reference: None)

    class Result:
        returncode = 1

    def run(args, **kwargs):
        calls.append(args)
        return Result()

    monkeypatch.setattr(fetch.subprocess, "run", run)
    with pytest.raises(fetch.DispositionError, match="could not load"):
        fetch.load_image(
            tmp_path / "approved.tar",
            {"index_digest": "sha256:index", "config_digest": "sha256:config"},
            fetch.SCAN_TAG,
        )
    assert len(calls) == 1 and calls[0][1] == "load"


def test_inventory_fixed_artifact_cannot_spread_to_other_service_or_rebuild(tmp_path, monkeypatch):
    monkeypatch.setattr(inventory, "load_binding", lambda root: {})
    config = {
        "services": {
            "minio": {"image": inventory.APPROVED_MINIO},
            "redis": {"image": "redis:7.4.11-alpine"},
            "app": {"build": {"context": str(tmp_path), "dockerfile": "Dockerfile"}},
        }
    }
    vendor, custom = inventory.matrices(config, tmp_path)
    assert [(v["services"], v["approved_artifact"]) for v in vendor["include"]] == [
        ("minio", True),
        ("redis", False),
    ]
    assert custom["include"][0]["services"] == "app"
    for mutate in (
        lambda c: c["services"]["minio"].update(build={"context": str(tmp_path)}),
        lambda c: c["services"]["minio"].update(image="rebuilt-minio:new"),
        lambda c: c["services"].update(other={"image": inventory.APPROVED_MINIO}),
    ):
        altered = deepcopy(config)
        mutate(altered)
        with pytest.raises(ValueError):
            inventory.matrices(altered, tmp_path)


@pytest.mark.parametrize("suffix", ["a" * 63, "a" * 65, "g" * 64, "a" * 64 + "extra"])
def test_inventory_rejects_malformed_digest_before_ci_matrix(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(inventory, "load_binding", lambda root: {})
    config = {
        "services": {
            "minio": {"image": inventory.APPROVED_MINIO},
            "clamav": {"image": "clamav/clamav:1.4.6_base@sha256:" + suffix},
        }
    }
    with pytest.raises(ValueError, match="complete SHA256"):
        inventory.matrices(config, tmp_path)


def test_grafana_matrix_has_independent_artifact_namespace_and_no_rebuild(tmp_path, monkeypatch):
    monkeypatch.setattr(inventory, "load_binding", lambda root: {})
    monkeypatch.setattr(inventory, "load_grafana_binding", lambda root: {})
    config = {
        "services": {
            "minio": {"image": inventory.APPROVED_MINIO},
            "grafana": {"image": inventory.APPROVED_GRAFANA},
            "other": {"image": "alpine:3.24.3"},
        }
    }
    matrix, _ = inventory.matrices(config, tmp_path)
    approved = {r["artifact"]: r for r in matrix["include"] if r["approved_artifact"]}
    assert set(approved) == {"minio", "grafana"}
    for update in ({"build": {"context": str(tmp_path)}}, {"image": "unreviewed-grafana:new"}):
        changed = deepcopy(config)
        changed["services"]["grafana"].update(update)
        with pytest.raises(ValueError):
            inventory.matrices(changed, tmp_path)
    changed = deepcopy(config)
    changed["services"]["other"]["image"] = inventory.APPROVED_GRAFANA
    with pytest.raises(ValueError, match="namespaces"):
        inventory.matrices(changed, tmp_path)


def test_source_grafana_stays_in_vendor_full_scan_matrix_and_out_of_generic_builds(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(inventory, 'load_binding', lambda root: {})
    monkeypatch.setattr(inventory, 'load_grafana_source_profile', lambda root: calls.append(root))
    config = {'services': {'minio': {'image': inventory.APPROVED_MINIO},
                           'grafana': {'image': inventory.SOURCE_GRAFANA},
                           'agent': {'build': {'context': str(tmp_path)}}}}
    vendor, custom = inventory.matrices(config, tmp_path)
    rows = [row for row in vendor['include'] if row['artifact'] == 'grafana']
    assert len(rows) == 1 and rows[0]['source_build_profile'] == inventory.SOURCE_PROFILE
    assert rows[0]['image'] == inventory.SOURCE_GRAFANA and rows[0]['services'] == 'grafana'
    assert rows[0]['approved_artifact'] is False
    assert [row['name'] for row in custom['include']] == ['agent']
    assert calls == [tmp_path]
    for extra in ({'image': inventory.SOURCE_GRAFANA},
                  {'image': inventory.SOURCE_GRAFANA, 'build': {'context': str(tmp_path)}}):
        altered = deepcopy(config)
        altered['services']['other'] = extra
        with pytest.raises(ValueError, match='namespaces'):
            inventory.matrices(altered, tmp_path)
    config['services']['grafana']['build'] = {'context': str(tmp_path)}
    with pytest.raises(ValueError, match='profile-bound build entry'):
        inventory.matrices(config, tmp_path)


def test_go_fixed_minio_requires_its_source_profile_and_cannot_inherit_old_approval(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(inventory, 'load_minio_source_profile', lambda root: calls.append(root))
    config = {'services': {'minio': {'image': inventory.SOURCE_MINIO},
                           'agent': {'build': {'context': str(tmp_path)}}}}
    vendor, custom = inventory.matrices(config, tmp_path)
    row, = vendor['include']
    assert row['image'] == inventory.SOURCE_MINIO and row['artifact'] == 'minio'
    assert row['source_build_profile'] == inventory.MINIO_PROFILE and row['approved_artifact'] is False
    assert calls == [tmp_path] and [row['name'] for row in custom['include']] == ['agent']
    copied = deepcopy(config)
    copied['services']['other'] = {'image': inventory.SOURCE_MINIO}
    with pytest.raises(ValueError, match='namespaces'):
        inventory.matrices(copied, tmp_path)
    config['services']['minio']['build'] = {'context': str(tmp_path)}
    with pytest.raises(ValueError, match='profile-bound build entry'):
        inventory.matrices(config, tmp_path)


def test_minio_inventory_selects_only_the_new_native_consumer_and_exact_recipe(tmp_path, monkeypatch):
    import scripts
    from types import SimpleNamespace

    path = 'deployment/docker/Dockerfile.minio-otel-20261115'
    recipe = tmp_path / path
    recipe.parent.mkdir(parents=True)
    recipe.write_text('FROM scratch\n')
    profile = {'profile': 'minio-otel-source-20261115', 'image': 'deepresearch-minio-source:20261115',
               'context': '.', 'dockerfile': path,
               'source_inputs': {path: inventory.candidate.file_hash(recipe)}}
    calls = []
    monkeypatch.setattr(scripts, 'check_minio_otel_20261115', SimpleNamespace(
        DOCKERFILE=path, load_profile=lambda root: calls.append(root) or profile), raising=False)
    monkeypatch.setattr(scripts, 'check_minio_source_build_20261112', SimpleNamespace(
        load_profile=lambda *_: pytest.fail('old Go-only consumer must not validate new native subject')), raising=False)
    assert inventory.load_minio_source_profile(tmp_path) == profile and calls == [tmp_path]
    recipe.write_text('FROM changed\n')
    with pytest.raises(ValueError, match='current build entry'):
        inventory.load_minio_source_profile(tmp_path)


@pytest.mark.parametrize('version', ['20261112', '20261113'])
def test_new_default_inventory_does_not_treat_the_old_go_only_namespace_as_native_review(tmp_path, version):
    config = {'services': {'minio': {'image': 'deepresearch-minio-source:' + version}}}
    with pytest.raises(ValueError, match='exact artifact or reviewed source profile'):
        inventory.matrices(config, tmp_path)


def test_source_grafana_inventory_binds_selected_recipe_and_does_not_claim_old_approval(tmp_path, monkeypatch):
    import scripts
    from types import SimpleNamespace

    dockerfile = tmp_path / inventory.SOURCE_DOCKERFILE
    dockerfile.parent.mkdir(parents=True)
    dockerfile.write_text('FROM scratch\n')
    from scripts.build_grafana_20261211 import REVIEW

    reviewed = tmp_path / REVIEW
    reviewed.parent.mkdir(parents=True)
    reviewed.write_text('synthetic security review\n')
    active_dockerfile = tmp_path / inventory.GRAFANA_1328_DOCKERFILE
    active_dockerfile.write_text('FROM checked-donor\n')
    profile_path = tmp_path / inventory.SOURCE_PROFILE_PATH
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_path.write_text('synthetic exact profile\n')
    profile = {'profile': inventory.SOURCE_PROFILE, 'image': inventory.SOURCE_GRAFANA,
               'context': '.', 'dockerfile': inventory.SOURCE_DOCKERFILE,
               'source_inputs': {inventory.SOURCE_DOCKERFILE: inventory.candidate.file_hash(dockerfile)}}
    monkeypatch.setattr(scripts, 'check_grafana_source_build_20261114',
                        SimpleNamespace(load_profile=lambda root: profile), raising=False)
    selection = inventory.grafana_selection(tmp_path)
    assert selection['profile'] == inventory.GRAFANA_1328_PROFILE and selection['mode'] == 'source_build'
    assert selection['published'] is False and 'authorization_verified' not in selection
    assert selection['recipe_sha256'] == inventory.candidate.file_hash(active_dockerfile)
    assert selection['subject'] == {
        'build_profile': inventory.GRAFANA_1328_PROFILE,
        'security_review_sha256': inventory.candidate.file_hash(reviewed),
    }
    assert selection['retained_asset_source'] == {'build_profile': inventory.SOURCE_PROFILE,
                                                   'profile_sha256': inventory.candidate.file_hash(profile_path)}
    dockerfile.write_text('FROM changed-recipe\n')
    with pytest.raises(ValueError, match='exact current build entry'):
        inventory.load_grafana_source_profile(tmp_path)
