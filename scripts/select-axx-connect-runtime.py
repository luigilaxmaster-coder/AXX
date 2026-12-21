"""Select an exact supported, already installed official Codex executable for Axx.

Copies only its executable into Axx's managed runtime directory, verifies the
bytes, and atomically records a non-secret selection. No downloads or account,
global environment, credential, pairing or application-setting changes.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.connect.provider import SUPPORTED_CODEX_VERSIONS
from backend.connect.runtime_selection import data_root, sha256_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = args.executable.resolve(strict=True)
    if source.name.lower() != 'codex.exe':
        raise ValueError('Select the actual Codex executable, not a shell launcher')
    version = subprocess.run([str(source), '--version'], capture_output=True, text=True,
        timeout=10, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.strip().removeprefix('codex-cli ')
    if version not in SUPPORTED_CODEX_VERSIONS:
        raise ValueError('Runtime version is not in the exact supported set')
    expected = sha256_file(source)
    root = data_root()
    target = root / 'runtime' / ('codex-' + version) / 'codex.exe'
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if sha256_file(target) != expected:
            raise ValueError('An existing runtime has different bytes; it was not overwritten')
    else:
        staging = target.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        try:
            shutil.copyfile(source, staging)
            if sha256_file(staging) != expected:
                raise ValueError('Runtime copy verification failed')
            # Never overwrite a concurrently installed runtime.
            staging.rename(target)
        finally:
            staging.unlink(missing_ok=True)
    if sha256_file(target) != expected:
        raise ValueError('Runtime integrity changed during selection')
    manifest = root / 'connect/codex-runtime.json'
    manifest.parent.mkdir(parents=True, exist_ok=True)
    previous = json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else None
    record = {'schema_version': 1, 'version': version, 'executable': str(target.resolve()), 'sha256': expected}
    staged_manifest = manifest.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    try:
        staged_manifest.write_text(json.dumps(record, indent=2), encoding='utf-8')
        os.replace(staged_manifest, manifest)
    finally:
        staged_manifest.unlink(missing_ok=True)
    report = {'selected': record, 'previous_selection': previous, 'source_executable': str(source),
              'global_environment_changed': False, 'credentials_changed': False, 'inference_verified': False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
