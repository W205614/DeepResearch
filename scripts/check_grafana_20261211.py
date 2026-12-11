"""Verify the exact rebuilt Grafana image and both complete scanner reports."""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import build_grafana_20261211 as runtime  # noqa: E402
from scripts import check_minio_os_20261113 as scans  # noqa: E402
from scripts.check_native_jvm import validate_source  # noqa: E402
from scripts.go_stdlib_rebuild_20261112 import require  # noqa: E402


def load_proof(root=ROOT):
    proof = scans.read(root / runtime.REVIEW)
    require(proof['schema'] == 'grafana-1328-exact-security-v1'
            and proof['version'] == runtime.VERSION and proof['revision'] == runtime.COMMIT
            and proof['binary_redistribution_approved'] is False,
            'Grafana security review identity differs')
    inputs = {path.relative_to(root).as_posix(): scans.digest(path)
              for path in (root / runtime.INPUTS).rglob('*') if path.is_file()}
    require(inputs == proof['input_locks_sha256'], 'Reviewed Grafana lock inventory changed')
    return proof


def retained_source_findings(proof, root=ROOT):
    retained = proof['retained_source_inputs']
    paths = {row['target'] for row in retained['findings']}
    checksums = {path.removesuffix('go.mod') + 'go.sum' for path in paths}
    require(paths.isdisjoint(proof['source_scan']['target_inventory_sha256'])
            and paths | checksums == retained['lock_sha256'].keys(),
            'Grafana retained input coverage overlaps the rebuilt locks')
    for name, digest in retained['lock_sha256'].items():
        require(scans.digest(root / name) == digest, 'Grafana retained source input changed: ' + name)
    require(all((row['id'], row['package']) in {
        ('CVE-2026-97044', 'golang.org/x/net'), ('CVE-2026-97047', 'golang.org/x/net'),
        ('CVE-2026-116591', 'github.com/klauspost/compress'),
    } for row in retained['findings']), 'An unreviewed retained Grafana finding changed')
    return retained['findings']


def graph_fingerprint(packages):
    def module_identity(module):
        # Go reports cache paths and proxy timestamps alongside module identity.
        identity = {key: value for key, value in module.items()
                    if key not in {'Dir', 'GoMod', 'Time', 'Replace'}}
        if 'Replace' in module:
            identity['Replace'] = module_identity(module['Replace'])
        return identity

    rows = {name: {'Imports': sorted(package.get('Imports', [])),
                   'Module': module_identity(package.get('Module', {}))}
            for name, package in packages.items()}
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def verify_payload(path, proof, graph_output=None):
    with tarfile.open(path) as image:
        for name, expected in {**proof['native_sha256'], 'bin/busybox': proof['busybox_sha256']}.items():
            with image.extractfile(name) as binary:
                require(hashlib.file_digest(binary, 'sha256').hexdigest() == expected,
                        'Reviewed Grafana ELF differs: ' + name)
        info = image.extractfile(runtime.EVIDENCE_PATH + 'native.json').read()
        provenance = image.extractfile(runtime.EVIDENCE_PATH + 'rebuild-provenance.json').read()
        graph = image.extractfile(runtime.EVIDENCE_PATH + 'main-graph.json').read()
    if graph_output is not None:
        graph_output.write_bytes(gzip.compress(graph, mtime=0))
    require(hashlib.sha256(info).hexdigest() == proof['native_build_info_sha256']
            and hashlib.sha256(provenance).hexdigest() == proof['rebuild_provenance_sha256'],
            'Grafana native or backend provenance differs')
    native = json.loads(info)
    versions = {d['Path']: d['Version'] for d in native['Deps'] if not d.get('Replace')}
    require(native['GoVersion'] == 'go1.27.5'
            and versions.get('golang.org/x/net') == 'v0.64.0'
            and versions.get('golang.org/x/crypto') == 'v0.60.0'
            and versions.get('github.com/klauspost/compress') == 'v1.20.3'
            and versions.get('github.com/openfga/openfga') == 'v1.23.0',
            'Grafana compiler or required fixed library differs')
    packages = scans.common.decode_graph(graph)
    require(len(packages) == proof['graph_package_count']
            and graph_fingerprint(packages) == proof['graph_identity_sha256']
            and not any(name == 'github.com/aws/aws-sdk-go/service/s3/s3crypto' or
                        name.startswith('github.com/aws/aws-sdk-go/service/s3/s3crypto/') for name in packages),
            'Grafana production package closure differs')
    return hashlib.sha256(graph).hexdigest()


