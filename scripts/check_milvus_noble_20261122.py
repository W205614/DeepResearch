"""Verify complete Noble package evidence and exact standalone Milvus dispositions."""
from __future__ import annotations

from collections import Counter
import hashlib
import tarfile

from scripts import check_milvus_os_20261115 as legacy
from scripts.build_milvus_legacy import LEGACY_RECIPE_SHA256
from scripts.go_stdlib_rebuild_20261112 import require


NOBLE_RECIPE = 'deployment/docker/Dockerfile.milvus-noble-20261122'
NOBLE_RECIPE_SHA256 = 'b2838913d6ae5e0d6dd4f77d81cb893fc9ff2867c96bbb79f79e6d1d6c5f6d1d'
CURL_SHA256 = '87a27363c9be038b49b6121dea98b5b6c86b2cb36ee14d3f2185ff2a840481bb'
SIGNER = b'VALIDSIG C4493CB739F4A89F9852CBC20CBA08575F8372DF '
OPENSSL_SIGNER = b'B146647E45A7B33947AB226B2A2C87D161692D40'
EMPTY_LAYER = 'sha256:5f70bf18a086007016e948b04aed3b82103a36bea41755b6cddfaf10ace3c6ef'
OS_INVENTORY_SHA256 = '72b5ec9e12df28706597b445ccc0f9851747aede9b3f692037c013133d010a72'
LIB_PATH = 'usr/lib/x86_64-linux-gnu'
NATIVE_PATHS = {
    'usr/bin/openssl',
    *(f'{LIB_PATH}/{name}' for name in (
        'libc.so.6', 'ld-linux-x86-64.so.2', 'libcrypto.so.3', 'libssl.so.3', 'libzstd.so.1.6.0',
        'gconv/UHC.so', 'gconv/ISO-2022-CN-EXT.so', 'gconv/IBM1390.so', 'gconv/IBM1399.so',
        'ossl-modules/legacy.so', 'ossl-modules/fips.so',
    )),
}
GLIBC_PATCHES = {
    'agent-native-20261122/glibc-local-production-only.patch': 'f6ec85f16fdf638b61830b9b0da8fc5b8393124e571740e9a4a920db6536b93d',
    'agent-native-20261122/glibc-iso2022-production-only.patch': '6b0cde363ccf8dfb51d3fe75bafaef8cdb002df8d2a7adf7e70adc48aeb59748',
    'milvus/runtime-20261202/CVE-2026-100290.patch': 'ca35f9533f8eaf193bd79c6c1852c34d8805019cebdf9aa395d6acb0e31bcadb',
    'milvus/runtime-20261202/CVE-2026-115819.patch': 'b3828dbbebc07bda6c005c7a942b05909067c3cb8a16cb2c55d915574cb00431',
}
OS_FINDINGS = {
    ('CVE-2026-102473', 'dash', '0.5.12-6ubuntu5', 'MEDIUM', 'affected', ''): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-102474', 'dash', '0.5.12-6ubuntu5', 'MEDIUM', 'affected', ''): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-18477', 'tar', '1.35+dfsg-3ubuntu0.4', 'MEDIUM', 'affected', ''): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-18508', 'tar', '1.35+dfsg-3ubuntu0.4', 'MEDIUM', 'affected', ''): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    **{(advisory, package, '2.39-0ubuntu8.12', 'MEDIUM', 'affected', ''):
       'FIXED_IN_VERIFIED_MILVUS_GLIBC_BUILD' for package in ('libc-bin', 'libc6')
       for advisory in ('CVE-2026-100290', 'CVE-2026-115819', 'CVE-2026-121757',
                        'CVE-2026-121758', 'CVE-2026-124024', 'CVE-2026-126765')},
    # USN-9466-1 updated the Ubuntu package records. The shipped ELF files
    # come from the signed OpenSSL 3.5.10 source, which fixes all four CVEs.
    **{(advisory, package, '3.0.13-0ubuntu3.17', 'MEDIUM', 'fixed', '3.0.13-0ubuntu3.18'):
       'FIXED_IN_VERIFIED_MILVUS_OPENSSL_BUILD' for package in ('libssl3t64', 'openssl')
       for advisory in ('CVE-2026-107493', 'CVE-2026-107496', 'CVE-2026-121482', 'CVE-2026-84786')},
    ('CVE-2026-124851', 'libzstd1', '1.5.5+dfsg2-2build1.1', 'MEDIUM', 'affected', ''):
        'FIXED_IN_VERIFIED_MILVUS_ZSTD_BUILD',
}


