"""Verify complete Noble package evidence and exact standalone Milvus dispositions."""
from __future__ import annotations

from collections import Counter
import hashlib
import tarfile

from scripts import check_milvus_os_20261115 as legacy
from scripts.build_milvus_legacy import LEGACY_RECIPE_SHA256
from scripts.go_stdlib_rebuild_20261112 import require


NOBLE_RECIPE = 'deployment/docker/Dockerfile.milvus-noble-20261122'
NOBLE_RECIPE_SHA256 = '5bdbd531388f34fb57de03e6ef4a773ec3431a480cea0b55248045014781c267'
NATIVE_RECIPE = 'deployment/docker/Dockerfile.milvus-native-20261205'
NATIVE_RECIPE_SHA256 = 'b6623ae8fbf715da3ba1ba47a9a044fd95db8838901cf3a655aec43ee946c947'
NATIVE_SOURCE_DIR = 'deployment/vendors/milvus/runtime-20261205'
NATIVE_PROGRESS_SHA256 = '56c75bf9b811709f1d6df6c0e20ecbfb85963c6e4f4c3f7cc5d99db6628ae325'
NATIVE_STAGE_SHA256 = 'd4150d791387cd02cf9cbfa96211d8731e1c8ba65f681048554ad2070b485398'
GCC_SIGNER = b'[GNUPG:] VALIDSIG D3A93CAD751C2AF4F8C7AD516C35B99309B5FA62 '
CURL_SHA256 = '87a27363c9be038b49b6121dea98b5b6c86b2cb36ee14d3f2185ff2a840481bb'
SIGNER = b'VALIDSIG C4493CB739F4A89F9852CBC20CBA08575F8372DF '
OPENSSL_SIGNER = b'B146647E45A7B33947AB226B2A2C87D161692D40'
EMPTY_LAYER = 'sha256:5f70bf18a086007016e948b04aed3b82103a36bea41755b6cddfaf10ace3c6ef'
OS_INVENTORY_SHA256 = '39e5a284fd3ecc3781c545246d9f580fa59bf47012bea9563f2ae810595582b7'
LIB_PATH = 'usr/lib/x86_64-linux-gnu'
GCC_RUNTIME_SHA256 = {
    f'{LIB_PATH}/libgcc_s.so.1': '6c8bc82d696fc13fa2ded74ff870ec5c650338f56797711911d120bf7ab3242c',
    f'{LIB_PATH}/libstdc++.so.6': '74a469bb7866fd5b27fbad2adfdb349b4efccbdb3e451d13cfc510f2e711fba7',
    f'{LIB_PATH}/libgomp.so.1': '7f1f1640d8fa3d6deb9b76746335b7e89dbc0700a2f7252159ae6c338864f1f1',
    f'{LIB_PATH}/libatomic.so.1': '20d4e56d66ec1a3d88421a658de8e2a9792913cfa1bbc7fd9f2a2f92029e6d21',
}
SUPERSEDED_CPP_SHA256 = {
    '14a0082f5ef92c9ce3a93391fcdead53be9e974eba76982dd4206a742ec0575b',  # libfolly
    '6f85ddc9eed69aeef08ef12ef6e70ffcb8ec6df69c358d174c6bfabb05b30665',  # libgrpc
    '4392bb4c0e7dfba6e0e5db8c3f4744cdbdad6a759b3c6ca5b71d8ea1d5286248',  # libgrpc_unsecure
    '9e343885a2c1ac545d7b5c4479059d4ad8b315a3d8e049f0010b6f1a478dc462',  # libknowhere
    '3bf7868498dabccc1d4c243dd602c0fcf4dc397a729bc2316095ca54c8950c97',  # libmilvus-common
    'da09040351490e96c22d10616d8e48d2a1186b833d3e9d4b9af85c994d6bcfe9',  # libmilvus-storage
    'ecd7f14901b22ba518592c2fbc3db49438b71f42bc25760f9905802210545aac',  # libmilvus_core
    '681f5ec0274ef3ced8fdb093756b9e03616aaf8019504963613bd78d4d3567fa',  # libprotobuf
    'b94dc2c6e192fe7c205065a57f5a6fa74cf819bd845df8dff57087819fc799e3',  # librocksdb
}
NATIVE_PATHS = {
    'usr/bin/openssl',
    *(f'{LIB_PATH}/{name}' for name in (
        'libc.so.6', 'ld-linux-x86-64.so.2', 'libcrypto.so.3', 'libssl.so.3', 'libzstd.so.1.6.0',
        'gconv/UHC.so', 'gconv/ISO-2022-CN-EXT.so', 'gconv/IBM1390.so', 'gconv/IBM1399.so',
        'ossl-modules/legacy.so', 'ossl-modules/fips.so',
    )),
}
OPENSSL_PATCHES = {
    'agent-native-20261122/CVE-2026-95690.patch': '132ed8a61a5e9d2c6f16c2a0c6bcf6d0da53d3859dd82d3642ffa591cca61503',
    'agent-native-20261122/CVE-2026-121481.patch': '75de7806eea2c224e541cf8b234555c1d6d052045e423e6e2407c090447cf675',
}
GLIBC_PATCHES = {
    'agent-native-20261122/glibc-regex-regs.patch': '48b396e17f653737aa7466e92d8ef753d05876b1d8cc78aa055be01159ef2641',
    'agent-native-20261122/glibc-output-charset.patch': 'a73f12a8650219491b218c937ec0455c93e44ab0fac4f9d3b489b598bc8d62ba',
    'agent-native-20261122/glibc-catalog-locale.patch': '5e40124410e732eb46817075e0dd34ac20016cb5e5cbf3a1baf4e5e3892e061b',
    'agent-native-20261122/glibc-stateful-charmaps.patch': '2cb81bb85b6010ad09dcf4d153d0d3255bdb10018fb0c16d1db5fae00e1f7cf9',
    'agent-native-20261122/glibc-local-production-only.patch': 'f6ec85f16fdf638b61830b9b0da8fc5b8393124e571740e9a4a920db6536b93d',
    'agent-native-20261122/glibc-iso2022-production-only.patch': '6b0cde363ccf8dfb51d3fe75bafaef8cdb002df8d2a7adf7e70adc48aeb59748',
    'milvus/runtime-20261202/CVE-2026-100290.patch': 'ca35f9533f8eaf193bd79c6c1852c34d8805019cebdf9aa395d6acb0e31bcadb',
    'milvus/runtime-20261202/CVE-2026-115819.patch': 'b3828dbbebc07bda6c005c7a942b05909067c3cb8a16cb2c55d915574cb00431',
}
OS_FINDINGS = {
    ('CVE-2026-102473', 'dash', '0.5.12-6ubuntu5', 'MEDIUM', 'affected', ''): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-102474', 'dash', '0.5.12-6ubuntu5', 'MEDIUM', 'affected', ''): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-18477', 'tar', '1.35+dfsg-3ubuntu0.4', 'MEDIUM', 'fixed', '1.35+dfsg-3ubuntu0.5'): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-18508', 'tar', '1.35+dfsg-3ubuntu0.4', 'MEDIUM', 'fixed', '1.35+dfsg-3ubuntu0.5'): 'AFFECTED_RUNTIME_EXECUTABLE_REMOVED',
    ('CVE-2026-91094', 'dpkg', '1.22.6ubuntu6.6', 'MEDIUM', 'fixed', '1.22.6ubuntu6.7'): 'DPKG_SOURCE_COMPONENT_ABSENT',
    # USN-9884-1 fixes these in Noble 0.9. Trivy DB 2026-12-18 still reports all six.
    # Require the exact signed package inventory, interpreter, module and absent paths below.
    **{(advisory, 'perl-base', '5.38.2-3.2ubuntu0.9', 'MEDIUM', 'affected', ''):
       'FIXED_IN_VERIFIED_UBUNTU_PERL_BUILD' for advisory in (
           'CVE-2026-139841', 'CVE-2026-139842', 'CVE-2026-139843', 'CVE-2026-139845')},
    **{(advisory, 'perl-base', '5.38.2-3.2ubuntu0.9', 'MEDIUM', 'affected', ''):
       'AFFECTED_PERL_MODULE_ABSENT' for advisory in ('CVE-2026-151128', 'CVE-2026-151129')},
    **{(advisory, package, '2.39-0ubuntu8.12', severity, status, fixed):
       'FIXED_IN_VERIFIED_MILVUS_GLIBC_BUILD' for package in ('libc-bin', 'libc6')
       for advisory, severity, status, fixed in (
           ('CVE-2026-121757', 'MEDIUM', 'affected', ''),
           ('CVE-2026-145112', 'MEDIUM', 'affected', ''),
           ('CVE-2026-136270', 'HIGH', 'fixed', '2.39-0ubuntu8.13'),
           *((cve, 'MEDIUM', 'fixed', '2.39-0ubuntu8.13') for cve in
             ('CVE-2026-100290', 'CVE-2026-115819', 'CVE-2026-121758', 'CVE-2026-124024', 'CVE-2026-126765')))},
    # USN-9466-1 updated the Ubuntu package records. The shipped ELF files
    # come from the signed OpenSSL 3.5.10 source, which fixes all four CVEs.
    **{(advisory, package, '3.0.13-0ubuntu3.17', 'MEDIUM', 'fixed', '3.0.13-0ubuntu3.18'):
       'FIXED_IN_VERIFIED_MILVUS_OPENSSL_BUILD' for package in ('libssl3t64', 'openssl')
       for advisory in ('CVE-2026-107493', 'CVE-2026-107496', 'CVE-2026-121482', 'CVE-2026-84786')},
    **{(advisory, package, '3.0.13-0ubuntu3.17', 'MEDIUM', 'affected', ''):
       'FIXED_IN_VERIFIED_MILVUS_OPENSSL_BUILD' for package in ('libssl3t64', 'openssl')
       for advisory in ('CVE-2026-120666', 'CVE-2026-121481', 'CVE-2026-95690')},
    ('CVE-2026-124851', 'libzstd1', '1.5.5+dfsg2-2build1.1', 'MEDIUM', 'fixed', '1.5.5+dfsg2-2ubuntu0.1'):
        'FIXED_IN_VERIFIED_MILVUS_ZSTD_BUILD',
    # Ubuntu package records remain independent of the replaced ELF payloads.
    **{(advisory, package, '14.2.0-4ubuntu2~24.04.1', 'MEDIUM', status, fixed):
       'FIXED_IN_VERIFIED_MILVUS_GCC_BUILD' for package in ('gcc-14-base', 'libgcc-s1', 'libatomic1', 'libgomp1', 'libstdc++6')
       for advisory, status, fixed in (
           ('CVE-2026-102010', 'fixed', '14.2.0-4ubuntu2~24.04.2'),
           *((cve, 'affected', '') for cve in ('CVE-2026-114690', 'CVE-2026-114691', 'CVE-2026-115455',
                                              'CVE-2026-115456', 'CVE-2026-125709')))},
}


