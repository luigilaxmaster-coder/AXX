"""Offline CycloneDX inventory of resolved source dependencies, not a shipping BOM.

No installation, credential access or model discovery. Cargo must already have
its locked metadata available. Explicitly retains missing license/build coverage.
"""
from __future__ import annotations
import argparse
import base64
import datetime as dt
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(cargo):
    components, edges, provenance, missing_licenses, missing_installed = {}, {}, {}, [], []
    def component(identity, name, version, ecosystem, license_name=None, **properties):
        ref = 'dep-' + hashlib.sha256(identity.encode()).hexdigest()
        record = {'type': 'library', 'bom-ref': ref, 'name': name, 'version': version,
            'properties': [{'name': 'axx:ecosystem', 'value': ecosystem},
                *[{'name': 'axx:' + k, 'value': str(v)} for k, v in sorted(properties.items())]]}
        if license_name and license_name not in ('UNKNOWN', 'NOASSERTION'):
            record['licenses'] = [{'license': {'name': license_name[:512]}}]
        else: missing_licenses.append(ref)
        components[ref] = record
        return ref

    cargo_refs = {}
    for package in cargo['packages']:
        cargo_refs[package['id']] = component(package['id'], package['name'], package['version'], 'cargo',
            package.get('license'), source='locked_cargo_metadata',
            coverage='resolved_all_targets_not_proof_of_linked_binary')
    for node in (cargo.get('resolve') or {}).get('nodes', []):
        edges[cargo_refs[node['id']]] = [cargo_refs[key] for key in node['dependencies']]
    provenance['src-tauri/Cargo.lock'] = sha(ROOT / 'src-tauri/Cargo.lock')

    for relative in ('package-lock.json', 'mobile/package-lock.json'):
        path = ROOT / relative; provenance[relative] = sha(path)
        lock = json.loads(path.read_text(encoding='utf-8'))
        for location, item in lock.get('packages', {}).items():
            if not location: continue
            name = item.get('name') or location.rsplit('node_modules/', 1)[-1]
            ref = component(relative + ':' + location, name, str(item.get('version', 'unknown')), 'npm',
                item.get('license'), source=relative, package_location=location,
                coverage='lockfile_entry_not_proof_of_runtime_import')
            integrity = item.get('integrity', '')
            if integrity.startswith('sha512-'):
                raw = base64.b64decode(integrity[7:], validate=True)
                if len(raw) != 64: raise ValueError('Invalid lockfile SHA-512 integrity')
                components[ref]['hashes'] = [{'alg': 'SHA-512', 'content': raw.hex()}]

    requirements = {}
    for path in sorted(ROOT.glob('requirements*.txt')):
        provenance[path.name] = sha(path)
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            line = line.split('#', 1)[0].strip()
            if not line: continue
            if line.startswith('-r '):
                included = (path.parent / line[3:].strip()).resolve()
                if included.parent != ROOT or included.name not in {p.name for p in ROOT.glob('requirements*.txt')}:
                    raise ValueError('Requirements include outside the inventoried source')
                continue  # Each in-repository requirements manifest is inventoried separately.
            matched = re.fullmatch(r'([A-Za-z0-9_.-]+)(?:\[[A-Za-z0-9_,.-]+\])?==([^;\s]+)(?:\s*;.*)?', line)
            if not matched: raise ValueError('Unpinned/unsupported requirement in ' + path.name)
            name, version = matched.groups(); normalized = re.sub(r'[-_.]+', '-', name).lower()
            requirements.setdefault((normalized, version), []).append(path.name)
    for (name, version), manifests in sorted(requirements.items()):
        try:
            installed = importlib.metadata.distribution(name)
            license_name = installed.metadata.get('License-Expression') or installed.metadata.get('License')
            actual = installed.version
            if actual != version: missing_installed.append({'name': name, 'declared': version, 'installed': actual})
        except importlib.metadata.PackageNotFoundError:
            actual, license_name = 'not_installed', None
            missing_installed.append({'name': name, 'declared': version, 'installed': actual})
        # Installed metadata is evidence only for its exact version.
        if actual != version: license_name = None
        component('pypi:' + name + '==' + version, name, version, 'pypi', license_name,
            source=','.join(manifests), installed_version=actual, coverage='direct_pinned_requirement_only')

    from backend.agents.cua_reader import BINARIES, VERSION, SOURCE_COMMIT
    cua = component('cua-driver:' + SOURCE_COMMIT, 'cua-driver', VERSION, 'external_optional', 'MIT',
        source_commit=SOURCE_COMMIT, distribution='not_bundled_explicit_opt_in',
        coverage='published_prebuilt_binary_transitives_not_resolved')
    components[cua]['hashes'] = [{'alg': 'SHA-256', 'content': BINARIES['cua-driver.exe']}]
    for name, digest in BINARIES.items():
        components[cua]['properties'].append({'name': 'axx:binary:' + name, 'value': digest})

    root = 'axx-omnis-source'
    package = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))
    bom = {'bomFormat': 'CycloneDX', 'specVersion': '1.6', 'serialNumber': 'urn:uuid:' + str(uuid.uuid4()), 'version': 1,
        'metadata': {'timestamp': dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z'),
            'component': {'type': 'application', 'bom-ref': root, 'name': 'AXX OMNIS source candidate', 'version': package['version']},
            'properties': [{'name': 'axx:coverage', 'value': 'source_resolution_inventory_not_installed_or_shipping_sbom'},
                {'name': 'axx:unresolved', 'value': 'Python transitives; CUA prebuilt transitives; models; final release installer'},
                {'name': 'axx:source_manifests_sha256', 'value': json.dumps(provenance, sort_keys=True)}]},
        'components': list(components.values()),
        'dependencies': [{'ref': root, 'dependsOn': sorted(components)},
            *[{'ref': ref, 'dependsOn': sorted(dependencies)} for ref, dependencies in sorted(edges.items())]],
        'compositions': [{'aggregate': 'incomplete', 'assemblies': [root]}]}
    findings = {'schema_version': '1.0', 'result': 'INCOMPLETE_SOURCE_INVENTORY',
        'components': len(components), 'missing_license_refs': missing_licenses,
        'declared_python_versions_not_installed': missing_installed, 'source_manifests_sha256': provenance,
        'not_covered': ['Python transitive lock', 'official CUA binary transitive licenses', 'actual release installer', 'model weights'],
        'vulnerability_audit': 'not_performed', 'new_product_dependencies': 0}
    return bom, findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'build/omnis/increment-04/dependencies')
    parser.add_argument('--schema', type=Path, help='Optional locally supplied official CycloneDX 1.6 JSON schema')
    args = parser.parse_args(); args.output_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(['cargo', 'metadata', '--offline', '--locked', '--format-version', '1',
        '--manifest-path', str(ROOT / 'src-tauri/Cargo.toml')], capture_output=True, text=True, encoding='utf-8', check=True, timeout=120)
    bom, findings = inventory(json.loads(result.stdout))
    if args.schema:
        import jsonschema
        jsonschema.Draft7Validator(json.loads(args.schema.read_text(encoding='utf-8'))).validate(bom)
        findings['schema_validation'] = {'result': 'PASS', 'schema_sha256': sha(args.schema)}
    for name, value in (('source.cdx.json', bom), ('findings.json', findings)):
        (args.output_dir / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'result': findings['result'], 'components': findings['components'],
        'missing_license_count': len(findings['missing_license_refs'])}))


if __name__ == '__main__': main()
