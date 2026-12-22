"""Original score, sound design and mix for one film. Everything except the narration is synthesized here.
python audio.py <film> [--env]   --env writes only the voice envelope the renderer needs."""
import json, re, subprocess, sys, wave
from pathlib import Path
import numpy as np
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt
SR = 48000
film = Path(__file__).resolve().parents[1]; build = film / 'build'
rng = np.random.default_rng(7)
mid = lambda m: 440 * 2 ** ((m - 69) / 12)
def filt(x, kind, f, order=2): return sosfilt(butter(order, f, kind, fs=SR, output='sos'), x, axis=0)
def env(n, a, r):
    e = np.ones(n); a = min(int(a * SR), n); r = min(int(r * SR), n)
    e[:a] = np.sin(np.linspace(0, np.pi / 2, a)) ** 2; e[n - r:] *= np.cos(np.linspace(0, np.pi / 2, r)) ** 2
    return e
def T(d): return np.arange(int(d * SR)) / SR
def saw(f, t, ph=0, top=14):
    return sum(np.sin(2 * np.pi * f * k * t + ph * k) / k for k in range(1, top + 1) if f * k < 9000)
def noise(d): return rng.standard_normal((int(d * SR), 2))
def pan(x, p): return np.stack([x * np.cos((p + 1) * np.pi / 4), x * np.sin((p + 1) * np.pi / 4)], 1)
def sweep(d, f0, f1, q=1.6):
    """Band-limited air: overlapping noise bands crossfaded along a frequency path."""
    n = noise(d); t = np.linspace(0, 1, len(n)); out = np.zeros_like(n); pos = t * 9
    for i in range(10):
        f = f0 * (f1 / f0) ** (i / 9); w = np.clip(1 - abs(pos - i), 0, 1)[:, None]
        if w.any(): out += filt(n, 'bandpass', [max(30, f / q), min(20000, f * q)]) * w
    return out
class Bus:
    def __init__(s, d): s.x = np.zeros((int(d * SR), 2))
    def add(s, t, y, g=1.0):
        if y.ndim == 1: y = np.stack([y, y], 1)
        i = int(round(t * SR)); j = max(0, -i); i = max(0, i); y = y[j:][:max(0, len(s.x) - i)]; s.x[i:i + len(y)] += y * g
def pad(notes, d, bright=1400, air=False):
    t = T(d); o = np.zeros((len(t), 2))
    for n in notes:
        for c in (0, 1):
            for det in (-.07, .05): o[:, c] += saw(mid(n + det * (1 if c else -1)), t, rng.random() * 6, 9) * .16
    o = filt(o, 'lowpass', bright); lfo = .82 + .18 * np.sin(2 * np.pi * .17 * t + 1)
    if air: o += filt(noise(d), 'bandpass', [2500, 7000]) * .010
    return o * (env(len(t), min(1.1, d * .35), min(1.3, d * .4)) * lfo)[:, None]
def bell(n, d=1.6, p=0, soft=1.0):
    t = T(d); f = mid(n); x = np.sin(2 * np.pi * f * t + soft * 1.7 * np.exp(-t * 7) * np.sin(2 * np.pi * f * 3.01 * t)) * np.exp(-t * 3.2)
    return pan((x + .3 * np.sin(4 * np.pi * f * t) * np.exp(-t * 6)) * env(len(t), .003, .1), p)
def keys(n, d=1.8, p=0):
    t = T(d); f = mid(n); x = sum(np.sin(2 * np.pi * f * k * (1 + .0003 * k * k) * t) * np.exp(-t * (1.6 + k * 1.1)) / k ** 1.4 for k in range(1, 8))
    return pan(x * env(len(t), .006, .15), p)
def pluck(n, d=.5, p=0, bright=2600):
    t = T(d); return pan(filt(saw(mid(n), t, 0, 16), 'lowpass', bright) * np.exp(-t * 9) * env(len(t), .002, .05), p)
