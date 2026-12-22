"""Real host, real WebView2, real overlay, live Open-Meteo. Isolated identifier; the installed Axx is untouched."""
import json, os, subprocess, sys, time, ctypes, hashlib
from ctypes import wintypes as w
from playwright.sync_api import sync_playwright
u = ctypes.windll.user32
exe, out = os.path.abspath(sys.argv[1]), sys.argv[2]
def windows(pid):
    found = []
    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(h, _):
        p = w.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p)); n = ctypes.create_unicode_buffer(128); u.GetClassNameW(h, n, 128)
        if p.value == pid and u.IsWindowVisible(h): found.append((n.value, u.GetWindowLongW(h, -20) & 0xffffffff))
        return True
    u.EnumWindows(each, 0); return found
env = {**os.environ, 'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS': '--remote-debugging-port=9377'}
r = {'exe_sha256': hashlib.sha256(open(exe, 'rb').read()).hexdigest()}
app = subprocess.Popen([exe], env=env)
try:
    with sync_playwright() as p:
        for _ in range(60):
            try: b = p.chromium.connect_over_cdp('http://127.0.0.1:9377', timeout=3000); break
            except Exception: time.sleep(.5)
        pages = [x for c in b.contexts for x in c.pages]
        page = next(x for x in pages if x.evaluate('Boolean(window.Axx)'))
        page.wait_for_function('()=>window.Axx?.atmosphere?.settings', timeout=30000)
        js = page.evaluate
        call = lambda n, a=None: js('([n,a])=>window.__TAURI__.core.invoke(n,a||undefined)', [n, a])
        def until(test, limit=15):
            t = time.time()
            while time.time() - t < limit:
                s = call('nimbus_get')
                if test(s): return s, round(time.time() - t, 2)
                time.sleep(.1)
            raise SystemExit('timeout: ' + json.dumps(call('nimbus_get')['status'])[:600])
        s = call('nimbus_get'); r['default'] = {k: s['settings'][k] for k in ('enabled','capture_desktop','audio','voice','flashes','history_opt_in')}
        before = windows(app.pid); r['windows_idle'] = before
        try: call('nimbus_play', {'request': {'scene': 'rain'}}); r['play_while_disabled'] = 'ACCEPTED'
        except Exception as e: r['play_while_disabled'] = 'rejected: ' + str(e).splitlines()[0][-120:]
        js('Axx.atmosphere.open()'); page.wait_for_timeout(700)
        page.locator('#nb-enabled').check()
        page.wait_for_function('()=>Axx.atmosphere.settings.enabled')
        # The user must not lose the foreground when a scene starts.
        js("document.querySelector('[data-scene=rain]').click()")
        s, dt = until(lambda s: s['status']['state'] == 'playing'); r['play_seconds'] = dt
        time.sleep(4); r['overlay'] = [x for x in windows(app.pid) if x not in before]
        page.wait_for_function("()=>document.querySelector('#nb-state').textContent.includes('Lluvia')")
        r['ui_event'] = page.locator('#nb-state').inner_text()
        r['notch'] = js('Axx.notchProjections.collectAtmosphereProjection(Axx,Date.now())?.title')
        time.sleep(4); r['stats'] = call('nimbus_get')['status']['stats']
        t = time.perf_counter(); js("document.querySelector('#nb-stop').click()"); s, _ = until(lambda s: s['status']['state'] in ('idle',)); r['stop_to_idle_ms_with_ipc_polling'] = round((time.perf_counter()-t)*1000)
        time.sleep(.3); r['windows_after_stop_equal_idle'] = len(windows(app.pid)) == len(before)
        # Live provider, public reference city.
        page.locator('#nb-place').fill('Madrid'); page.locator('#nb-place-form button').click()
        page.locator('#nb-places button').first.wait_for(timeout=20000); page.locator('#nb-places button').first.click()
        s, dt = until(lambda s: s['status']['weather'] is not None, 25); wx = s['status']['weather']
        r['weather'] = {'seconds': dt, 'age_minutes': round((time.time()-wx['valid_at_utc'])/60, 1), 'code': wx['weather_code'], 'temperature_c': wx['temperature_c'], 'timezone': wx['timezone'], 'hours': len(wx['hourly']), 'scene': s['status']['weather_scene'], 'stale': s['status']['weather_stale']}
        page.wait_for_timeout(500); r['weather_ui'] = page.locator('#nb-weather').inner_text()
        js("document.querySelector('#nb-auto').click()"); s, _ = until(lambda s: s['status']['state'] == 'playing'); r['auto_scene'] = s['status']['scene']
        call('nimbus_stop'); until(lambda s: s['status']['state'] == 'idle')
        page.screenshot(path=os.path.join(os.path.dirname(out), 'host-panel.png'))
finally:
    app.terminate(); app.wait(10)
    json.dump(r, open(out, 'w', encoding='utf8'), indent=1, ensure_ascii=False); print(json.dumps(r, indent=1, ensure_ascii=False))
