"""Collect the complete source graph for the patched Tempo runtime."""

import argparse
from pathlib import Path
import subprocess

from scripts import collect_source_contexts_20261115 as collector


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--go', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to((collector.ROOT / '.cache').resolve()):
        parser.error('Use a new output under this checkout cache')

    collector.GO = args.go.resolve()
    collector.OUT = output
    output.mkdir(parents=True)
    source, inputs, provenance, tool = collector.prepare('tempo')
    patch = 'deployment/vendors/tempo/otlp-http-metadata.patch'
    patch_path = collector.ROOT / patch
    subprocess.run(['git', 'init', '-q'], cwd=source, check=True)
    subprocess.run(['git', 'apply', str(patch_path)], cwd=source, check=True)
    inputs[patch] = collector.sha(patch_path)
    collector.collect('tempo', source, ['./cmd/tempo'], inputs, provenance, tool)


if __name__ == '__main__':
    main()
