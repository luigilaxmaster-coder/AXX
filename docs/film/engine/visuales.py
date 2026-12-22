"""README visuals: renders each scene of films/readme.js and saves a seamless animated WebP.
python visuales.py [index ...]   (0 hero, 1-6 cards, 7 forms, 8-18 guides)"""
import subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
film = Path(__file__).resolve().parents[1]; out = film.parent / 'images' / 'readme'; out.mkdir(parents=True, exist_ok=True)
CARD, WIDE, FULL = (1020, 1080, 510, 540), (1920, 760, 1440, 570), (1920, 1080, 1440, 810)
S = [('hero', WIDE), ('card-magic-pen', CARD), ('card-voice', CARD), ('card-acts', CARD), ('card-code-studio', CARD), ('card-notch', CARD), ('card-companion', CARD), ('forms', WIDE)] + [(f'guide-{n}', FULL) for n in ('tools', 'code-studio', 'acts', 'magic-pen', 'voice', 'notch', 'direct-chat', 'personalize', 'connections', 'design-lab', 'companion')]
FPS, LOOP, BLEND = 20, 100, 12
# Notch captures keep a transparent margin and the pen toolbar an empty tail: trim both once.
for q in (film / 'build' / 'plates-en').glob('u-*.png'):
    if q.stem[2:7] not in ('notch', 'music', 'direc', 'lapiz'): continue
    m = Image.open(q).convert('RGBA'); box = (0, 0, m.width, min(m.height, 150)) if q.stem == 'u-lapiz' else m.getchannel('A').point(lambda a: 255 if a > 235 else 0).getbbox()
    if box != (0, 0, *m.size): m.crop(box).save(q)
# English films: a silent three-shot preview for the README and a 720p copy with sound. python visuales.py film <name>
CUTS = {'12-the-signal': (2, 14, 18.8), '13-the-first-question': (6, 16, 22.4), '14-the-crew': (6, 14, 19), '15-twenty-four': (9, 13, 18), '16-anywhere': (2, 14.2, 18)}
if sys.argv[1:2] == ['film']:
    n = sys.argv[2]; src = film / 'salida' / f'{n}.mp4'; mp4 = film.parent / 'media' / 'films' / f'{n[3:]}.mp4'; mp4.parent.mkdir(parents=True, exist_ok=True)
    cut = ''.join(f'[0:v]trim={a}:{a + 2},setpts=PTS-STARTPTS[v{i}];' for i, a in enumerate(CUTS[n]))
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-threads', '3', '-i', str(src), '-filter_complex', cut + '[v0][v1][v2]concat=n=3,fps=12,scale=640:360:flags=lanczos', '-an', '-c:v', 'libwebp', '-lossless', '0', '-quality', '66', '-compression_level', '4', '-loop', '0', str(out / f'film-{n[3:]}.webp')], check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-threads', '3', '-i', str(src), '-vf', 'fps=30,scale=1280:720:flags=lanczos', '-c:v', 'libx264', '-preset', 'medium', '-crf', '25', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(mp4)], check=True)
    print(n, f"{(out / f'film-{n[3:]}.webp').stat().st_size / 1e6:.2f} MB", f'{mp4.stat().st_size / 1e6:.2f} MB'); sys.exit()
for i in map(int, sys.argv[1:] or range(len(S))):
    name, (cw, ch, w, h) = S[i]; seg = film / 'build' / f'{name}.mp4'
    subprocess.run(['node', str(film / 'engine' / 'render.cjs'), 'readme', '--range', f'{i * 6},{i * 6 + 5.7}', '--step', str(60 // FPS), '--out', str(seg)], check=True)
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(seg), '-vf', f'fps={FPS},crop={cw}:{ch},scale={w}:{h}:flags=lanczos', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(np.float32); assert len(f) >= LOOP + BLEND, len(f)
    # The tail melts into the opening frames, so the loop has no seam.
    for k in range(BLEND): a = (k + 1) / (BLEND + 1); f[k] = f[k] * a + f[LOOP + k] * (1 - a)
    fr = [Image.fromarray(x.round().astype(np.uint8)) for x in f[:LOOP]]; p = out / f'{name}.webp'
    fr[0].save(p, save_all=True, append_images=fr[1:], duration=1000 // FPS, loop=0, quality=74, method=4, minimize_size=False)
    print(name, f'{w}x{h}', len(fr), f'{p.stat().st_size / 1e6:.2f} MB')
