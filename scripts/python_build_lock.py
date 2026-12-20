"""Create/verify a platform-specific archive lock from a reviewed pip install report.

Generate a report in a disposable clean venv with pip --report, create the lock,
then reinstall in a second clean venv using pip install --require-hashes --no-deps
-r LOCK --report REPORT. Pass that lock/report to build-windows.ps1. No network,
installation, or package import is performed by this helper. A lock is not a CVE
audit or proof of byte-for-byte reproducible PyInstaller outputs.
"""
from __future__ import annotations
import argparse
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
# Reviewed packaging exception only: PyPI supplies no wheel for Telethon's
# pyaes dependency. No other source archive, version, URL or hash is authorized.
REVIEWED_PYAES_URL = ('https://files.pythonhosted.org/packages/44/66/'
                     '2c17bae31c906613795711fc78045c285048168919ace2220daa372c7d72/'
                     'pyaes-1.6.1.tar.gz')
REVIEWED_PYAES_SHA256 = '02c1b1405c38d3c370b085fb952dd8bea3fadcee6411ad99f312cc129c536d8f'


def canonical(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def packages(report):
    result = {}
    for entry in report.get('install', []):
        info = entry['download_info']
        url = urlsplit(info['url'])
        digest = info.get('archive_info', {}).get('hashes', {}).get('sha256', '')
        name, version = entry['metadata']['name'], entry['metadata']['version']
        reviewed_source = (name == 'pyaes' and version == '1.6.1'
                           and info['url'] == REVIEWED_PYAES_URL
                           and digest == REVIEWED_PYAES_SHA256)
        if (url.scheme != 'https' or url.hostname != 'files.pythonhosted.org'
                or (not url.path.endswith('.whl') and not reviewed_source)
                or not re.fullmatch('[0-9a-f]{64}', digest)
                or not re.fullmatch(r'[A-Za-z0-9_.-]+', name)
                or not re.fullmatch(r'[A-Za-z0-9_.+!-]+', version)):
            raise ValueError('Only versioned PyPI wheels with SHA256 or the exact reviewed pyaes archive are permitted')
        key = canonical(name)
        if key in result:
            raise ValueError('Duplicate package in report')
        result[key] = {'version': version, 'sha256': digest}
    if not result:
        raise ValueError('Empty pip report')
    return result


def input_hashes(paths):
    result = {}
    for path in paths:
        path = Path(path).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError('Requirement inputs must be inside the source tree')
        result[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def lock_text(items):
    return '# Platform-specific wheel lock; generated from pip report.\n' + ''.join(
        f'{name}=={item["version"]} --hash=sha256:{item["sha256"]}\n'
        for name, item in sorted(items.items()))


def check_input_pins(inputs, items):
    for path in inputs:
        for raw in Path(path).read_text(encoding='utf-8').splitlines():
            line = raw.split('#', 1)[0].strip()
            if not line:
                continue
            pin, _, marker = line.partition(';')
            if marker.strip() and marker.strip() != "sys_platform == 'win32'":
                raise ValueError('Unsupported requirement marker; resolve explicitly')
            if marker.strip() and platform.system() != 'Windows':
                continue
            match = re.fullmatch(r'([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+!-]+)', pin.strip())
            if not match or items.get(canonical(match[1]), {}).get('version') != match[2]:
                raise ValueError('Lock misses an exact requirement source pin')


def environment():
    return {'python': f'{sys.version_info.major}.{sys.version_info.minor}',
            'system': platform.system(), 'machine': platform.machine()}


def create(report, output, inputs):
    items = packages(json.loads(Path(report).read_text(encoding='utf-8')))
    if not inputs:
        raise ValueError('Requirement source inputs are mandatory')
    check_input_pins(inputs, items)
    text = lock_text(items)
    manifest = {'schema': 1, 'environment': environment(), 'packages': items,
                'inputs': input_hashes(inputs), 'lock_sha256': hashlib.sha256(text.encode()).hexdigest()}
    Path(output).write_text(text, encoding='utf-8', newline='\n')
    Path(str(output) + '.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8', newline='\n')


def verify(lock, report, inputs):
    if any(not Path(path).resolve().is_relative_to(ROOT.resolve())
           for path in (lock, str(lock) + '.json', report)):
        raise ValueError('Python environment evidence must remain inside the checkout')
    if sys.prefix == sys.base_prefix:
        raise ValueError('Packaging requires an isolated venv')
    config = (Path(sys.prefix) / 'pyvenv.cfg').read_text(encoding='utf-8').lower()
    if not re.search(r'include-system-site-packages\s*=\s*false', config):
        raise ValueError('Shared system site-packages are forbidden')
    manifest = json.loads(Path(str(lock) + '.json').read_text(encoding='utf-8'))
    if manifest['schema'] != 1 or manifest['environment'] != environment():
        raise ValueError('Lock platform/Python differs')
    if hashlib.sha256(Path(lock).read_bytes()).hexdigest() != manifest['lock_sha256']:
        raise ValueError('Lock hash mismatch')
    if Path(lock).read_text(encoding='utf-8') != lock_text(manifest['packages']):
        raise ValueError('Lock manifest mismatch')
    if not inputs or input_hashes(inputs) != manifest['inputs']:
        raise ValueError('Requirement source hashes differ')
    check_input_pins(inputs, manifest['packages'])
    if packages(json.loads(Path(report).read_text(encoding='utf-8'))) != manifest['packages']:
        raise ValueError('Installation report differs from locked wheel hashes')
    installed = {canonical(d.metadata['Name']): d.version for d in metadata.distributions()}
    expected = {name: item['version'] for name, item in manifest['packages'].items()}
    # pip is bootstrap tooling, not a bundled backend dependency.
    installed.pop('pip', None)
    if installed != expected:
        raise ValueError('Installed package inventory differs from complete lock')
    return {'result': 'PASS', 'packages': len(expected), 'lock_sha256': manifest['lock_sha256']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['create', 'verify'])
    parser.add_argument('--report', required=True)
    parser.add_argument('--lock', required=True)
    parser.add_argument('--input', action='append', required=True)
    args = parser.parse_args()
    try:
        result = (create(args.report, args.lock, args.input) if args.command == 'create'
                  else verify(args.lock, args.report, args.input))
        print(json.dumps(result or {'result': 'CREATED'}))
        return 0
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print(json.dumps({'result': 'BLOCKED', 'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
