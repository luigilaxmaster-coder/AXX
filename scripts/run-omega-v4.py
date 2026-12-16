"""Parallel Spaces Challenge. Distinguishes fixture checks from live acceptance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import html
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from spaces_evidence import verify_evidence, verify_cloud_evidence, verify_desktop_cloud

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CRITERIA = (
    'Space persistente', 'Provisionamiento idempotente', 'Asignación de Act',
    'Arrastre nativo', 'Smart Intake', 'Delegación natural', 'Space Gallery',
    'Preview real', 'Viewer funcional', 'Cua Driver real', 'Ejecución en segundo plano',
    'Concurrencia', 'Preservación del foco', 'Cursores auténticos', 'Aislamiento de recursos',
    'Preservación de originales', 'Handoff', 'Team Spaces', 'Hibernación', 'Reanudación',
    'Recuperación tras reinicio', 'Fencing', 'Control humano', 'Cancelación', 'Deduplicación',
    'Ollama Cloud', 'ChatGPT AX Connect', 'Desktop Space real', 'Remote Space real',
    'Companion', 'Configuración global', 'Rendimiento', 'Seguridad', 'Grabaciones verificadas',
)


def write_reports(output, report):
    """Write derived reports beside the receipt without changing prior run directories."""
    output.parent.mkdir(parents=True, exist_ok=True)
    def write_json(name, data):
        (output.parent / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    write_json('capability_matrix.json', report['criteria'])
    write_json('benchmark_spaces.json', report['benchmark'])
    summary = [f"# PROJECT OMEGA IV — {report['verdict']}", '',
               f"Fuente `{report['source_commit']}`", '',
               'Las pruebas de fixtures no acreditan aceptación del binario instalado.', '']
    summary += [f"- {c['id']} {c['name']} — {c['status']} ({c['scope']})" for c in report['criteria']]
    summary += ['', '## Limitaciones', *['- ' + x for x in report['limitations']]]
    (output.parent / 'SUMMARY_SPACES.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
    rows = ''.join('<tr>' + ''.join('<td>' + html.escape(str(c[k])) + '</td>' for k in ('id', 'name', 'status', 'scope')) + '</tr>' for c in report['criteria'])
    page = ('<!doctype html><html lang="es"><meta charset="utf-8"><title>OMEGA IV</title>'
            '<style>body{font:16px system-ui;max-width:1000px;margin:2rem auto}td,th{padding:.4rem;border-bottom:1px solid #ccc;text-align:left}</style>'
            '<h1>PROJECT OMEGA IV — PARTIAL</h1><p>Fuente ' + html.escape(report['source_commit']) +
            '</p><p>Los fixtures no acreditan aceptación del binario instalado.</p>'
            '<table><tr><th>Gate</th><th>Criterio</th><th>Estado</th><th>Alcance</th></tr>' + rows + '</table></html>')
    (output.parent / 'REPORT_SPACES.html').write_text(page, encoding='utf-8')
    names = [output.name, 'capability_matrix.json', 'benchmark_spaces.json', 'SUMMARY_SPACES.md', 'REPORT_SPACES.html']
    hashes = {name: hashlib.sha256((output.parent / name).read_bytes()).hexdigest() for name in names}
    write_json('manifest.json', {'source_commit': report['source_commit'], 'files_sha256': hashes,
                                 'scope': 'source and native fixtures; no installed-binary acceptance'})
    hashes['manifest.json'] = hashlib.sha256((output.parent / 'manifest.json').read_bytes()).hexdigest()
    (output.parent / 'checksums.sha256').write_text(''.join(f'{digest}  {name}\n' for name, digest in hashes.items()), encoding='utf-8')


class FixtureMissions:
    def __init__(self):
        self.rows = {}
        self.lock = threading.Lock()

    def start_mission(self, **kwargs):
        assert kwargs['async_run'] and kwargs['enforce_reserve']
        with self.lock:
            mid = 'fixture-' + str(len(self.rows))
            self.rows[mid] = {'status': 'running', 'events': []}
            return {'mission_id': mid}

    def get_mission(self, mid):
        return self.rows[mid]

    def pause_mission(self, mid):
        return {'paused': True}


def exercise_spaces(root):
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService
    db = root / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, root / 'spaces', leases)
    missions = FixtureMissions()
    service.bind_missions(missions)
    try:
        spaces = service.listing()['spaces']
        assert len(spaces) == 12 and len({s['owner_act_id'] for s in spaces}) == 12
        def run(space):
            return service.run(space['space_id'], {'instruction': 'Prepare a fixture report', 'revision': space['revision']})
        with ThreadPoolExecutor(max_workers=12) as pool:
            runs = list(pool.map(run, spaces))
        assert len(missions.rows) == 12
        assert run(spaces[0])['mission']['mission_id'] == runs[0]['mission']['mission_id']
        sid, mid = spaces[0]['space_id'], runs[0]['mission']['mission_id']
        assert service.control_run(sid, {'mission_id': mid, 'action': 'pause'})['receipt']['paused']
        missions.rows[mid]['status'] = 'completed'
        detail = service.detail(sid)
        assert detail['missions'][0]['status'] == 'COMPLETED'
        project = root / 'project'; project.mkdir()
        (project / 'readme.txt').write_text('fixture', encoding='utf-8')
        (project / '.env').write_text('excluded fixture', encoding='utf-8')
        space, resource = service.intake(sid, str(project))
        space, prepared = service.prepare_resource(sid, {'resource_id': resource['resource_id'], 'revision': space['revision']})
        copied = service.handoff(sid, {'resource_id': prepared['resource_id'], 'revision': space['revision'],
                                      'target_space_id': spaces[1]['space_id']})
        assert (Path(copied['path']) / 'readme.txt').read_text(encoding='utf-8') == 'fixture'
        assert not (Path(copied['path']) / '.env').exists() and (project / '.env').exists()
        assert copied['verified_sha256'] == resource['sha256']
    finally:
        service.close(); leases.close()
    leases = ResourceLeaseManager(db); service = SpacesService(db, root / 'spaces', leases)
    try:
        assert len(service.listing()['spaces']) == 12
        service.bind_missions(missions)
        assert any(m['status'] == 'UNCERTAIN' for m in service.detail(spaces[1]['space_id'])['missions'])
    finally:
        service.close(); leases.close()
    return {'spaces': 12, 'mission_engine': 'fixture', 'deduplication': True, 'project_handoff': True,
            'restart_uncertainty_preserved': True}


def exercise_browser(root):
    import base64
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.browser_sessions import BrowserSessionManager
    from backend.workspaces.space_browser import SpaceBrowserBindings
    from backend.workspaces.spaces import SpacesService
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    db = root / 'browser.db'; leases = ResourceLeaseManager(db)
    manager = BrowserSessionManager(leases, profiles_root=root / 'profiles')
    spaces = SpacesService(db, root / 'browser-spaces', leases)
    bindings = SpaceBrowserBindings(spaces, manager, leases)
    space = spaces.create({'owner_act_id': 'SCOUT', 'space_type': 'BROWSER', 'idempotency_key': 'fixture'})
    sid = space['space_id']
    start = bindings.provision(sid)
    executor = ActionExecutor(db, root / 'artifacts'); executor.runtime_services['spaces_browser_manager'] = manager
    service = CommandService(executor)
    try:
        for operation in ('start', 'observe', 'stop'):
            inputs = start | {'operation': operation} if operation != 'stop' else bindings.operation(sid, 'stop')
            pending = service.prepare('axx.spaces.browser.control', inputs)
            result = service.execute(pending['operation_id'], approved=True)
            if result['state'] != 'succeeded':
                raise RuntimeError('Browser fixture failed at ' + operation)
            if operation == 'start':
                assert base64.b64decode(bindings.preview(sid), validate=True).startswith(bytes.fromhex('ffd8'))
        bindings.release(sid)
    finally:
        bindings.close(); service.close(); executor.close(); spaces.close(); leases.close()
    return 'PASS_NATIVE_FIXTURE'


def verify_installed_probe(path: Path):
    """Validate a spaces probe receipt taken against the installed Axx.exe."""
    receipt = json.loads(path.read_text(encoding='utf-8'))
    if receipt.get('result') != 'PASS':
        raise SystemExit(f'Installed probe did not PASS: {path}')
    required = ('created_space_type', 'space_listed_after_create', 'space_detail_retrieved',
                'hibernate_ok', 'resume_ok', 'deleted')
    if not all(receipt.get(k) for k in required) or receipt.get('created_space_type') != 'LIGHT':
        raise SystemExit(f'Installed probe receipt is incomplete: {path}')
    installed_exe = Path(receipt.get('installed_exe', ''))
    sha = receipt.get('installed_exe_sha256', '').lower()
    if installed_exe.is_file():
        actual = hashlib.sha256(installed_exe.read_bytes()).hexdigest().lower()
        if actual != sha:
            raise SystemExit('Installed probe executable hash differs from the installed Axx.exe')
    return {
        'receipt_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'installed_exe': str(installed_exe),
        'installed_exe_sha256': sha,
        'axx_version': receipt.get('axx_version'),
        'existing_spaces_count': receipt.get('existing_spaces_count'),
        'scope': receipt.get('scope'),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--driver', type=Path)
    parser.add_argument('--browser', action='store_true')
    parser.add_argument('--desktop-receipt', type=Path)
    parser.add_argument('--remote-receipt', type=Path)
    parser.add_argument('--desktop-mission-receipt', type=Path)
    parser.add_argument('--desktop-cloud-receipt', type=Path)
    parser.add_argument('--installed-probe', type=Path)
    parser.add_argument('--cloud-evidence', nargs=2, action='append', default=[], metavar=('RECEIPT','VERIFICATION'))
    args = parser.parse_args()
    if args.output.exists() or any((args.output.parent / name).exists() for name in
            ('manifest.json', 'checksums.sha256', 'REPORT_SPACES.html', 'SUMMARY_SPACES.md')):
        parser.error('Use a new run directory to preserve existing evidence')
    import atexit
    from backend.workspaces.coordination import OperationLock
    acceptance_lock = OperationLock(ROOT, 'acceptance', revision=None)
    acceptance_lock.acquire()
    atexit.register(acceptance_lock.release)
    started = time.perf_counter()
    cloud_evidence = {}
    for receipt, verification in args.cloud_evidence:
        cloud_evidence.update(verify_cloud_evidence(receipt, verification))
    installed_probe = verify_installed_probe(args.installed_probe) if args.installed_probe else None
    native_evidence = {}
    for label, path, scope in (
        ('desktop',args.desktop_receipt,'native WSL X11 via CommandService and ActionExecutor'),
        ('remote',args.remote_receipt,'pinned SSH loopback, paired authority and WSL X11'),
        ('desktop_mission',args.desktop_mission_receipt,'native WSL, deterministic planner and test approval'),
        ('desktop_cloud',args.desktop_cloud_receipt,'source runtime, real Ollama vision, synthetic WSL editor workflow')):
        if path:
            receipt = verify_desktop_cloud(path) if label == 'desktop_cloud' else verify_evidence(path,scope)
            native_evidence[label] = {'source_commit':receipt['source']['commit'],
                'receipt_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'scope':scope}
            if label == 'remote':
                native_evidence[label]['external_host_verified'] = receipt.get('external_host_verified') is True
    started_utc = datetime.now(timezone.utc).isoformat()
    gates = {f'SPC-{n:02}': 'NOT_VERIFIED' for n in range(1, 35)}
    if 'desktop' in native_evidence: gates['SPC-28'] = 'PASS_NATIVE_DESKTOP_FIXTURE'
    if 'remote' in native_evidence: gates['SPC-29'] = 'PASS_SSH_LOOPBACK_FIXTURE'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp); spaces = exercise_spaces(root)
        for n in (1, 2, 3, 12, 15, 16, 17, 21, 25):
            gates[f'SPC-{n:02}'] = 'PASS_SOURCE_FIXTURE'
        fixture_ms = round((time.perf_counter() - started) * 1000, 2)
        browser = exercise_browser(root) if args.browser else 'NOT_RUN'
        if browser == 'PASS_NATIVE_FIXTURE':
            gates['SPC-08'] = gates['SPC-09'] = 'PASS_NATIVE_BROWSER_FIXTURE'
        cua = 'NOT_RUN'
        if args.driver:
            receipt = root / 'cua.json'
            proc = subprocess.run([sys.executable, str(ROOT / 'scripts/test-spaces-cua-native.py'),
                                   '--driver', str(args.driver.resolve()), '--output', str(receipt)], capture_output=True, text=True)
            cua = json.loads(receipt.read_text(encoding='utf-8')) if receipt.is_file() else {'result': 'FAIL', 'exit_code': proc.returncode}
            if cua.get('result') == 'PASS': gates['SPC-10'] = 'PASS_NATIVE_FIXTURE'
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    criteria = []
    for n, name in enumerate(CRITERIA, 1):
        key = f'SPC-{n:02}'
        status = gates[key]
        scope = 'Sin prueba de aceptación'
        if status == 'PASS_SOURCE_FIXTURE':
            scope, status = 'Fixture de fuente', 'PARTIAL'
        elif status == 'PASS_NATIVE_FIXTURE':
            scope, status = 'Cua nativo en ventana de prueba', 'PARTIAL'
        elif status == 'PASS_NATIVE_BROWSER_FIXTURE':
            scope, status = 'Captura real de Chromium aislado en prueba', 'PARTIAL'
        if n in (26, 27):
            status, scope = 'BLOCKED', 'Inferencia real no ejecutada en Spaces'
            if n == 26 and cloud_evidence:
                status, scope = 'PARTIAL', 'Misiones reales verificadas en revisiones anteriores'
        elif n in (28, 29):
            label = 'desktop' if n == 28 else 'remote'
            if label in native_evidence:
                if label == 'remote':
                    external = native_evidence[label].get('external_host_verified') is True
                    status = 'PARTIAL' if external else 'BLOCKED'
                    scope = ('SSH fijado en host externo autorizado' if external else
                             'Remote físico BLOCKED: solo SSH loopback fixture, no acredita computadora remota independiente')
                else:
                    status, scope = 'PARTIAL', 'WSL X11 nativo con aprobación'
                    if 'desktop_cloud' in native_evidence:
                        scope += '. Editor con visión Ollama y exportación verificadas en runtime de fuente'
            else:
                status, scope = 'NOT_VERIFIED', 'Sin recibo nativo coincidente'
        if installed_probe and n in (1, 19, 20):
            status = 'PARTIAL'
            label = {
                1: 'API Spaces del binario instalado: crear/listar/detalle',
                19: 'API Spaces del binario instalado: transición SUSPENDED',
                20: 'API Spaces del binario instalado: transición READY',
            }[n]
            scope = label + '; sin persistencia tras reinicio ni UI nativa en este recibo'
        criteria.append({'id': key, 'name': name, 'status': status, 'scope': scope})
    report = {'challenge': 'PROJECT OMEGA IV', 'verdict': 'PARTIAL', 'source_commit': commit,
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'spaces_fixture': spaces, 'browser': browser, 'cua': cua, 'gates': gates,
              'native_evidence':native_evidence,
              'installed_runtime_probe': installed_probe,
              'historical_cloud_evidence':cloud_evidence,
              'criteria': criteria,
              'benchmark': {'started_utc': started_utc, 'source_fixture_ms': fixture_ms,
                            'total_ms': round((time.perf_counter() - started) * 1000, 2),
                            'measurement_scope': 'Evaluator elapsed time, not application performance'},
              'limitations': ['Cloud mission receipts from earlier revisions require separate review.',
                              'Installed UI drag, native cursor correlation, physical remote hosts and packaged acceptance remain unverified.',
                              'Remote físico y Android físico permanecen BLOCKED sin host/dispositivo autorizado; el recibo SSH loopback no acredita una computadora remota independiente.']}
    write_reports(args.output, report)
    print(json.dumps({'verdict': report['verdict'], 'output': str(args.output), 'browser': browser, 'cua': cua if isinstance(cua, str) else cua.get('result')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
