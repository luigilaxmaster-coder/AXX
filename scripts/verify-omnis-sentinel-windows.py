"""VS01: real WPF -> Sentinel -> SQLite projection -> real chat UI -> local model.

The browser test supplies only a native IPC transport fixture; capture, identity,
HTTP authorization, chat store, context assembly and inference are real. This is
not installed-Tauri or physical voice acceptance. No user windows are captured.
Run: python scripts/verify-omnis-sentinel-windows.py --model llama3.2:1b
Requires that exact model already installed in the local Ollama service.
"""
from __future__ import annotations
import argparse
import asyncio
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.actions import windows_automation as uia
from backend.inference.adapter import InferenceAdapter
from backend.tests.test_evolution3_full_functional_audit import _HttpTestClient, _start_bound_server, _stop_bound_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/omnis/increment-03/native-vs01.json')
    args = parser.parse_args()
    if os.name != 'nt': raise RuntimeError('Windows is required')
    with urllib.request.urlopen('http://127.0.0.1:11434/api/tags', timeout=10) as response:
        models = [row['name'] for row in json.load(response)['models']]
    if args.model not in models: raise RuntimeError('Exact local model is not installed; no fallback/download')
    # Load only the existing local model with non-sensitive fixture input.
    warm = urllib.request.Request('http://127.0.0.1:11434/api/generate', data=json.dumps({
        'model': args.model, 'prompt': 'Reply READY.', 'stream': False, 'options': {'num_predict': 8}}).encode(),
        headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(warm, timeout=120) as response: json.load(response)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = {'result': 'FAIL', 'kind': 'NATIVE_WINDOW_BROWSER_UI_REAL_LOCAL_MODEL',
              'native_ipc': 'browser_transport_fixture', 'model': args.model,
              'not_tested': ['installed Tauri', 'physical microphone/voice', 'lock screen transition', '8-hour soak', 'global desktop observation']}
    from playwright.sync_api import sync_playwright
    print('VS01: existing local model ready', flush=True)
    with tempfile.TemporaryDirectory(prefix='axx-sentinel-') as directory:
        directory = Path(directory)
        executable = args.output.parent.resolve() / 'SentinelWindow.exe'
        csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        references = ['/reference:' + str(csc.parent / 'WPF' / (name + '.dll'))
                      for name in ('PresentationFramework', 'PresentationCore', 'WindowsBase')]
        subprocess.run([str(csc), '/nologo', '/target:winexe', '/out:' + str(executable),
            '/reference:' + str(csc.parent / 'System.Xaml.dll'), *references,
            str(ROOT / 'scripts/fixtures/SentinelWindow.cs')], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        target_file = directory / 'status.txt'
        child = subprocess.Popen([str(executable), str(target_file)], creationflags=subprocess.CREATE_NO_WINDOW)
        services = adapter = None
        stop_monitor = threading.Event()
        samples = []
        monitor = None
        browser = None
        try:
            window = None
            for _ in range(600):
                window = next((w for w in uia.list_windows() if w['pid'] == child.pid
                               and w['title'] == 'AXX Sentinel acceptance source'), None)
                if window: break
                if child.poll() is not None: raise RuntimeError('WPF source exited: ' + str(child.returncode))
                time.sleep(.1)
            assert window, 'WPF source did not start'
            print('VS01: disposable WPF windows ready', flush=True)
            services = _start_bound_server(directory / 'state.db', directory / 'runtime')
            server, chats = services[:2]
            config = {'allow_paid': False, 'timeout_seconds': 60, 'global_deadline_seconds': 70, 'max_attempts': 1,
                'providers': [{'name': 'omnis-local-test', 'base_url': 'http://127.0.0.1:11434/v1', 'model': args.model,
                    'api_key_env': 'OLLAMA_API_KEY', 'auth_optional': True, 'enabled': True, 'free_confirmed': True,
                    'allow_sensitive': True, 'route_kind': 'direct', 'protocol': 'openai', 'cost_evidence': 'direct_local',
                    'daily_attempt_limit': 20, 'max_output_tokens': 96, 'capabilities': ['text'], 'context_window': 8192}]}
            adapter = InferenceAdapter(config, directory / 'router.db')
            server.RequestHandlerClass.adapter = adapter
            rt = server.evolution_runtime
            original_observer = rt.sentinel.observer
            def audited_observer(grant):
                try: return original_observer(grant)
                except Exception as exc:
                    report.setdefault('native_capture_errors', []).append(str(exc)[:1000])
                    print('VS01 owned-window capture failed: ' + str(exc)[:300], flush=True)
                    raise
            rt.sentinel.observer = audited_observer
            for flag in ('omnis_core_v1', 'omnis_sentinel_v1'):
                rt.flags.set_flag(flag, True, reason='VS01 disposable real-window acceptance')
            api = _HttpTestClient(server.server_port, server.host_token)
            api_calls = []
            def request(method, path, body=None):
                api_calls.append({'method': method, 'path': path})  # no prompt/body logs
                # Test client has a short transport deadline; inference can use the chat budget.
                data = None if body is None else json.dumps(body).encode()
                req = urllib.request.Request(f'http://127.0.0.1:{server.server_port}' + path,
                    method=method, data=data, headers={'Authorization': 'Bearer ' + server.host_token, 'Content-Type': 'application/json'})
                try:
                    with urllib.request.urlopen(req, timeout=100) as response: return json.load(response)
                except urllib.error.HTTPError as exc:
                    result = json.load(exc)
                    errors = report.setdefault('api_errors', [])
                    if len(errors) < 16 or path == '/axx-api/chat':
                        errors.append({'path': path, 'status': exc.code, 'response': result})
                    raise RuntimeError(str(result.get('error', {}))) from None
            async def request_bridge(method, path, body=None):
                return await asyncio.to_thread(request, method, path, body)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 960}, reduced_motion='reduce')
                page.set_default_timeout(30000)
                page_errors = []
                page.on('pageerror', lambda error: page_errors.append(str(error)))
                page.expose_function('omnisBackend', request_bridge)
                page.add_init_script('''window.__TAURI__={core:{invoke:async(name,args)=>{
                    if(name==='backend_request')return window.omnisBackend(args.method,args.path,args.body);
                    if(name==='native_status')return {native:true,backendReady:true,dataDirectory:'DISPOSABLE_TEST',
                      desktop:{workWidth:1440,workHeight:960,spaceLeft:700,spaceRight:700,spaceAbove:400,spaceBelow:500}};
                    if(name==='desktop_layout')return args;return null;
                }},event:{listen:async()=>()=>{}}};''')
                def serve(route):
                    relative = urllib.parse.unquote(urllib.parse.urlsplit(route.request.url).path).lstrip('/') or 'Axx.html'
                    file = (ROOT / '1.AXX' / relative).resolve()
                    if not file.is_relative_to(ROOT / '1.AXX') or not file.is_file(): route.abort(); return
                    route.fulfill(path=str(file))
                page.goto((ROOT / '1.AXX/Axx.html').as_uri(), wait_until='domcontentloaded', timeout=60000)
                page.wait_for_function('()=>Axx.chatWorkspace?.ready&&Axx.chatWorkspace.active&&Axx.sentinel')
                print('VS01: real renderer and chat ready', flush=True)
                page.evaluate('''async model=>{const c=Axx.companion;Object.assign(c.data.prefs,{
                    provider:'bridge',apiConnection:'omnis-local-test',model,selection_mode:'manual',voiceRead:false,keepHistory:true});
                    c.save();c.syncPreferences();await c.connect();c.openChat();}''', args.model)
                page.evaluate("()=>Axx.sentinel.open('source')")
                page.locator('#slc-refresh').click()
                page.locator('#slc-window option', has_text='AXX Sentinel acceptance source').wait_for(state='attached')
                page.locator('#slc-window').select_option(label='AXX Sentinel acceptance source')
                page.locator('#slc-mode').select_option('FOCUSED')
                page.locator('#slc-next').click()
                page.locator('#slc-observe').check()
                page.locator('#slc-retain').check()
                page.locator('#slc-send').check()
                page.locator('#slc-destination').select_option(label='omnis-local-test · ' + args.model)
                page.locator('#slc-start').click()
                page.locator('#slc-stop').wait_for(state='visible')
                cid = page.evaluate('()=>Axx.chatWorkspace.active.id')
                deadline = time.monotonic() + 25
                while time.monotonic() < deadline:
                    status = request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)
                    if status.get('evidence'): break
                    page.wait_for_timeout(200)
                if not status.get('evidence'):
                    # Owned fixture only: retain the actual capture error to diagnose native failures.
                    try: rt.sentinel.observe(cid, status['grant_id'])
                    except Exception as exc:
                        report['native_error'] = str(exc)[:1000]
                        raise
                assert status.get('evidence'), status
                print('VS01: native Sentinel evidence ready', flush=True)
                first_hash = status['evidence']['text_sha256']
                # Measure capture only, after fixture startup and before test changes/other UI actions.
                user = ctypes.WinDLL('user32', use_last_error=True)
                user.GetForegroundWindow.restype = wintypes.HWND
                user.GetClipboardSequenceNumber.restype = wintypes.DWORD
                def sample():
                    point = wintypes.POINT()
                    if not user.GetCursorPos(ctypes.byref(point)): raise ctypes.WinError(ctypes.get_last_error())
                    return [int(user.GetForegroundWindow() or 0), point.x, point.y, int(user.GetClipboardSequenceNumber())]
                samples.append(sample())
                def watch():
                    while not stop_monitor.wait(.01): samples.append(sample())
                monitor = threading.Thread(target=watch, daemon=True)
                monitor.start()
                changed_at = time.monotonic()
                target_file.write_text('Verificado: lote 42', encoding='utf-8')
                while time.monotonic() - changed_at < 25:
                    status = request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)
                    if status.get('evidence') and status['evidence']['text_sha256'] != first_hash: break
                    page.wait_for_timeout(200)
                assert status.get('evidence') and status['evidence']['text_sha256'] != first_hash, status
                report['change_detected_ms'] = round((time.monotonic() - changed_at) * 1000)
                stop_monitor.set(); monitor.join(2)
                report['capture_interference'] = {'samples': len(samples), 'interval_ms': 10,
                    'focus_pointer_clipboard_changes': sum(s != samples[0] for s in samples)}
                assert all(s == samples[0] for s in samples), report['capture_interference']
                binding = rt.event_hub.capture_context(cid)
                snapshot = rt.event_hub.context_snapshot(cid, event_context=binding)
                assert any(r['context_source'] == 'sentinel' for r in snapshot['runs']), snapshot
                page.locator('#slc-use').check()
                question = 'Según la ventana autorizada, ¿cuál es el estado y el número de lote actuales? Responde en una frase y cita la observación.'
                page.locator('#chat-input').fill(question)
                started = time.monotonic()
                page.locator('#chat-input').press('Enter')
                page.wait_for_function("()=>!Axx.companion.pending&&Axx.companion.data.messages.at(-1)?.role==='assistant'&&['complete','error','failed'].includes(Axx.companion.data.messages.at(-1).status)", timeout=100000)
                result = page.evaluate('()=>({answer:Axx.companion.data.messages.at(-1),route:Axx.companion.brain.lastRoute})')
                report['response_ms'] = round((time.monotonic() - started) * 1000)
                report['response'] = result
                assert result['answer']['status'] == 'complete', result
                assert '42' in result['answer']['text'] and 'verific' in result['answer']['text'].lower(), result
                assert 'EXCLUDED_9F07_SECRET' not in result['answer']['text'], result
                assert result['route']['live_context']['images_sent'] is False, result
                assert result['route']['model'] == args.model, result
                assert any(call['path'] == '/axx-api/chat' for call in api_calls)
                page.screenshot(path=str(args.output.with_suffix('.png')), full_page=True)
                before_stop = request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)
                gid = before_stop['grant_id']
                page.locator('#slc-stop').click()
                page.wait_for_function("()=>document.querySelector('#sentinel-panel').dataset.state==='OFF'")
                assert not request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)['active']
                code, refused = api.request('POST', '/axx-api/agents/v1/sentinel/observe', {'conversation_id': cid, 'grant_id': gid})
                assert code == 400, refused
                journal = rt.event_hub.export_flight_recorder(cid)
                serialized = json.dumps(journal)
                assert 'EXCLUDED_9F07_SECRET' not in serialized and 'Verificado: lote 42' not in serialized
                assert not rt.sentinel.grants
                report.update(result='PASS_NATIVE_FIXTURE_UI_REAL_MODEL', observations=before_stop['observation_count'],
                    changes=before_stop['change_count'], event_count=len(journal['events']), revoked_submission='blocked',
                    page_errors=page_errors, source_hashes={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                        for name in ('backend/sentinel.py', 'backend/server.py', 'backend/agents/http_api.py',
                                     '1.AXX/scripts/sentinel.js', '1.AXX/Axx.html', 'scripts/fixtures/SentinelWindow.cs')})
        finally:
            report.setdefault('page_errors', locals().get('page_errors', [])[:10])
            stop_monitor.set()
            if monitor: monitor.join(2)
            if browser:
                try: browser.close()
                except Exception: pass
            if services: _stop_bound_server(*services)
            if adapter: adapter.close()
            child.terminate()
            child.wait(timeout=10)
            args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('result', 'model', 'change_detected_ms', 'response_ms', 'observations', 'changes')}))


if __name__ == '__main__': main()