def verify_native_libraries(archive, rows, elf_paths):
    sources = legacy.ROOT / 'deployment/vendors'
    require(all(hashlib.sha256((sources / name).read_bytes()).hexdigest() == digest
                for name, digest in GLIBC_PATCHES.items()), 'The applied glibc production fixes changed')
    receipt = archive.extractfile('usr/share/deepresearch/milvus-runtime-libs.sha256').read().decode('ascii')
    recorded = [line.split('  ', 1) for line in receipt.splitlines()]
    require(len(recorded) == len(NATIVE_PATHS)
            and {path for _, path in recorded} == {'/' + name for name in NATIVE_PATHS}
            and all(path[1:] in elf_paths and rows[path[1:]]['sha256'] == digest for digest, path in recorded),
            'The compiled Milvus system library receipt differs from the actual complete ELF payload')
    signature = archive.extractfile('usr/share/deepresearch/milvus-openssl-signature.txt').read()
    require(any(line.startswith(b'[GNUPG:] VALIDSIG ') and line.endswith(b' ' + OPENSSL_SIGNER)
                for line in signature.splitlines()) and b'BADSIG' not in signature,
            'The official OpenSSL source signature is missing')
    aliases = {
        'lib64/ld-linux-x86-64.so.2': f'{LIB_PATH}/ld-linux-x86-64.so.2',
        f'{LIB_PATH}/libzstd.so.1': f'{LIB_PATH}/libzstd.so.1.6.0',
        **{f'milvus/lib/{name}.so{suffix}': f'{LIB_PATH}/{name}.so.3'
           for name in ('libcrypto', 'libssl') for suffix in ('', '.3')},
        **{f'milvus/lib/ossl-modules/{name}.so': f'{LIB_PATH}/ossl-modules/{name}.so'
           for name in ('legacy', 'fips')},
    }
    require(all(legacy.resolve_owned_path('/' + name, rows)['resolved_path'] == target
                for name, target in aliases.items()) and f'{LIB_PATH}/libzstd.so.1.5.5' not in rows,
            'A superseded Milvus loader, OpenSSL provider or Zstandard library remains reachable')


def verify(facts, scan, rootfs):
    require(hashlib.sha256((legacy.ROOT / NOBLE_RECIPE).read_bytes()).hexdigest() == NOBLE_RECIPE_SHA256
            and hashlib.sha256((legacy.ROOT / 'Dockerfile.milvus').read_bytes()).hexdigest() == LEGACY_RECIPE_SHA256,
            'The reviewed Noble runtime recipe or retained Milvus application build changed')
    payload = legacy.collect_payload(rootfs, facts['runtime_manifest'], scan)
    rows = {row['path']: row for row in facts['runtime_manifest']}
    config = facts['inspection']['Config']
    require(payload['os_release'] == {'Family': 'ubuntu', 'Name': '24.04'}
            and facts['diff_ids'][1:] in ([], [EMPTY_LAYER])
            and facts['diff_ids'][0] != EMPTY_LAYER
            and config['User'] == 'milvus:milvus' and config['Entrypoint'] == ['/tini', '--']
            and 'LD_LIBRARY_PATH=/opt/milvus-krb5/lib:/milvus/lib:/usr/lib' in config['Env'],
            'Milvus Noble platform, layers or runtime configuration changed')
    inventory = payload['complete_os_package_inventory']
    require(len(inventory) == 78 and legacy.subject_hash(inventory) == OS_INVENTORY_SHA256
            and all(inventory[name]['Version'] + '-' + inventory[name]['Release'] == '2.39-0ubuntu8.12'
                    for name in ('libc6', 'libc-bin'))
            and all(inventory[name]['Version'] + '-' + inventory[name]['Release'] == '2.1.28+dfsg1-5ubuntu3.2'
                    for name in ('libsasl2-2', 'libsasl2-modules-db'))
            and not {'apt', 'gpgv', 'libgnutls30t64', 'libsystemd0', 'libudev1'} & inventory.keys(),
            'Complete Milvus Noble package inventory or signed libc update differs')
    os_result, = [result for result in scan['Results'] if result.get('Class') == 'os-pkgs']
    require(Counter(legacy.finding_key(row) for row in os_result.get('Vulnerabilities', []))
            == Counter(OS_FINDINGS.keys()), 'The exact Milvus Noble advisory tuples changed')
    for name in ('dash', 'tar'):
        owned = payload['packages'][name]['owned_payload']
        live_elfs = {(path, item['resolved_path']) for path, item in owned.items()
                     if item['resolved_path'] in payload['complete_elf_payload']}
        shell_replacement = {('/usr/bin/sh', 'usr/bin/bash')} if name == 'dash' else set()
        require(live_elfs == shell_replacement
                and not any(path.rsplit('/', 1)[-1] == name for path in payload['complete_executable_and_link_payload']),
                'An affected Milvus runtime tool returned: ' + name)
    require(rows['usr/bin/sh']['target'] == 'bash'
            and rows['usr/bin/curl']['sha256'] == CURL_SHA256
            and not any('digestmd5' in path.lower() or 'digestmd5' in row.get('target', '').lower()
                        for path, row in rows.items()),
            'Milvus shell, fixed curl or Cyrus SASL mechanism boundary changed')
    for library in ('libgssapi_krb5.so.2', 'libkrb5.so.3', 'libk5crypto.so.3',
                    'libkrb5support.so.0', 'libcom_err.so.3'):
        owned = legacy.resolve_owned_path('/opt/milvus-krb5/lib/' + library, rows)
        require(owned['resolved_path'] in payload['complete_elf_payload'],
                'The fixed Milvus Kerberos library is absent: ' + library)
    with tarfile.open(rootfs) as archive:
        signature = archive.extractfile('opt/milvus-krb5/lib/kerberos-signature.txt').read()
        require(SIGNER in signature and b'BADSIG' not in signature, 'Milvus Kerberos release signature is missing')
        verify_native_libraries(archive, rows, payload['complete_elf_payload'])
    return {key: {'disposition': reason} for key, reason in OS_FINDINGS.items()}
