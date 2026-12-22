/**
 * AXX Resonance · identidad sonora original de AXX.
 *
 * Extiende la autoridad sonora existente (Axx.SIGNALS, Axx.synthesizeSignal y
 * Axx.AudioManager); no crea un segundo motor ni otra preferencia.
 *  - Síntesis modal determinista: parciales inarmónicos con decaimientos
 *    propios, ataque de mazo suave, aire filtrado y un espacio estéreo corto.
 *    Todo se renderiza una vez a PCM y se reutiliza: en reposo no hay nodos,
 *    osciladores ni temporizadores activos.
 *  - Una tonalidad común (pentatónica mayor sobre Sol) para que todas las
 *    señales suenen como una familia y nunca choquen entre sí.
 *  - Paletas (presets) que cambian el material, no la semántica del evento.
 *  - cue(evento) traduce eventos reales del producto al bus de interacción
 *    existente (companion.emit → InteractionOrchestrator → presentEvent →
 *    AudioManager), que ya aplica consentimiento, silencio, captura y voz.
 * Sin muestras externas ni recursos de terceros.
 */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else if (root && root.Axx) api.install(root.Axx, root);
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const ROOT_HZ = 196; // Sol 3: cálido, deja espacio a la voz.
  const PENTATONIC = [0, 2, 4, 7, 9];
  const MAX_SECONDS = 1.25;

  /** Materiales. ratios/amps/decays describen los modos de vibración. */
  const BODIES = {
    bowl: { ratios: [1, 2.76, 5.40, 8.93], amps: [1, .34, .13, .05], decays: [3.4, 7.5, 13, 20] },
    mallet: { ratios: [1, 3.93, 9.54], amps: [1, .22, .06], decays: [9, 24, 44] },
    pluck: { ratios: [1, 2, 3.01], amps: [1, .16, .05], decays: [15, 32, 55] }
  };

  /** Presets de Design Studio. Cambian el material; el significado no cambia. */
  const PALETTES = {
    obsidian: { label: 'Obsidiana', description: 'Vidrio oscuro, grave y cálido.', body: 'bowl', tilt: .72, brightness: 3800, decay: 1, pitch: 0, air: .8, space: .16, width: .6, attack: .004 },
    crystal: { label: 'Cristal', description: 'Más brillante y abierto, con cola larga.', body: 'bowl', tilt: 1.15, brightness: 6800, decay: 1.2, pitch: 5, air: .5, space: .22, width: .8, attack: .002 },
    soft: { label: 'Zen suave', description: 'Madera mate, ataque redondo.', body: 'mallet', tilt: .8, brightness: 2400, decay: .9, pitch: -5, air: 1, space: .2, width: .5, attack: .007 },
    tactile: { label: 'Táctil mínimo', description: 'Toques secos y breves para trabajar en foco.', body: 'pluck', tilt: .9, brightness: 5200, decay: .6, pitch: 7, air: .25, space: .05, width: .25, attack: .0015 }
  };
  const DEFAULT_PALETTE = 'obsidian';

  /**
   * Cada señal: notas [tiempo s, grado de la escala, velocidad], duración del
   * gesto, y textura opcional. `channel` solo existe en las señales nuevas para
   * no alterar el enrutamiento de las 21 señales originales.
   * textures: drop (caída de afinación breve), glide (deslizamiento), dull
   * (más mate, para errores), air (soplo filtrado), space (más reverberación),
   * short (decaimiento más rápido).
   */
  const CUES = {
    // Señales originales, re-sintetizadas con el nuevo material.
    call: { label: 'Invocación', duration: .38, notes: [[0, 0, .8], [.06, 2, .6], [.12, 4, .5]], air: .45 },
    dock1: { label: 'Primera apertura · gota', duration: .13, notes: [[0, 3, .7]], drop: 1, short: .7 },
    dock2: { label: 'Segunda apertura · vidrio y aire', duration: .2, notes: [[0, 4, .6], [.035, 6, .45]], air: .6 },
    dock3: { label: 'Tercera apertura · resonancia abierta', duration: .28, notes: [[0, 5, .6], [.06, 7, .5]], space: 1.4 },
    back: { label: 'Volver un nivel', duration: .16, notes: [[0, 4, .6], [.05, 2, .45]], short: .8 },
    pin: { label: 'Fijar', duration: .09, notes: [[0, 8, .55], [.022, 10, .35]], short: .45 },
    settle: { label: 'Soltar', duration: .15, notes: [[0, 1, .7]], drop: 1, short: .7 },
    click: { label: 'Seleccionar', duration: .08, notes: [[0, 9, .45]], short: .35 },
    listening: { label: 'Captura iniciada', duration: .26, notes: [[0, 5, .55], [.09, 7, .5]] },
    'audio-stop': { label: 'Captura detenida', duration: .22, notes: [[0, 7, .5], [.09, 5, .45]] },
    thinking: { label: 'Inicio de espera', duration: .19, notes: [[0, 4, .4]], air: .3 },
    processing: { label: 'Trabajo iniciado', duration: .24, notes: [[0, 0, .6], [.05, 4, .45]] },
    focus: { label: 'Concentración', duration: .36, notes: [[0, 2, .5], [.07, 4, .45], [.13, 7, .4]] },
    approval: { label: 'Espera tu autorización', duration: .34, notes: [[0, 5, .6], [.16, 5, .55]] },
    paused: { label: 'Pausar', duration: .17, notes: [[0, 3, .5]], short: .6 },
    resume: { label: 'Reanudar', duration: .2, notes: [[0, 3, .45], [.05, 5, .45]], air: .4 },
    success: { label: 'Completado', duration: .43, notes: [[0, 5, .6], [.08, 7, .55], [.16, 10, .5]] },
    error: { label: 'No completado', duration: .32, notes: [[0, 3, .6], [.12, 2, .55]], dull: 1 },
    cancel: { label: 'Cancelado', duration: .23, notes: [[0, 2, .5]], glide: -2, air: .35 },
    notification: { label: 'Nueva actividad', duration: .21, notes: [[0, 7, .5], [.07, 9, .35]] },
    transform: { label: 'Cambio de materia', duration: .3, notes: [[0, 1, .5], [.1, 3, .4]], air: .8 },
    // Señales nuevas de PROJECT RESONANCE.
    sleep: { label: 'Desactivación', channel: 'state', duration: .32, notes: [[0, 4, .55], [.07, 2, .45], [.14, 0, .4]], air: .35 },
    'notch-open': { label: 'Notch · abrir', channel: 'ui', duration: .14, notes: [[0, 6, .45], [.03, 8, .35]], air: .5, short: .8 },
    'notch-close': { label: 'Notch · cerrar', channel: 'ui', duration: .14, notes: [[0, 8, .4], [.03, 6, .35]], air: .4, short: .8 },
    'pen-open': { label: 'Magic Pen · inicio', channel: 'state', duration: .24, notes: [[0, 7, .5], [.05, 9, .4], [.1, 11, .35]] },
    'pen-close': { label: 'Magic Pen · salida', channel: 'state', duration: .18, notes: [[0, 9, .4], [.06, 7, .35]], short: .8 },
    'pen-result': { label: 'Magic Pen · resultado', channel: 'notification', duration: .3, notes: [[0, 7, .5], [.09, 10, .5]] },
    'live-start': { label: 'LIVE · entrar', channel: 'state', duration: .42, notes: [[0, 0, .6], [.08, 4, .5], [.16, 7, .45], [.24, 9, .4]], air: .6, space: 1.3 },
    'live-end': { label: 'LIVE · salir', channel: 'state', duration: .34, notes: [[0, 7, .45], [.1, 4, .4], [.2, 0, .4]], air: .3 },
    'dive-in': { label: 'Dive · sumergirse', channel: 'state', duration: .44, notes: [[0, 5, .5], [.1, 2, .5], [.22, -1, .55]], glide: -1, air: .9, space: 1.8 },
    'dive-out': { label: 'Dive · emerger', channel: 'state', duration: .38, notes: [[0, -1, .5], [.1, 2, .45], [.2, 5, .45]], glide: 1, air: .6, space: 1.2 },
    'space-enter': { label: 'Spaces · entrar', channel: 'state', duration: .26, notes: [[0, 2, .5], [.06, 6, .45]], space: 1.6 },
    'act-start': { label: 'Act · inicio', channel: 'state', duration: .2, notes: [[0, 1, .5], [.05, 3, .4]] },
    'act-done': { label: 'Act · completado', channel: 'notification', duration: .36, notes: [[0, 3, .5], [.07, 5, .45], [.14, 8, .45]] },
    confirm: { label: 'Confirmación', channel: 'ui', duration: .16, notes: [[0, 5, .5], [.045, 7, .45]], short: .8 },
    reconnect: { label: 'Reconexión', channel: 'state', duration: .24, notes: [[0, 1, .4], [.07, 4, .45]], air: .3 },
    'transfer-complete': { label: 'Transferencia completada', channel: 'notification', duration: .3, notes: [[0, 4, .4], [.05, 6, .4], [.1, 9, .45]], air: .7 }
  };

  /** Nombres de producto → señal. Permite que cada módulo hable en sus propios términos. */
  const ALIASES = {
    activate: 'call', deactivate: 'sleep', wake: 'call',
    'task-start': 'processing', 'task-done': 'success', 'task-failed': 'error',
    interaction: 'click', select: 'click',
    'notch-dock': 'notch-open', 'notch-undock': 'notch-close', 'notch-click': 'click',
    'live-started': 'live-start', 'live-stopped': 'live-end',
    'act-completed': 'act-done', 'act-failed': 'error', 'act-approval': 'approval',
    transfer: 'transfer-complete', online: 'reconnect'
  };

  /** Preset del Notch (preferencia existente del Notch) → paleta central. */
  const NOTCH_PROFILE_PALETTE = { crystal: 'crystal', soft: 'soft', mechanical: 'tactile', synth: 'obsidian' };

  const CATEGORY_LABELS = { ui: 'Interfaz', state: 'Estados', notification: 'Avisos' };

  function paletteName(value) { return Object.prototype.hasOwnProperty.call(PALETTES, value) ? value : DEFAULT_PALETTE; }
  function resolve(event) {
    const name = typeof event === 'string' ? event.trim() : '';
    if (Object.prototype.hasOwnProperty.call(CUES, name)) return name;
    return Object.prototype.hasOwnProperty.call(ALIASES, name) ? ALIASES[name] : null;
  }
  function semitones(degree) {
    const octave = Math.floor(degree / PENTATONIC.length), step = degree - octave * PENTATONIC.length;
    return octave * 12 + PENTATONIC[step];
  }

  /** Pequeño espacio estéreo (Schroeder: 4 peines + 2 pasa-todo por canal). */
  function diffuse(input, sampleRate, amount, seedOffset) {
    if (amount <= 0) return input.slice();
    const combMs = seedOffset ? [24.7, 31.3, 35.9, 43.1] : [23.3, 29.1, 37.7, 41.3];
    const allMs = seedOffset ? [5.3, 1.9] : [5.0, 1.7];
    const out = new Float32Array(input.length), feedback = .5 + .28 * Math.min(1, amount * 2.2), damp = .35;
    for (const ms of combMs) {
      const n = Math.max(1, Math.round(ms * sampleRate / 1000)), line = new Float32Array(n);
      let index = 0, low = 0;
      for (let i = 0; i < input.length; i++) {
        const y = line[index];
        low = y * (1 - damp) + low * damp;
        line[index] = input[i] + low * feedback;
        out[i] += y * .25;
        if (++index === n) index = 0;
      }
    }
    for (const ms of allMs) {
      const n = Math.max(1, Math.round(ms * sampleRate / 1000)), line = new Float32Array(n), g = .5;
      let index = 0;
      for (let i = 0; i < out.length; i++) {
        const buffered = line[index], x = out[i], y = -g * x + buffered;
        line[index] = x + g * y;
        out[i] = y;
        if (++index === n) index = 0;
      }
    }
    const result = new Float32Array(input.length);
    for (let i = 0; i < input.length; i++) result[i] = input[i] + out[i] * amount;
    return result;
  }

  /**
   * Renderiza una señal a PCM estéreo. Determinista: mismo nombre, paleta y
   * frecuencia de muestreo → mismos bytes.
   */
  function render(name, sampleRate, palette) {
    if (!Number.isFinite(sampleRate) || sampleRate < 8000 || sampleRate > 192000) throw new Error('Frecuencia de muestreo inválida.');
    const cue = CUES[name];
    if (!cue) throw new Error('Señal sonora desconocida.');
    const p = PALETTES[paletteName(palette)], body = BODIES[p.body];
    const space = Math.min(.5, p.space * (cue.space || 1));
    const decayScale = p.decay * (cue.short || 1);
    const tail = Math.min(.45, .06 + space * .9 + .08 * decayScale);
    const length = Math.ceil(Math.min(MAX_SECONDS, cue.duration + tail) * sampleRate);
    const left = new Float32Array(length), right = new Float32Array(length);
    const nyquistGuard = Math.min(sampleRate * .42, p.brightness * 2.4);
    const voices = Math.sqrt(cue.notes.length);
    const dull = cue.dull ? .45 : 1;
    // Modos de cada nota, con desafinación estéreo mínima para un batido orgánico.
    for (let n = 0; n < cue.notes.length; n++) {
      const [start, degree, velocity] = cue.notes[n];
      const offset = Math.round(start * sampleRate);
      const base = ROOT_HZ * Math.pow(2, (semitones(degree) + p.pitch) / 12);
      for (let k = 0; k < body.ratios.length; k++) {
        const frequency = base * body.ratios[k];
        if (frequency >= nyquistGuard) continue;
        const amp = body.amps[k] * (k ? Math.pow(p.tilt * dull, k) : 1) * velocity / voices;
        const rate = body.decays[k] / decayScale;
        const spread = p.width * .0016 * (k + 1);
        let phaseL = 0, phaseR = 0, decay = 1, dropBend = .16;
        const stepL = 2 * Math.PI * frequency * (1 - spread) / sampleRate, stepR = 2 * Math.PI * frequency * (1 + spread) / sampleRate;
        // Recurrencias multiplicativas: sin exp/pow por muestra.
        const decayStep = Math.exp(-rate / sampleRate), dropStep = Math.exp(-38 / sampleRate);
        const attackSamples = Math.max(1, Math.round(p.attack * sampleRate));
        const glideSamples = Math.max(1, Math.round(Math.max(.05, cue.duration) * sampleRate));
        const glideStep = cue.glide ? Math.pow(2, cue.glide / 12 / glideSamples) : 1;
        let glide = 1;
        for (let i = offset, j = 0; i < length; i++, j++) {
          const env = decay * (j < attackSamples ? .5 - .5 * Math.cos(Math.PI * j / attackSamples) : 1);
          if (decay < 1e-4) break;
          const bend = (cue.drop ? 1 + dropBend : 1) * glide;
          phaseL += stepL * bend; phaseR += stepR * bend;
          left[i] += Math.sin(phaseL) * amp * env;
          right[i] += Math.sin(phaseR) * amp * env;
          decay *= decayStep; dropBend *= dropStep;
          if (j < glideSamples) glide *= glideStep;
        }
      }
    }
    // Aire: ruido coloreado con envolvente de soplo, distinto por canal.
    const air = (cue.air || 0) * p.air;
    if (air > 0) {
      let seedL = 0x9e3779b9 ^ name.length, seedR = 0x85ebca6b ^ (name.charCodeAt(0) || 1);
      let lowL = 0, lowR = 0, highL = 0, highR = 0, lastL = 0, lastR = 0;
      const lp = 1 - Math.exp(-2 * Math.PI * Math.min(p.brightness, 5000) / sampleRate);
      const hp = Math.exp(-2 * Math.PI * 420 / sampleRate);
      const span = Math.max(1, Math.round(cue.duration * sampleRate));
      for (let i = 0; i < Math.min(span, length); i++) {
        seedL = (Math.imul(seedL, 1664525) + 1013904223) >>> 0;
        seedR = (Math.imul(seedR, 1664525) + 1013904223) >>> 0;
        const nl = seedL / 4294967296 * 2 - 1, nr = seedR / 4294967296 * 2 - 1;
        lowL += lp * (nl - lowL); lowR += lp * (nr - lowR);
        highL = hp * (highL + lowL - lastL); highR = hp * (highR + lowR - lastR);
        lastL = lowL; lastR = lowR;
        const shape = Math.pow(Math.sin(Math.PI * i / span), 2) * .22 * air;
        left[i] += highL * shape; right[i] += highR * shape;
      }
    }
    // Brillo de la paleta (dos polos) y espacio estéreo.
    const cutoff = 1 - Math.exp(-2 * Math.PI * p.brightness * dull / sampleRate);
    for (const channel of [left, right]) {
      let a = 0, b = 0;
      for (let i = 0; i < length; i++) { a += cutoff * (channel[i] - a); b += cutoff * (a - b); channel[i] = b; }
    }
    const wetL = diffuse(left, sampleRate, space, 0), wetR = diffuse(right, sampleRate, space, 1);
    // Bloqueo de continua, fundidos limpios y normalización por pico.
    let peak = 0;
    for (const channel of [wetL, wetR]) {
      let x1 = 0, y1 = 0;
      for (let i = 0; i < length; i++) {
        const x = channel[i], y = x - x1 + .995 * y1; x1 = x; y1 = y;
        const t = i / sampleRate, remaining = (length - 1 - i) / sampleRate;
        const fadeIn = Math.min(1, t / .0015), fadeOut = remaining < .03 ? .5 - .5 * Math.cos(Math.PI * remaining / .03) : 1;
        channel[i] = y * fadeIn * fadeOut;
        peak = Math.max(peak, Math.abs(channel[i]));
      }
    }
    const level = cue.channel === 'ui' || ['click', 'pin', 'back', 'dock1', 'settle'].includes(name) ? .5 : .66;
    if (peak > 0) for (const channel of [wetL, wetR]) for (let i = 0; i < length; i++) channel[i] *= level / peak;
    wetL[0] = wetR[0] = 0; wetL[length - 1] = wetR[length - 1] = 0;
    return { left: wetL, right: wetR, sampleRate, palette: paletteName(palette), name };
  }

  /** Mezcla mono compatible con la firma histórica Axx.synthesizeSignal(name, rate). */
  function renderMono(name, sampleRate, palette) {
    const { left, right } = render(name, sampleRate, palette), mono = new Float32Array(left.length);
    for (let i = 0; i < mono.length; i++) mono[i] = (left[i] + right[i]) * .5;
    return mono;
  }

  function install(Axx, win) {
    if (!Axx || Axx.resonance) return Axx && Axx.resonance;
    const legacy = Axx.synthesizeSignal;
    Axx.SIGNALS = Axx.SIGNALS || {};
    for (const [name, cue] of Object.entries(CUES)) {
      const current = Axx.SIGNALS[name] || {};
      // Conserva los campos que el sintetizador histórico necesita como respaldo.
      Axx.SIGNALS[name] = Object.assign({ family: 'glass', frequency: ROOT_HZ * 1.5, notes: [0], noise: .02 }, current, { label: cue.label, duration: cue.duration }, cue.channel ? { channel: cue.channel } : {});
    }
    if (typeof legacy === 'function') Axx.synthesizeSignalLegacy = legacy;
    Axx.synthesizeSignal = (name, sampleRate, palette) => renderMono(name, sampleRate, palette);

    const doc = win && win.document;
    const companion = () => Axx.companion;
    const listeners = new Set();
    /**
     * cue(evento, {palette, surface}). Los eventos de estado viajan por el bus
     * semántico existente (historial, prioridad, avatar). Los toques de una
     * superficie (surface: 'notch') van directo al AudioManager para no
     * despertar el renderizador del avatar; ambos caminos respetan
     * consentimiento, silencio, captura, voz y categorías.
     */
    function cue(event, options) {
      const signal = resolve(event), c = companion();
      if (!signal || !c) return false;
      const palette = options && options.palette ? paletteName(options.palette) : undefined;
      let accepted = false;
      try {
        if (options && options.surface) {
          const channel = (Axx.SIGNALS[signal] && Axx.SIGNALS[signal].channel) || 'ui';
          accepted = !!(c.audio && c.audio.play(signal, channel, undefined, false, palette));
        } else if (typeof c.emit === 'function') {
          c.emit(signal, 'real', palette ? Object.freeze({ palette }) : undefined);
          accepted = true;
        }
      } catch { return false; }
      for (const listener of listeners) { try { listener({ event, signal, at: Date.now() }); } catch { /* observer errors stay local */ } }
      return accepted;
    }

    const resonance = Object.freeze({
      ROOT_HZ, PALETTES, CUES, ALIASES, NOTCH_PROFILE_PALETTE, DEFAULT_PALETTE,
      render, renderMono, resolve, paletteName, cue,
      notchPalette: profile => NOTCH_PROFILE_PALETTE[profile] || null,
      subscribe(listener) { if (typeof listener === 'function') listeners.add(listener); return () => listeners.delete(listener); },
      /** Crea (o reutiliza) un AudioBuffer estéreo para un contexto. */
      buffer(ctx, name, palette) {
        const pcm = render(name, ctx.sampleRate, palette), buffer = ctx.createBuffer(2, pcm.left.length, ctx.sampleRate);
        buffer.copyToChannel(pcm.left, 0); buffer.copyToChannel(pcm.right, 1);
        return buffer;
      }
    });
    Axx.resonance = resonance;
    if (!win || !doc) return resonance;

    // Eventos reales ya emitidos por los módulos (sin sondeo ni temporizadores).
    // Dive entra arrancando LIVE: su propia señal sustituye a la de LIVE.
    win.addEventListener('axx-live-started', () => { if (!(Axx.dive && Axx.dive.state && Axx.dive.state.open)) cue('live-start'); });
    // Dive marca su modo visible con una clase en <html>; observarla no cuesta nada en reposo.
    if (typeof win.MutationObserver === 'function' && doc.documentElement) {
      let diving = doc.documentElement.classList.contains('axx-dive-active');
      new win.MutationObserver(() => {
        const now = doc.documentElement.classList.contains('axx-dive-active');
        if (now !== diving) { diving = now; cue(now ? 'dive-in' : 'dive-out'); }
      }).observe(doc.documentElement, { attributes: true, attributeFilter: ['class'] });
    }
    win.addEventListener('axx-live-stopped', () => cue('live-end'));
    // Contrato genérico para módulos de otras ramas (Dive, Spaces, Acts…):
    //   dispatchEvent(new CustomEvent('axx-sound-cue', {detail: {event: 'dive-in'}}))
    win.addEventListener('axx-sound-cue', e => { const d = e && e.detail; if (d && typeof d.event === 'string') cue(d.event, d.palette ? { palette: d.palette } : undefined); });
    let wentOffline = false;
    win.addEventListener('offline', () => { wentOffline = true; });
    win.addEventListener('online', () => { if (wentOffline) { wentOffline = false; cue('reconnect'); } });

    // Design Studio · Sonido: muestras de las señales nuevas, por categoría.
    function mountPreviews() {
      const host = doc.getElementById('sound-previews');
      if (!host || host.dataset.resonance === 'mounted') return;
      host.dataset.resonance = 'mounted';
      for (const [category, label] of Object.entries(CATEGORY_LABELS)) {
        const names = Object.keys(CUES).filter(name => CUES[name].channel === category && !host.querySelector('[data-sound="' + name + '"]'));
        if (!names.length) continue;
        const group = doc.createElement('div');
        group.className = 'sound-preview-group';
        group.setAttribute('role', 'group');
        group.setAttribute('aria-label', 'Muestras · ' + label);
        for (const name of names) {
          const b = doc.createElement('button');
          b.type = 'button';
          b.textContent = CUES[name].label;
          b.dataset.sound = name;
          b.title = label;
          b.onclick = () => { const c = companion(); if (c && c.audio) void c.audio.preview(name, category).catch(e => c.app && c.app.toast && c.app.toast(String(e))); };
          group.append(b);
        }
        host.append(group);
      }
    }
    // Después de las muestras originales, para conservar su orden actual.
    if (doc.readyState === 'complete') setTimeout(mountPreviews, 0);
    else win.addEventListener('load', () => setTimeout(mountPreviews, 0), { once: true });
    return resonance;
  }

  return { ROOT_HZ, PALETTES, CUES, ALIASES, NOTCH_PROFILE_PALETTE, DEFAULT_PALETTE, BODIES, render, renderMono, resolve, paletteName, semitones, install };
});
