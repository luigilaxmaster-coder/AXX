"""Installed WebView2 Notch Spaces portal probe: gallery, natural mission dispatch and cursor guard.

Runs against an isolated temporary profile with CDP attached to the installed
renderer. The owner Ollama Cloud credential is decrypted in memory only and
injected into the child process environment; it is never written to receipts.
"""
from __future__ import annotations

from contextlib import closing
import argparse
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


def _stop_axx_and_wait(proc_info, exe: Path) -> None:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--real-config', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json')
    parser.add_argument('--provider-name', default='AXX Ultra Geometry')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=9231)
    parser.add_argument('--timeout', type=float, default=60.0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error(f'Executable not found: {args.executable}')

    from backend.inference.vault import CredentialVault

    real_config = json.loads(args.real_config.read_text(encoding='utf-8-sig')) if args.real_config.is_file() else {'providers': []}
    matches = [p for p in real_config.get('providers', [])
               if p.get('name') == args.provider_name and p.get('kind') == 'ollama_cloud'
               and p.get('enabled') is True and p.get('api_key_env')]
    if len(matches) != 1:
        parser.error('Exactly one enabled Ollama Cloud profile with credential reference is required')
    original = matches[0]
    try:
        secret = CredentialVault(args.real_config).api_key(original)
    except Exception as exc:
        parser.error(f'Unable to use owner credential in memory: {type(exc).__name__}')
    env_name = 'AXX_API_UNITY_PORTAL_PROBE'
    probe_entry = {k: v for k, v in original.items() if k != 'credential_revision'}
    probe_entry['name'] = 'axx11-unity-portal-probe'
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
        'kind': 'SPACES_INSTALLED_PORTAL_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
        'provider_config': {
            'alias': probe_entry['name'],
            'kind': 'ollama_cloud',
            'credential_injected_via_env': True,
            'secret_recorded': False,
        },
    }
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        app_dir = isolated_local / 'Axx'
        app_dir.mkdir(parents=True)
        (app_dir / 'providers.json').write_text(json.dumps(probe_config, indent=2, ensure_ascii=False), encoding='utf-8')
        intake_dir = temp / 'portal-intake'
        intake_dir.mkdir()
        intake_fixture = intake_dir / 'AXXPortalIntake.txt'
        intake_text = 'AXX portal intake fixture\n'
        intake_fixture.write_text(intake_text, encoding='utf-8')
        (intake_dir / '.env').write_text('PORTAL_PROBE_SECRET=excluded\n', encoding='utf-8')
        session_file = temp / 'axx-owner-session.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_secret = os.environ.get(env_name)
        previous_webview = os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ[env_name] = secret
        os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (
            f'--remote-debugging-port={args.port} --remote-allow-origins=*')
        launched = None
        port = None
        token = None
        mission_id = None
        sid = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')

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
                receipt['renderer_ready'] = True

                # Virtual cursor guard in the installed renderer.
                cursor = page.evaluate("""() => {
                  const C = window.AxxVirtualCursors?.VirtualCursorOverlay;
                  if (!C) return {available: false};
                  const count = () => document.querySelectorAll('.axx-virtual-cursor').length;
                  const initial = count();
                  const o = new C();
                  let rejectedUncorrelated = false, rejectedDecorative = false, accepted = null;
                  try { o.applyTelemetryFrame({cursor_id:'c1',event_type:'tool.dispatched',x:1,y:2}); }
                  catch (e) { rejectedUncorrelated = String(e.message).includes('I-10'); }
                  try { o.applyTelemetryFrame({cursor_id:'c1',correlating_event_id:'e1',event_type:'decorative',x:1,y:2}); }
                  catch (e) { rejectedDecorative = String(e.message).includes('I-10'); }
                  const rejectedNodes = count();
                  accepted = o.applyTelemetryFrame({cursor_id:'c1',agent_id:'FORGE',workspace_id:'ws',
                    correlating_event_id:'evt-1',event_type:'tool.dispatched',fencing_token:1,x:10,y:20,
                    action_state:'clicking',lease_id:'lease-1',observation_id:'obs-1',surface_type:'notch'});
                  const node = Array.from(document.querySelectorAll('.axx-virtual-cursor'))
                    .find(n => n.dataset && n.dataset.correlatingEventId === 'evt-1');
                  const result = {available: true, rejectedUncorrelated, rejectedDecorative,
                    acceptedCorrelated: accepted?.correlating_event_id === 'evt-1',
                    acceptedEventType: accepted?.event_type,
                    initialOverlayNodes: initial, rejectedNodesAdded: rejectedNodes - initial,
                    overlayNodes: node ? 1 : 0,
                    nodeCorrelated: Boolean(node && node.dataset.agentId === 'FORGE'
                      && node.dataset.eventType === 'tool.dispatched'
                      && Number(node.dataset.fencingToken || 0) === 1
                      && node.dataset.leaseId === 'lease-1'
                      && node.dataset.observationId === 'obs-1'),
                    nodeTag: node?.querySelector('.axx-virtual-cursor-tag')?.textContent || '',
                    nodeTransform: node?.style.transform || ''};
                  o.clear();
                  return result;
                }""")
                receipt['virtual_cursor_guard'] = cursor
                receipt['virtual_cursor_guard_ok'] = bool(
                    cursor.get('available') and cursor.get('rejectedUncorrelated')
                    and cursor.get('rejectedDecorative') and cursor.get('acceptedCorrelated')
                    and cursor.get('rejectedNodesAdded') == 0 and cursor.get('overlayNodes') == 1
                    and cursor.get('nodeCorrelated'))

                # Render the production Spaces portal in the installed renderer and open the gallery.
                page.evaluate("""(fixture) => {
                  document.getElementById('omega4-portal-host')?.remove();
                  const host = document.createElement('div');
                  host.id = 'omega4-portal-host';
                  host.style.cssText = 'position:fixed;inset:10% 10% auto 10%;z-index:2147483000;background:#ffffff;color:#111;padding:16px;max-height:70vh;overflow:auto';
                  document.body.append(host);
                  Axx.spacesPortal.render(host, [{id:'portal-fixture', kind:'file', name: fixture.name, path: fixture.path}]);
                }""", {'name': intake_fixture.name, 'path': str(intake_fixture)})
                page.locator('#omega4-portal-host').get_by_role('button', name=re.compile('Spaces.*Galería')).click()
                page.locator('#omega4-portal-host select[aria-label="Espacio y especialista"]').wait_for(timeout=15000)
                page.wait_for_function(
                    "() => document.querySelectorAll('#omega4-portal-host select[aria-label=\"Espacio y especialista\"] option').length >= 12",
                    timeout=20000)
                options = page.evaluate("""() => Array.from(
                  document.querySelectorAll('#omega4-portal-host select[aria-label="Espacio y especialista"] option')
                ).map(o => ({value: o.value, label: o.textContent}))""")
                receipt['gallery'] = {
                    'option_count': len(options),
                    'options': options[:20],
                    'distinct_space_ids': len({o['value'] for o in options}),
                    'has_forge': any(o['label'].startswith('FORGE ·') for o in options),
                }
                receipt['gallery_ok'] = bool(len(options) >= 12 and receipt['gallery']['distinct_space_ids'] >= 12
                                             and receipt['gallery']['has_forge'])
                receipt['gallery_rendered_in_installed_webview2'] = receipt['gallery_ok']

                # Smart Intake: preview the dropped fixture through the installed portal and real backend.
                # FORGE is selected by default after load(); selecting it would reset resourcePath via change handler.
                forge_value = next((o['value'] for o in options if o['label'].startswith('FORGE ·')), options[0]['value'])
                sid = forge_value
                resource_select = page.locator('#omega4-portal-host select[aria-label="Recurso para copiar"]')
                resource_select.wait_for(timeout=10000)
                resource_options = resource_select.locator('option').all_text_contents()
                receipt['smart_intake'] = {
                    'fixture_name': intake_fixture.name,
                    'resource_options': resource_options,
                    'fixture_sha256': hashlib.sha256(intake_fixture.read_bytes()).hexdigest(),
                }
                page.locator('#omega4-portal-host').get_by_role('button', name='Vista previa del recurso').click()
                page.wait_for_function(
                    "(text) => (document.getElementById('omega4-portal-host')?.innerText || '').includes(text)",
                    arg=intake_text.strip(), timeout=20000)
                host_text_after_intake = page.locator('#omega4-portal-host').inner_text()
                detail_intake = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                intake_resources = detail_intake.get('resources') or []
                intake_resource = next((r for r in intake_resources
                                        if r.get('sha256') == receipt['smart_intake']['fixture_sha256']), None)
                receipt['smart_intake'].update({
                    'preview_visible': intake_text.strip() in host_text_after_intake,
                    'backend_resource_registered': intake_resource is not None,
                    'backend_resource_sha256': (intake_resource or {}).get('sha256'),
                    'originals_preserved': intake_fixture.read_text(encoding='utf-8') == intake_text,
                })
                receipt['smart_intake_ok'] = bool(receipt['smart_intake']['preview_visible']
                                                 and receipt['smart_intake']['backend_resource_registered']
                                                 and receipt['smart_intake']['originals_preserved'])

                # Dispatch a natural-language mission from the installed portal UI to a real Space.
                page.locator('#omega4-portal-host select[aria-label="Espacio y especialista"]').select_option(forge_value)
                page.locator('#omega4-portal-host select[aria-label="Proveedor de la misión"]').select_option('ollama_cloud')
                page.locator('#omega4-portal-host textarea[aria-label="Objetivo de la misión"]').fill(
                    'Responde con una sola línea: AXX_PORTAL_NATURAL_DELEGATION_OK')
                page.locator('#omega4-portal-host').get_by_role('button', name='Iniciar misión').click()
                page.wait_for_function(
                    "() => /Misión · mission-[A-Za-z0-9-]+/.test(document.getElementById('omega4-portal-host')?.innerText || '')",
                    timeout=30000)
                host_text = page.locator('#omega4-portal-host').inner_text()
                match = re.search(r'Misión · (mission-[A-Za-z0-9-]+)', host_text)
                mission_id = match.group(1) if match else None
                detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                run = next((m for m in detail.get('missions', []) if m.get('mission_id') == mission_id), None)
                receipt['natural_delegation'] = {
                    'space_id': sid,
                    'mission_id': mission_id,
                    'portal_status_text': match.group(0) if match else None,
                    'api_run_status': (run or {}).get('status'),
                    'api_mission_found': run is not None,
                }
                receipt['natural_delegation_dispatched'] = bool(mission_id and run is not None)
                # Cancel immediately to avoid spending inference; cancellation proof belongs to the missions probe.
                if mission_id and run:
                    try:
                        control = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/run-control',
                                             {'mission_id': mission_id, 'action': 'cancel'}, timeout=15.0)
                        receipt['natural_delegation']['cancel_requested'] = bool(
                            (control.get('receipt') or {}).get('cancelled') is True)
                    except Exception as exc:
                        receipt['natural_delegation']['cancel_note'] = f'{type(exc).__name__}: {str(exc)[:160]}'
                    deadline2 = time.monotonic() + 60
                    final_status = None
                    while time.monotonic() < deadline2:
                        d = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
                        r = next((m for m in d.get('missions', []) if m.get('mission_id') == mission_id), None)
                        if r and str(r.get('status', '')).upper() in (
                                'CANCELLED', 'COMPLETED', 'FAILED', 'BLOCKED', 'BLOCKED_PROVIDER_QUOTA'):
                            final_status = str(r.get('status', '')).upper()
                            break
                        time.sleep(0.25)
                    receipt['natural_delegation']['final_status'] = final_status
                    receipt['natural_delegation']['cancelled'] = final_status == 'CANCELLED'
                if browser is not None:
                    browser.close()

            receipt['result'] = 'PASS' if (receipt['gallery_ok'] and receipt['natural_delegation_dispatched']
                                           and receipt['virtual_cursor_guard_ok']
                                           and receipt.get('smart_intake_ok')) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:700]
        finally:
            if port and token and sid and mission_id:
                try:
                    _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/run-control',
                               {'mission_id': mission_id, 'action': 'cancel'}, timeout=5.0)
                except Exception:
                    pass
            if launched is not None:
                _stop_axx_and_wait(launched, args.executable)
            time.sleep(0.75)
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
                      'gallery_ok': receipt.get('gallery_ok'),
                      'intake': receipt.get('smart_intake_ok'),
                      'delegation': receipt.get('natural_delegation_dispatched'),
                      'cursor_guard': receipt.get('virtual_cursor_guard_ok'),
                      'error': receipt.get('error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