def bass(n, d, grit=1.4):
    t = T(d); f = mid(n); return np.tanh((np.sin(2 * np.pi * f * t) + .35 * np.sin(4 * np.pi * f * t)) * grit) * env(len(t), .012, .09) * .7
def kick(hard=1.0):
    t = T(.42); return np.tanh(np.sin(2 * np.pi * (46 * t + 105 / 34 * (1 - np.exp(-34 * t)))) * 1.6 * hard) * np.exp(-t * 8.5) * env(len(t), .001, .08)
def hat(d=.06): return filt(noise(d), 'highpass', 8200) * np.exp(-T(d) * 70)[:, None] * .3
def clap():
    t = T(.28); e = np.exp(-t * 22) + sum(np.exp(-np.abs(t - k) * 500) * .6 for k in (.0, .011, .023)); return filt(noise(.28), 'bandpass', [900, 5200]) * e[:, None] * .35
# Sound effects. Each lands its accent exactly on its time; lead = seconds before it.
def fx(name):
    if name == 'impact':
        t = T(3.2); sub = np.sin(2 * np.pi * (31 * t + 70 / 6 * (1 - np.exp(-6 * t)))) * np.exp(-t * 1.5); x = np.stack([sub, sub], 1) * .95
        x += filt(noise(3.2), 'lowpass', 2600) * (np.exp(-t * 7) * .32)[:, None]; return x * env(len(t), .002, .6)[:, None], 0
    if name == 'boom':
        t = T(1.5); s = np.sin(2 * np.pi * (38 * t + 5 * (1 - np.exp(-11 * t)))) * np.exp(-t * 3.4); return np.stack([s, s], 1) * .8 * env(len(t), .002, .3)[:, None], 0
    if name in ('whoosh', 'whooshL'):
        d = .95; t = np.linspace(0, 1, int(d * SR)); e = np.exp(-((t - .62) / .17) ** 2); x = sweep(d, 260, 3400) * e[:, None]; m = np.linspace(-.8, .8, len(t)) * (-1 if name[-1] == 'L' else 1)
        return x * np.stack([np.sqrt(.5 - m / 2), np.sqrt(.5 + m / 2)], 1) * .75, .62 * d
    if name in ('riser', 'riserS'):
        d = 2.4 if name == 'riser' else 1.1; t = np.linspace(0, 1, int(d * SR)); ph = 2 * np.pi * np.cumsum(110 * 8 ** (t ** 1.6)) / SR
        return (sweep(d, 300, 7000) * .5 + np.stack([np.sin(ph), np.sin(ph * 1.006)], 1) * .10) * (t ** 2.4 * env(len(t), .01, .02))[:, None], d
    if name == 'shimmer':
        x = Bus(2.6); [x.add(i * .045, bell(m, 1.8, (i % 3 - 1) * .7), .13) for i, m in enumerate((84, 88, 91, 95, 96, 100, 103))]; return x.x, 0
    if name == 'tick':
        t = T(.05); return pan(np.sin(2 * np.pi * 2300 * t) * np.exp(-t * 130) * .22, 0) + filt(noise(.05), 'highpass', 5000) * np.exp(-t * 200)[:, None] * .12, 0
    if name == 'pop':
        t = T(.22); return pan(np.sin(2 * np.pi * (300 * t + 9 * (1 - np.exp(-26 * t)))) * np.exp(-t * 20) * .42, 0), 0
    if name == 'liquid':
        t = T(.6); f = 170 + 240 * np.exp(-t * 7) * (1 + .5 * np.sin(2 * np.pi * 11 * t)); s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 6.5) * env(len(t), .008, .1); return np.stack([s, np.roll(s, 160)], 1) * .5 + sweep(.6, 900, 300)[:len(t)] * (np.exp(-t * 7) * .22)[:, None], 0
    if name == 'pen':
        d = 1.1; t = T(d); e = env(len(t), .12, .35) * (.6 + .4 * np.sin(2 * np.pi * 3.1 * t) ** 2); return filt(noise(d), 'bandpass', [3200, 8200]) * (e * .13)[:, None], 0
    if name == 'type':
        x = Bus(1.5); [x.add(a + rng.random() * .03, filt(noise(.03), 'bandpass', [1800 + 900 * rng.random(), 6000]) * np.exp(-T(.03) * 190)[:, None], .34 + .15 * rng.random()) for a in np.arange(0, 1.4, .088)]; return x.x, 0
    if name == 'shutter':
        x = Bus(.3); [x.add(a, filt(noise(.05), 'bandpass', [1200, 7000]) * np.exp(-T(.05) * 110)[:, None], .7) for a in (0, .085)]; return x.x, 0
    if name == 'down':
        d = 1.2; t = np.linspace(0, 1, int(d * SR)); return sweep(d, 5200, 160) * ((1 - t) ** 1.7 * .55 * env(len(t), .01, .1))[:, None], 0
    if name == 'braam':
        d = 3.4; t = T(d); x = np.zeros((len(t), 2))
        for c in (0, 1):
            for n, g in ((26, 1), (38, .8), (45, .35), (50, .3)): x[:, c] += g * saw(mid(n + (.06 if c else -.05)), t, c * 2, 22)
        dark = filt(x, 'lowpass', 260); open_ = filt(x, 'lowpass', 1500); k = np.exp(-((t - .35) / .8) ** 2)[:, None]
        return np.tanh((dark * .8 + open_ * k * .7) * .8) * (env(len(t), .05, 1.6) * np.exp(-t * .55))[:, None] * .75, 0
    if name == 'taiko': return taiko(1.2), 0
    if name == 'anvil':
        t = T(2.4); s = sum(np.sin(2 * np.pi * 610 * k * t + k) * np.exp(-t * (2.2 + k * 1.5)) / k ** .7 for k in (1, 2.76, 4.1, 5.4, 8.93)); return pan(s * env(len(t), .001, .3) * .16, .15) + filt(noise(2.4), 'highpass', 3500) * (np.exp(-t * 30) * .35)[:, None], 0
    if name == 'heart':
        x = Bus(1.4); [x.add(a, np.sin(2 * np.pi * 44 * T(.35)) * np.exp(-T(.35) * 13), g) for a, g in ((0, 1), (.27, .7))]; return x.x, 0
    if name == 'thunder':
        d = 4.5; t = T(d); r = np.interp(t, np.arange(0, d + .2, .11), rng.random(int((d + .2) / .11) + 1)); return filt(noise(d), 'lowpass', 170) * (r * np.exp(-t * .8) * env(len(t), .02, 1.5) * 2.6)[:, None] + filt(noise(d), 'bandpass', [300, 1800]) * (np.exp(-t * 6) * .16)[:, None], 0
    if name == 'knock':
        x = Bus(1.6); [x.add(a, filt(noise(.3), 'bandpass', [90, 700]) * np.exp(-T(.3) * 26)[:, None] + (np.sin(2 * np.pi * 82 * T(.3)) * np.exp(-T(.3) * 16))[:, None], .9) for a in (0, .38, .76)]; return x.x, 0
    if name == 'stone':
        d = 3.2; t = T(d); g = .5 + .5 * np.interp(t, np.arange(0, d + .1, .035), rng.random(int((d + .1) / .035) + 1)); return filt(noise(d), 'bandpass', [50, 420]) * (g * env(len(t), .4, .9) * 1.1)[:, None], 0
    raise KeyError(name)