def verify_patch_receipts(archive):
    sources = legacy.ROOT / 'deployment/vendors'
    for library, patches in (('glibc', GLIBC_PATCHES), ('openssl', OPENSSL_PATCHES)):
        require(all(hashlib.sha256((sources / name).read_bytes()).hexdigest() == digest
                    for name, digest in patches.items()), f'The reviewed {library} production fixes changed')
        path = f'usr/share/deepresearch/milvus-{library}-patches.sha256'
        actual = archive.extractfile(path).read().decode('ascii').splitlines()
        expected = [f"{digest}  {name.rsplit('/', 1)[1]}" for name, digest in patches.items()]
        require(sorted(actual) == sorted(expected), f'Incorrect {library} patch receipt')


def verify_absent_components(rows):
    # These source packages also ship unrelated tools. Inspect the full filesystem, including links.
    absent = ('/dpkg-source', '/Dpkg/Source/Package/V3/Quilt.pm', '/CPAN/Meta/YAML.pm', '/Net/FTP.pm',
              '/Module/Load.pm')
    require(not any(('/' + name).endswith(absent) for name in rows),
            'An affected source package tool or Perl module is present')


def verify_noble_perl(rows):
    # Noble backports the File::Path fixes without changing the module's Perl version.
    for path, digest in (
        ('usr/bin/perl', '66a075b684cc20c6b8ce3daf539390bd1b8e15000dcf2ad575c4df762e344bc3'),
        (f'{LIB_PATH}/perl-base/File/Path.pm', '8f8a329c4ed4f73eb55959e7eabbdabda0c5fe429ba9a4c30d0d81aa24b5c9bb'),
    ):
        row = rows.get(path, {})
        require(row.get('type') == 'file' and row.get('sha256') == digest,
                'The Ubuntu security update for perl-base differs: ' + path)


