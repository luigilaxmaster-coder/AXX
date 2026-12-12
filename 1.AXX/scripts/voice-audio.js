/* Per-voice sound color for local PCM and WAV playback; no raw audio is stored. */
(function (Axx) {
    const key = 'axx.voice.audio.v3';
    const limits = { bass: [-9, 9], presence: [-9, 9], air: [-9, 9], sibilance: [0, 9], level: [.25, 1.5], pitch: [-3, 3] };
    const neutral = { bass: 0, presence: 0, air: 0, sibilance: 0, level: 1, pitch: 0 };
    const presets = {
        natural: neutral,
        warm: { bass: 5, presence: 0, air: -3, sibilance: 2, level: 1, pitch: -.5 },
        clear: { bass: -3, presence: 4, air: 3, sibilance: 1, level: 1, pitch: 0 },
        soft: { bass: 2, presence: -3, air: -4, sibilance: 4, level: .9, pitch: -.5 }
    };
    const personalitySound = {
        natural: neutral,
        friendly: { ...neutral, bass: 3, air: -2, pitch: -.5 },
        direct: { ...neutral, bass: -1, presence: 3, air: 2 },
        formal: { ...neutral, presence: 2, air: -1, pitch: -.5 },
        playful: { ...neutral, bass: -1, presence: 2, air: 3, pitch: 1.5 },
        psycho: { ...neutral, bass: 5, presence: -2, air: -4, pitch: -1.5 }
    };
    const personalityRate = { natural: 1, friendly: .96, direct: 1.07, formal: .94, playful: 1.06, psycho: .91 };
    let saved;
    try {
        const current = localStorage.getItem(key);
        saved = JSON.parse(current || localStorage.getItem('axx.voice.audio.v2') || localStorage.getItem('axx.voice.audio.v1') || '{}');
        if (!current) {
            const base = personalitySound[Axx.companion?.data?.prefs?.personalityStyle] || neutral;
            // shortcut: legacy values were absolute; the current personality preserves their audible value during migration.
            for (const [voice, values] of Object.entries(saved))
                saved[voice] = Object.fromEntries(Object.entries(values || {}).filter(([name, value]) =>
                    Object.hasOwn(neutral, name) && Number.isFinite(Number(value)) && Number(value) !== base[name])
                    .map(([name, value]) => [name, Number(value) - base[name]]));
            localStorage.setItem(key, JSON.stringify(saved));
        }
    } catch { saved = {}; }
    if (!saved || typeof saved !== 'object' || Array.isArray(saved)) saved = {};
    const chains = new Set();
    let audioContext;
    const clamp = (name, value) => {
        const number = Number(value), [min, max] = limits[name];
        return Number.isFinite(number) ? Math.round(Math.max(min, Math.min(max, number)) * 100) / 100 : neutral[name];
    };
    const valid = voice => /^(moss|piper):[a-z0-9_@-]{1,70}$/i.test(voice || '');
    const personality = () => Axx.companion?.data?.prefs?.personalityStyle || 'natural';
    const manual = voice => Object.keys(saved[voice] || {}).some(name => Object.hasOwn(limits, name));
    const isManualPitch = voice => valid(voice) && Number.isFinite(Number(saved[voice]?.pitch)) && Math.abs(Number(saved[voice].pitch)) > .01;
    const contextProfiles = {
        neutral: { bass: 0, presence: 0, air: 0, sibilance: 0, level: 1, rate: 1 },
        serious: { bass: 1.2, presence: .5, air: -1.0, sibilance: 1, level: .94, rate: 1 },
        analytical: { bass: .5, presence: 1.0, air: -.2, sibilance: .5, level: .99, rate: 1 },
        affectionate: { bass: 1.0, presence: .4, air: -1.0, sibilance: 1, level: .96, rate: 1 },
        reflective: { bass: .8, presence: -.3, air: -.8, sibilance: .8, level: .96, rate: 1 },
        excited: { bass: .3, presence: 1.0, air: .8, sibilance: .3, level: 1.02, rate: 1 },
        question: { bass: 0, presence: .8, air: .6, sibilance: 0, level: 1.01, rate: 1 },
        intro: { bass: .3, presence: .6, air: .3, sibilance: 0, level: 1.01, rate: 1 }
    };
    const contextForText = text => {
        const s = String(text || '').trim();
        if (!s) return 'neutral';
        if (/\b(?:vamos a ponernos serios|pong[aá]monos serios|hablando en serio|fuera de broma|sin rodeos|esc[uú]chame bien|presta mucha atenci[oó]n|esto es muy importante|esto es cr[ií]tico|en serio te digo|hablando claro|con toda seriedad|ten mucho cuidado|advertencia|peligro)\b/i.test(s)) return 'serious';
        if (/\b(?:te quiero|cari[nñ]o|amor|mi vida|coraz[oó]n|gracias de verdad|me alegra acompañarte|estoy contigo|cuenta conmigo|tranquilo|tranquila|no te preocupes|todo va a salir bien|descansa|cuidate|cu[ií]date|con mucho gusto)\b/i.test(s)) return 'affectionate';
        if (/^(?:ok(?:ay)?|bueno|mira|a ver|oye|f[ií]jate|escucha|entonces|pues bien|ahora bien)\b/i.test(s) && s.split(/\s+/).length <= 5) return 'intro';
        if (/[?¿]/.test(s)) return 'question';
        if (/[!¡]/.test(s) || /\b(?:incre[ií]ble|excelente|perfecto|genial|maravilloso|fant[aá]stico|brutal|espectacular|logrado|listo|completado con [eé]xito)\b/i.test(s)) return 'excited';
        if (s.includes('...') || s.includes('…') || /\b(?:quiz[aá]s|tal vez|a veces|pens[aá]ndolo bien|si lo piensas|en el fondo|la verdad es que|curiosamente|sinceramente|me pregunto)\b/i.test(s)) return 'reflective';
        if (/\b(?:primero|segundo|tercero|por un lado|por otro lado|en conclusi[oó]n|en resumen|el problema es|la soluci[oó]n es|t[eé]cnicamente|arquitectura|configuraci[oó]n|par[aá]metro|sistema|algoritmo|implementaci[oó]n|c[oó]digo|proceso|verifica|comprueba|analizando)\b/i.test(s)) return 'analytical';
        return 'neutral';
    };
    const get = voice => Object.fromEntries(Object.keys(limits).map(name =>
        [name, clamp(name, valid(voice) ? (personalitySound[personality()]?.[name] ?? neutral[name])
            + (Number(saved[voice]?.[name]) || 0) : undefined)]));
    const apply = chain => {
        const values = get(chain.voice), ctxMod = contextProfiles[chain.contextMood || 'neutral'] || contextProfiles.neutral, now = chain.context.currentTime;
        for (const [name, node] of [['bass', chain.bass], ['presence', chain.presence], ['air', chain.air]])
            node.gain.setTargetAtTime(clamp(name, values[name] + (ctxMod[name] || 0)), now, .035);
        chain.sibilance.gain.setTargetAtTime(-clamp('sibilance', values.sibilance + (ctxMod.sibilance || 0)), now, .035);
        chain.level.gain.setTargetAtTime(clamp('level', values.level * (ctxMod.level || 1)), now, .035);
    };
    const applyContext = (chain, text) => {
        if (!chain) return 'neutral';
        chain.contextMood = contextForText(text);
        apply(chain);
        return chain.contextMood;
    };
    const set = (voice, patch) => {
        if (!valid(voice) || !patch || typeof patch !== 'object') return get(voice);
        const base = personalitySound[personality()] || neutral, next = { ...saved[voice] };
        for (const name of Object.keys(limits)) if (Object.hasOwn(patch, name)) {
            const offset = clamp(name, patch[name]) - base[name];
            if (Math.abs(offset) < .001) delete next[name]; else next[name] = offset;
        }
        if (Object.keys(next).length) saved[voice] = next; else delete saved[voice];
        try { localStorage.setItem(key, JSON.stringify(saved)); } catch { }
        for (const chain of chains) if (chain.voice === voice) apply(chain);
        return get(voice);
    };
    const reset = voice => {
        if (!valid(voice)) return;
        delete saved[voice];
        try { localStorage.setItem(key, JSON.stringify(saved)); } catch { }
        for (const active of chains) if (active.voice === voice) apply(active);
    };
    const context = () => audioContext && audioContext.state !== 'closed' ? audioContext : (audioContext = new AudioContext());
    const chain = (ctx, voice) => {
        const bass = ctx.createBiquadFilter(); bass.type = 'lowshelf'; bass.frequency.value = 180;
        const presence = ctx.createBiquadFilter(); presence.type = 'peaking'; presence.frequency.value = 1550; presence.Q.value = .8;
        const air = ctx.createBiquadFilter(); air.type = 'highshelf'; air.frequency.value = 4200;
        const sibilance = ctx.createBiquadFilter(); sibilance.type = 'peaking'; sibilance.frequency.value = 6500; sibilance.Q.value = 1.4;
        const limiter = ctx.createDynamicsCompressor(); limiter.threshold.value = -3; limiter.knee.value = 3;
        limiter.ratio.value = 6; limiter.attack.value = .003; limiter.release.value = .15;
        const level = ctx.createGain();
        bass.connect(presence).connect(air).connect(sibilance).connect(level).connect(limiter).connect(ctx.destination);
        const result = { input: bass, context: ctx, voice, bass, presence, air, sibilance, level,
            dispose() { chains.delete(result); for (const node of [bass, presence, air, sibilance, limiter, level]) node.disconnect(); } };
        chains.add(result); apply(result);
        return result;
    };
    const attach = (element, voice) => {
        const ctx = context(), source = ctx.createMediaElementSource(element), output = chain(ctx, voice);
        source.connect(output.input);
        return { ...output, context: ctx, dispose() { source.disconnect(); output.dispose(); } };
    };
    Axx.voiceAudio = { get, set, reset, presets, chain, attach, context, isManualPitch, contextForText, applyContext,
        contextRate(text) { return (contextProfiles[contextForText(text)] || contextProfiles.neutral).rate || 1; },
        refreshPersonality() { for (const active of chains) apply(active); this.refreshPanel?.(); },
        speed(voice, rate, text) {
            const ctxRate = text ? ((contextProfiles[contextForText(text)] || contextProfiles.neutral).rate || 1) : 1;
            return Math.max(.7, Math.min(1.5, Math.max(.75, Math.min(1.3, Number(rate) || 1))
                * (personalityRate[personality()] || 1) * ctxRate * 2 ** (get(voice).pitch / 12)));
        } };
    const help = {
        language: 'Automático intenta seguir el idioma de la frase. Forzar español o inglés cambia la lectura; no traduce el contenido.',
        model: 'El modelo genera las palabras de la respuesta hablada. La voz seleccionada convierte esas palabras en audio.',
        speed: 'Cambia la velocidad de reproducción. Muy rápido puede reducir la claridad y alterar el tono.',
        personality: 'Cambia el estilo de respuesta y un poco el ritmo y el color del sonido. Mantiene la misma voz y el mismo modelo.',
        preset: 'Aplica un punto de partida de sonido a esta voz. Personalizado aparece cuando ajustas un control.',
        bass: 'Da cuerpo o reduce graves. Demasiados graves pueden tapar las palabras.',
        presence: 'Resalta o suaviza la zona donde se entienden las palabras. Un exceso puede sonar nasal.',
        air: 'Añade o reduce brillo. Un exceso puede hacer que las eses resulten ásperas.',
        sibilance: 'Suaviza las eses y ch agudas con un filtro fijo. No altera el archivo original.',
        pitch: 'Sube o baja el tono cambiando también un poco la velocidad y la duración; no modifica el modelo.',
        level: 'Ajusta el volumen de salida. El limitador protege de picos al subirlo.'
    };
    const helpIcon = name => {
        const icon = document.createElement('abbr');
        icon.textContent = 'ⓘ'; icon.title = help[name]; icon.dataset.help = help[name];
        icon.tabIndex = 0; icon.setAttribute('aria-label', help[name]);
        return icon;
    };
    const mount = () => {
        const host = document.getElementById('voice-panel-controls');
        const voiceSelect = document.getElementById('voice-panel-select');
        if (!host || !voiceSelect || document.getElementById('voice-audio-controls')) return;
        for (const [id, name] of [['chat-voice-language', 'language'], ['chat-voice-model', 'model'], ['chat-voice-speed', 'speed']]) {
            const control = host.querySelector('#' + id), label = control?.closest('label');
            if (!label || label.querySelector('abbr')) continue;
            const caption = document.createElement('span'); caption.textContent = label.firstChild.textContent;
            label.firstChild.remove(); caption.append(helpIcon(name)); label.prepend(caption);
        }
        const section = document.createElement('section');
        section.id = 'voice-audio-controls';
        section.innerHTML = '<div class="voice-studio-heading"><strong>Sonido de la voz</strong><span>Por voz · MOSS y Piper</span></div><label>Personalidad al hablar<select id="voice-audio-personality"><option value="natural">Natural</option><option value="friendly">Cercana</option><option value="direct">Directa</option><option value="formal">Formal</option><option value="playful">Juguetona</option><option value="psycho">Psicópata · ficción +17</option></select></label><label>Perfil de sonido<select id="voice-audio-preset"><option value="auto">Según personalidad</option><option value="natural">Natural</option><option value="warm">Cálida</option><option value="clear">Clara</option><option value="soft">Suave</option><option value="custom">Personalizado</option></select></label><div class="voice-audio-sliders"></div><button id="voice-audio-reset" type="button">Usar sonido de personalidad</button><p id="voice-audio-note" class="micro-copy"></p>';
        for (const name of ['personality', 'preset']) {
            const select = section.querySelector('#voice-audio-' + name), label = select.closest('label');
            const title = document.createElement('span'); title.textContent = label.firstChild.textContent;
            label.firstChild.remove(); title.append(helpIcon(name)); label.prepend(title);
        }
        const labels = { bass: ['Cuerpo · graves', '-9', '9', '1', ' dB'], presence: ['Claridad · medios', '-9', '9', '1', ' dB'], air: ['Brillo · agudos', '-9', '9', '1', ' dB'], sibilance: ['Suavizar eses', '0', '9', '1', ' dB'], pitch: ['Altura y tempo', '-3', '3', '.5', ' semitonos'], level: ['Volumen', '.25', '1.5', '.05', '×'] };
        for (const [name, [title, min, max, step]] of Object.entries(labels)) {
            const label = document.createElement('label');
            const caption = document.createElement('span'); caption.textContent = title; caption.append(helpIcon(name));
            const output = document.createElement('output'); output.id = 'voice-audio-' + name + '-value';
            const input = document.createElement('input'); input.id = 'voice-audio-' + name;
            input.type = 'range'; input.min = min; input.max = max; input.step = step;
            label.append(caption, output, input); section.querySelector('.voice-audio-sliders').append(label);
            input.oninput = () => { set(voiceSelect.value, { [name]: input.value }); refresh(); };
        }
        host.append(section);
        const preset = section.querySelector('#voice-audio-preset');
        const personalitySelect = section.querySelector('#voice-audio-personality');
        const refresh = () => {
            const voice = voiceSelect.value, enabled = valid(voice), values = get(voice);
            personalitySelect.value = personality();
            for (const [name, [, , , , unit]] of Object.entries(labels)) {
                const input = section.querySelector('#voice-audio-' + name);
                input.disabled = !enabled; input.value = String(values[name]);
                section.querySelector('#voice-audio-' + name + '-value').textContent = String(values[name]).replace('.', ',') + unit;
            }
            preset.disabled = !enabled;
            preset.value = enabled && !manual(voice) ? 'auto' : Object.keys(presets).find(name => Object.keys(limits).every(field => presets[name][field] === values[field])) || 'custom';
            section.querySelector('#voice-audio-reset').disabled = !enabled;
            section.querySelector('#voice-audio-note').textContent = enabled
                ? 'Pulsa Probar voz después de cada cambio. Graves, claridad, brillo, eses y volumen se aplican a la reproducción; altura y tempo, a la próxima frase. Estos ajustes se combinan con la personalidad y se guardan solo para esta voz.'
                : 'El sonido de Windows se ajusta en su propio motor. Elige MOSS o Piper para usar estos controles.';
        };
        personalitySelect.onchange = () => {
            const chatSelect = document.getElementById('chat-personality-style');
            if (!chatSelect) return;
            chatSelect.value = personalitySelect.value;
            chatSelect.dispatchEvent(new Event('change', { bubbles: true }));
        };
        preset.onchange = () => { if (preset.value === 'auto') reset(voiceSelect.value); else if (presets[preset.value]) set(voiceSelect.value, presets[preset.value]); refresh(); };
        section.querySelector('#voice-audio-reset').onclick = () => { reset(voiceSelect.value); refresh(); };
        voiceSelect.addEventListener('change', refresh);
        Axx.voiceAudio.refreshPanel = refresh;
        refresh();
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, { once: true });
    else mount();
    const style = document.createElement('style');
    style.textContent = '#view-voices #voice-audio-controls{display:grid;gap:14px;margin-top:3px;padding:18px;border:1px solid var(--line,#b0baf033);border-radius:15px;background:var(--surface-subtle,#292b36)}#view-voices #voice-audio-controls .voice-studio-heading{margin:0 0 3px}#view-voices .voice-audio-sliders{display:grid;gap:14px}#panel #view-voices #voice-audio-controls button{min-height:40px;border:1px solid var(--line,#b0baf033);border-radius:10px;background:var(--button,#2e303b)!important;color:var(--ink,#eff0f8)!important;font-weight:600}#panel #view-voices #voice-audio-controls .micro-copy{color:var(--secondary,#b6b9cf)!important;opacity:1}#view-voices #voice-audio-controls button:focus-visible,#view-voices #voice-audio-controls select:focus-visible,#view-voices #voice-audio-controls input:focus-visible,#view-voices .voice-phrases-toggle input:focus-visible{outline:2px solid var(--accent,#b0baf0);outline-offset:2px}#view-voices .voice-phrases-toggle{display:flex!important;align-items:flex-start;gap:12px;padding:14px;border:1px solid var(--line,#b0baf033);border-radius:12px;background:var(--surface-subtle,#292b36)}#view-voices .voice-phrases-toggle input{width:18px;height:18px;flex:none;margin:2px 0 0;accent-color:var(--accent-fill,#4f5f9b)}#view-voices .voice-phrases-toggle span{display:grid;gap:4px}#view-voices .voice-phrases-toggle small{color:var(--secondary,#b6b9cf);font-size:11px;line-height:1.45;font-weight:400}';
    style.textContent += '#view-voices #voice-audio-controls abbr{position:relative;display:inline-grid;place-items:center;margin-left:7px;width:20px;height:20px;border:1px solid var(--line,#b0baf033);border-radius:50%;color:var(--accent,#b0baf0);cursor:help;text-decoration:none;font-size:13px;font-weight:700}#view-voices #voice-audio-controls abbr:is(:hover,:focus-visible)::after{content:attr(data-help);position:absolute;right:0;bottom:calc(100% + 6px);z-index:5;width:min(250px,70vw);padding:9px 11px;border:1px solid var(--line,#b0baf033);border-radius:9px;background:var(--surface-raised,#323441);color:var(--ink,#eff0f8);font-size:12px;font-weight:400;line-height:1.45;box-shadow:var(--shadow,0 8px 24px #0008)}#view-voices #voice-audio-controls abbr:focus-visible{outline:2px solid var(--accent,#b0baf0);outline-offset:2px}';
    style.textContent += '#view-voices #voice-panel-controls>label abbr{margin-left:7px;color:var(--accent,#b0baf0);cursor:help;text-decoration:none;font-size:15px}#view-voices #voice-panel-controls>label abbr:focus-visible{outline:2px solid var(--accent,#b0baf0);outline-offset:2px}';
    document.head.append(style);
    window.addEventListener('pagehide', () => { void audioContext?.close().catch(() => {}); });
})(window.Axx = window.Axx || {});
