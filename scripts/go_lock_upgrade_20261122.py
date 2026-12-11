"""Bind the updated MinIO and Loki locks and their original review checkout."""
from pathlib import Path
import hashlib
import subprocess

from scripts.go_stdlib_rebuild_20261112 import require


PREVIOUS = '083fe5272cd0670e13d198bf5d774bfa5267248c'
LOCKS = {
    'deployment/vendors/loki/go.mod': '1e3b70d0f4f326e4646470c5c5933a8794cda1f3a605954d956d2e09d004309c',
    'deployment/vendors/loki/go.sum': '660c2227c740d1a8ad45a17a1c32ddb5c11a6450263f976fa5f651ed0f6a2010',
    'deployment/vendors/minio-otel-20261115/go.mod': 'f7135d5b5ff5ef26ffef46a1b0d292ca7848977e701e50e23bbd62d9c2004182',
    'deployment/vendors/minio-otel-20261115/go.sum': 'b5107da910a2e8272f26ab0708823acc6404f5b2b1fd02f2e48f84f72b7ec8da',
}
SCAN_INVENTORIES = {
    'deployment/vendors/loki/go.mod': '316c8f03f2b2d9b3faafdec046396fd7d0619568d8ae9c16f9bf01b60f15a63b',
    'deployment/vendors/minio-otel-20261115/go.mod': '4ffff3ca4d8b514662c58b442dfa88f9c27c70a14b4b1804677c7f2e059b9b0e',
}


def verify_locks(root):
    for name, digest in LOCKS.items():
        require(hashlib.sha256((root / name).read_bytes()).hexdigest() == digest,
                'The reviewed Go dependency lock changed: ' + name)


def previous_source(root):
    root = Path(root).resolve()
    cache = root / '.cache'
    path = cache / 'go-lock-upgrade-20261122' / PREVIOUS
    require(not path.is_symlink() and path.resolve().is_relative_to(cache.resolve()),
            'The immutable dependency review checkout must stay under the workspace cache')
    subprocess.run(['git', 'merge-base', '--is-ancestor', PREVIOUS, 'HEAD'], cwd=root, check=True)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['git', '-c', 'core.longpaths=true', '-c', 'core.hooksPath=/dev/null',
                        'worktree', 'add', '--detach', str(path), PREVIOUS],
                       cwd=root, capture_output=True, check=True)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=path).decode().strip()
    status = subprocess.check_output(['git', '-c', 'core.longpaths=true', 'status',
                                      '--porcelain=v1', '--untracked-files=no'], cwd=path)
    require(head == PREVIOUS and not status.strip(), 'The original dependency review checkout changed')
    return path
