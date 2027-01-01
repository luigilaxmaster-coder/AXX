"""Build a CycloneDX SBOM and an integrity manifest for a desktop candidate.

Usage:
    python scripts/build_integrity_manifest.py --output build/security-<version>

Reads the lockfiles tracked in Git, the pinned Python requirements and the
installed build environment, and optionally a build receipt. It never runs,
downloads or modifies a package. The result records what the source declares and
what the build environment reports; it is not a vulnerability verdict.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.metadata as metadata
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PURL_SAFE = re.compile(r'[^a-z0-9._-]')


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def npm_components(lock_path: Path, scope: str) -> list[dict]:
    components = []
    lock = json.loads(lock_path.read_text(encoding='utf-8'))
    for key, package in lock.get('packages', {}).items():
        if not key or not package.get('version'):
            continue
        name = package.get('name') or key.split('node_modules/')[-1]
        component = {'type': 'library', 'name': name, 'version': package['version'],
                      'purl': f'pkg:npm/{PURL_SAFE.sub(lambda m: "%%%02X" % ord(m.group()), name.lower())}@{package["version"]}',
                      'scope': scope,
                      'properties': [{'name': 'axx:lockfile-path', 'value': key}]}
        if package.get('integrity'):
            component['hashes'] = [{'alg': 'SHA-512', 'content': package['integrity'].removeprefix('sha512-')}]
        resolved = package.get('resolved') or ''
        component['properties'].append({'name': 'axx:registry-origin',
                                         'value': 'registry.npmjs.org' if resolved.startswith('https://registry.npmjs.org/') else
                                         ('none' if not resolved else re.sub(r'^https?://([^/]+)/.*$', r'\1', resolved))})
        components.append(component)
    return components


def cargo_components(lock_path: Path, scope: str) -> list[dict]:
    components = []
    lock = tomllib.loads(lock_path.read_text(encoding='utf-8'))
    for package in lock.get('package', []):
        if package.get('source', '').startswith('registry+'):
            component = {'type': 'library', 'name': package['name'], 'version': package['version'],
                          'purl': f'pkg:cargo/{package["name"]}@{package["version"]}', 'scope': scope,
                          'properties': [{'name': 'axx:registry-origin', 'value': 'crates.io'}]}
            if package.get('checksum'):
                component['hashes'] = [{'alg': 'SHA-256', 'content': package['checksum']}]
            components.append(component)
        else:
            components.append({'type': 'application', 'name': package['name'], 'version': package.get('version', ''),
                               'purl': None, 'scope': scope,
                               'properties': [{'name': 'axx:registry-origin', 'value': 'workspace'}]})
    return components


def python_components() -> tuple[list[dict], list[dict]]:
    installed = []
    for dist in sorted(metadata.distributions(), key=lambda d: (d.metadata['Name'] or '').lower()):
        name = dist.metadata['Name']
        if not name:
            continue
        component = {'type': 'library', 'name': name, 'version': dist.version,
                      'purl': f'pkg:pypi/{name.lower().replace("_", "-")}@{dist.version}', 'scope': 'python-build-environment'}
        origin = 'pypi' if dist.read_text('INSTALLER') or dist.read_text('WHEEL') else 'unknown'
        component['properties'] = [{'name': 'axx:registry-origin', 'value': origin},
                                    {'name': 'axx:hash-available', 'value': 'false'}]
        installed.append(component)
    pins = []
    for requirements in sorted(ROOT.glob('requirements*.txt')):
        for line in requirements.read_text(encoding='utf-8').splitlines():
            match = re.fullmatch(r'\s*([A-Za-z0-9_.-]+)==([^\s;#]+)', line)
            if match:
                pins.append({'name': match.group(1), 'version': match.group(2), 'file': requirements.name})
    return installed, pins


def git(*args: str) -> str:
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def profile_bundled_python(components: list[dict], bundle_path: Path | None) -> dict | None:
    """Separate Python packages shipped inside the backend from build-only tools.

    A package is distributed only when files of its installed distribution exist
    in the packaged onedir bundle with the same relative path; identical SHA-256
    is recorded separately.
    """
    if bundle_path is None or not bundle_path.exists():
        return None
    bundle = json.loads(bundle_path.read_text(encoding='utf-8-sig'))
    entries = {entry['path'].removeprefix('_internal/').replace('\\', '/'): entry for entry in bundle['files']}
    distributed, identical, different = [], 0, 0
    python_scoped = [c for c in components if c['scope'] == 'python-build-environment']
    for component in python_scoped:
        try:
            files = [str(item) for item in metadata.files(component['name']) or []]
        except Exception:
            files = []
        matched = same = 0
        for relative in files:
            entry = entries.get(relative.replace('\\', '/'))
            if entry is None:
                continue
            matched += 1
            source = Path(metadata.distribution(component['name']).locate_file(relative))
            if source.is_file() and sha256(source).lower() == str(entry['sha256']).lower():
                same += 1
        role = 'distributed' if matched else 'build-only'
        component['properties'] += [{'name': 'axx:role', 'value': role},
                                   {'name': 'axx:bundled_files', 'value': str(matched)},
                                   {'name': 'axx:bundled_files_identical_to_installed', 'value': str(same)}]
        if matched:
            distributed.append(component['name'])
            identical += same
            different += matched - same
    return {'distributed_packages': len(distributed), 'build_only_packages': len(python_scoped) - len(distributed),
            'bundled_files_matched': identical + different, 'identical_to_installed': identical,
            'different_from_installed': different, 'distributed_names': sorted(distributed),
            'bundle_manifest_sha256': bundle.get('manifest_sha256'), 'bundle_files': len(bundle['files'])}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--build-result', type=Path)
    parser.add_argument('--backend-bundle', type=Path, help='Packaged backend inventory used to separate distributed from build-only Python packages')
    args = parser.parse_args()
    output: Path = args.output if args.output.is_absolute() else ROOT / args.output
    output.mkdir(parents=True, exist_ok=True)

    npm_desktop = npm_components(ROOT / 'package-lock.json', 'desktop')
    npm_companion = npm_components(ROOT / 'mobile/package-lock.json', 'companion')
    cargo_desktop = cargo_components(ROOT / 'src-tauri/Cargo.lock', 'desktop')
    cargo_worker = cargo_components(ROOT / 'workers/dictation-asr/Cargo.lock', 'dictation-worker')
    installed, pins = python_components()
    dependency = json.loads((ROOT / 'resources/dependency-manifest.json').read_text(encoding='utf-8'))
    commit, status = git('rev-parse', 'HEAD'), git('status', '--porcelain')
    bundle_path = args.backend_bundle
    if bundle_path is not None and not bundle_path.is_absolute():
        bundle_path = ROOT / bundle_path
    python_profile = profile_bundled_python(installed, bundle_path)

    tracked = ['package-lock.json', 'mobile/package-lock.json', 'src-tauri/Cargo.lock', 'workers/dictation-asr/Cargo.lock',
               'resources/dependency-manifest.json'] + sorted(p.name for p in ROOT.glob('requirements*.txt'))
    source_files = {name: sha256(ROOT / name) for name in tracked}

    sbom = {
        'bomFormat': 'CycloneDX', 'specVersion': '1.6',
        'metadata': {
            'timestamp': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'component': {'type': 'application', 'name': 'AXX', 'version': dependency.get('desktop_version') or
                          json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))['version'],
                          'properties': [{'name': 'axx:source-commit', 'value': commit},
                                         {'name': 'axx:source-tree-clean', 'value': str(not status).lower()}]},
            'tools': [{'name': 'scripts/build_integrity_manifest.py', 'version': '1'}],
        },
        'components': npm_desktop + npm_companion + cargo_desktop + cargo_worker + installed,
    }
    sbom_path = output / 'sbom.cyclonedx.json'
    sbom_path.write_text(json.dumps(sbom, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')

    build_receipt = None
    if args.build_result and args.build_result.exists():
        build_receipt = json.loads(args.build_result.read_text(encoding='utf-8-sig'))
    manifest = {
        'tool': 'scripts/build_integrity_manifest.py', 'source_commit': commit, 'source_tree_clean': not status,
        'generated_at': sbom['metadata']['timestamp'],
        'counts': {'npm_desktop': len(npm_desktop), 'npm_companion': len(npm_companion), 'cargo_desktop': len(cargo_desktop),
                   'cargo_worker': len(cargo_worker), 'python_installed': len(installed), 'python_requirement_pins': len(pins)},
        'registry_origins': _origins(sbom['components']),
        'python_pins': pins,
        'python_distribution_profile': python_profile,
        'python_environment': {'virtual_environment': sys.prefix != sys.base_prefix,
                               'version': sys.version.split()[0], 'implementation': sys.implementation.name},
        'ai_memory_dependency': dependency,
        'lockfiles_sha256': source_files,
        'sbom': {'path': str(sbom_path), 'sha256': sha256(sbom_path)},
        'build_receipt': ({'source_commit': build_receipt.get('source_commit'), 'analysis_only': build_receipt.get('analysis_only'),
                          'started': build_receipt.get('started'), 'completed': build_receipt.get('completed'),
                          'artifacts': build_receipt.get('artifacts')}
                         if build_receipt else None),
        'limits': ['Python components describe the selected environment; packaged contents require a matching build inventory.',
                   'A registry origin, a lockfile checksum or a byte comparison with the installed package is provenance evidence, not a malware or vulnerability verdict.',
                   'A build-only classification does not prove exclusion without a matching packaged inventory.'],
    }
    manifest_path = output / 'INTEGRITY.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({'sbom': manifest['sbom'], 'counts': manifest['counts'],
                      'registry_origins': manifest['registry_origins'], 'manifest': str(manifest_path)}, indent=2))
    return 0


def _origins(components: list[dict]) -> dict:
    origins: dict[str, int] = {}
    for component in components:
        origin = next((p['value'] for p in component.get('properties', []) if p['name'] == 'axx:registry-origin'), 'unknown')
        origins[f"{component['scope']}:{origin}"] = origins.get(f"{component['scope']}:{origin}", 0) + 1
    return dict(sorted(origins.items()))


if __name__ == '__main__':
    sys.exit(main())
