"""VS01 through a real isolated debug Tauri host, real IPC and existing local model.

Build first with process-local TAURI_CONFIG:
{"identifier":"com.axx.omnis-acceptance","bundle":{"resources":[]}}
cargo build --locked --manifest-path src-tauri/Cargo.toml
No installer, stable app configuration, user source windows or microphone used.
"""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.actions import windows_automation as uia


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--operational', action='store_true')
    parser.add_argument('--operational-only', action='store_true', help='Separate I04 vertical receipt; does not certify VS01')
    parser.add_argument('--restart', action='store_true', help='After I04, restart the owned host and verify durable mission state')
    parser.add_argument('--reflex-only', action='store_true', help='Separate real native REFLEX latency receipt, without model inference or input')
    parser.add_argument('--event-fixture', action='store_true', help='Owned WPF fixture explicitly emits real accessibility notifications')
    parser.add_argument('--debug-stacks', action='store_true', help='Private stack-only watchdog for the isolated source backend')
    parser.add_argument('--cua-driver', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/omnis/increment-03/native-host.json')
    args = parser.parse_args()
    if args.restart and not (args.operational or args.operational_only): parser.error('--restart requires an I04 vertical')
    if args.reflex_only and (args.operational or args.operational_only or args.restart): parser.error('Use a separate REFLEX receipt')
    binary = ROOT / 'src-tauri/target/debug/Axx.exe'
    if os.name != 'nt' or not binary.is_file(): raise RuntimeError('Build the isolated debug Windows host first')
    with urllib.request.urlopen('http://127.0.0.1:11434/api/tags', timeout=10) as response:
        assert args.model in [row['name'] for row in json.load(response)['models']], 'Exact installed model required'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    runtime = args.output.parent.resolve() / ('native-host-runtime-' + uuid.uuid4().hex)
    appdata = runtime / 'com.axx.omnis-acceptance/Axx'
    appdata.mkdir(parents=True)
    config = {'allow_paid': False, 'timeout_seconds': 60, 'global_deadline_seconds': 70, 'max_attempts': 1,
        'providers': [{'name': 'ollama-local', 'model': args.model, 'base_url': 'http://127.0.0.1:11434/v1',
            'api_key_env': 'OLLAMA_API_KEY', 'auth_optional': True, 'enabled': True, 'free_confirmed': True,
            'allow_sensitive': True, 'route_kind': 'direct', 'protocol': 'openai', 'cost_evidence': 'direct_local',
            'daily_attempt_limit': 20, 'max_output_tokens': 96, 'capabilities': ['text'], 'context_window': 8192}]}
    (appdata / 'providers.json').write_text(json.dumps(config), encoding='utf-8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    env = dict(os.environ, LOCALAPPDATA=str(runtime), AXX_DEV_SOURCE_BACKEND='1',
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--remote-debugging-port={port} --remote-debugging-address=127.0.0.1')
    env.pop('TAURI_CONFIG', None)
    if args.debug_stacks:
        diagnostics = runtime / 'private-stack-diagnostics'; diagnostics.mkdir()
        (diagnostics / 'sitecustomize.py').write_text(
            'import faulthandler,os\n'
            + '_axx_stack_file=open(' + repr(str(diagnostics)) + '+"/"+str(os.getpid())+".log","a",encoding="utf-8")\n'
            + 'faulthandler.enable(file=_axx_stack_file)\n'
            + 'faulthandler.dump_traceback_later(120,repeat=False,file=_axx_stack_file)\n', encoding='utf-8')
        env['PYTHONPATH'] = os.pathsep.join((str(diagnostics), str(ROOT)))
    if args.cua_driver:
        from backend.agents.cua_reader import CuaReader
        CuaReader(args.cua_driver, runtime).verify()
        env['AXX_CUA_DRIVER_PATH'] = str(args.cua_driver.resolve())
    source = args.output.parent.resolve() / 'SentinelWindow.exe'
    csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    references = ['/reference:' + str(csc.parent / 'WPF' / (name + '.dll'))
                  for name in ('PresentationFramework', 'PresentationCore', 'WindowsBase')]
    subprocess.run([str(csc), '/nologo', '/target:winexe', '/out:' + str(source),
        '/reference:' + str(csc.parent / 'System.Xaml.dll'), *references,
        str(ROOT / 'scripts/fixtures/SentinelWindow.cs')], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    state_file = runtime / 'source-status.txt'
    tracked = subprocess.run(['git', 'ls-files', '-z', '--', 'backend', '1.AXX', 'src-tauri/src',
        'src-tauri/Cargo.toml', 'src-tauri/Cargo.lock', 'scripts'], cwd=ROOT, check=True, capture_output=True).stdout
    untracked = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard', '-z', '--', 'backend', '1.AXX', 'scripts'],
        cwd=ROOT, check=True, capture_output=True).stdout
    source_files = sorted(name for name in set((tracked + untracked).decode().split('\0')) if name and
        Path(name).suffix in {'.py', '.ps1', '.js', '.cjs', '.css', '.html', '.rs', '.toml', '.lock', '.json', '.cs'})
    source_before = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in source_files}
    target = subprocess.Popen([str(source), str(state_file), *(['--emit-events'] if args.event_fixture else [])], creationflags=subprocess.CREATE_NO_WINDOW)
    host = subprocess.Popen([str(binary)], env=env, cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
    report = {'result': 'FAIL', 'kind': 'REAL_DEBUG_TAURI_NATIVE_IPC_WINDOW_LOCAL_MODEL', 'model': args.model,
        'binary_sha256': hashlib.sha256(binary.read_bytes()).hexdigest(), 'runtime': str(runtime),
        'not_tested': ['installed release', 'physical voice', 'lock transition', '8-hour soak', 'visual-only content understanding']}
    stop = threading.Event()
    watcher = browser = None
    try:
        ready = False
        for _ in range(120):
            if host.poll() is not None: raise RuntimeError('Isolated host exited; verify its unique identifier')
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version', timeout=1): ready = True
            except Exception: time.sleep(.25)
            if ready: break
        assert ready, 'Own WebView2 debug endpoint did not start'
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
            page = next(p for context in browser.contexts for p in context.pages if 'Axx.html' in p.url)
            page.set_default_timeout(60000)
            page.wait_for_function('()=>window.Axx?.chatWorkspace?.ready&&Axx.chatWorkspace.active&&Axx.sentinel')
            # Source-backend mode does not prove embedded renderer freshness.
            # Read the actual bytes served by this binary before exercising UI.
            report['delivered_renderer_hashes'] = {}
            for name in ('scripts/sentinel.js', 'scripts/magic-pen.js', 'scripts/agents/acts-studio.js',
                         'scripts/capability-workshop.js', 'scripts/notch/notch-projections.js', 'magic-pen-live.html'):
                actual = page.evaluate('''async name=>{const r=await fetch(new URL(name,location.href));
                    if(!r.ok)throw new Error('Missing embedded asset '+name);
                    return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await r.arrayBuffer())))
                      .map(v=>v.toString(16).padStart(2,'0')).join('');}''', name)
                assert actual == hashlib.sha256((ROOT / '1.AXX' / name).read_bytes()).hexdigest(), 'Stale embedded asset: ' + name
                report['delivered_renderer_hashes'][name] = actual
            native = page.evaluate("()=>Axx.nativeInvoke('native_status')")
            assert Path(native['dataDirectory']).resolve() == appdata.resolve(), native
            assert native['backendReady'], native
            report['native_host'] = {'backend_ready': True, 'data_isolated': True, 'pid': host.pid}
            print('VS01 native host: real WebView2, IPC and source backend ready', flush=True)
            def request(method, path, body=None):
                return page.evaluate('''async ({method,path,body})=>Axx.backendRequest(method,path,body)''',
                                     {'method': method, 'path': path, 'body': body})
            def verify_restart():
                nonlocal host, browser, page
                cid = page.evaluate('()=>Axx.chatWorkspace.active.id')
                expected = report['operational']['continuity']['receipt']['continuation']['after']
                original = page.evaluate("()=>Axx.nativeInvoke('native_status')")
                old_pid = host.pid
                browser.close()
                if host.poll() is None: host.terminate()
                host.wait(10)
                host = subprocess.Popen([str(binary)], env=env, cwd=ROOT, creationflags=subprocess.CREATE_NO_WINDOW)
                ready = False
                for _ in range(120):
                    if host.poll() is not None: raise RuntimeError('Owned host failed to restart')
                    try:
                        with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/version', timeout=1): ready = True
                    except Exception: time.sleep(.25)
                    if ready: break
                assert ready, 'Restarted WebView2 debug endpoint unavailable'
                # The debug listener can precede creation/navigation of the
                # native main WebView. A listener alone is not UI readiness.
                for _ in range(120):
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=2) as response:
                        targets = json.load(response)
                    if any('Axx.html' in target.get('url', '') for target in targets): break
                    time.sleep(.25)
                else: raise RuntimeError('Restarted main WebView did not navigate to Axx.html')
                browser = playwright.chromium.connect_over_cdp(f'http://127.0.0.1:{port}')
                page = next(p for c in browser.contexts for p in c.pages if 'Axx.html' in p.url)
                page.set_default_timeout(60000)
                page.wait_for_function('()=>window.Axx?.chatWorkspace?.ready&&Axx.sentinel')
                current = page.evaluate("()=>Axx.nativeInvoke('native_status')")
                assert current['backendReady'] and current['backendInstance'] != original['backendInstance']
                assert Path(current['dataDirectory']).resolve() == appdata.resolve()
                assert host.pid != old_pid
                audit = request('POST', '/axx-api/agents/v1/intelligence/audit',
                    {'conversation_id': cid, 'run_id': expected['run_id']})
                assert audit['goal_verified'] and audit['goal_hash'] == expected['goal_hash'] and not audit['pending_task_ids']
                assert request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)['active'] is False
                selected = []
                for _ in range(100):
                    selected = request('GET', '/axx-api/agents/v1/intelligence/status?conversation_id=' + cid)['missions']
                    if any(m['run_id'] == expected['run_id'] and m['goal_verified'] for m in selected): break
                    page.wait_for_timeout(250)
                assert any(m['run_id'] == expected['run_id'] and m['goal_verified'] for m in selected)
                report['restart'] = {'result': 'PASS_NATIVE_NEW_HOST_AND_BACKEND_INSTANCE', 'host_pid_changed': True,
                    'backend_instance_changed': True, 'goal_hash_preserved': True, 'goal_verified_by_fresh_readback': True,
                    'watch_restored': True, 'sentinel_grants_restored': False, 'effects_dispatched': 0}
                print('I04 native restart: durable goal, independent readback and selected watch restored; no grant/effect restored', flush=True)
            for flag in ('omnis_core_v1', 'omnis_sentinel_v1'):
                page.evaluate('''async flag=>Axx.evolution3.setFlag(flag,true,1,'isolated native VS01','build/omnis/increment-03/native-host.json')''', flag)
            if args.reflex_only:
                from omnis_reflex_acceptance import run
                report['not_tested'].extend(['VS01 model inference in this run', 'Computer Use effects', 'Magic Pen in this run'])
                report['reflex'] = run(page, request, appdata, target.pid, state_file, args.model,
                    event_fixture=args.event_fixture)
                assert source_before == {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in source_files}
                report.update(result='PASS_NATIVE_REFLEX_LATENCY', source_hashes=source_before)
                print('Native REFLEX latency passed without provider inference', flush=True)
                return
            page.evaluate('''async model=>{const c=Axx.companion;Object.assign(c.data.prefs,{
                provider:'bridge',apiConnection:'ollama-local',model,selection_mode:'manual',voiceRead:false,keepHistory:true});
                c.save();c.syncPreferences();await c.connect();c.openChat();}''', args.model)
            if args.operational_only:
                from omnis_operational_acceptance import run
                report['not_tested'].append('Sentinel VS01 in this separate I04 run')
                try:
                    report['operational'] = run(page, request, appdata, args.output, args.model, cua=bool(args.cua_driver))
                except Exception:
                    # Preserve diagnostics while the owned WebView still exists;
                    # the outer Playwright context closes it during unwinding.
                    try:
                        report['guide_failure'] = page.evaluate('''()=>{const g=Axx.magicPen.guide;
                            return {running:!!g?.running,message:String(g?.message||'').slice(0,1000),
                                step_id:g?.stepId,guide_id:g?.liveId};}''')
                        page.screenshot(path=str(args.output.with_suffix('.failure.png')), full_page=True)
                    except Exception: pass
                    raise
                if args.restart: verify_restart()
                report.update(result='PASS_NATIVE_I04_PARTIAL', source_hashes=source_before)
                assert source_before == {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in source_files}
                print('I04 separate native verticals passed', flush=True)
                return
            page.evaluate("()=>Axx.sentinel.open('source')")
            page.wait_for_function("()=>document.getElementById('slc-refresh')&&!document.getElementById('slc-refresh').disabled")
            page.locator('#slc-refresh').evaluate('(button)=>button.click()')
            page.wait_for_timeout(2000)
            report['refresh_state'] = page.evaluate('''()=>({url:location.href,
                sentinel:!!Axx.sentinel, panel:!!document.getElementById('sentinel-panel'),
                options:document.querySelectorAll('#slc-window option').length,
                disabled:document.getElementById('slc-refresh')?.disabled,
                error:document.getElementById('slc-error')?.textContent})''')
            page.locator('#slc-window option', has_text='AXX Sentinel acceptance source').wait_for(state='attached')
            page.locator('#slc-window').select_option(label='AXX Sentinel acceptance source')
            page.locator('#slc-mode').select_option('FOCUSED')
            page.screenshot(path=str(args.output.with_suffix('.source.png')), full_page=True)
            page.locator('#slc-next').click()
            for name in ('observe', 'retain', 'send'): page.locator('#slc-' + name).check()
            page.locator('#slc-destination').select_option(label='ollama-local · ' + args.model)
            page.screenshot(path=str(args.output.with_suffix('.permissions.png')), full_page=True)
            page.locator('#slc-start').click()
            page.locator('#slc-stop').wait_for(state='visible')
            cid = page.evaluate('()=>Axx.chatWorkspace.active.id')
            path = '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid
            for _ in range(100):
                status = request('GET', path)
                if status.get('evidence'): break
                page.wait_for_timeout(200)
            assert status.get('evidence'), status
            before = status['evidence']['text_sha256']
            user = ctypes.WinDLL('user32', use_last_error=True)
            user.GetForegroundWindow.restype = wintypes.HWND
            user.GetClipboardSequenceNumber.restype = wintypes.DWORD
            def sample():
                point = wintypes.POINT()
                if not user.GetCursorPos(ctypes.byref(point)): raise ctypes.WinError(ctypes.get_last_error())
                return [int(user.GetForegroundWindow() or 0), point.x, point.y, int(user.GetClipboardSequenceNumber())]
            samples = [sample()]
            def watch():
                while not stop.wait(.01): samples.append(sample())
            watcher = threading.Thread(target=watch, daemon=True); watcher.start()
            changed = time.monotonic()
            state_file.write_text('Verificado: lote 42', encoding='utf-8')
            for _ in range(100):
                status = request('GET', path)
                if status.get('evidence') and status['evidence']['text_sha256'] != before: break
                page.wait_for_timeout(200)
            stop.set(); watcher.join(2)
            assert status.get('evidence') and status['evidence']['text_sha256'] != before, status
            report['change_detected_ms'] = round((time.monotonic() - changed) * 1000)
            report['interference'] = {'samples': len(samples), 'interval_ms': 10,
                'focus_pointer_clipboard_changes': sum(s != samples[0] for s in samples),
                'focus_changes': sum(s[0] != samples[0][0] for s in samples),
                'pointer_changes': sum(s[1:3] != samples[0][1:3] for s in samples),
                'clipboard_changes': sum(s[3] != samples[0][3] for s in samples),
                'first': samples[0], 'last': samples[-1]}
            assert all(s == samples[0] for s in samples), report['interference']
            snapshot = request('GET', '/axx-api/agents/v1/context/snapshot?conversation_id=' + cid)
            assert any(r['context_source'] == 'sentinel' for r in snapshot['runs']), snapshot
            page.locator('#slc-use').check()
            page.locator('#chat-input').fill('Según la ventana autorizada, ¿cuál es el estado y número de lote actuales? Responde en una frase y cita la observación.')
            started = time.monotonic()
            page.locator('#chat-input').press('Enter')
            page.wait_for_function("()=>!Axx.companion.pending&&Axx.companion.data.messages.at(-1)?.role==='assistant'&&['complete','error','failed'].includes(Axx.companion.data.messages.at(-1).status)", timeout=100000)
            response = page.evaluate('()=>({answer:Axx.companion.data.messages.at(-1),route:Axx.companion.brain.lastRoute})')
            report.update(response=response, response_ms=round((time.monotonic() - started) * 1000))
            assert response['answer']['status'] == 'complete', response
            assert '42' in response['answer']['text'] and 'verific' in response['answer']['text'].lower(), response
            assert response['route']['model'] == args.model and response['route']['live_context']['images_sent'] is False
            assert 'EXCLUDED_9F07_SECRET' not in json.dumps(response)
            assert page.locator('#slc-inspector').is_hidden(), 'The response must restore conversation space'
            page.screenshot(path=str(args.output.with_suffix('.png')), full_page=True)
            page.evaluate("()=>Axx.sentinel.open('evidence')")
            layout = page.locator('#slc-inspector').evaluate('(n)=>{const a=n.getBoundingClientRect(),b=document.getElementById("cw-main").getBoundingClientRect();return {contained:a.left>=b.left&&a.right<=b.right&&a.top>=b.top&&a.bottom<=b.bottom,height:a.height};}')
            assert layout['contained'], layout
            report['context_panel_layout'] = layout
            page.screenshot(path=str(args.output.with_suffix('.evidence.png')), full_page=True)
            page.evaluate('()=>Axx.sentinel.close()')
            gid = request('GET', path)['grant_id']
            # The real source disappears: no old frame or invented image may remain usable.
            target.terminate(); target.wait(10)
            for _ in range(100):
                unavailable = request('GET', path)
                if unavailable.get('state') == 'PAUSED' and unavailable.get('evidence') is None: break
                page.wait_for_timeout(200)
            assert unavailable.get('state') == 'PAUSED' and unavailable.get('evidence') is None, unavailable
            report['source_closed'] = 'PAUSED_empty_cache'
            def attempts():
                with sqlite3.connect(appdata / 'state.db') as db:
                    return db.execute("SELECT coalesce(sum(attempts),0) FROM usage WHERE name='ollama-local'").fetchone()[0]
            before_attempts = attempts()
            page.locator('#slc-stop').click()
            page.wait_for_function("()=>document.querySelector('#sentinel-panel').dataset.state==='OFF'")
            assert not request('GET', path)['active']
            rejected = False
            try: request('POST', '/axx-api/agents/v1/sentinel/observe', {'conversation_id': cid, 'grant_id': gid})
            except Exception as exc: rejected = 'SOURCE_CONTEXT_STALE' in str(exc)
            assert rejected, 'Revoked source must be rejected through actual native IPC'
            token = page.evaluate('()=>Axx.chatWorkspace.captureMemoryToken()')
            stale_chat = {'provider_name': 'ollama-local', 'model': args.model, 'selection_mode': 'manual',
                          'memory_scope': token['memory_scope'], 'conversation_id': token['memory_context_id'],
                          'live_context': {'grant_id': gid}, 'messages': [{'role': 'user', 'content': 'Describe la ventana actual.'}]}
            rejected = False
            try: request('POST', '/axx-api/chat', stale_chat)
            except Exception as exc: rejected = 'SOURCE_DESTINATION_UNAUTHORIZED' in str(exc)
            assert rejected and attempts() == before_attempts, 'Revoked chat must not invoke the model'
            if args.operational:
                from omnis_operational_acceptance import run
                report['operational'] = run(page, request, appdata, args.output, args.model, cua=bool(args.cua_driver))
                if args.restart: verify_restart()
            assert source_before == {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in source_files}, 'Source changed during native acceptance'
            report.update(result='PASS_NATIVE_HOST_VS01', revoked_source='blocked', source_hashes=source_before)
    except Exception as exc:
        report['failure'] = str(exc)[:2000]
        report['source_process_exit'] = target.poll()
        report['owned_source_windows'] = [w for w in uia.list_windows() if w['pid'] == target.pid]
        if 'page' in locals():
            try:
                report['ui_error'] = page.locator('#slc-error').text_content()
                report['window_option_count'] = page.locator('#slc-window option').count()
                page.screenshot(path=str(args.output.with_suffix('.failure.png')), full_page=True)
            except Exception: pass
        raise
    finally:
        stop.set()
        if watcher: watcher.join(2)
        if browser:
            try: browser.close()
            except Exception: pass
        for child in (host, target):
            if child.poll() is None: child.terminate()
            child.wait(10)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('result', 'model', 'change_detected_ms', 'response_ms')}))


if __name__ == '__main__': main()
