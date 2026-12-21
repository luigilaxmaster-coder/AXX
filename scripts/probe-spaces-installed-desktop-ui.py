"""Installed WebView2 portal probe for natural desktop delegation with explicit step approval.

Uses an isolated profile configured with the existing WSL X11 runtime and a real
Ollama Cloud vision provider injected only through the child environment.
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


def _command_api(port: int, token: str, command_id: str, inputs: dict, timeout: float = 60.0) -> dict:
    pending = _http_json(port, token, 'POST', '/axx-api/commands/prepare', {
        'command_id': command_id, 'inputs': inputs, 'delivery_mode': 'background'}, timeout=20.0)
    oid = pending.get('operation_id')
    if not oid:
        raise RuntimeError('Command prepare failed: ' + str(pending)[:300])
    result = _http_json(port, token, 'POST', '/axx-api/commands/execute', {'operation_id': oid, 'approved': True}, timeout=timeout)
    deadline = time.monotonic() + timeout
    while result.get('state') in ('prepared', 'running', 'queued') and time.monotonic() < deadline:
        time.sleep(0.25)
        result = (_http_json(port, token, 'GET', '/axx-api/commands/operations?operation_id=' + oid, timeout=15.0).get('operation') or result)
    return result


def _cleanup_desktop(port: int, token: str, sid: str) -> None:
    if not (port and token and sid):
        return
    try:
        inputs = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/desktop-operation',
                            {'operation': 'stop', 'parameters': {}}, timeout=15.0)['inputs']
        _command_api(port, token, 'axx.spaces.desktop.control', inputs, timeout=45.0)
    except Exception:
        pass
    try:
        _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/desktop-release', {}, timeout=15.0)
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--real-config', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json')
    parser.add_argument('--desktop-config', type=Path, required=True)
    parser.add_argument('--provider-name', default='AXX Ultra Geometry')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=9234)
    parser.add_argument('--timeout', type=float, default=60.0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error('Executable not found')
    if not args.real_config.is_file():
        parser.error('Real providers config not found')
    if not args.desktop_config.is_file():
        parser.error('Desktop config not found')

    from backend.inference.vault import CredentialVault
    real_config = json.loads(args.real_config.read_text(encoding='utf-8-sig'))
    matches = [p for p in real_config.get('providers', [])
               if p.get('name') == args.provider_name and p.get('kind') == 'ollama_cloud'
               and p.get('enabled') is True and 'vision' in (p.get('capabilities') or [])
               and p.get('api_key_env')]
    if len(matches) != 1:
        parser.error('Exactly one enabled Ollama Cloud vision profile required')
    original = matches[0]
    try:
        secret = CredentialVault(args.real_config).api_key(original)
    except Exception as exc:
        parser.error(f'Unable to use owner credential in memory: {type(exc).__name__}')
    env_name = 'AXX_API_UNITY_DESKTOP_UI'
    probe_entry = {k: v for k, v in original.items() if k != 'credential_revision'}
    probe_entry['name'] = 'axx11-unity-desktop-ui'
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
        'kind': 'SPACES_INSTALLED_DESKTOP_UI_PROBE',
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
        desktop_config = json.loads(args.desktop_config.read_text(encoding='utf-8-sig'))
        evolution_dir = app_dir / 'evolution3'
        evolution_dir.mkdir(parents=True, exist_ok=True)
        (evolution_dir / 'spaces-x11.json').write_text(json.dumps({
            'runtime': desktop_config['runtime'], 'distro': desktop_config['distro'], 'user': desktop_config['user'],
        }), encoding='utf-8')
        session_file = temp / 'axx-owner-session.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_secret = os.environ.get(env_name)
        previous_webview = os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ[env_name] = secret
        os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (
            f'--remote-debugging-port={args.port} --remote-allow-origins=*')
        launched = None
        port = token = sid = mission_id = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')
            run_id = f'installed-desktop-ui-{exe_sha[:16]}-{int(time.time())}'
            space = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'FORGE', 'space_type': 'DESKTOP', 'display_name': 'OMEGA4 Desktop UI',
                'idempotency_key': run_id}, timeout=20.0)['space']
            sid = space['space_id']
            receipt['desktop_space'] = {'space_id': sid, 'space_type': space.get('space_type')}
            if space.get('space_type') != 'DESKTOP':
                raise RuntimeError('Desktop Space type was not accepted by the installed backend')

            page = None
            with sync_playwright() as pw:
                browser = None
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline and page is None:
                    try:
                        browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{args.port}')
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
                page.wait_for_function('() => window.Axx && Axx.backendRequest && Axx.spacesPortal', timeout=60000)
                def _accept_dialog(dialog):
                    try:
                        dialog.accept()
                    except Exception:
                        pass
                page.on('dialog', _accept_dialog)
                page.evaluate("""() => {
                  document.getElementById('omega4-portal-host')?.remove();
                  const host = document.createElement('div');
                  host.id = 'omega4-portal-host';
                  host.style.cssText = 'position:fixed;inset:8% 10% auto 10%;z-index:2147483000;background:#ffffff;color:#111;padding:16px;max-height:76vh;overflow:auto';
                  document.body.append(host);
                  Axx.spacesPortal.render(host, []);
                }""")
                host = page.locator('#omega4-portal-host')
                host.get_by_role('button', name=re.compile('Spaces.*Galería')).click()
                select_space = host.locator('select[aria-label="Espacio y especialista"]')
                select_space.wait_for(timeout=15000)
                page.wait_for_function(
                    "(sid) => Array.from(document.querySelectorAll('#omega4-portal-host select[aria-label=\"Espacio y especialista\"] option')).some(o => o.value === sid)",
                    arg=sid, timeout=20000)
                select_space.select_option(sid)
                host.get_by_role('button', name='Iniciar escritorio').click()
                try:
                    page.wait_for_selector('#omega4-portal-host img.axx-space-desktop-preview', timeout=60000)
                except Exception:
                    try:
                        receipt['portal_text_after_start_failure'] = host.inner_text()[:2000]
                    except Exception:
                        pass
                    try:
                        receipt['dialog_or_page_errors'] = page.evaluate('() => ({text: document.getElementById("omega4-portal-host")?.innerText?.slice(-1200)})')
                    except Exception:
                        pass
                    raise
                receipt['desktop_started'] = True
                receipt['desktop_preview_visible'] = True

                checkbox = host.locator('label', has_text='Delegar control del escritorio').locator('input[type=checkbox]')
                checkbox.wait_for(timeout=10000)
                checkbox.check()
                host.locator('input[aria-label="Resultado esperado del escritorio"]').wait_for(timeout=10000)
                host.locator('input[aria-label="Resultado esperado del escritorio"]').fill('AXX Space Message')
                host.locator('select[aria-label="Proveedor de la misión"]').select_option('ollama_cloud')
                host.locator('textarea[aria-label="Objetivo de la misión"]').fill(
                    'Abre la ventana de prueba del escritorio llamada AXX Space Message.')
                host.get_by_role('button', name='Iniciar misión').click()
                try:
                    page.wait_for_function(
                        "() => /Misión · mission-[A-Za-z0-9-]+/.test(document.getElementById('omega4-portal-host')?.innerText || '')",
                        timeout=30000)
                except Exception:
                    try:
                        receipt['portal_text_after_mission_failure'] = host.inner_text()[:2500]
                        receipt['inputs_before_mission_failure'] = {
                            'instruction': host.locator('textarea[aria-label="Objetivo de la misión"]').input_value(),
                            'goal': host.locator('input[aria-label="Resultado esperado del escritorio"]').input_value(),
                            'provider': host.locator('select[aria-label="Proveedor de la misión"]').input_value(),
                            'delegate_checked': host.locator('label', has_text='Delegar control del escritorio').locator('input[type=checkbox]').is_checked(),
                        }
                    except Exception:
                        pass
                    raise
                text = host.inner_text()
                match = re.search(r'Misión · (mission-[A-Za-z0-9-]+)', text)
                mission_id = match.group(1) if match else None
                receipt['delegation_dispatch'] = {'mission_id': mission_id, 'status_text': match.group(0) if match else None}
                if not mission_id:
                    raise RuntimeError('Desktop delegation mission id was not shown in portal')

                pending_op = None
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                    row = next((m for m in detail.get('missions', []) if m.get('mission_id') == mission_id), None)
                    if row and row.get('desktop_pending'):
                        pending_op = row['desktop_pending']
                        break
                    if row and str(row.get('status', '')).upper() not in ('RUNNING', 'STARTING'):
                        break
                    time.sleep(1.0)
                receipt['pending_step'] = {'operation_id': pending_op, 'observed': bool(pending_op)}
                if not pending_op:
                    detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                    receipt['pending_step']['detail'] = detail.get('missions')
                    raise RuntimeError('No desktop pending step was observed')

                # Refresh the portal detail and approve the pending Act step through the installed UI.
                host.locator('.axx-space-more:not([open]) > summary').click()
                host.get_by_role('button', name='Actividad y resultados').click()
                review = host.get_by_role('button', name='Revisar paso del Act')
                review.wait_for(timeout=20000)
                review.click()
                command_state = None
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    op = _http_json(port, token, 'GET', '/axx-api/commands/operations?operation_id=' + pending_op, timeout=15.0).get('operation') or {}
                    command_state = op.get('state')
                    if command_state in ('succeeded', 'failed', 'rejected', 'cancelled', 'unknown'):
                        break
                    time.sleep(0.5)
                try:
                    receipt['review_debug'] = {
                        'host_tail': host.inner_text()[-1200:],
                        'portal_lookup': page.evaluate(
                            "async id => { try { return await Axx.backendRequest('GET', '/axx-api/commands/operations?operation_id=' + encodeURIComponent(id)); } catch (e) { return {error: String(e?.message || e)}; } }",
                            pending_op),
                    }
                except Exception as exc:
                    receipt['review_debug'] = f'error: {type(exc).__name__}: {exc}'
                receipt['step_approval'] = {'operation_id': pending_op, 'state': command_state}
                receipt['step_approved_in_ui'] = command_state == 'succeeded'

                # Cancel the continued mission through the portal UI button.
                cancel_clicked = False
                try:
                    cancel = host.get_by_role('button', name='Cancelar', exact=True)
                    if cancel.count():
                        cancel.first.click()
                        cancel_clicked = True
                except Exception:
                    pass
                deadline = time.monotonic() + 30
                final_status = None
                while time.monotonic() < deadline:
                    detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                    row = next((m for m in detail.get('missions', []) if m.get('mission_id') == mission_id), None)
                    final_status = str((row or {}).get('status', '')).upper()
                    if final_status in ('CANCELLED', 'COMPLETED', 'FAILED', 'BLOCKED'):
                        break
                    time.sleep(0.5)
                receipt['cancel_ui'] = {'clicked': cancel_clicked, 'final_status': final_status}
                receipt['mission_completed_or_cancelled'] = final_status in ('CANCELLED', 'COMPLETED')

                # Stop and release the desktop through the portal UI; retry while the portal's perform() busy guard clears,
                # then fall back to the same approved API cleanup.
                preview_available = True
                attempts = 0
                for attempt in range(3):
                    time.sleep(3.0)
                    try:
                        stop_button = host.get_by_role('button', name='Detener escritorio')
                        if not stop_button.count():
                            break
                        stop_button.first.click()
                        attempts += 1
                    except Exception:
                        continue
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        try:
                            _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}/desktop-preview', timeout=10.0)
                            preview_available = True
                        except Exception:
                            preview_available = False
                            break
                        time.sleep(0.5)
                    if not preview_available:
                        break
                receipt['desktop_stop'] = {'ui_stop_ok': not preview_available, 'ui_stop_attempts': attempts}
                try:
                    receipt['desktop_stop']['portal_text_tail'] = host.inner_text()[-500:]
                except Exception:
                    pass
                if preview_available:
                    _cleanup_desktop(port, token, sid)
                    time.sleep(1.0)
                    try:
                        _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}/desktop-preview', timeout=10.0)
                        preview_available = True
                    except Exception:
                        preview_available = False
                    receipt['desktop_stop']['cleanup_api_ok'] = not preview_available
                receipt['desktop_stopped'] = not preview_available

                if browser is not None:
                    try:
                        browser.close()
                    except Exception:
                        pass
            _stop_app(launched, args.executable)
            launched = None
            context = _get_mission_context(app_dir / 'state.db', mission_id)
            receipt['mission_context'] = context
            receipt['desktop_goal_sent'] = bool(
                context and context.get('provider') == 'ollama_cloud'
                and context.get('desktop_goal') == {'window_title': 'AXX Space Message'})
            receipt['result'] = 'PASS' if (
                receipt['desktop_started'] and receipt['desktop_preview_visible']
                and receipt['step_approved_in_ui'] and receipt['mission_completed_or_cancelled']
                and receipt['desktop_stopped'] and receipt['desktop_goal_sent']) else 'FAIL'
            if not receipt['desktop_stopped']:
                _cleanup_desktop(port, token, sid)
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:700]
        finally:
            try:
                if port and token and sid:
                    _cleanup_desktop(port, token, sid)
            except Exception:
                pass
            if launched is not None:
                _stop_app(launched, args.executable)
            time.sleep(0.5)
            try:
                log_path = app_dir / 'logs' / 'backend-stderr.log'
                if log_path.is_file():
                    receipt['backend_stderr_tail'] = log_path.read_text(encoding='utf-8', errors='replace')[-3000:]
            except Exception:
                pass
            session_file.unlink(missing_ok=True)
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
                      'desktop_started': receipt.get('desktop_started'),
                      'step_approved': receipt.get('step_approved_in_ui'),
                      'mission_completed_or_cancelled': receipt.get('mission_completed_or_cancelled'),
                      'desktop_stopped': receipt.get('desktop_stopped'),
                      'desktop_goal_sent': receipt.get('desktop_goal_sent'),
                      'error': receipt.get('error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
