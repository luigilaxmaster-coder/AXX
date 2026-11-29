"""Read-only probes of the running AXX profile; never retain API response content."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.connect.mcp_server import LocalAxxClient


def verify(output, version):
    profile = Path(os.environ['LOCALAPPDATA']) / 'Axx'
    runtime = json.loads((profile / 'logs/native-runtime.json').read_text(encoding='utf-8-sig'))
    if runtime.get('version') != version or not runtime.get('backendReady') or not runtime.get('windowVisible'):
        raise RuntimeError('El host instalado no confirmó versión, backend y ventana visible.')
    descriptor = LocalAxxClient()._descriptor()
    if descriptor['instance_id'] != runtime['backendInstance'] or descriptor['port'] != runtime['backendPort']:
        raise RuntimeError('La instancia del conector no coincide con el host activo.')
    log = profile / 'logs/backend-stderr.log'
    initial_bytes = log.stat().st_size

    def probe(_):
        request = urllib.request.Request(
            f'http://127.0.0.1:{descriptor["port"]}/axx-api/anticipation/status',
            headers={'Authorization': 'Bearer ' + descriptor['token']})
        started = time.monotonic()
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=20) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise ValueError('La proyección excede el límite diagnóstico.')
                data = json.loads(raw)
                if not isinstance(data.get('suggestions'), list):
                    raise ValueError('Proyección de estado incompleta.')
                return {'http': response.status, 'milliseconds': round((time.monotonic()-started)*1000)}
        except (OSError, ValueError) as error:
            return {'http': getattr(error, 'code', 0), 'error_type': type(error).__name__}

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(probe, range(24)))
    if log.stat().st_size - initial_bytes > 8 * 1024 * 1024:
        raise RuntimeError('El log excedió el límite diagnóstico; no se afirma una prueba completa.')
    with log.open('rb') as stream:
        stream.seek(initial_bytes)
        new_errors = stream.read(8 * 1024 * 1024)
    with sqlite3.connect((profile / 'state.db').as_uri() + '?mode=ro', uri=True, timeout=10) as db:
        integrity = db.execute('PRAGMA quick_check').fetchone()[0]
        plans = db.execute('SELECT COUNT(*) FROM learning_plans').fetchone()[0]
    errors = {name: new_errors.count(name.encode()) for name in ('sqlite3.InterfaceError', 'sqlite3.DatabaseError', 'sqlite3.ProgrammingError')}
    receipt = {
        'result': 'PASS' if all(row['http'] == 200 for row in results) and not any(errors.values()) and integrity == 'ok' else 'FAIL',
        'version': version, 'pid': runtime['pid'], 'instance_id': descriptor['instance_id'],
        'executable': runtime['executable'],
        'executable_sha256': hashlib.sha256(Path(runtime['executable']).read_bytes()).hexdigest(),
        'profile': 'existing', 'queries': results, 'new_sqlite_errors': errors,
        'database_quick_check': integrity, 'learning_plans_present': plans,
        'scope': 'Read-only API/SQLite probes; no prompts, credentials, user content or settings retained.'}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps({key: receipt[key] for key in ('result', 'version', 'pid', 'new_sqlite_errors', 'database_quick_check')}))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version', required=True)
    arguments = parser.parse_args()
    raise SystemExit(verify(arguments.output, arguments.version))