def verify_native_libraries(archive, rows, elf_paths):
    verify_patch_receipts(archive)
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


def verify_rebuilt_cpp_libraries(archive, rows, elf_paths):
    documentation = 'usr/share/doc/deepresearch/gcc-14'
    signature = archive.extractfile(f'{documentation}/gcc-signature.txt').read()
    lock = legacy.ROOT / NATIVE_SOURCE_DIR / 'source.lock.json'
    require(GCC_SIGNER in signature and b'BADSIG' not in signature
            and archive.extractfile(f'{documentation}/source.lock.json').read() == lock.read_bytes(),
            'GCC 14.4.0 build source identity differs')
    observed = archive.extractfile('usr/share/deepresearch/milvus-gcc-payload.sha256').read().decode('ascii')
    recorded = {path.removeprefix('/'): digest for digest, path in (line.split('  ', 1) for line in observed.splitlines())}
    require(recorded == GCC_RUNTIME_SHA256 and all(path in elf_paths and rows[path]['sha256'] == digest
                                                  for path, digest in recorded.items()),
            'GCC 14.4.0 receipt differs from installed runtime ELFs')
    require(not SUPERSEDED_CPP_SHA256.intersection(row['sha256'] for row in elf_paths.values()),
            'A superseded Milvus C++ ELF remains in the scanned payload')
    native = archive.extractfile('usr/share/deepresearch/milvus-native-payload.sha256').read().decode('ascii')
    files = {path.removeprefix('/'): digest for digest, path in (line.split('  ', 1) for line in native.splitlines())}
    resolved = {name: legacy.resolve_owned_path('/milvus/lib/' + name, rows)['resolved_path']
                for name in ('libmilvus_core.so', 'libmilvus-storage.so', 'libmilvus-common.so',
                             'libknowhere.so', 'librocksdb.so.6', 'libgrpc.so', 'libprotobuf.so', 'libfolly.so')}
    require(set(resolved.values()) <= files.keys()
            and files.keys() == {path for path in elf_paths if path.startswith('milvus/lib/')
                                 and path.count('/') == 2 and '.so' in path}
            and all(rows[path]['sha256'] == digest for path, digest in files.items()),
            'The Milvus C++ receipt differs from the complete installed shared library payload')
    rocksdb = archive.extractfile('usr/share/deepresearch/milvus-rocksdb-build.sha256').read().decode('ascii').split()
    needed = archive.extractfile('usr/share/deepresearch/milvus-rocksdb-dynamic.txt').read()
    symbols = archive.extractfile('usr/share/deepresearch/milvus-rocksdb-exports.txt').read()
    loader = archive.extractfile('usr/share/deepresearch/milvus-rocksdb-loader.txt').read()
    require(rocksdb == [files[resolved['librocksdb.so.6']], '/source/internal/core/output/lib/librocksdb.so.6']
            and b'Shared library: [libzstd.so.1]' in needed and b' ZSTD_versionNumber' not in symbols
            and b'libzstd.so.1 =>' in loader and b'not found' not in loader and b'undefined symbol' not in loader
            and legacy.resolve_owned_path('/milvus/lib/libzstd.so.1', rows)['resolved_path'] == f'{LIB_PATH}/libzstd.so.1.6.0',
            'The installed RocksDB does not use the reviewed shared Zstandard runtime')
    rust_linkage = archive.extractfile('usr/share/deepresearch/milvus-rust-zstd.txt').read().splitlines()
    require(rust_linkage[:1] == [b'1.6.0']
            and b'cargo:rustc-link-search=native=/opt/deepresearch/zstd-1.6.0/lib' in rust_linkage
            and {b'cargo:rustc-link-lib=zstd', b'cargo:rustc-link-lib=dylib=zstd'}.intersection(rust_linkage)
            and b'cargo:rustc-link-lib=static=zstd' not in rust_linkage,
            'The installed Rust components did not build against the reviewed shared Zstandard runtime')


def verify(facts, scan, rootfs):
    require(hashlib.sha256((legacy.ROOT / NOBLE_RECIPE).read_bytes()).hexdigest() == NOBLE_RECIPE_SHA256
            and hashlib.sha256((legacy.ROOT / NATIVE_RECIPE).read_bytes()).hexdigest() == NATIVE_RECIPE_SHA256
            and hashlib.sha256((legacy.ROOT / NATIVE_SOURCE_DIR / 'build-progress.sh').read_bytes()).hexdigest() == NATIVE_PROGRESS_SHA256
            and hashlib.sha256((legacy.ROOT / NATIVE_SOURCE_DIR / 'stage-native.sh').read_bytes()).hexdigest() == NATIVE_STAGE_SHA256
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
    verify_absent_components(rows)
    verify_noble_perl(rows)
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
        verify_rebuilt_cpp_libraries(archive, rows, payload['complete_elf_payload'])
    return {key: {'disposition': reason} for key, reason in OS_FINDINGS.items()}
