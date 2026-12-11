"""Bind the updated Milvus source locks and build graphs to the scanned image."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import tarfile

from scripts.go_stdlib_rebuild_20261112 import decode_graph, require

ROOT = Path(__file__).resolve().parents[1]
MODULES = 'deployment/vendors/milvus/modules'
REVIEW = 'deployment/security/milvus-go-source-20261211.json'
COMPILER = 'go1.26.12'
AVRO_PATCH = 'deployment/vendors/milvus/patches/avro-bounded-default.patch'
GRAPH_COMMANDS = {
    'milvus_main': ['-tags=dynamic,sonic,with_jemalloc,bytedance_tango', './cmd/main.go'],
    'milvus_parser': ['./internal/parser/planparserv2/cwrapper'],
}
CONTEXT_PATH = 'milvus/go-context/'


def load_review(root=ROOT):
    proof = json.loads((root / REVIEW).read_bytes())
    locks = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in (root / MODULES).rglob('go.*') if path.name in {'go.mod', 'go.sum'}}
    manifests = {name for name in locks if name.endswith('/go.mod')}
    require(proof['schema'] == 'milvus-go-source-20261211-v1'
            and proof['compiler'] == COMPILER and locks == proof['lock_sha256']
            and set(proof['target_inventory_sha256']) == manifests,
            'The complete refreshed Milvus Go source lock identity differs')
    limit = proof['avro_map_limit']
    require(limit['entries'] == 1 << 20 and limit['patch'] == AVRO_PATCH
            and hashlib.sha256((root / AVRO_PATCH).read_bytes()).hexdigest() == limit['sha256'],
            'The reviewed Milvus Avro decoder policy differs')
    return proof


def checksum_rows(content):
    lines = content.decode('ascii').splitlines()
    rows = {name: sha for sha, name in (line.split('  ', 1) for line in lines)}
    require(len(rows) == len(lines), 'Duplicate Milvus build checksum entry')
    return rows


def image_contexts(rootfs, files, root=ROOT):
    proof = load_review(root)
    with tarfile.open(rootfs) as archive:
        source = checksum_rows(archive.extractfile(CONTEXT_PATH + 'source-locks.sha256').read())
        native = checksum_rows(archive.extractfile(CONTEXT_PATH + 'payload.sha256').read())
        require({MODULES + '/' + name: digest for name, digest in source.items()} == proof['lock_sha256'],
                'Actual Milvus build used different Go source locks')
        graphs = {name: archive.extractfile(CONTEXT_PATH + name + '.json.gz').read()
                  for name in GRAPH_COMMANDS}
    payload = {name.rsplit('/', 1)[-1]: digest for name, digest in files.items()}
    payload.update({'go-context/' + name + '.json.gz': hashlib.sha256(graph).hexdigest()
                    for name, graph in graphs.items()})
    require(native == payload, 'Milvus graphs and actual ELF digests do not match the build output')
    packages = {name: decode_graph(gzip.decompress(graph), allow_cgo=True) for name, graph in graphs.items()}
    require(not any(name == 'encoding/json/v2' or name.startswith('encoding/json/v2/')
                    for graph in packages.values() for name in graph),
            'Milvus imports the affected experimental Go JSON package')
    main = packages['milvus_main']
    avro = main['github.com/hamba/avro/v2']['Module']['Replace']
    crc64 = main['github.com/iskorotkov/avro/v2/pkg/crc64']['Module']
    require(f"{avro['Path']}@{avro['Version']}" == proof['avro_map_limit']['shim']
            and f"{crc64['Path']}@{crc64['Version']}/pkg/crc64" == proof['avro_map_limit']['checksum_helper']
            and main['github.com/andybalholm/brotli']['Module']['Version'] == 'v1.2.7',
            'Milvus production graph uses a different codec source')
    return {name: ({
        'collector': 'milvus-current-image', 'profile': name, 'compiler': COMPILER,
        'environment': {'GOOS': 'linux', 'GOARCH': 'amd64', 'CGO_ENABLED': '1'},
        'command': ['go', 'list', '-mod=readonly', '-buildvcs=false', '-deps', '-json', *GRAPH_COMMANDS[name]],
    }, graph) for name, graph in packages.items()}
