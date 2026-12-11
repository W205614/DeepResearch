"""Bind the updated MinIO and Loki locks and their original review checkout."""
from pathlib import Path
import hashlib
import subprocess

from scripts.go_stdlib_rebuild_20261112 import require


PREVIOUS = '083fe5272cd0670e13d198bf5d774bfa5267248c'
LOCKS = {
    'deployment/vendors/loki/go.mod': '1e3b70d0f4f326e4646470c5c5933a8794cda1f3a605954d956d2e09d004309c',
    'deployment/vendors/loki/go.sum': '660c2227c740d1a8ad45a17a1c32ddb5c11a6450263f976fa5f651ed0f6a2010',
    'deployment/vendors/minio-otel-20261115/go.mod': 'c6ed73e263c4fc4cbef8488018f7b0916d38566c62b25fd0ac05304d29e75f32',
    'deployment/vendors/minio-otel-20261115/go.sum': 'c2ee5141f83269f6a5c1343aa7baa86f220d62ca8e0f5ebdb1ca755e6fd29a88',
}
SCAN_INVENTORIES = {
    'deployment/vendors/loki/go.mod': '316c8f03f2b2d9b3faafdec046396fd7d0619568d8ae9c16f9bf01b60f15a63b',
    'deployment/vendors/minio-otel-20261115/go.mod': 'c32d2571d43708583fb5bdf8cae8740770bbb84c9a18f42fbfc6314c7d875b5a',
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
