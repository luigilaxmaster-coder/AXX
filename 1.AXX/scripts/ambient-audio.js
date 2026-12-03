/* Explicit, bounded PC/phone audio relay. Audio and transcripts stay in memory. */
(function (Axx) {
    'use strict';
    if (!Axx?.isNative?.() || !Axx.companion) return;
    const api = (method, route, body) => Axx.backendRequest(method, '/axx-api/mobile/ambient/' + route, body);
    const $ = id => document.getElementById(id);
    const card = document.createElement('section'); card.className = 'setup-card'; card.id = 'axx-ambient-audio';
    card.innerHTML = '<strong>Audio entre PC y teléfono</strong><p id="ambient-pc-status" role="status">Sin sesión activa.</p><p id="ambient-pc-request"></p><div class="quick-row"><button id="ambient-pc-approve" disabled>Autorizar sesión</button><button id="ambient-pc-stop" disabled>Detener</button></div><p class="micro-copy">Inicia la solicitud desde el teléfono. Cada sesión dura hasta 10 minutos; el micrófono solo se abre durante una sesión autorizada y la transcripción usa el motor local.</p><p id="ambient-pc-text" aria-live="polite"></p>';
    ($('view-settings') || document.body).append(card);
    let session = null, audio = null, stream = null, source = null, processor = null, generation = 0;
    let polling = false, sending = false, reading = false, started = false, sequence = 0, nextPlay = 0;
    let chunks = [], chunkBytes = 0, asrBusy = false, asrRequest = null, messages = [], deviceName = '';
    const owner = {stop: () => void stop('Micrófono liberado.')};
    const say = text => { $('ambient-pc-status').textContent = text; };
    const body = () => ({session_id: session.session_id});
    const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
    function encode(bytes) { let value = ''; for (let i = 0; i < bytes.length; i += 8192) value += String.fromCharCode(...bytes.subarray(i, i + 8192)); return btoa(value); }
    function wav(pcm) {
        const result = new Uint8Array(44 + pcm.length), v = new DataView(result.buffer);
        const text = (offset, word) => [...word].forEach((ch, i) => v.setUint8(offset + i, ch.charCodeAt(0)));
        text(0, 'RIFF'); v.setUint32(4, 36 + pcm.length, true); text(8, 'WAVE'); text(12, 'fmt ');
        v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true);
        v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); text(36, 'data'); v.setUint32(40, pcm.length, true); result.set(pcm, 44); return result;
    }
    function accumulate(pcm, ticket) {
        if (asrBusy) return;
        chunks.push(pcm); chunkBytes += pcm.length;
        if (chunkBytes < 160000) return;
        const joined = new Uint8Array(chunkBytes); let offset = 0;
        for (const part of chunks) { joined.set(part, offset); offset += part.length; }
        chunks = []; chunkBytes = 0;
        const view = new DataView(joined.buffer); let energy = 0;
        for (let i = 0; i < joined.length; i += 2) { const n = view.getInt16(i, true) / 32768; energy += n * n; }
        if (Math.sqrt(energy / (joined.length / 2)) < .008) return;
        asrBusy = true; const id = 'ambient-' + crypto.randomUUID(); asrRequest = id;
        void (async () => {
            try {
                const response = await Axx.backendRequest('POST', '/axx-api/speech/transcribe', {audio_base64: encode(wav(joined)), mime: 'audio/wav', language: 'auto', task: 'transcribe', request_id: id});
                if (ticket !== generation || !session || typeof response?.text !== 'string') return;
                const text = response.text.trim().slice(0, 1000); if (!text) return;
                await api('POST', 'transcript', {...body(), text});
                if (ticket !== generation) return;
                messages.push(text); if (messages.length > 8) messages.shift(); $('ambient-pc-text').textContent = messages.join('\n');
            } catch { if (ticket === generation) say('Audio activo · transcripción local no disponible.'); }
            finally { if (asrRequest === id) { asrRequest = null; asrBusy = false; } }
        })();
    }
    async function stop(message = 'Sesión detenida.') {
        const current = session; generation++; session = null; started = false; deviceName = '';
        if (asrRequest) void Axx.backendRequest('POST', '/axx-api/speech/cancel', {request_id: asrRequest}).catch(() => {});
        asrRequest = null; asrBusy = false; chunks = []; chunkBytes = 0; messages = [];
        if (processor) { processor.onaudioprocess = null; processor.disconnect(); processor = null; }
        if (source) { source.disconnect(); source = null; }
        if (stream) { stream.getTracks().forEach(track => track.stop()); stream = null; }
        if (Axx.nativeVoice?.activeCapture === owner) Axx.nativeVoice.activeCapture = null;
        if (audio) { void audio.close().catch(() => {}); audio = null; }
        const indicator = $('speech-indicator'); if (indicator && !Axx.nativeVoice?.activeCapture && !Axx.companion?.speaking) indicator.hidden = true;
        $('ambient-pc-text').textContent = ''; $('ambient-pc-approve').disabled = true; $('ambient-pc-stop').disabled = true;
        say(message);
        if (current) try { await api('POST', 'stop', {session_id: current.session_id}); } catch { /* session will also expire */ }
    }
    async function startCapture(ticket) {
        if (!Axx.nativeVoice?.acquireCapture(owner, false)) throw Error('Otro proceso de AXX está usando el micrófono.');
        await Axx.nativeVoice.waitForNativeCaptureRelease?.();
        if (ticket !== generation) return;
        const obtained = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true}, video: false});
        if (ticket !== generation) { obtained.getTracks().forEach(track => track.stop()); return; }
        stream = obtained; source = audio.createMediaStreamSource(stream); processor = audio.createScriptProcessor(8192, 1, 1);
        source.connect(processor); processor.connect(audio.destination);
        processor.onaudioprocess = event => {
            if (ticket !== generation || !session) return;
            const input = event.inputBuffer.getChannelData(0), pcm = new Uint8Array(input.length * 2), view = new DataView(pcm.buffer);
            for (let i = 0; i < input.length; i++) view.setInt16(i * 2, Math.round(Math.max(-1, Math.min(1, input[i])) * 32767), true);
            accumulate(pcm, ticket);
            if (sending) return; sending = true; const current = session.session_id, n = sequence++;
            void api('POST', 'audio', {session_id: current, sequence: n, pcm: encode(pcm)})
                .catch(() => { if (ticket === generation) void stop('Audio interrumpido; no se reenvió el segmento.'); })
                .finally(() => { sending = false; });
        };
        const indicator = $('speech-indicator'); if (indicator) indicator.hidden = false;
        const label = $('speech-status'); if (label) label.textContent = 'Micrófono de la PC compartido · sesión de audio activa';
    }
    async function receive(ticket) {
        if (reading) return; reading = true;
        try {
            while (ticket === generation && session?.state === 'active') {
                const response = await api('POST', 'read', body());
                if (ticket !== generation) break;
                if (!response) { await delay(150); continue; }
                const raw = atob(response.pcm), bytes = Uint8Array.from(raw, ch => ch.charCodeAt(0));
                if (!bytes.length || bytes.length > 32000 || bytes.length % 2) throw Error('Audio inválido.');
                accumulate(bytes, ticket);
                if (nextPlay - audio.currentTime > 2) continue;
                const samples = audio.createBuffer(1, bytes.length / 2, 16000), channel = samples.getChannelData(0), view = new DataView(bytes.buffer);
                for (let i = 0; i < channel.length; i++) channel[i] = view.getInt16(i * 2, true) / 32768;
                const node = audio.createBufferSource(); node.buffer = samples; node.connect(audio.destination);
                nextPlay = Math.max(audio.currentTime + .04, nextPlay); node.start(nextPlay); nextPlay += samples.duration;
            }
        } catch { if (ticket === generation) void stop('Audio interrumpido.'); }
        finally { reading = false; }
    }
    $('ambient-pc-approve').onclick = async () => {
        if (!session || session.state !== 'requested') return;
        $('ambient-pc-approve').disabled = true;
        const ticket = generation;
        try {
            const context = new AudioContext({sampleRate: 16000});
            if (context.sampleRate !== 16000) { await context.close(); throw Error('La salida de audio no admite 16 kHz.'); }
            await context.resume(); if (ticket !== generation) { await context.close(); return; }
            audio = context; await api('POST', 'approve', body()); say('Aprobado en la PC · inicia la sesión en el teléfono.');
        } catch (error) { say(error?.message || 'No se pudo aprobar.'); }
    };
    $('ambient-pc-stop').onclick = () => void stop();
    async function poll() {
        if (polling || (document.hidden && !session) || (!session && typeof card.getClientRects === 'function' && !card.getClientRects().length)) return;
        polling = true;
        try {
            const current = await api('GET', 'status');
            if (!current || current.state === 'stopped') { if (session) await stop('Sesión detenida o conexión perdida.'); return; }
            if (session && session.session_id !== current.session_id) { await stop('Cambió la sesión.'); return; }
            if (!session) {
                const access = await Axx.backendRequest('GET', '/axx-api/mobile/status');
                const device = (access?.devices || []).find(item => item.device_id === current.device_id && !item.revoked);
                if (!device || typeof device.name !== 'string') throw Error('No se pudo identificar el teléfono.');
                deviceName = device.name.slice(0, 80);
            }
            session = current; $('ambient-pc-stop').disabled = false;
            $('ambient-pc-request').textContent = current.direction === 'pc_to_phone' ? `Solicitud de ${deviceName}: escuchar el micrófono de esta PC en el teléfono.` : `Solicitud de ${deviceName}: escuchar el micrófono del teléfono en esta PC.`;
            $('ambient-pc-approve').disabled = current.state !== 'requested';
            if (current.state === 'requested') say('El teléfono solicita audio. Revísalo antes de autorizar.');
            if (current.state === 'approved') say('Aprobado · espera a que el teléfono inicie la sesión.');
            if (current.state === 'active') {
                await api('POST', 'heartbeat', body());
                if (!started) {
                    if (!audio) throw Error('La PC debe autorizar de nuevo la sesión.');
                    started = true; sequence = 0; nextPlay = 0; const ticket = ++generation;
                    say('Sesión de audio activa · transcripción local.');
                    if (current.direction === 'pc_to_phone') await startCapture(ticket); else void receive(ticket);
                }
            }
        } catch (error) { if (session) await stop(error?.message || 'Conexión perdida.'); }
        finally { polling = false; }
    }
    window.addEventListener('pagehide', () => void stop('Sesión terminada.'));
    setInterval(() => void poll(), 2000); void poll();
})(window.Axx);
