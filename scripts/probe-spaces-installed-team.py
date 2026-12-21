"""Installed WebView2 probe for Team Spaces: UI creation with multiple Acts, a real collaborative
mission dispatched from the portal, and persisted results shown in the portal after relaunch.

Uses an isolated profile with one Ollama Cloud provider injected through the child
environment only. The mission must produce a TaskGraph limited to the team's authorized Acts.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_omega_v3 import _http_json, _launch_installed_axx, _stop_installed_axx


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def _wait_no_axx(timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any((p.info.get('name') or '').lower() == 'axx.exe' for p in psutil.process_iter(['name'])):
            return True
        time.sleep(0.25)
    return False


def _stop_app(proc_info, exe: Path) -> None:
    _stop_installed_axx()
    if proc_info is not None:
        try:
            session_pid = int((proc_info.get('session') or {}).get('pid'))
            proc = psutil.Process(session_pid)
            if proc.name().lower() == 'axx.exe' and Path(proc.exe()).resolve() == exe.resolve():
                children = proc.children(recursive=True)
                for child in children:
                    child.terminate()
                proc.terminate()
                psutil.wait_procs([*children, proc], timeout=5)
        except (psutil.Error, ValueError, TypeError):
            pass
    _wait_no_axx()


def _get_mission_context(db_path: Path, mission_id: str) -> dict | None:
    if not db_path.is_file():
        return None
    try:
        with closing(sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True)) as con:
            row = con.execute('SELECT context_json FROM autonomous_space_contexts WHERE mission_id=?', (mission_id,)).fetchone()
            return json.loads(row[0]) if row else None
    except Exception:
        return None


def _read_plan(workspace_root: str) -> dict | None:
    if not workspace_root:
        return None
    path = Path(workspace_root) / 'artifacts' / 'project_plan.json'
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except Exception:
        return None


def _connect_page(pw, cdp_port: int, connect_timeout: float = 60.0):
    browser = None
    page = None
    deadline = time.monotonic() + connect_timeout
    while time.monotonic() < deadline and page is None:
        try:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{cdp_port}', timeout=5000)
            for context in browser.contexts:
                for candidate in context.pages:
                    if 'Axx.html' in candidate.url:
                        page = candidate
                        break
            if page is None:
                browser.close()
                browser = None
        except Exception:
            browser = None
        if page is None:
            time.sleep(1.0)
    if page is None:
        raise RuntimeError('Installed WebView2 CDP page did not become available')
    page.set_default_timeout(12000)
    page.wait_for_function('() => window.Axx && Axx.backendRequest && Axx.spacesPortal', timeout=60000)

    def _accept_dialog(dialog):
        try:
            dialog.accept()
        except Exception:
            pass
    page.on('dialog', _accept_dialog)
    return browser, page


def _render_portal(page) -> None:
    page.evaluate("""() => {
      document.getElementById('omega4-portal-host')?.remove();
      const host = document.createElement('div');
      host.id = 'omega4-portal-host';
      host.style.cssText = 'position:fixed;inset:8% 10% auto 10%;z-index:2143000;background:#ffffff;color:#111;padding:16px;max-height:76vh;overflow:auto';
      document.body.append(host);
      Axx.spacesPortal.render(host, []);
    }""")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--real-config', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json')
    parser.add_argument('--provider-name', default='AXX Ultra Geometry')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=9235)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument('--mission-timeout', type=float, default=200.0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error('Executable not found')
    if not args.real_config.is_file():
        parser.error('Real providers config not found')

    from backend.inference.vault import CredentialVault
    real_config = json.loads(args.real_config.read_text(encoding='utf-8-sig'))
    matches = [p for p in real_config.get('providers', [])
               if p.get('name') == args.provider_name and p.get('kind') == 'ollama_cloud'
               and p.get('enabled') is True and p.get('api_key_env')]
    if len(matches) != 1:
        parser.error('Exactly one enabled Ollama Cloud profile required')
    original = matches[0]
    try:
        secret = CredentialVault(args.real_config).api_key(original)
    except Exception as exc:
        parser.error(f'Unable to use owner credential in memory: {type(exc).__name__}')
    env_name = 'AXX_API_UNITY_TEAM'
    probe_entry = {k: v for k, v in original.items() if k != 'credential_revision'}
    probe_entry['name'] = 'axx11-unity-team'
    probe_entry['api_key_env'] = env_name
    probe_entry['enabled'] = True
    probe_config = {k: v for k, v in real_config.items() if k != 'providers'}
    probe_config['allow_paid'] = False
    probe_config['providers'] = [probe_entry]

    import atexit
    from backend.workspaces.coordination import OperationLock
    try:
        lock = OperationLock(ROOT, 'acceptance', revision=None)
        lock.acquire()
    except Exception as exc:
        print(json.dumps({'result': 'BLOCKED', 'error': str(exc)}))
        return 2
    atexit.register(lock.release)

    from playwright.sync_api import sync_playwright

    exe_sha = _sha256_file(args.executable)
    receipt = {
        'kind': 'SPACES_INSTALLED_TEAM_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
        'provider_config': {'alias': probe_entry['name'], 'secret_recorded': False},
    }
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        app_dir = isolated_local / 'Axx'
        app_dir.mkdir(parents=True)
        (app_dir / 'providers.json').write_text(json.dumps(probe_config, indent=2, ensure_ascii=False), encoding='utf-8')
        session_a = temp / 'session-a.json'
        session_b = temp / 'session-b.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_secret = os.environ.get(env_name)
        previous_webview = os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ[env_name] = secret

        def _env_port(port: int) -> None:
            os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (
                f'--remote-debugging-port={port} --remote-allow-origins=*')

        launched = None
        port = token = sid = mission_id = None
        workspace_root = ''
        try:
            # Instance A: create the Team Space through the portal UI and dispatch a collaborative mission.
            _env_port(args.port)
            launched = _launch_installed_axx(args.executable, session_a, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')

            with sync_playwright() as pw:
                browser, page = _connect_page(pw, args.port)
                _render_portal(page)
                host = page.locator('#omega4-portal-host')
                host.get_by_role('button', name=re.compile('Spaces.*Galería')).click(timeout=12000)
                select_space = host.locator('select[aria-label="Espacio y especialista"]')
                select_space.wait_for(timeout=15000)
                host.get_by_role('button', name='Crear espacio').click(timeout=12000)
                host.locator('input[aria-label="Nombre del nuevo espacio"]').fill('OMEGA4 Team UI')
                host.locator('select[aria-label="Act responsable"]').select_option('MUSE')
                host.locator('select[aria-label="Acts adicionales del equipo"]').select_option(['ARCHIVE'])
                host.get_by_role('button', name='Guardar espacio').click(timeout=12000)
                page.wait_for_function(
                    "() => Array.from(document.querySelectorAll('#omega4-portal-host select[aria-label=\"Espacio y especialista\"] option'))"
                    ".some(o => o.textContent.includes('OMEGA4 Team UI') && o.value.length === 32)",
                    timeout=25000)
                option_value = page.evaluate(
                    "() => Array.from(document.querySelectorAll('#omega4-portal-host select[aria-label=\"Espacio y especialista\"] option'))"
                    ".find(o => o.textContent.includes('OMEGA4 Team UI'))?.value || ''")
                sid = str(option_value)
                if len(sid) != 32:
                    raise RuntimeError('Team Space created in UI was not listed')
                select_space.select_option(sid)
                detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                space = detail.get('space') or {}
                workspace_root = str(space.get('workspace_root') or '')
                receipt['team_space'] = {
                    'space_id': sid,
                    'display_name': space.get('display_name'),
                    'owner_act_id': space.get('owner_act_id'),
                    'member_act_ids': space.get('member_act_ids'),
                    'created_via_ui': True,
                }
                receipt['team_space_created_in_ui'] = bool(
                    space.get('display_name') == 'OMEGA4 Team UI'
                    and space.get('owner_act_id') == 'MUSE'
                    and set(space.get('member_act_ids') or []) == {'MUSE', 'ARCHIVE'})
                if not receipt['team_space_created_in_ui']:
                    raise RuntimeError('Team Space created in UI has unexpected owner/members')

                instruction = ('Colabora como equipo: MUSE crea la identidad visual de AXX con brand kit, '
                               'paleta y presentación; ARCHIVE registra las decisiones y el índice del equipo.')
                host.locator('textarea[aria-label="Objetivo de la misión"]').fill(instruction)
                host.locator('select[aria-label="Proveedor de la misión"]').select_option('ollama_cloud')
                host.get_by_role('button', name='Iniciar misión').click(timeout=12000)
                try:
                    page.wait_for_function(
                        "() => /Misión · mission-[A-Za-z0-9-]+/.test(document.getElementById('omega4-portal-host')?.innerText || '')",
                        timeout=30000)
                except Exception:
                    receipt['portal_text_after_dispatch_failure'] = host.inner_text()[:2500]
                    raise
                text = host.inner_text()
                match = re.search(r'Misión · (mission-[A-Za-z0-9-]+)', text)
                mission_id = match.group(1) if match else None
                receipt['dispatch'] = {'mission_id': mission_id, 'portal_status_text': match.group(0) if match else None}
                if not mission_id:
                    raise RuntimeError('Mission id was not shown in portal')

                deadline = time.monotonic() + args.mission_timeout
                row = None
                activity = []
                while time.monotonic() < deadline:
                    detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                    row = next((m for m in detail.get('missions', []) if m.get('mission_id') == mission_id), None)
                    activity = (row or {}).get('activity') or activity
                    status_name = str((row or {}).get('status', '')).upper()
                    if status_name in ('COMPLETED', 'FAILED', 'CANCELLED', 'BLOCKED', 'BLOCKED_PROVIDER_QUOTA'):
                        break
                    time.sleep(1.0)
                receipt['final_status'] = str((row or {}).get('status', '')).upper()
                receipt['observed_status'] = (row or {}).get('observed_status')
                receipt['activity'] = activity
                receipt['activity_acts'] = sorted({str(e.get('act_id')) for e in activity if e.get('act_id')})
                receipt['mission_completed'] = receipt['final_status'] == 'COMPLETED'
                try:
                    browser.close()
                except Exception:
                    pass

            _stop_app(launched, args.executable)
            launched = None
            time.sleep(0.6)

            context = _get_mission_context(app_dir / 'state.db', mission_id)
            receipt['mission_context'] = context
            receipt['context_members_ok'] = bool(
                context and context.get('provider') == 'ollama_cloud'
                and context.get('owner_act_id') == 'MUSE'
                and set(context.get('member_act_ids') or []) == {'MUSE', 'ARCHIVE'}
                and context.get('memory_scope') == 'space:' + str(sid))
            plan = _read_plan(workspace_root)
            team = (plan or {}).get('team') or {}
            graph = (plan or {}).get('task_graph') or {}
            nodes = graph.get('nodes') or []
            node_acts = [str(n.get('act')) for n in nodes]
            allowed = {'MUSE', 'ARCHIVE', 'ATLAS', 'SENTINEL'}
            member_node_acts = sorted({a for a in node_acts if a in ('MUSE', 'ARCHIVE')})
            receipt['task_graph'] = {
                'generated_by': graph.get('generated_by'),
                'provenance': graph.get('provenance'),
                'team_name': team.get('team_name'),
                'selected_acts': team.get('selected_acts'),
                'node_acts': node_acts,
                'owner_included': 'MUSE' in node_acts,
                'authorized_acts_only': bool(nodes) and all(a in allowed for a in node_acts),
                'member_acts_executed': member_node_acts,
            }
            receipt['collaborative_plan_ok'] = bool(
                receipt['task_graph']['authorized_acts_only']
                and receipt['task_graph']['owner_included']
                and len(member_node_acts) >= 2)

            # Instance B: fresh renderer proves the Team Space and completed mission are visible in the portal UI.
            _env_port(args.port + 1)
            launched = _launch_installed_axx(args.executable, session_b, timeout_s=args.timeout)
            port_b = int(launched['session']['port'])
            token_b = str(launched['session']['token'])
            with sync_playwright() as pw:
                browser, page = _connect_page(pw, args.port + 1)
                _render_portal(page)
                host = page.locator('#omega4-portal-host')
                host.get_by_role('button', name=re.compile('Spaces.*Galería')).click(timeout=12000)
                select_space = host.locator('select[aria-label="Espacio y especialista"]')
                select_space.wait_for(timeout=15000)
                page.wait_for_function(
                    "(sid) => Array.from(document.querySelectorAll('#omega4-portal-host select[aria-label=\"Espacio y especialista\"] option'))"
                    ".some(o => o.value === sid)", arg=sid, timeout=20000)
                select_space.select_option(sid)
                host.locator('.axx-space-more:not([open]) > summary').click()
                host.get_by_role('button', name='Actividad y resultados').click(timeout=12000)
                try:
                    page.wait_for_function(
                        "(mid) => (document.getElementById('omega4-portal-host')?.innerText || '').includes(mid)",
                        arg=mission_id, timeout=20000)
                except Exception:
                    pass
                try:
                    receipt['portal_activity_text'] = host.inner_text()[-3000:]
                except Exception:
                    receipt['portal_activity_text'] = ''
                receipt['portal_shows_mission'] = bool(
                    mission_id and mission_id in receipt['portal_activity_text']
                    and receipt['final_status'] in receipt['portal_activity_text'])
                receipt['portal_team_space_visible'] = 'OMEGA4 Team UI' in (receipt.get('portal_activity_text') or '')
                try:
                    browser.close()
                except Exception:
                    pass
            _stop_app(launched, args.executable)
            launched = None

            receipt['result'] = 'PASS' if (
                receipt.get('team_space_created_in_ui')
                and receipt.get('mission_completed')
                and receipt.get('context_members_ok')
                and receipt.get('collaborative_plan_ok')
                and receipt.get('portal_shows_mission')
                and receipt.get('portal_team_space_visible')) else 'FAIL'
            if receipt['result'] != 'PASS' and not receipt.get('error'):
                receipt['error'] = ('Missing criteria: ' + ', '.join(k for k in (
                    'team_space_created_in_ui', 'mission_completed', 'context_members_ok',
                    'collaborative_plan_ok', 'portal_shows_mission', 'portal_team_space_visible') if not receipt.get(k)))
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:900]
        finally:
            if launched is not None:
                _stop_app(launched, args.executable)
            time.sleep(0.5)
            session_a.unlink(missing_ok=True)
            session_b.unlink(missing_ok=True)
            if previous_local is None:
                os.environ.pop('LOCALAPPDATA', None)
            else:
                os.environ['LOCALAPPDATA'] = previous_local
            if previous_secret is None:
                os.environ.pop(env_name, None)
            else:
                os.environ[env_name] = previous_secret
            if previous_webview is None:
                os.environ.pop('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', None)
            else:
                os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = previous_webview

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output),
                      'team_space_created_in_ui': receipt.get('team_space_created_in_ui'),
                      'mission_id': mission_id, 'final_status': receipt.get('final_status'),
                      'task_graph': receipt.get('task_graph'),
                      'collaborative_plan_ok': receipt.get('collaborative_plan_ok'),
                      'portal_shows_mission': receipt.get('portal_shows_mission'),
                      'error': receipt.get('error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