def taiko(hard=1.0):
    t = T(1.1); s = np.tanh(np.sin(2 * np.pi * (54 * t + 40 / 26 * (1 - np.exp(-26 * t)))) * 1.8 * hard) * np.exp(-t * 4.6); return np.stack([s, s], 1) * .8 * env(len(t), .001, .2)[:, None] + filt(noise(1.1), 'bandpass', [120, 1400]) * (np.exp(-t * 32) * .5)[:, None]
def spiccato(n, d=.5, p=0):
    t = T(d); x = sum(saw(mid(n + k), t, k * 40, 12) for k in (-.06, 0, .07)) / 2; return pan(filt(x, 'lowpass', 2300) * np.exp(-t * 6) * env(len(t), .014, .12), p)
def ambience(kind, d):
    """Continuous location sound."""
    t = T(d); n = noise(d); slow = lambda f, ph=0: .5 + .5 * np.sin(2 * np.pi * f * t + ph + 1.3 * np.sin(2 * np.pi * f * .37 * t))
    def grains(rate, make, g):
        b = Bus(d); [b.add(a, make(), g * rng.random() ** 2) for a in rng.random(int(d * rate)) * d]; return b.x
    if kind == 'lluvia': return filt(n, 'bandpass', [900, 9000]) * .035 + filt(n, 'lowpass', 220) * .10 + grains(26, lambda: pan(np.sin(2 * np.pi * (900 + 2600 * rng.random()) * T(.03)) * np.exp(-T(.03) * 160), rng.random() * 2 - 1), .10)
    if kind == 'viento': return filt(n, 'bandpass', [140, 620]) * (.05 + .13 * slow(.11) ** 2)[:, None] + filt(n, 'bandpass', [900, 2600]) * (.022 * slow(.17, 2) ** 3)[:, None]
    if kind == 'fuego': return filt(n, 'bandpass', [60, 420]) * (.09 + .05 * slow(.9))[:, None] + grains(16, lambda: filt(noise(.02), 'highpass', 1500) * np.exp(-T(.02) * 300)[:, None], .5)
    if kind == 'mar':
        b = Bus(d); [b.add(a, pan(np.sin(2 * np.pi * np.cumsum(190 + 70 * np.sin(np.linspace(0, 4, int(2.6 * SR))) + 50 * rng.random()) / SR) * env(int(2.6 * SR), .9, 1.2), rng.random() - .5), .05) for a in np.arange(3, d - 3, 6.3)]; return b.x + filt(n, 'lowpass', 130) * (.16 + .12 * slow(.13))[:, None]
    if kind == 'cueva': return filt(n, 'lowpass', 160) * .10 + grains(.9, lambda: pan(np.sin(2 * np.pi * np.cumsum(np.linspace(900, 1700, int(.07 * SR))) / SR) * np.exp(-T(.07) * 50), rng.random() - .5), .30)
    if kind == 'carretera': return filt(n, 'lowpass', 190) * .22 + filt(n, 'bandpass', [400, 1500]) * (.02 + .02 * slow(.35))[:, None]
    raise KeyError(kind)
