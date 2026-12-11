"""Derive vendor-image CI matrix from the exact Compose source being checked."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.image_disposition import load_binding  # noqa: E402
from scripts import check_grafana_release_20261107 as candidate  # noqa: E402

APPROVED_MINIO = "deepresearch-approved-minio:20261026"
APPROVED_GRAFANA = candidate.APPROVED_TAG
SOURCE_GRAFANA = 'deepresearch-grafana-source:20261114'
SOURCE_PROFILE = 'grafana-source-20261114'
SOURCE_DOCKERFILE = 'deployment/docker/Dockerfile.grafana-20261114'
SOURCE_PROFILE_PATH = Path('deployment/security/grafana-source-20261114-profile.json')
GRAFANA_1326 = 'deepresearch-grafana-source:20261122'
GRAFANA_1326_PROFILE = 'grafana-source-20261122'
GRAFANA_1326_DOCKERFILE = 'deployment/docker/Dockerfile.grafana-20261122'
GRAFANA_1328 = 'deepresearch-grafana-source:20261211'
GRAFANA_1328_PROFILE = 'grafana-source-20261211'
GRAFANA_1328_DOCKERFILE = 'deployment/docker/Dockerfile.grafana-20261211'
GRAFANA_IMAGES = {APPROVED_GRAFANA, SOURCE_GRAFANA, GRAFANA_1326, GRAFANA_1328}
SOURCE_MINIO = 'deepresearch-minio-source:20261115'
MINIO_PROFILE = 'minio-otel-source-20261115'
ALPINE_MINIO = 'deepresearch-minio-alpine:20261121'
ALPINE_MINIO_PROFILE = 'minio-alpine-source-20261121'
MINIO_IMAGES = {APPROVED_MINIO, SOURCE_MINIO, ALPINE_MINIO}
SOURCE_PROFILES = {SOURCE_GRAFANA: SOURCE_PROFILE, GRAFANA_1326: GRAFANA_1326_PROFILE,
                   GRAFANA_1328: GRAFANA_1328_PROFILE,
                   SOURCE_MINIO: MINIO_PROFILE, ALPINE_MINIO: ALPINE_MINIO_PROFILE}


def load_grafana_binding(root):
    """The new namespace has its own exact request and genuine authorization."""
    request = candidate.load_request(root)
    auth = candidate.read_json(candidate.repository_file(root, candidate.AUTH_PATH.as_posix()))
    candidate.validate_authorization(auth, request)
    if request['binding']['approved_tag'] != APPROVED_GRAFANA:
        raise ValueError('Current Grafana image namespace differs from its new approval')
    return request['binding']


def load_grafana_source_profile(root):
    from scripts import check_grafana_source_build_20261114 as source_candidate

    profile = source_candidate.load_profile(root)
    if (profile['profile'] != SOURCE_PROFILE or profile['image'] != SOURCE_GRAFANA
            or profile['context'] != '.' or profile['dockerfile'] != SOURCE_DOCKERFILE
            or profile['source_inputs'].get(SOURCE_DOCKERFILE) != candidate.file_hash(root / SOURCE_DOCKERFILE)):
        raise ValueError('Grafana source profile does not bind the exact current build entry')
    return profile


def grafana_selection(root):
    load_grafana_source_profile(root)
    digest = candidate.file_hash(root / SOURCE_PROFILE_PATH)
    from scripts import build_grafana_20261211 as grafana

    return {'image': GRAFANA_1328, 'profile': 'grafana-source-20261211',
            'recipe_sha256': candidate.file_hash(root / GRAFANA_1328_DOCKERFILE),
            'mode': 'source_build', 'published': False,
            'subject': {'build_profile': GRAFANA_1328_PROFILE,
                        'security_review_sha256': candidate.file_hash(root / grafana.REVIEW)},
            'retained_asset_source': {'build_profile': SOURCE_PROFILE, 'profile_sha256': digest}}


def load_minio_source_profile(root):
    from scripts import check_minio_otel_20261115 as source
    profile = source.load_profile(root)
    if (profile['profile'] != MINIO_PROFILE or profile['image'] != SOURCE_MINIO
            or profile['context'] != '.' or profile['dockerfile'] != source.DOCKERFILE
            or profile['source_inputs'].get(source.DOCKERFILE) != candidate.file_hash(root / source.DOCKERFILE)):
        raise ValueError('MinIO source profile does not bind the current build entry')
    return profile


def matrices(configuration, root):
    """Never let a rebuild or another service inherit the fixed-artifact approval."""
    minio = configuration.get("services", {}).get("minio", {})
    if minio.get('build'):
        raise ValueError('MinIO source builds must use the profile-bound build entry')
    if minio.get('image') == SOURCE_MINIO:
        load_minio_source_profile(root)
    elif minio.get('image') == ALPINE_MINIO:
        from scripts import build_minio_alpine_20261121 as alpine
        from scripts.go_lock_upgrade_20261122 import verify_locks

        verify_locks(root)
        if (alpine.PROFILE != ALPINE_MINIO_PROFILE or alpine.IMAGE != ALPINE_MINIO
                or not (root / alpine.DOCKERFILE).is_file()):
            raise ValueError('Alpine MinIO must bind its exact build entry')
    elif minio.get('image') == APPROVED_MINIO:
        load_binding(root)
    else:
        raise ValueError('MinIO must select its exact artifact or reviewed source profile')
    if "grafana" in configuration.get("services", {}):
        grafana = configuration["services"]["grafana"]
        if grafana.get("build"):
            raise ValueError('Grafana source builds must use the profile-bound build entry')
        if grafana.get('image') in {SOURCE_GRAFANA, GRAFANA_1326, GRAFANA_1328}:
            load_grafana_source_profile(root)
            if grafana.get('image') == GRAFANA_1326 and not (root / GRAFANA_1326_DOCKERFILE).is_file():
                raise ValueError('Grafana 13.2.7 must bind its exact build entry')
            if grafana.get('image') == GRAFANA_1328:
                from scripts import check_grafana_20261211 as refreshed

                refreshed.load_proof(root)
                grafana_selection(root)
        elif grafana.get('image') == APPROVED_GRAFANA:
            load_grafana_binding(root)
        else:
            raise ValueError('Grafana must select an exact approved artifact or the reviewed source profile')
    by_reference, custom = {}, {}
    for name, definition in configuration["services"].items():
        reference = definition.get("image")
        if reference and "@" in reference and not re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", reference):
            raise ValueError("Runtime image digest must be a complete SHA256 descriptor")
        if ((reference in MINIO_IMAGES and name != "minio")
                or (reference in GRAFANA_IMAGES and name != "grafana")):
            raise ValueError("Approved or source-profile namespaces cannot spread to another service")
        if definition.get("build"):
            build = definition["build"]
            context = Path(build["context"]).resolve()
            if not context.is_relative_to(root) or build.get("args") or build.get("target"):
                raise ValueError("Custom build context/args require explicit security inventory support")
            filename = build.get("dockerfile", "Dockerfile")
            key = (str(context.relative_to(root)).replace("\\", "/") or ".", filename)
            if name == 'backend' and key != ('.', 'business-backend/Dockerfile'):
                raise ValueError('Backend must include the exact reviewed BusyBox source build context')
            custom.setdefault(key, []).append(name)
            continue
        reference = definition.get("image")
        if not reference:
            raise ValueError("Runtime service has no inspectable image")
        by_reference.setdefault(reference, []).append(name)
    matrix = {"include": [{"name": "-".join(services), "image": image, "services": ",".join(services),
                            "approved_artifact": image in {APPROVED_MINIO, APPROVED_GRAFANA},
                            "artifact": "minio" if image in MINIO_IMAGES else "grafana" if image in GRAFANA_IMAGES else "",
                            "source_build_profile": SOURCE_PROFILES.get(image, ""),
                            "native_jvm_profile": "keycloak" if "keycloak" in services else ""}
                           for image, services in sorted(by_reference.items())]}
    custom_matrix = {"include": [{"name": services[0], "context": key[0], "dockerfile": key[1], "services": ",".join(services),
                                 "native_jvm_profile": "keycloak" if "keycloak" in services else "business-java" if "backend" in services else ""}
                                for key, services in sorted(custom.items())]}
    return matrix, custom_matrix


def resolve_configuration(root):
    """Read Compose only; never create, start, stop, or remove containers."""
    compose = root / 'compose.yaml'
    environment = dict(os.environ)
    for key in re.findall(r'\$\{([A-Z][A-Z0-9_]*):\?', compose.read_text(encoding='utf-8')):
        environment[key] = 'ci-inventory-fixture-' + key.lower()
    empty = root / '.cache/runtime-inventory-empty.env'
    empty.parent.mkdir(parents=True, exist_ok=True)
    empty.write_text('', encoding='utf-8')
    result = subprocess.run(['docker', 'compose', '--env-file', str(empty), '-f', str(compose), '-p', 'dr-ci-inventory',
                             'config', '--format', 'json'], env=environment, cwd=root, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError('Compose inventory cannot be resolved; private output withheld')
    return candidate.strict_json(result.stdout)


def build_record(root=ROOT):
    configuration = resolve_configuration(root)
    if configuration['services']['grafana']['image'] != GRAFANA_1328:
        raise ValueError('The current runtime must select the reviewed Grafana 13.2.8 build')
    matrix, custom_matrix = matrices(configuration, root)
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    workflow_files = sorted(p.relative_to(root).as_posix() for p in (root / '.github/workflows').iterdir()
                            if p.is_file() and p.suffix in {'.yml', '.yaml'})
    return {'schema': 'runtime-image-inventory-v2', 'source_commit': head,
            'github_sha': os.environ.get('GITHUB_SHA'),
            'compose_sha256': candidate.file_hash(root / 'compose.yaml'),
            'workflow_sha256': {name: candidate.file_hash(root / name) for name in workflow_files},
            'resolved_configuration_sha256': hashlib.sha256(json.dumps(configuration, sort_keys=True,
                separators=(',', ':')).encode()).hexdigest(),
            'vendor_matrix': matrix, 'custom_matrix': custom_matrix,
            'grafana_selection': grafana_selection(root)}


def inventory():
    root = Path(__file__).resolve().parents[1]
    record = build_record(root)
    matrix, custom_matrix = record['vendor_matrix'], record['custom_matrix']
    output = root / '.cache/eval/runtime-image-inventory.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, indent=2), encoding='utf-8')
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as stream:
            stream.write('matrix=' + json.dumps(matrix, separators=(',', ':')) + '\n')
            stream.write('custom_matrix=' + json.dumps(custom_matrix, separators=(',', ':')) + '\n')
    return record


if __name__ == '__main__':
    value = inventory()
    print(json.dumps({'vendor_images': len(value['vendor_matrix']['include']), 'compose_sha256': value['compose_sha256']}))