def assess(args):
    proof = load_proof()
    receipt = scans.read(args.build_dir / 'build-receipt.json')
    inspect = scans.read(args.build_dir / 'image-inspect.json')
    trivy, grype, sbom = (scans.read(path) for path in (args.trivy, args.grype, args.sbom))
    require(receipt['profile'] == runtime.PROFILE and receipt['image'] == runtime.IMAGE
            and receipt['native_sha256'] == proof['native_sha256']
            and receipt['image_id'] == inspect['Id'] and receipt['diff_ids'] == inspect['RootFS']['Layers']
            and receipt['runtime_config'] == runtime.runtime_config(inspect['Config'])
            and receipt['binary_redistribution_approved'] is False,
            'Rebuilt Grafana image identity differs')
    require(trivy.get('SchemaVersion') == 2 and trivy.get('Trivy') == {'Version': '0.75.0'}
            and not trivy.get('Errors') and trivy.get('ArtifactType') == 'container_image'
            and scans.assess_secrets(trivy)['passed'],
            'Complete Grafana Trivy and secret checks required')
    scans.common.verify_trivy_source(trivy, inspect, receipt)
    trivy_rows, inventory = scans.trivy_rows(trivy)
    require(inventory == proof['trivy_inventory_sha256']
            and scans.row_counter(trivy_rows) == scans.row_counter(proof['trivy_findings']),
            'Complete Grafana Trivy inventory or raw finding tuples changed')
    validate_source(sbom, inspect)
    config = base64.b64decode(sbom['source']['metadata']['config'], validate=True)
    require('sha256:' + hashlib.sha256(config).hexdigest() == receipt['config_digest']
            and runtime.runtime_config(json.loads(config)['config']) == receipt['runtime_config']
            and grype['source']['target']['imageID'] == receipt['config_digest']
            and grype['descriptor']['name'] == 'grype' and grype['descriptor']['version'] == '0.121.0'
            and grype['descriptor']['db']['status']['valid'] is True
            and not grype.get('ignoredMatches') and not grype.get('errors'),
            'Grafana Grype scan is incomplete, filtered or bound to another image')
    require(scans.scanner_controls(grype, sbom) == proof['scanner_controls'],
            'Full native scanner controls differ')
    scans.bind_matches(grype, sbom)
    grype_rows = scans.grype_rows(grype)
    require(scans.row_counter(grype_rows) == scans.row_counter(proof['grype_findings']),
            'Complete Grafana Grype finding tuples changed')
    for row in trivy_rows:
        fix = proof['tempo_fixes'][row['id']]
        require(row['package'] == 'github.com/grafana/tempo'
                and proof['tempo_revision'].startswith(row['version'].rsplit('-', 1)[-1])
                and fix['behind'] == 0 and fix['ahead'] > 0,
                'The exact reviewed Tempo plugin fixes differ')
    graph = verify_payload(args.build_dir / 'actual-payload/rootfs.tar', proof, args.graph_output)
    return {'passed': True, 'actual_image_id': receipt['image_id'], 'unresolved': 0,
            'raw_findings': {'Trivy': len(trivy_rows), 'Grype': len(grype_rows)},
            'main_graph_raw_sha256': graph, 'raw_reports_modified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build-dir', 'trivy', 'grype', 'sbom', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--graph-output', type=Path)
    args = parser.parse_args()
    try:
        result = assess(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = {'passed': False, 'error': str(error)}
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
