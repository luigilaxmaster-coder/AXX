"""Provision the pinned external Cua Driver without changing system settings."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import urllib.request
import zipfile

VERSION = '0.76.3'
NAME = 'cua-driver-rs-0.76.3-windows-x86_64-binary.zip'
ARCHIVE_SHA256 = 'be2aee04a0cb2b9167910f1a34e5a42c7d01d6493dd3123de315cd63ad0899a4'
EXE_SHA256 = '6227d4965e0abb8efde049f2df1e4adf1bc4cd83fde6cd81ddd0f965bf76149a'
URL = 'https://github.com/trycua/cua/releases/download/cua-driver-rs-v0.76.3/' + NAME


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--config', type=Path, help='Create a new AXX configuration file')
    args = parser.parse_args()
    destination = args.destination.resolve()
    if destination.exists() or (args.config and args.config.exists()):
        raise SystemExit('Destination or configuration already exists')
    with tempfile.TemporaryDirectory() as tmp:
        archive = args.archive or Path(tmp) / NAME
        if not args.archive:
            urllib.request.urlretrieve(URL, archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
            raise SystemExit('Archive SHA-256 mismatch')
        with zipfile.ZipFile(archive) as bundle:
            names = bundle.namelist()
            if any(Path(n).name != n or ':' in n or n in ('.', '..') for n in names):
                raise SystemExit('Unexpected archive entry')
            exe = bundle.read('cua-driver.exe')
            if hashlib.sha256(exe).hexdigest() != EXE_SHA256:
                raise SystemExit('Executable SHA-256 mismatch')
            destination.mkdir(parents=True)
            bundle.extractall(destination)
    if args.config:
        args.config.parent.mkdir(parents=True, exist_ok=True)
        with args.config.open('x', encoding='utf-8') as stream:
            json.dump({'path': str(destination / 'cua-driver.exe'), 'sha256': EXE_SHA256, 'version': VERSION}, stream, indent=2)
    print('Verified Cua Driver', VERSION, destination)


if __name__ == '__main__':
    main()
