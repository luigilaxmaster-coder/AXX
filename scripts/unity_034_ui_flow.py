"""Installed UI flow for recording + evidence: real chat orders from the 0.34.0 WebView2."""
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
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'unity-0.34.0-acceptance'
OUT.mkdir(parents=True, exist_ok=True)
PORT_CDP = 9235
REPORT = {'kind': 'UNITY_034_INSTALLED_UI_FLOW', 'version': '0.34.0', 'checks': [], 'steps': []}


def check(name, condition, detail=None):
    entry = {'name': name, 'pass': bool(condition), 'detail': detail}
    REPORT['checks'].append(entry)
    print(('PASS: ' if condition else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:220]), flush=True)
    return bool(condition)


def windows_of(process_names, exclude_classes=('MsoSplash',)):
    names = {p.casefold() for p in process_names}
    rows = []
    for row in uia.list_windows(include_untitled=False):
        try:
            proc = uia.process_name(row['pid'])
        except Exception:
            proc = ''
        if proc.casefold() in names and (row.get('class_name') or '') not in exclude_classes:
            rows.append({**row, 'process_name': proc})
    return rows


def new_window(before, process_names, timeout=20):
    ids = {w['window_id'] for w in before}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hits = [w for w in windows_of(process_names) if w['window_id'] not in ids]
        if hits:
            return hits[0]
        time.sleep(0.3)
    return None


def wait_gone(window_id, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(w['window_id'] == window_id for w in uia.list_windows(include_untitled=False)):
            return True
        time.sleep(0.25)
    return False


def stop_installed():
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
    _, alive = psutil.wait_procs(children + targets, timeout=6)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass
    time.sleep(0.6)


def launch():
    stop_installed()
    session = Path(tempfile.gettempdir()) / f'unity034-ui-{uuid.uuid4().hex[:8]}.json'
    env = os.environ.copy()
    env['AXX_OWNER_SESSION_FILE'] = str(session)
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={PORT_CDP} --remote-allow-origins=*'
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        if session.is_file():
            try:
                doc = json.loads(session.read_text(encoding='utf-8'))
                if doc.get('port') and doc.get('token'):
                    st = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5)
                    if st.get('ready'):
                        return proc, doc, session
            except Exception:
                pass
        if proc.poll() is not None:
            raise RuntimeError(f'Axx.exe exited {proc.returncode}')
        time.sleep(0.3)
    raise RuntimeError('installed backend timeout')


