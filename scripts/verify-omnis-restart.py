"""Reopen a completed owned native acceptance runtime without replaying its effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous-receipt', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    old = json.loads(args.previous_receipt.read_text(encoding='utf-8'))
    assert old['result'] in ('PASS_NATIVE_HOST_VS01', 'PASS_NATIVE_I04_PARTIAL') and old['native_host']['data_isolated'] is True
    assert old['operational']['continuity']['result'] == 'PASS_NATIVE_IPC_REAL_LOCAL_ACT_HANDOFF'
    runtime = Path(old['runtime']).resolve()
    assert runtime.is_relative_to((ROOT / 'build/omnis').resolve())
    appdata = runtime / 'com.axx.omnis-acceptance/Axx'
    binary = ROOT / 'src-tauri/target/debug/Axx.exe'
    assert hashlib.sha256(binary.read_bytes()).hexdigest() == old['binary_sha256'], 'Different binary: do not reuse acceptance'
    expected = old['operational']['continuity']['receipt']['continuation']['after']
    assert expected['goal_verified'] is True
    cid, run_id = expected['origin_conversation_id'], expected['run_id']
    previous = json.loads((appdata / 'logs/native-runtime.json').read_text(encoding='utf-8'))
    def commands():
        with sqlite3.connect('file:' + (appdata / 'state.db').as_posix() + '?mode=ro', uri=True) as db:
            return db.execute('SELECT operation_id,state,result_json FROM command_runs ORDER BY operation_id').fetchall()
    before = commands()
    paths = [*ROOT.glob('backend/agents/*.py'), ROOT / 'backend/sentinel.py', ROOT / 'backend/goal_criteria.py',
        ROOT / 'backend/commands.py', ROOT / 'backend/actions/executor.py', ROOT / 'backend/memory/task_memory.py', Path(__file__)]
    fingerprints = lambda: {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    source = fingerprints()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    env = dict(os.environ, LOCALAPPDATA=str(runtime), AXX_DEV_SOURCE_BACKEND='1',
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f'--remote-debugging-port={port} --remote-debugging-address=127.0.0.1')
    env.pop('TAURI_CONFIG', None)
    report = {'result': 'FAIL', 'kind': 'REAL_NATIVE_RESTART_READ_ONLY_NO_EFFECT_REPLAY',
        'previous_receipt': str(args.previous_receipt), 'binary_sha256': old['binary_sha256'], 'source_hashes': source}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    host = subprocess.Popen([str(binary)], cwd=ROOT, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        ready = False
        for _ in range(160):
            assert host.poll() is None, 'Owned host exited during restart'
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=1) as response:
                    ready = any('Axx.html' in row.get('url', '') for row in json.load(response))
            except Exception: pass
            if ready: break
            time.sleep(.25)
        assert ready, 'Native main WebView did not navigate'
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(f'http://127.0.0.1:{port}', timeout=10000)
            page = next(p for c in browser.contexts for p in c.pages if 'Axx.html' in p.url)
            page.wait_for_function('()=>window.Axx?.chatWorkspace?.ready&&Axx.sentinel', timeout=60000)
            current = page.evaluate("()=>Axx.nativeInvoke('native_status')")
            assert current['backendReady'] and current['backendInstance'] != previous['backendInstance']
            assert Path(current['dataDirectory']).resolve() == appdata.resolve()
            assert host.pid != previous['pid']
            def request(method, path, body=None):
                return page.evaluate('''async a=>Promise.race([Axx.backendRequest(a.method,a.path,a.body),
                    new Promise((_,reject)=>setTimeout(()=>reject(new Error('Restart read deadline')),15000))])''',
                    {'method': method, 'path': path, 'body': body})
            audit = request('POST', '/axx-api/agents/v1/intelligence/audit', {'conversation_id': cid, 'run_id': run_id})
            assert audit['goal_verified'] and audit['goal_hash'] == expected['goal_hash'] and not audit['pending_task_ids']
            assert request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + cid)['active'] is False
            for _ in range(100):
                selected = request('GET', '/axx-api/agents/v1/intelligence/status?conversation_id=' + cid)['missions']
                if any(m['run_id'] == run_id and m['goal_verified'] for m in selected): break
                page.wait_for_timeout(250)
            else: raise AssertionError('Selected watch was not restored/reverified')
            assert commands() == before, 'Restart modified original command receipts'
            assert fingerprints() == source
            report.update(result='PASS_NATIVE_DURABLE_RESTART', goal_hash=audit['goal_hash'],
                host_pid_changed=True, backend_instance_changed=True, watch_restored=True,
                goal_verified_by_fresh_readback=True, sentinel_grants_restored=False,
                effects_dispatched=0, original_command_receipts_unchanged=True)
            browser.close()
    except Exception as exc:
        report['failure'] = type(exc).__name__ + ': ' + str(exc)[:1000]
        raise
    finally:
        if host.poll() is None: host.terminate()
        host.wait(10)
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(report['result'])


if __name__ == '__main__': main()
