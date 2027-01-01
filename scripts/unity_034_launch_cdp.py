"""Stop installed AXX and relaunch it with WebView2 CDP 9235 for performance measurement.

Usage: python -X utf8 scripts/unity_034_launch_cdp.py
Then:  python -X utf8 scripts/measure-installed-performance.py --output build/unity-0.34.0-acceptance/performance.json --port 9235
"""
from __future__ import annotations
import json, os, subprocess, sys, tempfile, time, uuid, urllib.request
from pathlib import Path
import psutil

EXE = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Axx' / 'Axx.exe'
PORT = 9235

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
        try: children.extend(p.children(recursive=True))
        except Exception: pass
    for p in children + targets:
        try: p.terminate()
        except Exception: pass
    _, alive = psutil.wait_procs(children + targets, timeout=6)
    for p in alive:
        try: p.kill()
        except Exception: pass
    time.sleep(0.8)

def main():
    stop_installed()
    session = Path(tempfile.gettempdir()) / f'unity034-perf-{uuid.uuid4().hex[:8]}.json'
    env = os.environ.copy()
    env['AXX_OWNER_SESSION_FILE'] = str(session)
    env['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={PORT} --remote-allow-origins=*'
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env, creationflags=flags,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/json/version', timeout=2) as response:
                if response.status == 200:
                    doc = json.loads(session.read_text(encoding='utf-8')) if session.is_file() else {}
                    print(json.dumps({'launched': True, 'pid': proc.pid, 'port': PORT,
                                      'session': str(session), 'backend_port': doc.get('port')}), flush=True)
                    return 0
        except Exception:
            pass
        if proc.poll() is not None:
            raise SystemExit(f'Axx exited {proc.returncode}')
        time.sleep(0.5)
    raise SystemExit('CDP did not become available')

if __name__ == '__main__':
    raise SystemExit(main())
