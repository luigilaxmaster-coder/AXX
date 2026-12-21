"""Audit every registered launcher with existing inert fixtures in fresh browsers.

Each feature has an isolated process and receipt. This avoids cumulative GPU
context exhaustion hiding later functions in a long catalogue run. Navigation
success is explicitly separate from backend effects and native acceptance.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/functional/features')
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    inputs = {str(path.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted((ROOT / '1.AXX').rglob('*'))
              if path.is_file() and path.suffix in ('.html', '.js', '.css') and 'test-' not in path.name}
    source_digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    (args.output / 'source.json').write_text(json.dumps({'source_digest': source_digest, 'inputs': inputs}, indent=2), encoding='utf-8')
    spec = importlib.util.spec_from_file_location('catalog_audit', ROOT / 'scripts/test-apex-catalog.py')
    catalog = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(catalog)
    catalog.ARGS = SimpleNamespace(stage='after', baseline_head=None, feature=None, gate='launchers')
    def inventory(page, port):
        errors = catalog.renderer.load_renderer(page, port)
        if errors:
            raise RuntimeError('Renderer startup errors: ' + json.dumps(errors))
        return {'features': page.evaluate('() => Axx.FEATURES.map(f=>({id:f.id,title:f.title,description:f.description,view:f.view,availability:f.availability}))')}
    features = catalog.run_browser(inventory)['features']
    (args.output / 'inventory.json').write_text(json.dumps(features, ensure_ascii=False, indent=2), encoding='utf-8')
    rows = []
    env = os.environ.copy()
    for index, feature in enumerate(features, 1):
        receipt = args.output / (feature['id'] + '.json')
        if args.resume and receipt.is_file():
            row = json.loads(receipt.read_text(encoding='utf-8'))
        else:
            row = None
        if row is None or row.get('source_digest') != source_digest:
            log_path = args.output / (feature['id'] + '.log')
            with log_path.open('w', encoding='utf-8') as log:
                try:
                    process = subprocess.run([sys.executable, str(ROOT / 'scripts/test-apex-catalog.py'),
                        '--gate', 'launchers', '--feature', feature['id']], cwd=ROOT, env=env,
                        stdout=log, stderr=subprocess.STDOUT, timeout=90,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                    source = ROOT / 'build/apex-catalog' / ('launcher-' + feature['id'] + '-progress.json')
                    evidence = json.loads(source.read_text(encoding='utf-8'))[0] if source.is_file() else {}
                    row = {**feature, 'exit_code': process.returncode,
                           'navigation': evidence.get('navigation', 'FAILED'),
                           'page_errors': evidence.get('page_errors', []),
                           'backend_effect': 'NOT_RUN', 'native': 'NOT_RUN', 'fixture': 'INERT_BROWSER_IPC',
                           'destination': evidence.get('destination'), 'log': str(log_path)}
                except subprocess.TimeoutExpired:
                    row = {**feature, 'navigation': 'TIMEOUT', 'backend_effect': 'NOT_RUN', 'native': 'NOT_RUN', 'log': str(log_path)}
            row['source_digest'] = source_digest
            receipt.write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding='utf-8')
        rows.append(row)
        print(f"{index}/{len(features)} {feature['id']}: {row['navigation']}", flush=True)
        (args.output / 'summary.json').write_text(json.dumps({'scope': 'BROWSER_NAVIGATION_ONLY', 'source_digest': source_digest,
            'total_registered': len(features), 'checked': len(rows), 'features': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
    return int(any(r['navigation'] not in ('OPENED', 'EXPLICIT_REJECTION') or r.get('exit_code', 1) for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
