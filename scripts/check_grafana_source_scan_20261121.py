"""Verify current source findings against the retained compiled and source-only proofs."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import check_grafana_source_scan_20261110 as prior  # noqa: E402
from scripts import check_grafana_source_build_20261110 as prior_build  # noqa: E402
from scripts import check_grafana_source_build_20261114 as current  # noqa: E402
from scripts.retained_source_review_20261112 import snapshot  # noqa: E402
from scripts import go_lock_upgrade_20261122 as lock_upgrade  # noqa: E402
from scripts import check_grafana_20261211 as grafana_refresh  # noqa: E402
from scripts.milvus_go_source_20261211 import load_review as load_milvus_source_review  # noqa: E402


from scripts.source_dependency_migration_20261115 import (  # noqa: E402
    CONTEXTS_SHA256, MINIO_FINDINGS, MINIO_TARGET, REVIEW, REVIEW_SHA256, checked_review,
    verify_current_proofs, verify_observed,
)


BACKEND_INVENTORY_REVIEW = 'deployment/security/backend-jetty-source-inventory-20261127.json'
BACKEND_INVENTORY_REVIEW_SHA256 = '568958dc206ba8065080cb38fb7c6721232d19ab8c4653c55afe6822dd0839d9'
SOURCE_ONLY_FINDINGS = {
    ('GO-2026-5932', 'deployment/vendors/tempo/go.mod', 'golang.org/x/crypto', 'v0.58.0', 'UNKNOWN'):
        ('tempo',),
    ('GO-2026-5932', 'deployment/vendors/loki/go.mod', 'golang.org/x/crypto', 'v0.58.0', 'UNKNOWN'):
        ('loki',),
    ('CVE-2026-95839', 'deployment/vendors/loki/go.mod', 'github.com/containerd/containerd/v2', 'v2.2.9', 'HIGH'):
        ('loki',),
    ('GO-2026-5932', 'deployment/vendors/otel-collector/source/go.mod', 'golang.org/x/crypto', 'v0.58.0', 'UNKNOWN'):
        ('otel',),
    **dict.fromkeys(sorted(MINIO_FINDINGS), ('minio_silo', 'minio_mcli')),
    **{(identifier, MINIO_TARGET, 'github.com/nats-io/nats-server/v2', 'v2.11.15', severity):
       ('minio_silo', 'minio_mcli') for identifier, severity in (
           ('CVE-2026-58208', 'MEDIUM'), ('CVE-2026-58209', 'MEDIUM'), ('CVE-2026-58210', 'HIGH'),
           ('CVE-2026-58213', 'HIGH'), ('CVE-2026-58214', 'MEDIUM'), ('CVE-2026-58254', 'MEDIUM'))},
    ('CVE-2026-2303', 'deployment/vendors/etcd/modules/tools/mod/go.mod',
     'go.mongodb.org/mongo-driver', 'v1.5.4', 'MEDIUM'): (),
    **{('GO-2026-5932', path, 'golang.org/x/crypto', 'v0.58.0', 'UNKNOWN'): (component,)
       for path, component in (
           ('deployment/vendors/alertmanager/go.mod', 'alertmanager'),
           ('deployment/vendors/prometheus/go.mod', 'prometheus'),
           ('scripts/storage-bootstrap/go.mod', 'storage-bootstrap'),
           *((f'deployment/vendors/etcd/modules/{module}', component) for module, component in (
               ('go.mod', 'etcd'), ('tests/go.mod', 'etcd'), ('server/go.mod', 'etcd'),
               ('etcdctl/go.mod', 'etcdctl'), ('etcdutl/go.mod', 'etcdutl'))),
       )},
}


OPENFGA_RETAINED_LOCKS = {
    'deployment/security/grafana-fixed-20261107-evidence/native/build-evidence/actual-locks/main/main/go.mod': '199183753d1ab3e924e97570739bc5e54ccaf3c209b4f882688953d0dc9bb45d',
    'deployment/security/grafana-source-20261110-evidence/main/locks/go.mod': '120976b75ce3f338b41c0c25f83cc2e5e0b5bff889210c8eec9d6677c526687d',
    'deployment/vendors/grafana-20261107/main/go.mod': '1bdfe247bb9aaba7e6ead33adc3d7281d76a2ea80dd3ed98ae1e4352f58aee72',
    'deployment/vendors/grafana-20261110/main/go.mod': '748856e0bcf5be724486f5dd1e098d3499a4646eda61e3a20fc4a508ba14404b',
    'deployment/vendors/grafana-security/main/go.mod': 'bed407aea0ed3bc51f6e0c5b7e089d5dc1f60e460cd06729c77f0d8035d4f9e4',
    'deployment/vendors/grafana/main/go.mod': '3d7b62d54be5a271c339355f9203eec32b7fdaa715d946b00bdd62af7317523d',
}

OPENPGP_CONTEXTS = {
    'deployment/vendors/loki/go.mod': ('loki', 'v0.60.0'),
    'deployment/vendors/otel-collector/source/go.mod': ('otel', 'v0.60.0'),
    'deployment/vendors/tempo/go.mod': ('tempo', 'v0.60.0'),
}


def collect(scan, receipt, original, candidate, *, raw_sha256, original_sha256,
            source_commit, tracked_clean, historical, historical_root, root):
    lock_upgrade.verify_locks(root)
    previous_root = lock_upgrade.previous_source(root)
    review = checked_review(previous_root)
    current.require(review['contexts_sha256'] == CONTEXTS_SHA256, 'Source finding and context reviews differ')
    observed, counts, findings = prior.source_facts(scan)
    current.require(not any(prior_build.finding_key(row) in SOURCE_ONLY_FINDINGS for row in observed['findings']),
                    'An upgraded Go source dependency still reports its original alert')
    backend_review = prior_build.checked(root, BACKEND_INVENTORY_REVIEW)
    current.require(current.digest(backend_review) == BACKEND_INVENTORY_REVIEW_SHA256,
                    'Reviewed Backend source inventory changed')
    backend = prior.old.json_loads(backend_review.read_bytes())
    inventories = review['target_inventory_sha256'] | lock_upgrade.SCAN_INVENTORIES
    target = backend['target']
    current.require(current.digest(prior_build.checked(root, target)) == backend['pom_sha256']
                    and inventories[target] == backend['previous_inventory_sha256'],
                    'The Backend POM or preceding exact inventory differs')
    inventories[target] = backend['inventory_sha256']
    # The complete Trivy UV inventories include dev dependencies. Only FastAPI changed.
    current.require(current.digest(prior_build.checked(root, 'uv.lock')) == '88bcb8ade4474cf35f0841f7a4119f338442b110e4ffb47eab1a0406756facfb'
                    and inventories['uv.lock'] == '283c667e69da74e1743fc3b8e6c87be79a3da48c5a6d3559d6f7ec48ab80a75b',
                    'The reviewed FastAPI lock or preceding UV inventory differs')
    inventories['uv.lock'] = '67e4c98c77914f59ecbb587abef0940698a82524911ccade81f90727a43bba91'
    frontend_lock = 'frontend/package-lock.json'
    current.require(current.digest(root / frontend_lock) == '415b4690683b59965596a9aa8ab51a01866d409fca331134977db482fc98d922',
                    'The reviewed frontend dependency lock changed')
    inventories[frontend_lock] = '60dde32a99909efb3c5b2c833663a1b6ff4e64c44f8294e64dc46e514f6e4adc'
    updated_go_locks = {
        'deployment/vendors/loki/push/go.mod': (
            '41feb688a493af8954223ba2642c072c93373d532df2f07b38f36c01c870579b',
            '3bbc97c3692a46d93f676c1fca2d06aece2977dffbb3865d74ca140239b90607',
            '3f806b066462f51fc0fff71c6a62a3821f4aaab8a3b88e9d711c7cfe7bb61ccf',
        ),
        'deployment/vendors/prometheus/go.mod': (
            'bc6621e494f23199145bb82af7daeac3c0dec3feb5eddfaf8d48dbf305f540a6',
            '7f61e93d12e5daafbf39c5b866fe8844ba61929602fd2dcd01a1b38c48d811ec',
            'a768a7e14e750113a731f3adde9ce5b23231e07e377be41daf14bcc709f80f13',
        ),
        'deployment/vendors/otel-collector/source/go.mod': (
            '4aaf237b12488f093364b977d5c8a1a84aaafa6074eb1b9fd70a2c96026109bf',
            '15127a3f50d8386153f84d98b16021a29978c08122e9d6e2235b16d23da5f8dd',
            '044e34f678fe375e0ef95fddb9431302edcd18a16241d2bc375c45df24ed5cbb',
        ),
        'deployment/vendors/tempo/go.mod': (
            '25a98b46c8efd2805f37b1e92fab7dd0417faef0a3b286f60a2bc1633967ab0d',
            '31241e2f007d43619365b4e0cc223be7dedddf84d897aea2c1899beb8f5a1558',
            '5d472eee5a7af4dcffe0cdc359663e826ccd8d72035b2c1c67fa68ce7966c951',
        ),
        'scripts/storage-bootstrap/go.mod': (
            '42283d9631647fd8409ab1fe217ccf5aeda425a5b66dd305e3223303f7d486ca',
            '749682490088fcaf156c1702ae65008419c1d2555c79821e990313f638f35011',
            '7e553b8dd9ad476f92d4a6eb8ca98445bc88a3317d06b90017b6b6118944dfda',
        ),
        'deployment/vendors/alertmanager/go.mod': (
            'cfc409ce568ad556964bf61ca07ba8373501141102cc4ca2744fb916f516d17c',
            'cfdd8e19214d4fb9bcbd1956af7017fe23f6d6eace3156ba541bd6685dbb1db8',
            'a383b37edb05ba7e4e971d932aa14d8d00192b23b7c180abe9bf464f6e641b10',
        ),
        'deployment/vendors/etcd/modules/api/go.mod': (
            '443159e33e7be6d4f8d6f4cf29623aeebd49b6f0e94688959515d11a98fbbb8d',
            'd462dda0a404e895c5d3df0d8067c1bb364df6b445468eb0fc6c0968ff432923',
            '3dc8662c005db275deeb9c0cc30e708b50b51ef435921e0783367a15ccf7c7e4',
        ),
        'deployment/vendors/etcd/modules/client/v3/go.mod': (
            'ec92358e324f8b1983c500492f93e48b1ca8554a53dc41e1f81edae3a6409a37',
            'e758808f4778a95f664fa602469f3b77104b7f0305fd2eab1fec89fb31e4e4fd',
            '03db5563602982cd7ac263b51b58cad275e3f39a4d31d24be3eb9a5fe30c481e',
        ),
        'deployment/vendors/etcd/modules/etcdctl/go.mod': (
            '7ec75db4f315bc87e9327d7d91bc07dd69f0b6bf6243145b5faa310b7da2bcbc',
            'a53f81539066b2a8f0f370301650018ee7223c63b69fb3c6c8a0a7fb3a3fe3d9',
            '997a0e0d9f5e3a0f914270d84a2f2ab31838241db32495effd8e339dae8f0aee',
        ),
        'deployment/vendors/etcd/modules/etcdutl/go.mod': (
            'f1d8b32cae5ad8c4ea5aa4965faa87a89d31ad0277635788b09078d817e7fc10',
            'ccb16d83885430d94674715f4c0d2328d7b69afd4c2128d7699c8bd9a3b2c4b6',
            '81b8fb687a65fdc3dc8b514556bb08c3577fdc867f674e921c66f20124a662bb',
        ),
        'deployment/vendors/etcd/modules/go.mod': (
            '8818592496d2bad28024414e7bf3425b5169e190e1a504a42b4d8f372593eb07',
            '20fcaa16176cf3f8e738e21b6529d68bce3fb10258ff6950efc664049c4ae16a',
            '2c016f685af1b533c6f18c59bc73b1e936727326a5dd494f7e7ab7c7fc7ec03d',
        ),
        'deployment/vendors/etcd/modules/pkg/go.mod': (
            '12efdc6346c66623adc3bb4a402156471f37b33c8928507c468dc67f3b17dda3',
            '264975bf3a2592353e6b0d6cbcadfabe64fe2072ef93bbeefbacbf75bc892ea7',
            '1989005afd748c83a4c49b46eece601096a61d623bb1055d4d4dd6538491862a',
        ),
        'deployment/vendors/etcd/modules/server/go.mod': (
            'c781ebdeb0bba8f90d2ad3865fbf4fce5d3058f47d8233334f074e08e0f5a036',
            '2c74b44bfc5e161564a1f1a2e38085846d152f30fa4ea2c38b861608c954f02f',
            'b3acac11c88e98e4862bb2d29dd0a5a36ab6185fe88bfbd4e305c084bb96889b',
        ),
        'deployment/vendors/etcd/modules/tests/go.mod': (
            '2867d89ce2c248a325a1e70f6772468c98573be38168a1f7dce55daeb16fc17c',
            '4b9477619652d69fe36c0f816d89428df6490e2dd4628b33a6bfc3a530f02478',
            '1dda30bfc212e719c0418ccc97f22981a360d124f52a305ecdae03a719cb42ac',
        ),
        'deployment/vendors/etcd/modules/tools/mod/go.mod': (
            'dfd805a81575db9b30b6520a8a63f11732bc51b7cdbe1fa8554a42253d21d441',
            '361b9e8e7ac612c38d76a9b11d5f100113fed8ccf932eaa670c77e6856007cf4',
            '4f5ef073b08be527b3c2538167c0a8432afd0317065d55b6fdd4c74d93c613c8',
        ),
    }
    for target, (manifest_sha, checksum_sha, inventory_sha) in updated_go_locks.items():
        current.require(current.digest(prior_build.checked(root, target)) == manifest_sha
                        and current.digest(prior_build.checked(root, target.removesuffix('.mod') + '.sum')) == checksum_sha,
                        'A reviewed Go dependency lock changed: ' + target)
        inventories[target] = inventory_sha

    # The donor and archived locks predate the shipped main. Its build uses the
    # fixed dependency lock and the image checks independently verify the ELF.
    openfga_target = 'deployment/vendors/grafana-openfga-20261202/openfga-1.23.0.patch'
    current.require(current.digest(prior_build.checked(root, openfga_target)) == '5407cb5f154841b5a495fd9e80186c64a14971bbba02d4ed3726a5aba8fe8a99'
                    and current.digest(prior_build.checked(root, 'deployment/docker/Dockerfile.grafana-20261122'))
                    == '1dd5b2c64c547ebd5cbcfaee35c2ce91949628d0e1be114489e0f3a2a105ab99', 'The reviewed replacement Grafana main build changed')
    for archived_path, digest in OPENFGA_RETAINED_LOCKS.items():
        current.require(current.digest(prior_build.checked(root, archived_path)) == digest,
                        'The retained Grafana OpenFGA lock changed: ' + archived_path)
    openfga_rows = [{'id': 'CVE-2026-137181', 'target': path, 'package': 'github.com/openfga/openfga',
                     'version': 'v1.18.3', 'severity': 'HIGH'} for path in OPENFGA_RETAINED_LOCKS]
    grafana_proof = grafana_refresh.load_proof(root)
    refreshed_grafana = grafana_proof['source_scan']
    retained_grafana_inputs = grafana_refresh.retained_source_findings(grafana_proof, root)
    milvus = load_milvus_source_review(root)
    milvus_targets = milvus['target_inventory_sha256'].keys()
    current.require(milvus_targets <= inventories.keys(), 'Milvus source target coverage differs')
    inventories.update(milvus['target_inventory_sha256'])
    current.require(not (inventories.keys() & refreshed_grafana['target_inventory_sha256'].keys()),
                    'Refreshed Grafana must have its own immutable lock paths')
    expected = {**review, 'scan_targets': sorted(review['scan_targets'] + refreshed_grafana['scan_targets']),
                'target_inventory_sha256': inventories | refreshed_grafana['target_inventory_sha256'],
                'findings': [row for row in review['findings']
                             if prior_build.finding_key(row) not in SOURCE_ONLY_FINDINGS
                             and row['target'] not in milvus_targets]
                + openfga_rows + refreshed_grafana['findings'] + retained_grafana_inputs}
    verify_observed(observed, expected)
    from scripts.check_go_runtime_20261115 import load_observability_context

    for path, (component, version) in OPENPGP_CONTEXTS.items():
        context, graph = load_observability_context(component, root)
        current.require(path in context['source_inputs']
                        and any(row.get('Module', {}).get('Path') == 'golang.org/x/crypto'
                                and row['Module'].get('Version') == version for row in graph.values())
                        and not any(package == 'golang.org/x/crypto/openpgp'
                                    or package.startswith('golang.org/x/crypto/openpgp/') for package in graph),
                        'The OpenPGP review lacks a matching source build context: ' + path)
    now = datetime.now(timezone.utc)
    _, scope, _ = prior.old.load_scope(root, prior.old.POLICY, now)
    scope = deepcopy(scope)
    target = next(r for r in scan['Results'] if r['Target'] == scope['source_path'])
    packages = prior.old.inventory(target['Packages'])
    scope['source_inventory_count'] = len(packages)
    scope['source_inventory_sha256'] = hashlib.sha256(prior.old.canonical(packages)).hexdigest()
    expected_targets = prior.old.committed_manifest_targets(root, source_commit)
    prior.old.validate_completion(scan, receipt, raw_sha256, scope, source_commit,
        tracked_clean, findings, now, expected_targets=expected_targets)
    recomputed = prior.old.evaluate(scan, receipt, raw_sha256=raw_sha256,
        source_commit=source_commit, tracked_clean=tracked_clean, root=root, now=now,
        expected_targets=expected_targets)
    current.require(recomputed == original, 'Original failed verdict differs from recomputation')
    recomputed_candidate = prior.candidate.evaluate(scan, receipt, original,
        raw_sha256=raw_sha256, source_commit=source_commit, tracked_clean=tracked_clean,
        root=root, now=now, expected_targets=expected_targets)
    current.require({k: v for k, v in candidate.items()
                     if k != 'preserved_original_verdict_file_sha256'} == recomputed_candidate
                    and candidate['preserved_original_verdict_file_sha256'] == original_sha256,
                    'Candidate failed verdict differs from recomputation')
    compiled = prior.verify_compiled(historical_root, historical)
    legacy = historical['expected']['source_scan']
    retained_keys = set(map(prior_build.finding_key, legacy['reviewed_findings']))
    refreshed_milvus_keys = {prior_build.finding_key(row) for row in legacy['reviewed_findings']
                             if row['target'] in milvus_targets}
    actual_keys = set(map(prior_build.finding_key, observed['findings']))
    current.require(retained_keys - SOURCE_ONLY_FINDINGS.keys() - refreshed_milvus_keys <= actual_keys,
                    'An original reviewed finding disappeared or changed without a verified source update')
    retained = {'scan_targets': legacy['scan_targets'],
                'target_inventory_sha256': legacy['target_inventory_sha256'],
                'findings': legacy['reviewed_findings']}
    # This separate projection validates the old immutable compilation; the raw
    # current scan and its full inventories above are never rewritten.
    prior.assess_findings(historical_root, historical, retained, compiled)
    prior.verify_busybox(historical_root, historical)
    new = [row for row in observed['findings'] if prior_build.finding_key(row) not in retained_keys]
    minio_rows = [row for row in new if row['target'] == MINIO_TARGET]
    new = [row for row in new if row['target'] != MINIO_TARGET and row not in openfga_rows
           and row not in refreshed_grafana['findings'] and row not in retained_grafana_inputs]
    current.require(new == review['additional_historical_otel_findings'] and not minio_rows,
                    'Additional source findings exceed the exact reviewed migration scope')
    profile = current.load_profile(root)
    current_proofs = verify_current_proofs(previous_root, historical, profile)
    for row in new:
        current.require(row['id'] == 'CVE-2026-128085' and row['severity'] == 'MEDIUM'
                        and row['target'].startswith('deployment/security/')
                        and row['package'].startswith('go.opentelemetry.io/otel/'),
                        'Only the retained historical otel findings have a migration proof')
        target_name = 'main'
        if '/plugins/' in row['target']:
            target_name = row['target'].split('/plugins/', 1)[1].split('/', 1)[0]
        paths = [name for name in profile['native_evidence']
                 if name == prior_build.MAIN and target_name == 'main'
                 or '/plugins-bundled/' + target_name + '/' in name]
        current.require(len(paths) == 1, 'Current executable migration fact is ambiguous')
        evidence = profile['native_evidence'][paths[0]]
        native = json.loads(prior_build.checked(root, evidence['native']).read_bytes())
        modules = {m['Path']: m for m in [native['Main'], *native.get('Deps', [])]}
        module = modules.get(row['package'])
        current.require(module is None or module['Version'] == 'v1.47.0',
                        'Affected otel module remains in the current executable')
    return {'passed': True, 'mode': 'exact_source_dependency_migration_verified',
            'unresolved_count': 0, 'raw_counts': counts,
            'verified_all_severity_findings': len(observed['findings']),
            'additional_historical_otel_findings': new, 'retained_openfga_findings': openfga_rows,
            'current_retained_proofs': current_proofs,
            'new_grafana_source_findings': refreshed_grafana['findings'],
            'retained_grafana_source_findings': retained_grafana_inputs,
            'refreshed_milvus_source_targets': sorted(milvus_targets),
            'additional_minio_findings': minio_rows,
            'upgraded_source_dependency_alerts_absent': list(SOURCE_ONLY_FINDINGS),
            'raw_report_modified': False, 'historical_compilation_is_current': False,
            'source_dependency_review': REVIEW, 'source_dependency_review_sha256': REVIEW_SHA256,
            'preserved_original_failed_verdict': original,
            'preserved_candidate_failed_verdict': candidate,
            'binary_redistribution_approved': False}


def evaluate(scan, receipt, original, candidate, inventory, *, raw_sha256, original_sha256,
             source_commit, tracked_clean, root=ROOT):
    from scripts import runtime_ci_inventory
    historical_root = snapshot(root)
    historical = prior_build.load_profile(historical_root)
    result = collect(scan, receipt, original, candidate,
        raw_sha256=raw_sha256, original_sha256=original_sha256,
        source_commit=source_commit, tracked_clean=tracked_clean,
        historical=historical, historical_root=historical_root, root=root)
    current.require(inventory == runtime_ci_inventory.build_record(root)
                    and inventory['grafana_selection']['profile'] == runtime_ci_inventory.GRAFANA_1328_PROFILE
                    and inventory['grafana_selection']['mode'] == 'source_build'
                    and inventory['grafana_selection']['retained_asset_source']['build_profile'] == current.PROFILE,
                    'Actual current Compose/CI selection differs from the new source subject')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('scan', 'scan-receipt', 'original-verdict', 'candidate-verdict', 'runtime-inventory', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink() or not args.output.resolve().is_relative_to(ROOT / '.cache'):
        print(json.dumps({'passed': False, 'error': 'Use a new output under this checkout .cache'}))
        return 1
    try:
        current.require(args.scan.is_file() and not args.scan.is_symlink()
                        and 0 < args.scan.stat().st_size <= prior.old.MAX_REPORT_BYTES,
                        'Complete raw source scan is unavailable')
        scan, receipt, original, candidate, inventory = [prior.old.json_loads(path.read_bytes()) for path in
            (args.scan, args.scan_receipt, args.original_verdict, args.candidate_verdict, args.runtime_inventory)]
        head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip()
        dirty = subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=ROOT)
        result = evaluate(scan, receipt, original, candidate, inventory, raw_sha256=current.digest(args.scan),
            original_sha256=current.digest(args.original_verdict), source_commit=head, tracked_clean=not dirty)
    except (ValueError, KeyError, TypeError, OSError, EOFError, UnicodeError, subprocess.SubprocessError) as error:
        result = {'passed': False, 'mode': 'fixed_go_source_failed_closed', 'error_type': type(error).__name__,
                  'error': str(error)[:240] if isinstance(error, ValueError) else 'Required exact source evidence unavailable'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(result, indent=2) + '\n').encode())
    print(json.dumps({key: result[key] for key in ('passed', 'mode', 'unresolved_count', 'error') if key in result}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