def master(x, target=-14.2, peak=-1.8):
    from math import log10
    tmp = build / 'mix.tmp';
    def loud(y, tag):
        p = build / f'{tag}.wav'; save(p, y); r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(p), '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr; p.unlink()
        return float(re.findall(r'I:\s+(-?[\d.]+) LUFS', r)[-1]), float(re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r)[-1])
    def limit(y):
        c = 10 ** (peak / 20); from scipy.ndimage import minimum_filter1d, uniform_filter1d
        g = np.minimum(1, c / np.maximum(np.abs(y).max(1), 1e-9)); n = int(.005 * SR); g = uniform_filter1d(minimum_filter1d(g, 2 * n), n); return y * g[:, None]
    tag = 'tmp-' + sys.argv[1]; y = x / max(1e-9, np.abs(x).max()) * .5
    for _ in range(4):
        i, _p = loud(limit(y), tag); y = y * 10 ** ((target - i) / 20)
    y = limit(y); return y, loud(y, tag)
def save(p, y):
    with wave.open(str(p), 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(y, -1, 1) * 32767).astype('<i2').tobytes())
def voice(name, d):
    b = Bus(d)
    for key, _, _, at in json.loads((film / 'guion.json').read_text(encoding='utf-8'))[name]['voz']:
        with wave.open(str(build / 'voz' / f'{name}-{key}.wav')) as w: x = np.frombuffer(w.readframes(w.getnframes()), '<i2') / 32768; r = w.getframerate()
        x = filt(resample_poly(x, SR // 150, r // 150), 'highpass', 75); lo = filt(x, 'lowpass', 240); hi = filt(x, 'highpass', 3000); x = x + lo * .35 + hi * .25
        e = np.sqrt(np.maximum(filt(x ** 2, 'lowpass', 12, 1), 1e-9)); x = x * (np.maximum(e, .05) / .12) ** -.38
        b.add(at, x * .085 / np.sqrt((x[e > .02] ** 2).mean()))  # every line lands at the same level
    return b.x
def captions(name):
    item = json.loads((film / 'guion.json').read_text(encoding='utf-8'))[name]; out = []
    if 'narrador' not in item: return out
    for key, text, _, at in item['voz']:
        with wave.open(str(build / 'voz' / f'{name}-{key}.wav')) as w: out.append([at, round(at + w.getnframes() / w.getframerate(), 2), text])
    return out
def envelope(v):
    n = SR // 60; m = np.abs(v[:, 0]); m = m[:len(m) // n * n].reshape(-1, n).max(1); k = np.array([.1, .2, .4, .2, .1]); return np.clip(np.convolve(m, k, 'same') / max(.05, np.quantile(m[m > .02], .93)), 0, 1)
def score(s, d):
    dry, wet, low, drums = Bus(d), Bus(d), Bus(d), Bus(d); beat = 60 / s['bpm']; bar = beat * s.get('meter', 4); kicks = []
    has = lambda name, t: any(a - 1e-3 <= t < b - 1e-3 for a, b in s['on'].get(name, []))
    first = -int(np.ceil(s.get('zero', 0) / bar)); n = first
    while s.get('zero', 0) + n * bar < d:
        t0 = s.get('zero', 0) + n * bar; ch = s['chords'][n % len(s['chords'])]; root = ch[0]; tones = [root + 12 + i for i in ch[1]]
        if has('pad', max(0, t0) + .01) or has('pad', t0 + bar / 2): wet.add(t0 - .2, pad(tones, bar + .9, s.get('bright', 1300), True), s.get('pad', .30)); dry.add(t0 - .2, pad([root, root + 7], bar + .7, 500), .22)
        if has('bass', t0 + .01):
            for q, l in s.get('bassline', [(0, 3.7)]): low.add(t0 + q * beat, bass(root - 12 if root > 40 else root, l * beat, s.get('grit', 1.4)), .42)
        for q in np.arange(0, s.get('meter', 4), .25):
            t = t0 + q * beat + (beat * s.get('swing', 0) if round(q * 4) % 2 else 0); h = int(round(q * 4))
            if h % 4 == 0 and has('kick', t) and h // 4 in s.get('kicks', (0, 1, 2, 3)): drums.add(t, taiko(s.get('hard', 1)) if s.get('taiko') else kick(s.get('hard', 1)), .62); kicks.append(t)
            if h in s.get('claps', (4, 12)) and has('clap', t): drums.add(t, clap(), .55); wet.add(t, clap(), .13)
            if has('hat', t) and h % s.get('hats', 2) == s.get('hatoff', 0): drums.add(t, hat(.05 + .05 * (h % 4 == 2)), .55 * (.6 + .4 * ((h * 7) % 3) / 2))
            if has('arp', t) and h in s.get('steps', range(0, 16, 2)):
                k = (n * 5 + h) if s.get('walk') else h; tone = tones[(k * 3 // 2) % len(tones)] + 12 * ((k // 3) % 2) + s.get('oct', 0); y = {'bell': bell, 'keys': keys, 'pluck': pluck, 'strings': spiccato}[s.get('lead', 'bell')](tone, p=((h * 5) % 7 - 3) / 5); g = s.get('arp', .13) * (.75 + .25 * (h % 4 == 0)); dry.add(t, y, g * .55); wet.add(t, y, g)
        n += 1
    return dry.x, wet.x, low.x, drums.x, kicks
def main():
    name = sys.argv[1]; s = json.loads((film / 'partituras.json').read_text(encoding='utf-8'))[name]
    if '--env' in sys.argv:
        d = s['dur']; e = envelope(voice(name, d)); (build / f'{name}.json').write_text(json.dumps({'env': [round(float(x), 3) for x in e], 'captions': captions(name)}, ensure_ascii=False), encoding='utf-8'); return print(name, 'voz', len(e))
    info = json.loads((build / f'{name}.sfx.json').read_text()); d = info['duration']; assert abs(d - s['dur']) < .01, 'duración distinta'
    v = voice(name, d); dry, wet, low, drums, kicks = score(s, d); f = Bus(d); fw = Bus(d)
    for t, n, *g in info['sfx']:
        y, lead = fx(n); g = g[0] if g else 1; f.add(t - lead, y, g * .55); fw.add(t - lead, y, g * .22)
    if s.get('amb'): fw.add(0, ambience(s['amb'], d), s.get('ambg', .5)); f.add(0, ambience(s['amb'], d), s.get('ambg', .5) * .6)
    t = np.arange(len(v)) / SR; duck = np.ones(len(v))
    for k in kicks: i = int(k * SR); m = min(int(.3 * SR), len(v) - i); duck[i:i + m] = np.minimum(duck[i:i + m], 1 - .5 * np.exp(-np.arange(m) / SR * 13))
    tail = float(s.get('room', 2.6)); ir = noise(tail) * np.exp(-T(tail) * 6.9 / tail)[:, None]; ir = filt(filt(ir, 'lowpass', 6500), 'highpass', 180); ir /= np.sqrt((ir ** 2).sum())
    room = lambda x: np.stack([fftconvolve(x[:, c], ir[:, c])[:len(x)] for c in (0, 1)], 1)
    ve = np.repeat(envelope(v), SR // 60); ve = np.pad(ve, (0, max(0, len(v) - len(ve))))[:len(v)]; ve = np.concatenate([ve[int(.18 * SR):], np.zeros(int(.18 * SR))])  # the bed makes room just before he speaks
    talk = 1 - .66 * np.clip(filt(np.maximum(ve > .08, 0).astype(float), 'lowpass', 2.2, 1), 0, 1)
    music = ((dry + room(wet) * .85 + wet * .5) * duck[:, None] + low * duck[:, None] + drums) * talk[:, None] * s.get('level', 1)
    # Leave the speech band to the narrator: the bed dips there, not only in level.
    carve = np.clip((1 - talk) / .66, 0, 1)[:, None]; bed = music * .60; bed -= filt(bed, 'bandpass', [500, 3600]) * .55 * carve
    mix = bed + (f.x + room(fw.x)) * (1 - .55 * carve) + v * s.get('voz', 1.7) + room(v * .07)
    mix *= np.clip(np.minimum(t / .03, (d - t) / .55), 0, 1)[:, None]
    y, (i, p) = master(filt(mix, 'highpass', 26)); save(build / f'{name}.wav', y); print(f'{name} {d:.2f}s {i:.1f} LUFS pico {p:.1f} dBTP')
    out = film / 'salida'; out.mkdir(exist_ok=True)
    if (build / f'{name}.silent.mp4').exists():
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(build / f'{name}.silent.mp4'), '-i', str(build / f'{name}.wav'), '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-maxrate', '24M', '-bufsize', '48M', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '256k', '-movflags', '+faststart', '-shortest', '-metadata', 'title=' + json.loads((film / 'guion.json').read_text(encoding='utf-8'))[name]['titulo'], str(out / f'{name}.mp4')], check=True)
if __name__ == '__main__': main()
