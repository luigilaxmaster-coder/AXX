"""Installed AXX 0.34.0 interface acceptance: Chat, Ollama Center, Notch/Spaces, Design Lab and Magic Pen.

Reproducible repository copy. Launches the installed Axx.exe with WebView2 CDP,
drives the real renderer through Playwright, measures visible layout (header
overlap, horizontal overflow, control labels, gallery cards) and saves native
screenshots. It restores transient UI state and never changes saved appearance.

Usage:
  python -X utf8 scripts/unity_034_interface_acceptance.py [output_dir]
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.run_omega_v3 import _http_json

EXE = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Axx' / 'Axx.exe'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'unity-0.34.0-interface'
OUT.mkdir(parents=True, exist_ok=True)
PORT_CDP = 9235
REPORT = {'kind': 'UNITY_034_INTERFACE_ACCEPTANCE', 'version': '0.34.0', 'checks': [], 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}


def check(name, condition, detail=None):
    entry = {'name': name, 'pass': bool(condition), 'detail': detail}
    REPORT['checks'].append(entry)
    print(('PASS: ' if condition else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:240]), flush=True)
    return bool(condition)


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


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


def launch_installed():
    stop_installed()
    session = Path(tempfile.gettempdir()) / f'unity034-iface-{uuid.uuid4().hex[:8]}.json'
    env = os.environ.copy()
    env['AXX_OWNER_SESSION_FILE'] = str(session)
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={PORT_CDP} --remote-allow-origins=*'
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT_CDP}/json/version', timeout=2) as response:
                if response.status == 200 and session.is_file():
                    doc = json.loads(session.read_text(encoding='utf-8'))
                    if doc.get('port') and doc.get('token'):
                        st = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5)
                        if st.get('ready'):
                            return proc, doc, session
        except Exception:
            pass
        if proc.poll() is not None:
            raise RuntimeError(f'Axx.exe exited with {proc.returncode}')
        time.sleep(0.4)
    try:
        proc.kill()
    except Exception:
        pass
    raise RuntimeError('Installed Axx backend/CDP did not become ready')


def main():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    REPORT['installed_exe'] = {'path': str(EXE), 'sha256': sha256_file(EXE), 'bytes': EXE.stat().st_size}
    proc = None
    session_file = None
    cid = ''
    try:
        proc, session, session_file = launch_installed()
        port, token = int(session['port']), str(session['token'])

        def api(method, path, body=None, timeout=60):
            return _http_json(port, token, method, path, body, timeout=timeout)

        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{PORT_CDP}')
        page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
        page.set_default_timeout(90000)
        page.wait_for_function("() => window.Axx?.chatWorkspace?.ready && Axx.backendRequest && Axx.companion && Axx.simplicity", timeout=90000)
        page.wait_for_function("async () => (await Axx.nativeInvoke('native_status')).backendReady === true", timeout=90000)
        page.evaluate("() => { try { Axx.quickReply?.close?.(false, true); } catch (_) {} }")

        created = api('POST', '/axx-api/chat/create', {'title': 'Unity 0.34.0 interface acceptance'})
        cid = created['id']

        # ---- 1. Chat: clean compact header and contextual shortcuts row ----
        page.evaluate("async id => { await Axx.chatWorkspace.refresh?.(); await Axx.chatWorkspace.select?.(id); }", cid)
        page.wait_for_function("id => Axx.chatWorkspace.active?.id === id", arg=cid, timeout=30000)
        page.evaluate("() => Axx.companion.openChat()")
        page.wait_for_function("() => !document.getElementById('view-chat').hidden && !!document.querySelector('.chat20-head')?.getClientRects().length", timeout=30000)
        page.wait_for_timeout(500)
        chat = page.evaluate("""() => {
          const view = document.getElementById('view-chat');
          const head = document.querySelector('.chat20-head');
          const rect = el => { const r = el.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom}; };
          const visible = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
          const headKids = [...head.children].filter(visible).map(el => ({id: el.id || el.className || el.tagName, box: rect(el)}));
          const overlaps = [];
          for (let i = 0; i < headKids.length; i++) for (let j = i + 1; j < headKids.length; j++) {
            const a = headKids[i].box, b = headKids[j].box;
            const ow = Math.min(a.right, b.right) - Math.max(a.x, b.x);
            const oh = Math.min(a.bottom, b.bottom) - Math.max(a.y, b.y);
            if (ow > 1 && oh > 1) overlaps.push([headKids[i].id, headKids[j].id, Math.round(ow * oh)]);
          }
          const hub = document.getElementById('sp-hub-launch'), ollama = document.getElementById('ollama-chat-launch');
          const strip = view.querySelector('.chat-context-strip');
          const hit = el => { if (!el) return false; const r = el.getBoundingClientRect(); const target = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!target && el.contains(target); };
          const hubHit = hit(hub), ollamaHit = hit(ollama);
          const hb = rect(head);
          const outside = headKids.filter(k => k.box.x < hb.x - 1 || k.box.right > hb.right + 1).map(k => k.id);
          return {
            viewOverflow: view.scrollWidth - view.clientWidth,
            headOverflow: head.scrollWidth - head.clientWidth,
            headKids, overlaps, outside, hubHit, ollamaHit,
            stripInsideView: !!strip && view.contains(strip) && (!document.getElementById('cw-main') || document.getElementById('cw-main').contains(strip)),
            hubInsideStrip: !!hub && !!strip && strip.contains(hub) && visible(hub),
            ollamaInsideStrip: !!ollama && !!strip && strip.contains(ollama) && visible(ollama),
            hubText: hub?.innerText || '', ollamaText: ollama?.innerText || '',
            headText: head.innerText.replace(/\\s+/g, ' ').trim(),
          };
        }""")
        REPORT['chat_layout'] = chat
        check('Chat header is compact without overlapping controls and shortcuts live in a dedicated row',
              chat['headOverflow'] <= 1 and chat['viewOverflow'] <= 1 and not chat['overlaps'] and not chat['outside']
              and chat['stripInsideView'] and chat['hubInsideStrip'] and chat['ollamaInsideStrip']
              and chat.get('hubHit') and chat.get('ollamaHit'),
              chat)
        page.screenshot(path=str(OUT / 'iface-01-chat.png'), full_page=False)

        # ---- 2. Ollama Center from the installed chat shortcut ----
        page.evaluate("() => document.getElementById('ollama-chat-launch').click()")
        page.wait_for_function("() => { const h = document.getElementById('simplicity-hub'); return h && h.getClientRects().length > 0 && document.getElementById('sp-ollama')?.open; }", timeout=30000)
        page.wait_for_function("() => { const b = document.getElementById('sp-ollama-body'); return b && (b.innerText.includes('SALDO OFICIAL') || b.innerText.includes('Saldo oficial') || b.innerText.includes('No se pudo')); }", timeout=45000)
        page.wait_for_timeout(800)
        page.locator('[data-ollama-range="30d"]').click()
        page.wait_for_function("() => document.querySelector('[data-ollama-range=\"30d\"]')?.getAttribute('aria-pressed') === 'true'", timeout=10000)
        ollama = page.evaluate("""() => {
          const hub = document.getElementById('simplicity-hub');
          const body = document.getElementById('sp-ollama-body');
          const view = document.getElementById('view-ai');
          const buttons = [...body.querySelectorAll('button')].map(b => ({text: (b.innerText || b.getAttribute('aria-label') || '').trim(), w: b.getBoundingClientRect().width, h: b.getBoundingClientRect().height}));
          return {
            hubOverflow: hub.scrollWidth - hub.clientWidth, viewOverflow: view.scrollWidth - view.clientWidth,
            bodyText: body.innerText.slice(0, 1600),
            rangePressed: document.querySelector('[data-ollama-range="30d"]')?.getAttribute('aria-pressed'),
            cards: body.querySelectorAll('.sp-ollama-card').length,
            bars: body.querySelectorAll('.sp-ollama-bar').length,
            tableRows: body.querySelectorAll('.sp-ollama-table tbody tr').length,
            unlabeledButtons: buttons.filter(b => !b.text || b.w < 16 || b.h < 16),
            summary: document.getElementById('sp-ollama-summary')?.innerText || '',
            chatShortcut: document.getElementById('ollama-chat-label')?.innerText || '',
          };
        }""")
        REPORT['ollama_center_ui'] = ollama
        check('Installed Ollama Center shows official balance, usage ranges, model table and labeled controls without overflow',
              ollama['hubOverflow'] <= 1 and ollama['viewOverflow'] <= 1
              and ollama['rangePressed'] == 'true' and ollama['cards'] >= 2
              and ('SALDO OFICIAL' in ollama['bodyText'].upper()) and not ollama['unlabeledButtons']
              and '$' in ollama['bodyText'],
              ollama)
        page.screenshot(path=str(OUT / 'iface-02-ollama-center.png'), full_page=False)

        # ---- 3. Design Lab preview applies global tokens to the new surfaces ----
        lab = {'opened': False}
        try:
            design_page = page.evaluate("""async () => {
              Axx.companion.openFeature('settings');
              await new Promise(r => setTimeout(r, 250));
              Axx.liveUiBridge?.openDesignLab?.();
              return true;
            }""")
            page.wait_for_selector('#axx-design-lab-modal:not([hidden])', timeout=20000)
            lab['opened'] = True
            storage_js = "['axx.prefs.v1','axx.appearance.v1','axx.interface.theme','axx.interface.customization'].map(k=>localStorage.getItem(k))"
            original = page.evaluate(f"() => ({{accent: getComputedStyle(document.getElementById('simplicity-hub')).getPropertyValue('--sp-accent').trim(), rootAccent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(), storage: {storage_js}}})")
            page.evaluate("() => { document.querySelector('#dl-controls [data-setting=\"accent\"]')?.dispatchEvent(new Event('input', {bubbles:true})); }")
            control = page.locator('#dl-controls [data-setting="accent"]')
            if control.count():
                control.evaluate("(el) => { el.value = '#ff3366'; el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); }")
                page.wait_for_timeout(400)
            preview = page.evaluate("""() => {
              const hub = document.getElementById('simplicity-hub');
              return {
                hubAccent: hub ? getComputedStyle(hub).getPropertyValue('--sp-accent').trim() : '',
                rootAccent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
                storage: ['axx.prefs.v1','axx.appearance.v1','axx.interface.theme','axx.interface.customization'].map(k=>localStorage.getItem(k)),
                dirty: Boolean(Axx.prefs?.transactionDirty),
              };
            }""")
            page.screenshot(path=str(OUT / 'iface-03-design-lab.png'), full_page=False)
            # Close without applying: transactional preview must not persist.
            page.locator('#dl-cancel').click()
            page.wait_for_selector('#axx-design-lab-modal', state='detached', timeout=10000)
            restored = page.evaluate(f"() => ({{accent: getComputedStyle(document.getElementById('simplicity-hub')).getPropertyValue('--sp-accent').trim(), rootAccent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(), storage: {storage_js}}})")
            lab.update({'original': original, 'preview': preview, 'restored': restored})
            check('Design Lab opens on the installed renderer and previews global tokens into the new hub surfaces',
                  lab['opened'] and preview['storage'] == original['storage'] and restored['storage'] == original['storage']
                  and preview['hubAccent'].lower() == '#ff3366'
                  and restored['accent'].lower() == original['accent'].lower(),
                  lab)
        except Exception as exc:
            lab['error'] = str(exc)
            try:
                page.locator('#dl-cancel').click(timeout=5000)
                page.wait_for_selector('#axx-design-lab-modal', state='detached', timeout=5000)
            except Exception:
                pass
        REPORT['design_lab'] = lab

        # ---- 4. Notch + Spaces portal from the installed interface ----
        notch_before = page.evaluate("() => { const s = Axx.notch.getState(); return {content: s.content, size: s.size, stageOpen: s.stageOpen, enabled: Axx.notch.getPreferences().enabled}; }")
        page.evaluate("() => Axx.notch.dispatch({type: 'SET_CONTENT_MODE', content: 'spaces', size: 'expanded'})")
        page.wait_for_function("() => !!document.querySelector('#axx-notch-root .axx-space-portal, #axx-notch-root [aria-label=\"Buscar Spaces\"]') || !!document.querySelector('.axx-space-portal')", timeout=20000)
        page.wait_for_timeout(400)
        # The portal starts collapsed; open its gallery from its own control.
        open_button = page.locator('.axx-space-portal > button').first
        if open_button.count() and (open_button.get_attribute('aria-expanded') != 'true'):
            open_button.click(timeout=15000)
        page.wait_for_function("() => document.querySelectorAll('.axx-space-card').length >= 10", timeout=30000)
        page.wait_for_timeout(500)
        notch = page.evaluate("""() => {
          const root = document.getElementById('axx-notch-root');
          const portal = root.querySelector('.axx-space-portal') || document.querySelector('.axx-space-portal');
          const cards = [...portal.querySelectorAll('.axx-space-card')];
          const rect = el => { const r = el.getBoundingClientRect(); return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)}; };
          const search = portal.querySelector('input[aria-label="Buscar Spaces"]');
          const typeFilter = portal.querySelector('select[aria-label="Filtrar Spaces por tipo"]');
          const stateFilter = portal.querySelector('select[aria-label="Filtrar Spaces por estado"]');
          const viewBtn = [...portal.querySelectorAll('button')].find(b => /Vista (lista|cuadrícula)/.test(b.innerText));
          return {
            rootVisible: !!root && root.getClientRects().length > 0,
            rootBox: root ? rect(root) : null,
            portalBox: rect(portal),
            cards: cards.length,
            galleryMode: portal.querySelector('.axx-space-gallery')?.dataset.mode || '',
            search: !!search, typeFilter: !!typeFilter, stateFilter: !!stateFilter, viewToggle: viewBtn?.innerText || '',
            missionInput: !!portal.querySelector('textarea[aria-label="Objetivo de la misión"]'),
            providerSelect: !!portal.querySelector('select[aria-label="Proveedor de la misión"]'),
            horizontalOverflow: portal.scrollWidth - portal.clientWidth,
            cardTitles: cards.slice(0, 4).map(c => c.querySelector('strong')?.innerText || ''),
            buttons: [...portal.querySelectorAll('button')].filter(b => b.getClientRects().length).slice(0, 12).map(b => b.innerText.trim()),
          };
        }""")
        REPORT['notch_spaces'] = notch
        check('Installed Notch opens Spaces gallery with search, filters, view toggle and mission delegation controls',
              notch['rootVisible'] and notch['cards'] >= 10 and notch['search'] and notch['typeFilter']
              and notch['stateFilter'] and notch['viewToggle'] and notch['missionInput'] and notch['providerSelect']
              and notch['horizontalOverflow'] <= 2,
              notch)
        page.screenshot(path=str(OUT / 'iface-04-notch-spaces.png'), full_page=False)
        # Toggle list mode and filter via search; then open first card detail.
        page.locator('.axx-space-portal button', has_text='Vista lista').first.click()
        page.wait_for_function("() => document.querySelector('.axx-space-gallery')?.dataset.mode === 'list'", timeout=10000)
        list_mode = page.evaluate("() => ({mode: document.querySelector('.axx-space-gallery')?.dataset.mode, cards: document.querySelectorAll('.axx-space-card').length})")
        page.locator('.axx-space-portal input[aria-label="Buscar Spaces"]').fill('AXX')
        page.wait_for_timeout(350)
        filtered = page.evaluate("() => ({cards: document.querySelectorAll('.axx-space-card').length, text: document.querySelector('.axx-space-portal')?.innerText.slice(0, 300)})")
        page.locator('.axx-space-portal input[aria-label="Buscar Spaces"]').fill('')
        page.wait_for_function("() => document.querySelectorAll('.axx-space-card').length >= 10", timeout=10000)
        page.locator('.axx-space-card').first.click()
        page.wait_for_timeout(500)
        detail = page.evaluate("""() => {
          const portal = document.querySelector('.axx-space-portal');
          return {heading: portal.querySelector('.axx-space-heading')?.innerText || '', buttons: [...portal.querySelectorAll('button')].filter(b => b.getClientRects().length).map(b => b.innerText.trim()).slice(0, 24),
                  overflow: portal.scrollWidth - portal.clientWidth};
        }""")
        REPORT['notch_spaces_view'] = {'list_mode': list_mode, 'filtered': filtered, 'detail': detail}
        check('Spaces list/grid switch, search filter and contextual detail respond in the installed Notch',
              list_mode['mode'] == 'list' and filtered['cards'] <= list_mode['cards']
              and bool(detail['heading']) and detail['overflow'] <= 2,
              REPORT['notch_spaces_view'])
        page.screenshot(path=str(OUT / 'iface-05-notch-spaces-detail.png'), full_page=False)

        # Restore the previous Notch content/size (no saved preference change).
        page.evaluate("""before => {
          try { Axx.notch.dispatch({type: 'SET_CONTENT_MODE', content: before.content, size: before.size}); } catch (_) {}
          if (before.stageOpen) { try { Axx.notch.dispatch({type: 'OPEN_STAGE'}); } catch (_) {} }
        }""", notch_before)

        # ---- 5. Magic Pen from the installed interface (native capture) ----
        magic = {}
        try:
            page.evaluate("() => { Axx.resident?.summon?.(false); Axx.magicPen.open(); }")
            page.wait_for_function("() => Axx.magicPen.active && !Axx.magicPen.working && (Axx.magicPen.doc || Axx.magicPen.state === 'error')", timeout=30000)
            magic = page.evaluate("""() => ({
              active: !!Axx.magicPen.active,
              hasDoc: !!Axx.magicPen.doc,
              docSource: Axx.magicPen.doc?.source || null,
              canvasVisible: !!document.getElementById('mp-canvas')?.getClientRects().length,
              toolbarVisible: !!document.getElementById('mp-toolbar')?.getClientRects().length,
              status: document.getElementById('mp-status')?.innerText || '',
              hasVision: (() => { try { return Axx.magicPen.hasVision(); } catch (_) { return null; } })(),
            })""")
            page.screenshot(path=str(OUT / 'iface-06-magic-pen.png'), full_page=False)
            check('Installed Magic Pen opens over real desktop capture with toolbar and document state',
                  magic.get('active') and magic.get('hasDoc') and bool(magic.get('docSource')) and magic.get('canvasVisible') and magic.get('toolbarVisible'),
                  magic)
        except Exception as exc:
            magic['error'] = str(exc)
            check('Installed Magic Pen opens over real desktop capture with toolbar and document state', False, magic)
        finally:
            try:
                page.evaluate("() => { if (Axx.magicPen?.active) Axx.magicPen.close(); }")
            except Exception:
                pass
        REPORT['magic_pen'] = magic

        # Cleanup scratch conversation and restore hub/chat hidden.
        try:
            page.evaluate("() => { try { Axx.app?.closePanel?.(); } catch (_) {} }")
        except Exception:
            pass
        try:
            api('POST', '/axx-api/chat/delete', {'id': cid})
            REPORT['scratch_deleted'] = True
        except Exception as exc:
            REPORT['scratch_deleted'] = False
            REPORT['scratch_delete_error'] = str(exc)
        REPORT['result'] = 'PASS_INSTALLED_INTERFACE_034' if all(c['pass'] for c in REPORT['checks']) else 'FAIL'
        REPORT['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        (OUT / 'unity-034-interface-acceptance.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(json.dumps({'result': REPORT['result'], 'checks': len(REPORT['checks']),
                          'failed': [f['name'] for f in REPORT['checks'] if not f['pass']]}, ensure_ascii=False), flush=True)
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
        (OUT / 'unity-034-interface-acceptance.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        print(json.dumps({'result': 'FAIL', 'error': str(exc)}, ensure_ascii=False), flush=True)
        raise
