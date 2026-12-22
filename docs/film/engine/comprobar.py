"""Delivery check for finished films: streams, duration, loudness, narration clarity, black or frozen picture."""
import json, re, subprocess, sys, wave
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent)); names = sys.argv[1:]; sys.argv = ['audio.py', names[0]]
import audio as A
bad = 0
for n in names:
    d = json.loads((A.film / 'partituras.json').read_text(encoding='utf-8'))[n]['dur']; mp4 = A.film / 'salida' / f'{n}.mp4'
    st = {s['codec_type']: s for s in json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(mp4)], capture_output=True, text=True).stdout)['streams']}
    log = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(mp4), '-vf', 'scale=480:-1,blackdetect=d=0.5:pix_th=0.04,freezedetect=n=0.0003:d=1.2', '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    lufs, peak = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', log)[-1]), float(re.findall(r'Peak:\s+(-?[\d.]+) dBFS', log)[-1])
    with wave.open(str(A.build / f'{n}.wav')) as w: m = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, 2) / 32768
    v = A.voice(n, d); on = np.repeat(A.envelope(v) > .15, A.SR // 60); on = np.pad(on, (0, max(0, len(m) - len(on))))[:len(m)]
    band = lambda x: A.filt(A.filt(x, 'highpass', 300), 'lowpass', 3400)[on]; V, M = band(v[:, 0]), band(m[:, 0])
    k = A.SR // 10; r = len(V) // k * k; V, M = V[:r].reshape(-1, k), M[:r].reshape(-1, k)  # 100 ms windows, so limiter gain is not counted as bed
    g = (V * M).sum(1) / np.maximum((V * V).sum(1), 1e-9); clear = 10 * np.log10(((g[:, None] * V) ** 2).sum() / ((M - g[:, None] * V) ** 2).sum())
    ok = [st['video']['width'] == 1920 and st['video']['height'] == 1080 and st['video']['r_frame_rate'] == '60/1', st['audio']['codec_name'] == 'aac', abs(float(st['video']['duration']) - d) < .05, -15.2 < lufs < -13.2, peak < -.9, clear > 8, all(float(b) == 0 and float(e) < 1 for b, e in re.findall(r'black_start:([\d.]+) black_end:([\d.]+)', log)), 'freeze_start' not in log]
    bad += not all(ok); print('OK ' if all(ok) else 'MAL', n, f"{float(st['video']['duration']):.1f}s {lufs:.1f} LUFS pico {peak:.1f} voz/fondo {clear:.1f} dB {mp4.stat().st_size / 1e6:.0f} MB", ok if not all(ok) else '')
sys.exit(bad > 0)
