"""Record a new video of the installed AXX 0.36.0 WebView2 renderer via CDP screencast.

The Windows interactive session may be locked, which prevents OS desktop
capture (gdigrab shows only the lock screen). Page.startScreencast captures
the real installed WebView2 compositor instead; scope is stated in the receipt.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('build/presence-0.36.0-recording')
OUT.mkdir(parents=True, exist_ok=True)
FRAMES = OUT / 'frames'
if FRAMES.exists():
    shutil.rmtree(FRAMES)
FRAMES.mkdir()

steps = []
errors = []
frames = 0


def main():
    global frames
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp('http://127.0.0.1:9224')
        page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
        page.set_default_timeout(12000)
        page.wait_for_function('() => !!window.Axx?.chatWorkspace?.ready', timeout=90000)
        page.on('pageerror', lambda e: errors.append(str(e)))
        cdp = page.context.new_cdp_session(page)
        started = time.time()

        def on_frame(params):
            global frames
            data = base64.b64decode(params['data'])
            if data[:2] == b'\xff\xd8':
                (FRAMES / f'frame-{frames:05d}.jpg').write_bytes(data)
                frames += 1
            try:
                cdp.send('Page.screencastFrameAck', {'sessionId': params['sessionId']})
            except Exception:
                pass

        cdp.on('Page.screencastFrame', on_frame)
        cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': 82, 'maxWidth': 1536, 'maxHeight': 816, 'everyNthFrame': 1})
        original = page.evaluate("() => ({theme: Axx.interfaceTheme?.value || 'dark', view: Axx.companion?.dock?.selected || '', chat: Axx.chatWorkspace?.active?.id || ''})")
        sequence = [
            ('chat', None), ('acts', None), ('ai', None), ('files', None),
            ('codestudio', None), ('magicpen', None), ('personalize', 'light'),
            ('personalize', 'dark'), ('settings', None), ('chat', None),
        ]
        try:
            for feature, theme in sequence:
                t0 = time.time()
                try:
                    if theme:
                        page.evaluate("t => Axx.interfaceTheme.apply(t)", theme)
                        page.wait_for_timeout(350)
                    page.evaluate("id => Axx.companion.openFeature(id)", feature)
                    steps.append({'feature': feature, 'theme': theme, 'at': round(t0 - started, 2)})
                except Exception as exc:
                    steps.append({'feature': feature, 'error': str(exc)[:160]})
                page.wait_for_timeout(2300)
            try:
                page.evaluate("() => { if (Axx.freefallLive?.openAuthorizationCenter) Axx.freefallLive.openAuthorizationCenter(); }")
                steps.append({'surface': 'authorization_center', 'at': round(time.time() - started, 2)})
                page.wait_for_timeout(2600)
                page.evaluate("() => { const b=document.querySelector('.ffl-close,#ffl-close'); if(b) b.click(); else document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})); }")
                page.wait_for_timeout(500)
            except Exception as exc:
                steps.append({'surface': 'authorization_center', 'error': str(exc)[:160]})
            try:
                page.evaluate("() => Axx.liveUiBridge.openDesignLab()")
                steps.append({'surface': 'design_lab', 'at': round(time.time() - started, 2)})
                page.wait_for_timeout(3200)
                page.evaluate("() => { const b=document.getElementById('dl-cancel'); if(b) b.click(); }")
                page.wait_for_timeout(700)
            except Exception as exc:
                steps.append({'surface': 'design_lab', 'error': str(exc)[:160]})
            page.wait_for_timeout(1200)
        finally:
            try:
                page.evaluate("o => { Axx.interfaceTheme.apply(o.theme); if(o.view) Axx.companion.openFeature(o.view); }", original)
            except Exception:
                pass
            try:
                cdp.send('Page.stopScreencast')
            except Exception:
                pass
            browser.close()
        elapsed = round(time.time() - started, 2)

    fps = max(4, min(12, round(frames / max(1.0, elapsed)))) if frames else 8
    mp4 = OUT / 'installed-renderer-screencast.mp4'
    ffmpeg = shutil.which('ffmpeg')
    encode = None
    if frames and ffmpeg:
        cmd = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-framerate', str(fps), '-i', str(FRAMES / 'frame-%05d.jpg'),
               '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
               '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-y', str(mp4)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        encode = {'exit_code': proc.returncode, 'stderr': proc.stderr[-400:]}
    probe = None
    ffprobe = shutil.which('ffprobe')
    if mp4.is_file() and ffprobe:
        out = subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                                       '-show_entries', 'stream=codec_name,width,height,nb_read_frames,r_frame_rate',
                                       '-show_entries', 'format=duration,size', '-of', 'json', str(mp4)], text=True)
        probe = json.loads(out)
    receipt = {
        'kind': 'INSTALLED_RENDERER_SCREENCAST_036',
        'version': '0.36.0',
        'scope': 'WebView2 CDP Page.startScreencast of the installed Axx.exe renderer (isolated profile); not OS desktop capture because the interactive Windows session was locked.',
        'recording_path': str(mp4).replace('\\', '/'),
        'recording_sha256': hashlib.sha256(mp4.read_bytes()).hexdigest() if mp4.is_file() else None,
        'recording_bytes': mp4.stat().st_size if mp4.is_file() else 0,
        'frames': frames,
        'driver_elapsed_sec': elapsed,
        'encode_fps': fps,
        'encode': encode,
        'ffprobe': probe,
        'steps': steps,
        'page_errors': errors,
        'completed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    ok = bool(mp4.is_file() and frames >= 20 and probe and int(((probe.get('streams') or [{}])[0]).get('nb_read_frames') or 0) >= 20 and not errors)
    receipt['result'] = 'PASS' if ok else 'FAIL'
    (OUT / 'SCREENCAST_RECEIPT.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: receipt[k] for k in ('result', 'frames', 'driver_elapsed_sec', 'encode_fps', 'recording_bytes', 'recording_sha256')}, ensure_ascii=False))
    if probe:
        st = (probe.get('streams') or [{}])[0]
        print('probe', st.get('codec_name'), st.get('width'), st.get('height'), st.get('nb_read_frames'), 'duration', (probe.get('format') or {}).get('duration'))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
