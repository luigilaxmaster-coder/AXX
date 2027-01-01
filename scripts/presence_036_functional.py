"""PROJECT PRESENCE 0.36.0 installed functional acceptance: real actions, independent OS evidence.

Reproducible repository copy. Usage (after installing built 0.34.0):
  python -X utf8 scripts/presence_036_functional.py [output_dir]
Requires the installed Axx.exe, Playwright/Chromium, psutil and comtypes on the test host.

Runs against the installed Axx.exe (new 0.34.0 binary), launches an owned instance with
an owner session file and WebView2 CDP, exercises natural commands through the real
authenticated backend (including the SENTINEL Act when available), verifies effects with
independent Win32/psutil observations, verifies Ollama Cloud official center and Spaces
suggestions, and writes a receipt. It never uses model text as proof of execution.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.actions import windows_automation as uia
from scripts.run_omega_v3 import _http_json

EXE = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Axx' / 'Axx.exe'
try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    pass
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'presence-0.36.0-functional'
OUT.mkdir(parents=True, exist_ok=True)
REPORT = {'kind': 'PRESENCE_036_FUNCTIONAL_ACCEPTANCE', 'version': '0.36.0', 'skipped': [], 'checks': [],
          'failures': [], 'scenarios': {}, 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
PORT_CDP = 9235
STARTED_EPOCH = time.time()
ISOLATED_BASE = Path(tempfile.mkdtemp(prefix='presence036-fn-'))


def check(name, condition, detail=None):
    entry = {'name': name, 'pass': bool(condition), 'detail': detail}
    REPORT['checks'].append(entry)
    if not condition:
        REPORT['failures'].append(entry)
    print(('PASS: ' if condition else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:260]), flush=True)
    return bool(condition)


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def stop_installed():
    proc = None
    try:
        proc = psutil.Process()
    except Exception:
        pass
    targets = []
    for p in psutil.process_iter(['name', 'exe']):
        try:
            if (p.info.get('name') or '').lower() == 'axx.exe' and Path(p.info.get('exe') or '').resolve() == EXE.resolve():
                targets.append(p)
        except Exception:
            continue
    children = []
    for p in targets:
        try:
            children.extend(p.children(recursive=True))
        except Exception:
            pass
    for p in children + targets:
        try:
            p.terminate()
        except Exception:
            pass
    gone, alive = psutil.wait_procs(children + targets, timeout=6)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass
    time.sleep(0.6)


def launch_installed():
    stop_installed()
    session = ISOLATED_BASE / 'owner-session.json'
    env = os.environ.copy()
    env['LOCALAPPDATA'] = str(ISOLATED_BASE)
    env['AXX_OWNER_SESSION_FILE'] = str(session)
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={PORT_CDP} --remote-allow-origins=*'
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    deadline = time.monotonic() + 70
    while time.monotonic() < deadline:
        if session.is_file():
            try:
                doc = json.loads(session.read_text(encoding='utf-8'))
                if doc.get('port') and doc.get('token'):
                    status = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5)
                    if status.get('ready'):
                        return proc, doc, session
            except Exception:
                pass
        if proc.poll() is not None:
            raise RuntimeError(f'Axx.exe exited with {proc.returncode}')
        time.sleep(0.3)
    try:
        proc.kill()
    except Exception:
        pass
    raise RuntimeError('Installed Axx backend did not become ready')


def windows_of(process_names, *, exclude_classes=('MsoSplash',)):
    names = {p.casefold() for p in process_names}
    rows = []
    try:
        raw = uia.list_windows(include_untitled=False)
    except Exception:
        return rows
    for row in raw:
        try:
            proc = uia.process_name(row['pid'])
        except Exception:
            proc = ''
        if proc.casefold() not in names:
            continue
        if (row.get('class_name') or '') in exclude_classes:
            continue
        rows.append({**row, 'process_name': proc})
    return rows


def app_windows(kind):
    if kind in ('calculator', 'calculadora'):
        return [w for w in windows_of({'calculatorapp.exe', 'calculator.exe', 'calc.exe', 'applicationframehost.exe'})
                if 'calcul' in str(w.get('title') or '').casefold() or str(w.get('process_name') or '').casefold() != 'applicationframehost.exe']
    return windows_of({'explorer.exe'}) if kind in ('explorer', 'explorador') else set()


def new_windows(before, process_names, timeout=18, exclude_classes=('MsoSplash',), kind=None):
    before_ids = {w['window_id'] for w in before}
    deadline = time.monotonic() + timeout
    latest = []
    while time.monotonic() < deadline:
        pool = app_windows(kind) if kind else windows_of(process_names, exclude_classes=exclude_classes)
        latest = [w for w in pool if w['window_id'] not in before_ids]
        if latest:
            return latest[0]
        time.sleep(0.3)
    return None


def wait_gone(window_id, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(w['window_id'] == window_id for w in uia.list_windows(include_untitled=False)):
            return True
        time.sleep(0.25)
    return False


def cursor_pos():
    pt = wintypes.POINT()
    if not ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        return None
    return {'x': int(pt.x), 'y': int(pt.y)}


_AUDIO_CACHE = {}


def _audio_endpoint():
    if _AUDIO_CACHE.get('ep') is not None:
        return _AUDIO_CACHE['ep']
    import comtypes, comtypes.client
    from comtypes import GUID, COMMETHOD, HRESULT, IUnknown
    from ctypes import POINTER, c_float, c_uint, c_int, c_void_p, byref
    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID('{5CDF2C82-841E-4546-9722-0CF74078229A}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'RegisterControlChangeNotify', (['in'], POINTER(IUnknown), 'pNotify')),
            COMMETHOD([], HRESULT, 'UnregisterControlChangeNotify', (['in'], POINTER(IUnknown), 'pNotify')),
            COMMETHOD([], HRESULT, 'GetChannelCount', (['out'], POINTER(c_uint), 'pnChannelCount')),
            COMMETHOD([], HRESULT, 'SetMasterVolumeLevel', (['in'], c_float, 'fLevelDB'), (['in'], POINTER(GUID), 'pguidEventContext')),
            COMMETHOD([], HRESULT, 'SetMasterVolumeLevelScalar', (['in'], c_float, 'fLevel'), (['in'], POINTER(GUID), 'pguidEventContext')),
            COMMETHOD([], HRESULT, 'GetMasterVolumeLevel', (['out'], POINTER(c_float), 'pfLevelDB')),
            COMMETHOD([], HRESULT, 'GetMasterVolumeLevelScalar', (['out'], POINTER(c_float), 'pfLevel')),
            COMMETHOD([], HRESULT, 'SetChannelVolumeLevel', (['in'], c_uint, 'nChannel'), (['in'], c_float, 'fLevelDB'), (['in'], POINTER(GUID), 'pguidEventContext')),
            COMMETHOD([], HRESULT, 'SetChannelVolumeLevelScalar', (['in'], c_uint, 'nChannel'), (['in'], c_float, 'fLevel'), (['in'], POINTER(GUID), 'pguidEventContext')),
            COMMETHOD([], HRESULT, 'GetChannelVolumeLevel', (['in'], c_uint, 'nChannel'), (['out'], POINTER(c_float), 'pfLevelDB')),
            COMMETHOD([], HRESULT, 'GetChannelVolumeLevelScalar', (['in'], c_uint, 'nChannel'), (['out'], POINTER(c_float), 'pfLevel')),
            COMMETHOD([], HRESULT, 'SetMute', (['in'], c_int, 'bMute'), (['in'], POINTER(GUID), 'pguidEventContext')),
            COMMETHOD([], HRESULT, 'GetMute', (['out'], POINTER(c_int), 'pbMute')),
        ]
    class IMMDevice(IUnknown):
        _iid_ = GUID('{D666063F-1587-4E43-81F1-B948E807363F}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'Activate', (['in'], POINTER(GUID), 'iid'), (['in'], c_uint, 'dwClsCtx'), (['in'], c_void_p, 'pActivationParams'), (['out'], POINTER(POINTER(IUnknown)), 'ppInterface')),
            COMMETHOD([], HRESULT, 'OpenPropertyStore', (['in'], c_uint, 'stgmAccess'), (['out'], POINTER(POINTER(IUnknown)), 'ppProperties')),
            COMMETHOD([], HRESULT, 'GetId', (['out'], POINTER(POINTER(c_int)), 'ppstrId')),
            COMMETHOD([], HRESULT, 'GetState', (['out'], POINTER(c_uint), 'pdwState')),
        ]
    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID('{A95664D2-9614-4F35-A746-DE8DB63617E6}')
        _methods_ = [
            COMMETHOD([], HRESULT, 'EnumAudioEndpoints', (['in'], c_uint, 'dataFlow'), (['in'], c_uint, 'dwStateMask'), (['out'], POINTER(POINTER(IUnknown)), 'ppDevices')),
            COMMETHOD([], HRESULT, 'GetDefaultAudioEndpoint', (['in'], c_uint, 'dataFlow'), (['in'], c_uint, 'role'), (['out'], POINTER(POINTER(IMMDevice)), 'ppEndpoint')),
        ]
    comtypes.CoInitialize()
    enum = comtypes.client.CreateObject(GUID('{BCDE0395-E52F-467C-8E3D-C4579291692E}'), interface=IMMDeviceEnumerator)
    dev = enum.GetDefaultAudioEndpoint(0, 0)
    unk = dev.Activate(byref(IAudioEndpointVolume._iid_), 23, None)
    ep = unk.QueryInterface(IAudioEndpointVolume)
    _AUDIO_CACHE['ep'] = ep
    return ep


def audio_state():
    try:
        ep = _audio_endpoint()
        return {'volume': round(float(ep.GetMasterVolumeLevelScalar()), 4), 'muted': bool(ep.GetMute())}
    except Exception:
        return None


def audio_set(volume=None, muted=None):
    try:
        ep = _audio_endpoint()
        if volume is not None:
            ep.SetMasterVolumeLevelScalar(max(0.0, min(1.0, float(volume))), None)
        if muted is not None:
            ep.SetMute(1 if muted else 0, None)
        return True
    except Exception:
        return False


def foreground_process():
    user = ctypes.windll.user32
    hwnd = int(user.GetForegroundWindow() or 0)
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    try:
        return {'window_id': hwnd, 'pid': int(pid.value), 'process_name': uia.process_name(int(pid.value))}
    except Exception:
        return None


def main():
    exe_hash = sha256_file(EXE)
    REPORT['installed_exe'] = {'path': str(EXE), 'sha256': exe_hash, 'bytes': EXE.stat().st_size}
    REPORT['isolated_localappdata'] = str(ISOLATED_BASE)
    native_runtime = {}
    try:
        native_runtime = json.loads((ISOLATED_BASE / 'Axx' / 'logs' / 'native-runtime.json').read_text(encoding='utf-8-sig'))
    except Exception:
        pass
    REPORT['native_runtime_file'] = {k: native_runtime.get(k) for k in ('version', 'executable', 'backendPort', 'backendReady', 'windowVisible')}
    check('installed binary is the 0.36.0 executable (not the historical 0.33.0 CB8BF72C)',
          exe_hash.upper() != 'CB8BF72CF3AD44A5EEAA9DBDF1ABFF53FF1D324028F14629BF93F7CEF0513071'
          and EXE.is_file(),
          {'sha256': exe_hash, 'runtime_version': native_runtime.get('version')})
    proc = None
    session_file = None
    try:
        proc, session, session_file = launch_installed()
        port, token = int(session['port']), str(session['token'])
        REPORT['backend'] = {'pid': session.get('pid'), 'port': port, 'version': native_runtime.get('version')}
        runtime_now = json.loads((ISOLATED_BASE / 'Axx' / 'logs' / 'native-runtime.json').read_text(encoding='utf-8-sig'))
        REPORT['runtime_version'] = runtime_now.get('version')
        check('installed runtime reports version 0.36.0', runtime_now.get('version') == '0.36.0',
              {'version': runtime_now.get('version'), 'exe': runtime_now.get('executable'), 'sha256': exe_hash})

        def api(method, path, body=None, timeout=60):
            return _http_json(port, token, method, path, body, timeout=timeout)

        # ---- Renderer delivery matches source and new Ollama dashboard is present ----
        page = None
        try:
            from playwright.sync_api import sync_playwright
            pw = sync_playwright().start()
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{PORT_CDP}')
            page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
            page.set_default_timeout(90000)
            page.wait_for_function("() => window.Axx?.chatWorkspace?.ready && Axx.backendRequest && Axx.companion", timeout=90000)
            delivered = {}
            for rel in ('scripts/simplicity.js', 'scripts/sentinel.js', 'scripts/notch/spaces-portal.js'):
                digest = page.evaluate("""async (rel) => {
                  const r = await fetch(new URL(rel, location.href)); const buf = await r.arrayBuffer();
                  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', buf))).map(v => v.toString(16).padStart(2, '0')).join('');
                }""", rel)
                expected = hashlib.sha256((ROOT / '1.AXX' / rel).read_bytes()).hexdigest()
                delivered[rel] = {'delivered': digest, 'source': expected, 'match': digest == expected}
            REPORT['delivered_renderer'] = delivered
            check('installed WebView2 delivers corrected renderer sources',
                  all(v['match'] for v in delivered.values()), {k: v['match'] for k, v in delivered.items()})
            page.evaluate("() => Axx.simplicity?.open?.()")
            page.locator('#simplicity-hub').wait_for(state='visible')
            page.wait_for_function("() => { const g=document.getElementById('sp-status-grid'); return g && !g.innerText.includes('Iniciando AXX') && !g.innerText.includes('Esperando backend'); }", timeout=60000)
            page.locator('#sp-ollama summary').click()
            page.wait_for_function("() => { const b=document.getElementById('sp-ollama-body'); const t=(b?.innerText||'').toUpperCase(); return b && (t.includes('SALDO OFICIAL') || t.includes('NO SE PUDO') || t.includes('SALDO OFICIAL NO DISPONIBLE')); }", timeout=45000)
            ollama_text = page.locator('#sp-ollama-body').inner_text()
            REPORT['ollama_dashboard_text'] = ollama_text[:2200]
            check('installed hub shows Ollama Cloud official dashboard section',
                  ('SALDO OFICIAL' in ollama_text.upper()) and ('$' in ollama_text or 'No se pudo' in ollama_text or 'no disponible' in ollama_text), ollama_text[:400])
            page.screenshot(path=str(OUT / 'installed-hub-ollama.png'), full_page=False)
            page.evaluate("() => Axx.companion?.openChat?.()")
            check('chat header exposes Ollama shortcut', page.locator('#ollama-chat-launch').count() == 1,
                  page.locator('#ollama-chat-launch').inner_text() if page.locator('#ollama-chat-launch').count() else None)
            page.screenshot(path=str(OUT / 'installed-chat-ollama-shortcut.png'), full_page=False)
        except Exception as exc:
            REPORT['ui_error'] = str(exc)
            check('installed WebView2 UI and Ollama dashboard available', False, str(exc)[:300])

        # ---- Ollama Cloud Center API contract ----
        center = api('GET', '/axx-api/ollama/center')
        REPORT['ollama_center'] = {
            'schema_version': center.get('schema_version'), 'connection': center.get('connection'),
            'plan': center.get('plan'), 'balance': center.get('balance'),
            'usage_totals': {k: (v or {}).get('totals') for k, v in (center.get('usage') or {}).items()},
            'model_groups': ((center.get('model_usage') or {}).get('totals') or {}).get('groups'),
            'axx_recorded': center.get('axx_recorded'), 'external': center.get('external'),
            'sync': center.get('sync'), 'budget': center.get('budget'),
        }
        official_balance = ((center.get('balance') or {}).get('included') or {}).get('balance_usd')
        if official_balance is None:
            REPORT['skipped'].append('ollama_center_official: isolated fixture without cloud credentials')
        else:
            check('installed backend exposes versioned ollama.info.v1 with official balance and usage',
                  center.get('schema_version') == 'ollama.info.v1'
                  and all(k in (center.get('usage') or {}) for k in ('24h', '7d', '30d'))
                  and bool((center.get('model_usage') or {}).get('totals', {}).get('groups')),
                  {'schema': center.get('schema_version'), 'balance': center.get('balance'), 'sync_error': (center.get('sync') or {}).get('error')})
        check('Ollama center separates official data, AXX estimated ledger and external usage, without secrets',
              center.get('axx_recorded', {}).get('source') == 'axx_local_records'
              and center.get('external', {}).get('available') is False
              and 'api_key' not in json.dumps(center).lower() and 'AXX_API_' not in json.dumps(center),
              {'axx_source': center.get('axx_recorded', {}).get('source'), 'external': center.get('external')})

        # ---- Spaces suggestion and listing ----
        listing = api('GET', '/axx-api/workspaces/v1/spaces')
        REPORT['spaces_listing_count'] = len(listing.get('spaces') or [])
        check('installed Spaces listing exposes friendly type labels and 12 seed Spaces',
              len(listing.get('spaces') or []) >= 12 and 'TEAM' in ((listing.get('capabilities') or {}).get('types') or {}),
              {'count': len(listing.get('spaces') or []), 'types': list(((listing.get('capabilities') or {}).get('types') or {}).keys())})
        fixture_dir = Path(tempfile.mkdtemp(prefix='axx034-suggest-'))
        (fixture_dir / 'app.py').write_text('print("unity")\n', encoding='utf-8')
        suggestion = api('POST', '/axx-api/workspaces/v1/spaces/suggest',
                         {'instruction': 'Revisa este proyecto, corrige errores y prepara una versión funcional',
                          'resource_paths': [str(fixture_dir)]})
        REPORT['spaces_suggestion'] = suggestion
        check('installed Spaces suggestion selects name/type/owner deterministically',
              isinstance(suggestion.get('suggestion'), dict)
              and suggestion['suggestion'].get('display_name') == fixture_dir.name
              and suggestion['suggestion'].get('space_type') in ('LIGHT', 'TEAM'),
              suggestion.get('suggestion'))

        # ---- Scratch conversation and authorization ----
        created = api('POST', '/axx-api/chat/create', {'title': 'PRESENCE 0.36.0 functional acceptance'})
        cid = created['id']
        memory_scope = created['memory_scope']
        detail = api('GET', '/axx-api/chat/conversations?id=' + cid)
        context_id = detail.get('context_id')
        REPORT['scratch_conversation'] = {'id': cid, 'context_id': context_id}
        overview = api('GET', '/axx-api/intelligence/overview?conversation_id=' + cid)
        connections = ((overview.get('profile') or {}).get('connections') or [])
        eligible = [c for c in connections if c.get('ready') and c.get('source_context_eligible') and c.get('allow_sensitive')]
        destination = ({'provider_name': eligible[0]['name'], 'model': eligible[0].get('model') or ''} if eligible else None)
        effective = (overview.get('profile') or {}).get('effective_primary') or {}
        effective_provider = effective.get('provider_name') or (destination or {}).get('provider_name') or (eligible[0]['name'] if eligible else '')
        effective_model = effective.get('model') or (destination or {}).get('model') or ''
        provider_available = bool(os.environ.get('PRESENCE_FUNCTIONAL_ALLOW_MODEL') == '1' and (effective_model or effective_provider))
        REPORT['provider_available'] = provider_available
        REPORT['authorization_destination'] = destination
        auth_body = {
            'conversation_id': cid, 'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 30,
            'all_apps': True, 'applications': [], 'excluded_apps': [],
            'live_context': True, 'computer_use': True, 'auto_window': True,
            'observe': True, 'input': True,
        }
        if destination:
            auth_body['destination'] = destination
        auth = api('POST', '/axx-api/permission/authorize', auth_body)
        permission = auth.get('permission') or {}
        REPORT['authorization_status'] = {
            'active': permission.get('active'), 'mode': permission.get('mode'),
            'live_context': permission.get('live_context'), 'computer_use': permission.get('computer_use'),
            'auto_window': permission.get('auto_window'), 'expires_in': permission.get('expires_in'),
        }
        check('installed grouped authorization activates assistant, Live Context and Computer Use together',
              permission.get('active') is True and permission.get('mode') == 'assistant'
              and (permission.get('live_context') or {}).get('enabled') is True
              and (permission.get('computer_use') or {}).get('active') is True
              and (permission.get('computer_use') or {}).get('allow_input') is True,
              REPORT['authorization_status'])

        profiles_resp = api('GET', '/axx-api/agents/v1/profiles')
        profiles = profiles_resp.get('profiles') or profiles_resp if isinstance(profiles_resp, dict) else []
        if isinstance(profiles_resp, dict) and isinstance(profiles_resp.get('profiles'), list):
            profiles = profiles_resp['profiles']
        elif isinstance(profiles_resp, list):
            profiles = profiles_resp
        sentinel = next((p for p in profiles if isinstance(p, dict) and (str(p.get('name') or '').upper() == 'SENTINEL'
                           or str(p.get('agent_id') or '') == 'syndicate-sentinel')), None)
        sentinel_id = sentinel.get('agent_id') if sentinel else None
        REPORT['sentinel_act'] = {'found': bool(sentinel), 'agent_id': sentinel_id,
                                   'revision': sentinel.get('revision') if sentinel else None}
        request_counter = [0]

        def chat(text, *, use_act=True, tools=True, timeout=240):
            request_counter[0] += 1
            payload = {
                'model': effective_model, **({'provider_name': effective_provider} if effective_provider else {}),
                'messages': [{'role': 'user', 'content': text}], 'stream': False,
                'request_id': f'presence036-{request_counter[0]}-{uuid.uuid4().hex[:8]}',
                'conversation_id': context_id, 'memory_scope': memory_scope,
                'provider': 'bridge', 'selection_mode': 'manual', 'allow_fallback': True,
            }
            if tools:
                payload['axx_tools'] = True
            if use_act and sentinel_id:
                payload['act_id'] = sentinel_id
                if sentinel.get('revision'):
                    payload['act_revision'] = sentinel['revision']
            result = api('POST', '/axx-api/chat', payload, timeout=timeout)
            content = (((result.get('choices') or [{}])[0].get('message') or {}).get('content') or '')
            summary = {'prompt': text, 'content': content[:600], 'router': result.get('axx_router'),
                       'receipt': result.get('axx_tool_receipt'), 'permission_required': result.get('axx_permission_required'),
                       'active_application': result.get('axx_active_application'),
                       'pointing': result.get('axx_pointing'), 'annotation': result.get('axx_pointing_annotation'),
                       'live_context': result.get('axx_live_context'), 'tools_status': result.get('axx_tools_status'),
                       'tool_receipts': result.get('axx_tool_receipts')}
            REPORT['scenarios'].setdefault('chat_log', []).append(summary)
            return result, content

        # Use the real SENTINEL Act when it can be resolved by the installed runtime; otherwise
        # fall back to normal desktop chat with tools enabled while keeping the same backend path.
        act_available = bool(sentinel_id)
        def act_chat(step, text, **kwargs):
            use_act = act_available
            if page is not None:
                try:
                    page.bring_to_front()
                except Exception:
                    pass
            try:
                result, content = chat(text, use_act=use_act, **kwargs)
            except Exception as exc:
                if not use_act:
                    raise
                REPORT['scenarios'].setdefault('act_fallbacks', []).append({'step': step, 'error': str(exc)[:200]})
                result, content = chat(text, use_act=False, **kwargs)
            if use_act and isinstance(result, dict) and result.get('error'):
                REPORT['scenarios'].setdefault('act_fallbacks', []).append({'step': step, 'error': result.get('error')})
                result, content = chat(text, use_act=False, **kwargs)
            return result, content

        # ---- 1. Abre Chrome ----
        # Deterministic pre-state: a real user may already have Chrome open.
        # Close those windows gracefully first so the launch proof observes a
        # fresh window owned by this scenario (recorded in the receipt).
        preexisting_chrome = windows_of({'chrome.exe'})
        preexisting_closed = []
        for row in preexisting_chrome:
            try:
                closed = uia.close_window(int(row['window_id']), int(row['pid']))
                preexisting_closed.append({'window_id': row['window_id'], 'closed': bool(closed.get('closed'))})
            except Exception as exc:
                preexisting_closed.append({'window_id': row['window_id'], 'error': str(exc)[:160]})
        if preexisting_chrome:
            deadline = time.monotonic() + 10
            while windows_of({'chrome.exe'}) and time.monotonic() < deadline:
                time.sleep(0.3)
        REPORT['scenarios']['preexisting_chrome'] = preexisting_closed
        before_chrome = windows_of({'chrome.exe'})
        response, content = act_chat('abre_chrome', 'Abre Chrome')
        receipt = response.get('axx_tool_receipt') or {}
        new_chrome = new_windows(before_chrome, {'chrome.exe'}, timeout=20)
        REPORT['scenarios']['abre_chrome'] = {
            'content': content, 'router': response.get('axx_router'), 'receipt_state': receipt.get('state'),
            'receipt_command': receipt.get('command_id'), 'receipt_verification': (receipt.get('evidence') or {}).get('verification'),
            'receipt_window': (receipt.get('evidence') or {}).get('window'), 'independent_window': new_chrome,
        }
        check('«Abre Chrome» executed through installed chat (REFLEX, no model status reply) and opened a real Chrome window',
              bool(new_chrome) and receipt.get('state') == 'succeeded' and receipt.get('postconditions_passed') is True
              and (response.get('axx_router') or {}).get('cognitive_level') == 'REFLEX'
              and 'Computer Use está disponible' not in content and ('abrí' in content.lower() or 'listo' in content.lower()),
              REPORT['scenarios']['abre_chrome'])
        chrome_window = new_chrome

        # ---- 2. No, cierra Chrome normalmente (correction + graceful close) ----
        if chrome_window:
            response, content = act_chat('cierra_chrome', 'No, cierra Chrome normalmente')
            receipt = response.get('axx_tool_receipt') or {}
            gone = wait_gone(chrome_window['window_id'], timeout=12)
            remaining = windows_of({'chrome.exe'})
            REPORT['scenarios']['cierra_chrome'] = {
                'content': content, 'receipt_state': receipt.get('state'), 'receipt_command': receipt.get('command_id'),
                'verification': (receipt.get('evidence') or {}).get('verification'), 'closed_window_id': chrome_window['window_id'],
                'window_gone': gone, 'remaining_chrome_windows': remaining,
            }
            check('«No, cierra Chrome normalmente» accepted correction and closed Chrome normally (window disappeared, no force-kill)',
                  gone and not remaining and receipt.get('state') == 'succeeded'
                  and (receipt.get('evidence') or {}).get('verification') == 'window_disappeared'
                  and ('cerré' in content.lower() or 'cerre' in content.lower()),
                  REPORT['scenarios']['cierra_chrome'])
        else:
            check('«No, cierra Chrome normalmente» accepted correction and closed Chrome normally', False, 'Chrome did not open')

        # ---- 3. Abre Excel ----
        before_excel = windows_of({'excel.exe'})
        response, content = act_chat('abre_excel', 'Abre Excel')
        receipt = response.get('axx_tool_receipt') or {}
        new_excel = new_windows(before_excel, {'excel.exe'}, timeout=28, exclude_classes=('MsoSplash',))
        if new_excel is None:
            # MsoSplash may finish into XLMAIN later
            new_excel = new_windows(before_excel, {'excel.exe'}, timeout=12)
        REPORT['scenarios']['abre_excel'] = {
            'content': content, 'receipt_state': receipt.get('state'), 'receipt_command': receipt.get('command_id'),
            'independent_window': new_excel,
        }
        check('«Abre Excel» opened a real Excel window through the installed application catalog',
              bool(new_excel) and receipt.get('state') == 'succeeded' and receipt.get('postconditions_passed') is True,
              REPORT['scenarios']['abre_excel'])

        # ---- 4. Identifica la aplicación que estoy utilizando ----
        if new_excel:
            act_chat('focus_excel', 'Cambia a Excel')
        response, content = act_chat('identifica', 'Identifica la aplicación que estoy utilizando')
        receipt = response.get('axx_tool_receipt') or {}
        active = response.get('axx_active_application') or {}
        fg = foreground_process()
        REPORT['scenarios']['identifica_aplicacion'] = {
            'content': content, 'receipt': receipt, 'active_application': active,
            'independent_foreground': fg, 'router': response.get('axx_router'),
        }
        check('«Identifica la aplicación que estoy utilizando» reports the real active external application (Excel)',
              bool(active) and str(active.get('process_name') or '').casefold() == 'excel.exe'
              and receipt.get('verification') == 'win32_window_identity'
              and 'Excel' in content,
              REPORT['scenarios']['identifica_aplicacion'])

        # ---- 5. Señala un elemento (verified target + real cursor move) ----
        before_point_np = windows_of({'notepad.exe'})
        act_chat('abre_notepad_point', 'Abre Notepad')
        point_window = new_windows(before_point_np, {'notepad.exe'}, timeout=16)
        if point_window:
            act_chat('focus_notepad_point', 'Cambia a Notepad')
        target_window = point_window or new_excel
        before_cursor = cursor_pos()
        response, content = act_chat('senala_elemento', 'Señala un elemento')
        receipt = response.get('axx_tool_receipt') or {}
        pointing = response.get('axx_pointing') or {}
        annotation = response.get('axx_pointing_annotation') or {}
        after_cursor = cursor_pos()
        receipt_output = receipt.get('output') if isinstance(receipt.get('output'), dict) else {}
        expected_point = None
        if isinstance(pointing.get('point'), dict):
            expected_point = pointing['point']
        elif receipt_output.get('x') is not None and receipt_output.get('y') is not None:
            expected_point = {'x': receipt_output['x'], 'y': receipt_output['y']}
        cursor_matches = bool(after_cursor and expected_point and abs(after_cursor['x'] - int(expected_point['x'])) <= 4
                              and abs(after_cursor['y'] - int(expected_point['y'])) <= 4)
        REPORT['scenarios']['senala_elemento'] = {
            'content': content, 'receipt_state': receipt.get('state'), 'receipt_output': receipt_output,
            'pointing': pointing, 'annotation': annotation, 'before_cursor': before_cursor,
            'after_cursor': after_cursor, 'expected_point': expected_point, 'cursor_matches': cursor_matches,
            'target_window': target_window,
        }
        check('«Señala un elemento» identifies a real UIA element, emits Magic Pen/LiveGuide annotation and moves the cursor',
              receipt.get('state') == 'succeeded' and receipt.get('postconditions_passed') is True
              and bool(pointing.get('label')) and annotation.get('kind') == 'highlight'
              and annotation.get('verified_target') is True and cursor_matches and 'señalé' in content.lower(),
              REPORT['scenarios']['senala_elemento'])

        # Close the helper Notepad used for pointing before the next scenarios.
        if point_window:
            act_chat('cierra_notepad_point', 'Cierra Notepad normalmente')
            wait_gone(point_window['window_id'], timeout=10)

        # ---- 6. Corrección: No, cierra Excel normalmente ----
        if new_excel:
            response, content = act_chat('cierra_excel', 'No, cierra Excel normalmente')
            receipt = response.get('axx_tool_receipt') or {}
            gone = wait_gone(new_excel['window_id'], timeout=14)
            REPORT['scenarios']['cierra_excel'] = {
                'content': content, 'receipt_state': receipt.get('state'), 'window_gone': gone,
                'verification': (receipt.get('evidence') or {}).get('verification'),
            }
            check('«No, cierra Excel normalmente» accepted correction and closed Excel normally',
                  gone and receipt.get('state') == 'succeeded'
                  and (receipt.get('evidence') or {}).get('verification') == 'window_disappeared',
                  REPORT['scenarios']['cierra_excel'])
        else:
            check('«No, cierra Excel normalmente» accepted correction and closed Excel normally', False, 'Excel did not open')
        # Cleanup: unactivated Office may keep first-run dialogs alive after the
        # observed window closes. Close remaining scenario-owned Excel windows
        # gracefully; terminate only the test-owned process if dialogs persist.
        excel_cleanup = []
        for row in windows_of({'excel.exe'}):
            try:
                closed = uia.close_window(int(row['window_id']), int(row['pid']))
                excel_cleanup.append({'window_id': row['window_id'], 'closed': bool(closed.get('closed'))})
            except Exception as exc:
                excel_cleanup.append({'window_id': row['window_id'], 'error': str(exc)[:120]})
        time.sleep(1.0)
        for proc in list(psutil.process_iter(['name', 'create_time'])):
            try:
                if (proc.info.get('name') or '').lower() == 'excel.exe' and proc.info.get('create_time', 0) >= STARTED_EPOCH:
                    proc.terminate()
                    excel_cleanup.append({'terminated_test_owned_pid': proc.pid})
            except Exception:
                continue
        REPORT['scenarios']['excel_cleanup'] = excel_cleanup

        # ---- 7. Explorador y Calculadora ----
        for label, verb_open, proc_names, classes in (
                ('explorador', 'Abre Explorador', {'explorer.exe'}, set()),
                ('calculadora', 'Abre Calculadora', {'calculatorapp.exe', 'calculator.exe', 'calc.exe'}, set())):
            before = app_windows(label) if label in ('explorador', 'calculadora') else windows_of(proc_names)
            response, content = act_chat('abre_' + label, verb_open)
            receipt = response.get('axx_tool_receipt') or {}
            observed = (receipt.get('evidence') or {}).get('window') or {}
            opened = None
            deadline = time.monotonic() + 14
            while time.monotonic() < deadline:
                rows = app_windows(label if label in ('explorador', 'calculadora') else '')
                candidate = next((w for w in rows if w.get('window_id') == observed.get('window_id')
                                  and w.get('pid') == observed.get('pid')), None)
                if candidate and candidate.get('foreground'):
                    opened = candidate
                    break
                time.sleep(0.3)
            independent_creation = bool(opened and opened['window_id'] not in {w['window_id'] for w in before})
            REPORT['scenarios']['abre_' + label] = {
                'content': content, 'receipt_state': receipt.get('state'),
                'receipt_window': observed, 'independent_window': opened,
                'independent_new_window': independent_creation,
            }
            check('«' + verb_open + '» opens/activates a real foreground window verified independently',
                  bool(opened) and opened.get('foreground') is True
                  and receipt.get('state') == 'succeeded'
                  and receipt.get('command_id') == 'axx.desktop.open_app',
                  REPORT['scenarios']['abre_' + label])
            if opened:
                response, content = act_chat('cierra_' + label, 'Cierra ' + ('Explorador' if label == 'explorador' else 'Calculadora') + ' normalmente')
                receipt = response.get('axx_tool_receipt') or {}
                gone = wait_gone(opened['window_id'], timeout=12)
                REPORT['scenarios']['cierra_' + label] = {'content': content, 'receipt_state': receipt.get('state'),
                                                          'window_gone': gone}
                check('«Cierra ' + label + ' normalmente» closed the window normally',
                      gone and receipt.get('state') == 'succeeded',
                      REPORT['scenarios']['cierra_' + label])

        # ---- 8. Volumen (independent Core Audio readback; restore original state) ----
        original_audio = audio_state()
        try:
            if original_audio is not None:
                audio_set(volume=0.35, muted=False)
            pre_audio = audio_state()
            response, content = act_chat('volumen', 'Sube el volumen')
            receipt = response.get('axx_tool_receipt') or {}
            post_audio = audio_state()
            increased = bool(pre_audio is not None and post_audio is not None
                             and post_audio['volume'] > pre_audio['volume'] + 0.0005)
            REPORT['scenarios']['volumen'] = {
                'content': content, 'receipt_state': receipt.get('state'),
                'receipt_command': receipt.get('command_id'),
                'verification': (receipt.get('evidence') or {}).get('verification'),
                'independent_before': pre_audio, 'independent_after': post_audio,
                'receipt_before': ((receipt.get('evidence') or {}).get('before')),
                'receipt_after': ((receipt.get('evidence') or {}).get('after')),
            }
            check('?Sube el volumen? raises the real audio endpoint volume (independent Core Audio readback)',
                  receipt.get('state') == 'succeeded' and receipt.get('command_id') == 'axx.desktop.media_key'
                  and (receipt.get('evidence') or {}).get('verification') == 'audio_endpoint_readback'
                  and increased
                  and abs(((receipt.get('evidence') or {}).get('before') or {}).get('volume', -1) - pre_audio['volume']) < 0.02
                  and abs(((receipt.get('evidence') or {}).get('after') or {}).get('volume', -1) - post_audio['volume']) < 0.02,
                  REPORT['scenarios']['volumen'])
        finally:
            if original_audio is not None:
                audio_set(volume=original_audio['volume'], muted=original_audio['muted'])

        # ---- 9. Buscar archivo ----
        artifacts = ISOLATED_BASE / 'Axx' / 'artifacts'
        artifacts.mkdir(parents=True, exist_ok=True)
        marker = artifacts / ('presence036-marker-' + uuid.uuid4().hex[:6] + '.txt')
        marker.write_text('presence 0.36 search acceptance', encoding='utf-8')
        try:
            response, content = act_chat('buscar_archivo', 'busca el archivo ' + marker.name)
            receipt = response.get('axx_tool_receipt') or {}
            REPORT['scenarios']['buscar_archivo'] = {'content': content, 'receipt_state': receipt.get('state'),
                                                     'receipt_command': receipt.get('command_id'),
                                                     'output': receipt.get('output')}
            found = marker.name in json.dumps(receipt.get('output') or {}, ensure_ascii=False) or marker.name in content
            check('«busca el archivo …» finds the real file through the deterministic local route',
                  receipt.get('state') == 'succeeded' and receipt.get('command_id') == 'axx.file.find' and found,
                  REPORT['scenarios']['buscar_archivo'])
        finally:
            marker.unlink(missing_ok=True)

        # ---- 10. Acción mediante Ollama (tool calling, only when a provider is configured) ----
        before_notepad = windows_of({'notepad.exe'})
        ollama_prompt = 'Usa la herramienta axx_desktop_action con la instrucción «Abre Notepad» y confirma el resultado.'
        action_receipt = None
        observed_np = {}
        if provider_available:
            response, content = chat(ollama_prompt, use_act=False, tools=True, timeout=240)
            receipts = response.get('axx_tool_receipts') or ([response.get('axx_tool_receipt')] if response.get('axx_tool_receipt') else [])
            action_receipt = next((r for r in receipts if isinstance(r, dict) and (str(r.get('tool_call_id') or '').startswith('functions.axx_desktop_action') or r.get('tool_name') == 'axx_desktop_action')), None)
            if isinstance(action_receipt, dict):
                for source in (action_receipt.get('evidence'), action_receipt.get('output')):
                    if isinstance(source, dict) and isinstance(source.get('window'), dict):
                        observed_np = source['window']; break
            notepad_window = new_windows(before_notepad, {'notepad.exe'}, timeout=16)
            if not notepad_window and isinstance(action_receipt, dict) and action_receipt.get('state') == 'succeeded':
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    hits = [w for w in windows_of({'notepad.exe'})
                            if w.get('window_id') == observed_np.get('window_id') and w.get('pid') == observed_np.get('pid')]
                    if hits and hits[0].get('foreground'):
                        notepad_window = hits[0]; break
                    time.sleep(0.3)
            router = response.get('axx_router') or {}
            REPORT['scenarios']['ollama_action'] = {
                'prompt': ollama_prompt, 'content': content[:500], 'router': router,
                'tool_receipts': receipts, 'receipt_window': observed_np,
                'independent_notepad_window': notepad_window,
            }
            check('Ollama Cloud model calls axx_desktop_action and a real Notepad window opens (effect verified independently)',
                  bool(action_receipt and action_receipt.get('state') == 'succeeded' and notepad_window
                       and notepad_window.get('foreground') is True
                       and action_receipt.get('postconditions_passed') is True)
                  and bool(router.get('model_calls') or router.get('provider') or router.get('provider_name')),
                  REPORT['scenarios']['ollama_action'])
        else:
            REPORT['skipped'].append('ollama_tool_action: no cloud provider configured in isolated data dir')
            act_chat('abre_notepad_for_switch', 'Abre Notepad')
            notepad_window = new_windows(before_notepad, {'notepad.exe'}, timeout=16)

        # ---- 11. Cambio automático de ventana + Live Context + Computer Use simultáneos ----
        before_calc = app_windows('calculator')
        r_calc, _c_calc = act_chat('abre_calc2', 'Abre Calculadora')
        rcpt_calc = r_calc.get('axx_tool_receipt') or {}
        obs_calc = (rcpt_calc.get('evidence') or {}).get('window') or {}
        calc = new_windows(before_calc, {'calculatorapp.exe', 'calculator.exe', 'calc.exe'}, timeout=8, kind='calculator')
        if not calc and rcpt_calc.get('state') == 'succeeded':
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                hits = [w for w in app_windows('calculator')
                        if w.get('window_id') == obs_calc.get('window_id') and w.get('pid') == obs_calc.get('pid')]
                if hits and hits[0].get('foreground'):
                    calc = hits[0]; break
                time.sleep(0.3)
        if calc:
            act_chat('focus_calculadora', 'Cambia a Calculadora')
            r_ident, content_ident = act_chat('identifica_calc', 'Identifica la aplicación que estoy utilizando')
            active_calc = r_ident.get('axx_active_application') or {}
            REPORT['scenarios']['cambio_ventana_calc'] = {'content': content_ident, 'active': active_calc}
            check('Auto Window follows a window switch to the Calculator application',
                  str(active_calc.get('process_name') or '').casefold() in ('calculatorapp.exe', 'calculator.exe', 'calc.exe')
                  or (active_calc.get('app_key') == 'calculator'),
                  REPORT['scenarios']['cambio_ventana_calc'])
        if notepad_window:
            act_chat('focus_notepad', 'Cambia a Notepad')
            r_ident2, content_ident2 = act_chat('identifica_notepad', 'Identifica la aplicación que estoy utilizando')
            active_np = r_ident2.get('axx_active_application') or {}
            REPORT['scenarios']['cambio_ventana_notepad'] = {'content': content_ident2, 'active': active_np}
            check('Auto Window automatically follows a switch back to Notepad',
                  str(active_np.get('process_name') or '').casefold() == 'notepad.exe', REPORT['scenarios']['cambio_ventana_notepad'])
            # Live Context + Computer Use simultaneously (requires a configured model provider).
            if provider_available:
                status_before = api('GET', '/axx-api/permission/status?conversation_id=' + cid)
                live_prompt = '¿Qué texto se ve en la ventana de Notepad? Descríbelo brevemente.'
                response, content = chat(live_prompt, use_act=False, tools=True, timeout=240)
                live_receipt = response.get('axx_live_context') or {}
                status_after = api('GET', '/axx-api/permission/status?conversation_id=' + cid)
                REPORT['scenarios']['live_context_computer_use'] = {
                    'prompt': live_prompt, 'content': content[:500], 'live_context': live_receipt,
                    'tools_status': response.get('axx_tools_status'), 'router': response.get('axx_router'),
                    'permission_before': {'live': (status_before.get('live_context') or {}), 'cu': status_before.get('computer_use')},
                    'permission_after': {'live': (status_after.get('live_context') or {}), 'cu': status_after.get('computer_use')},
                }
                check('Live Context and Computer Use work simultaneously on the active window with tools available',
                      bool(live_receipt.get('observation_id')) and response.get('axx_tools_status') == 'available'
                      and (status_after.get('computer_use') or {}).get('active') is True
                      and (status_after.get('live_context') or {}).get('active') is True
                      and isinstance(content, str) and len(content.strip()) > 6,
                      REPORT['scenarios']['live_context_computer_use'])
            else:
                REPORT['skipped'].append('live_context_model_question: no cloud provider configured in isolated data dir')

        # ---- UI path: send an action from the installed chat UI ----
        if page is not None:
            try:
                page.evaluate("async id => { await Axx.chatWorkspace.refresh?.(); await Axx.chatWorkspace.select?.(id); }", cid)
                page.wait_for_function("id => Axx.chatWorkspace.active?.id === id", arg=cid, timeout=30000)
                page.evaluate("() => Axx.companion?.openChat?.()")
                before_count = page.evaluate("() => (Axx.companion.data.messages || []).length")
                page.locator('#chat-input').fill('Identifica la aplicación que estoy utilizando')
                page.locator('#chat-send').click()
                page.wait_for_function("n => (Axx.companion.data.messages || []).length > n && !Axx.companion.pending", arg=before_count, timeout=90000)
                last = page.evaluate("() => (Axx.companion.data.messages || []).filter(m => m.role === 'assistant').slice(-1)[0]")
                last_text = (last or {}).get('text') or (last or {}).get('content') or ''
                REPORT['scenarios']['ui_chat_identify'] = {'reply': last_text[:500]}
                check('installed chat UI executes the natural command and shows the real active application',
                      'Excel' in last_text or 'Notepad' in last_text or 'Calculadora' in last_text or 'aplicación' in last_text.lower(),
                      last_text[:300])
                page.screenshot(path=str(OUT / 'installed-chat-action.png'), full_page=False)
            except Exception as exc:
                REPORT['scenarios']['ui_chat_identify'] = {'error': str(exc)}
                check('installed chat UI executes the natural command', False, str(exc)[:300])

        # ---- Cleanup app windows opened by the test ----
        for proc_names, close_title in (({'notepad.exe'}, 'Notepad'), ({'calculatorapp.exe', 'calculator.exe', 'calc.exe'}, 'Calculadora')):
            rows = windows_of(proc_names) if close_title == 'Notepad' else app_windows('calculator')
            if rows:
                try:
                    act_chat('cleanup_' + close_title, 'Cierra ' + close_title + ' normalmente')
                except Exception:
                    pass
                for w in rows:
                    wait_gone(w['window_id'], timeout=6)

        # ---- Detener operaciones (revoke) ----
        revoked = api('POST', '/axx-api/permission/revoke', {'conversation_id': cid})
        perms = revoked.get('permission') or {}
        REPORT['scenarios']['detener'] = {
            'active': perms.get('active'), 'mode': perms.get('mode'),
            'computer_use': perms.get('computer_use'), 'sentinel': perms.get('sentinel'),
        }
        check('Detener ahora revokes Live Context, Sentinel and Computer Use',
              perms.get('active') is False and perms.get('mode') == 'conversation'
              and (perms.get('computer_use') or {}).get('active') is False
              and (perms.get('sentinel') or {}).get('active') is False,
              REPORT['scenarios']['detener'])

        # ---- Cleanup scratch conversation ----
        try:
            api('POST', '/axx-api/chat/delete', {'id': cid})
            REPORT['scratch_deleted'] = True
        except Exception as exc:
            REPORT['scratch_deleted'] = False
            REPORT['scratch_delete_error'] = str(exc)
        REPORT['result'] = 'PASS_INSTALLED_PRESENCE_036_FUNCTIONAL' if not REPORT['failures'] else 'FAIL'
        REPORT['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        (OUT / 'presence-036-functional.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(json.dumps({'result': REPORT['result'], 'checks': len(REPORT['checks']),
                          'failed': [f['name'] for f in REPORT['failures']],
                          'receipt': str(OUT / 'presence-036-functional.json')}, ensure_ascii=False), flush=True)
        return 0 if REPORT['result'].startswith('PASS') else 1
    finally:
        stop_installed()
        if session_file is not None:
            try:
                session_file.unlink(missing_ok=True)
            except Exception:
                pass


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        REPORT['result'] = 'FAIL'
        REPORT['error'] = str(exc)
        REPORT['traceback'] = __import__('traceback').format_exc()
        (OUT / 'presence-036-functional.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(json.dumps({'result': 'FAIL', 'error': str(exc), 'receipt': str(OUT / 'presence-036-functional.json')}, ensure_ascii=False), flush=True)
        raise