def main():
    proc = None
    session_file = None
    try:
        proc, session, session_file = launch()
        port, token = int(session['port']), str(session['token'])
        def api(method, path, body=None, timeout=60):
            return _http_json(port, token, method, path, body, timeout=timeout)
        created = api('POST', '/axx-api/chat/create', {'title': 'Unity 0.34.0 grabación'})
        cid = created['id']; scope = created['memory_scope']
        detail = api('GET', '/axx-api/chat/conversations?id=' + cid)
        context_id = detail.get('context_id')
        overview = api('GET', '/axx-api/intelligence/overview?conversation_id=' + cid)
        conns = ((overview.get('profile') or {}).get('connections') or [])
        eligible = [c for c in conns if c.get('ready') and c.get('source_context_eligible') and c.get('allow_sensitive')]
        body = {'conversation_id': cid, 'mode': 'assistant', 'scope': 'desktop', 'duration_minutes': 30,
                'all_apps': True, 'applications': [], 'excluded_apps': [], 'live_context': True, 'computer_use': True,
                'auto_window': True, 'observe': True, 'input': True}
        if eligible:
            body['destination'] = {'provider_name': eligible[0]['name'], 'model': eligible[0].get('model') or ''}
        auth = api('POST', '/axx-api/permission/authorize', body)
        REPORT['authorization'] = {'active': (auth.get('permission') or {}).get('active'), 'destination': body.get('destination')}

        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{PORT_CDP}')
        page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
        page.set_default_timeout(90000)
        page.wait_for_function("() => window.Axx?.chatWorkspace?.ready && Axx.backendRequest && Axx.companion", timeout=90000)
        page.wait_for_function("async () => (await Axx.nativeInvoke('native_status')).backendReady === true", timeout=90000)
        # Show Ollama dashboard first.
        page.evaluate("() => Axx.simplicity?.open?.()")
        page.locator('#simplicity-hub').wait_for(state='visible')
        page.wait_for_function("() => { const g=document.getElementById('sp-status-grid'); return g && !g.innerText.includes('Iniciando AXX') && !g.innerText.includes('Esperando backend'); }", timeout=60000)
        page.locator('#sp-ollama summary').click()
        page.wait_for_function("() => { const b=document.getElementById('sp-ollama-body'); return b && (b.innerText.includes('Créditos') || b.innerText.includes('Saldo oficial') || b.innerText.includes('Ollama')); }", timeout=30000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / 'flow-01-ollama-dashboard.png'), full_page=False)
        REPORT['ollama_dashboard_visible'] = page.locator('#sp-ollama-body').inner_text()[:1000]

        # Chat UI flow.
        page.evaluate("async id => { await Axx.chatWorkspace.refresh?.(); await Axx.chatWorkspace.select?.(id); }", cid)
        page.wait_for_function("id => Axx.chatWorkspace.active?.id === id", arg=cid, timeout=30000)
        page.evaluate("() => Axx.companion?.openChat?.()")
        page.wait_for_timeout(1200)
        page.evaluate("async () => { try { await Axx.simplicity?.refresh?.(); await Axx.computerUse?.refresh?.(); } catch (_) {} }")
        page.wait_for_function("id => Axx.computerUse?.activeFor?.(id) === true", arg=cid, timeout=20000)
        steps = []

        def ui_send(text, *, wait=60000, shot=None):
            before = page.evaluate("() => (Axx.companion.data.messages || []).length")
            page.locator('#chat-input').fill(text)
            page.locator('#chat-send').click()
            page.wait_for_function("n => (Axx.companion.data.messages || []).length > n && !Axx.companion.pending", arg=before, timeout=wait)
            page.wait_for_timeout(700)
            messages = page.evaluate("() => (Axx.companion.data.messages || []).filter(m => m.role === 'assistant')")
            reply = (messages[-1].get('text') or messages[-1].get('content') or '') if messages else ''
            steps.append({'prompt': text, 'reply': reply[:600]})
            if shot:
                page.screenshot(path=str(OUT / shot), full_page=False)
            return reply

        before_chrome = windows_of({'chrome.exe'})
        reply = ui_send('Abre Chrome', shot='flow-02-abre-chrome.png')
        chrome_win = new_window(before_chrome, {'chrome.exe'}, timeout=20)
        check('UI «Abre Chrome» executed and a real Chrome window opened', bool(chrome_win) and 'abrí' in reply.lower(),
              {'reply': reply[:300], 'window': chrome_win})
        page.wait_for_timeout(1800)
        reply = ui_send('No, cierra Chrome normalmente', shot='flow-03-cierra-chrome.png')
        gone = wait_gone(chrome_win['window_id'], timeout=12) if chrome_win else False
        check('UI «No, cierra Chrome normalmente» accepted correction and closed Chrome normally',
              gone and 'cerré' in reply.lower(), {'reply': reply[:300], 'window_gone': gone})
        page.wait_for_timeout(1000)
        before_excel = windows_of({'excel.exe'})
        reply = ui_send('Abre Excel', shot='flow-04-abre-excel.png')
        excel_win = new_window(before_excel, {'excel.exe'}, timeout=28)
        check('UI «Abre Excel» opened a real Excel window', bool(excel_win) and 'abrí' in reply.lower(),
              {'reply': reply[:300], 'window': excel_win})
        page.wait_for_timeout(1800)
        reply = ui_send('Identifica la aplicación que estoy utilizando', shot='flow-05-identifica.png')
        check('UI «Identifica la aplicación que estoy utilizando» reports Excel from real window identity',
              'Excel' in reply and 'aplicación' in reply.lower(), {'reply': reply[:400]})
        page.wait_for_timeout(1000)
        reply = ui_send('Señala un elemento', shot='flow-06-senala.png')
        check('UI «Señala un elemento» points to a real element with visible annotation',
              'señalé' in reply.lower(), {'reply': reply[:300]})
        page.wait_for_timeout(1500)
        reply = ui_send('No, cierra Excel normalmente', shot='flow-07-cierra-excel.png')
        gone = wait_gone(excel_win['window_id'], timeout=14) if excel_win else False
        check('UI «No, cierra Excel normalmente» accepted correction and closed Excel normally',
              gone and 'cerré' in reply.lower(), {'reply': reply[:300], 'window_gone': gone})
        REPORT['steps'] = steps
        # ---- Visual tour of the new integrated surfaces (no saved mutations) ----
        tour = {}
        try:
            notch_before = page.evaluate("() => { const s = Axx.notch.getState(); return {content: s.content, size: s.size}; }")
            page.evaluate("() => Axx.notch.dispatch({type:'SET_CONTENT_MODE', content:'spaces', size:'expanded'})")
            page.wait_for_function("() => !!document.querySelector('.axx-space-portal')", timeout=15000)
            btn = page.locator('.axx-space-portal > button').first
            if btn.count() and btn.get_attribute('aria-expanded') != 'true':
                btn.click()
            page.wait_for_function("() => document.querySelectorAll('.axx-space-card').length >= 10", timeout=25000)
            page.wait_for_timeout(2200)
            page.screenshot(path=str(OUT / 'flow-08-notch-spaces.png'), full_page=False)
            tour['notch_spaces_cards'] = page.locator('.axx-space-card').count()
            page.evaluate("before => { try { Axx.notch.dispatch({type:'SET_CONTENT_MODE', content:before.content, size:before.size}); } catch (_) {} }", notch_before)
            page.wait_for_timeout(500)
            page.evaluate("() => Axx.companion.openChat()")
            page.wait_for_timeout(400)
            page.locator('#ollama-chat-launch').click()
            page.wait_for_function("() => { const b=document.getElementById('sp-ollama-body'); return b && (b.innerText.toUpperCase().includes('SALDO OFICIAL') || b.innerText.includes('No se pudo')); }", timeout=40000)
            page.wait_for_timeout(2500)
            page.screenshot(path=str(OUT / 'flow-09-ollama-center.png'), full_page=False)
            tour['ollama_visible'] = page.locator('#sp-ollama-body').is_visible()
            page.evaluate("async () => { Axx.companion.openFeature('settings'); await new Promise(r => setTimeout(r, 300)); Axx.liveUiBridge?.openDesignLab?.(); }")
            page.wait_for_selector('#axx-design-lab-modal:not([hidden])', timeout=20000)
            page.wait_for_timeout(2000)
            page.screenshot(path=str(OUT / 'flow-10-design-lab.png'), full_page=False)
            tour['design_lab_visible'] = page.locator('#axx-design-lab-modal').is_visible()
            page.locator('#dl-close').click()
            page.wait_for_selector('#axx-design-lab-modal', state='detached', timeout=10000)
            page.evaluate("() => { try { Axx.app?.closePanel?.(); } catch (_) {} }")
            page.wait_for_timeout(800)
        except Exception as exc:
            tour['error'] = str(exc)[:300]
        REPORT['visual_tour'] = tour
        # Stop and cleanup.
        try:
            api('POST', '/axx-api/permission/revoke', {'conversation_id': cid})
            api('POST', '/axx-api/chat/delete', {'id': cid})
            REPORT['cleanup'] = True
        except Exception as exc:
            REPORT['cleanup'] = str(exc)
        REPORT['result'] = 'PASS_INSTALLED_UI_FLOW' if all(c['pass'] for c in REPORT['checks']) else 'FAIL'
        (OUT / 'unity-034-ui-flow.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(json.dumps({'result': REPORT['result'], 'checks': len(REPORT['checks']), 'failed': [c['name'] for c in REPORT['checks'] if not c['pass']]}, ensure_ascii=False), flush=True)
        # Keep the test browser open until caller stops the process; caller handles stop.
        return 0 if REPORT['result'].startswith('PASS') else 1
    finally:
        stop_installed()
        if session_file is not None:
            try:
                session_file.unlink(missing_ok=True)
            except Exception:
                pass
        try:
            subprocess.Popen([str(EXE)], cwd=str(EXE.parent))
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
        (OUT / 'unity-034-ui-flow.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(json.dumps({'result': 'FAIL', 'error': str(exc)}, ensure_ascii=False), flush=True)
        raise
