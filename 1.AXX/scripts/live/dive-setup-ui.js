/* Configurar AXX DIVE + Comprobar y reparar AXX — unified single-flow UI.
 * Zero localStorage, zero secrets, reuses backend ONE TOUCH, Vault, IntelligenceProfile.
 */
(function () {
  'use strict';

  const API_BASE = '/axx-api/live/dive-setup';
  const PROFILE_LABELS = {
    recommended: 'Automático recomendado',
    fast: 'Máxima velocidad',
    quality: 'Máxima calidad',
    economy: 'Económico',
    custom: 'Personalizado',
  };

  const state = {
    open: false,
    theme: 'dark',
    tab: 'setup', // setup | diagnostics
    selectedProfile: 'recommended',
    discovery: null,
    profiles: [],
    diagnostics: null,
    custom: {
      fast_model: '',
      reasoning_model: '',
      vision_model: '',
      voice: 'auto',
      input_device: 'auto',
    },
    statusMessage: '',
    smokeResult: null,
    autoConfigResult: null,
    frictionlessMode: false,
    busy: false,
    micStream: null,
    micTimer: null,
    micLevel: 0,
  };

  let backdrop = null;

  function esc(val) {
    return String(val == null ? '' : val)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  async function apiFetch(path, options) {
    const req = (window.Axx && typeof window.Axx.backendRequest === 'function')
      ? (url, opts) => window.Axx.backendRequest((opts && opts.method) || 'GET', url, opts && opts.body ? JSON.parse(opts.body) : null)
      : async (url, opts) => {
          const r = await fetch(url, opts);
          const data = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error((data.error && data.error.message) || ('HTTP ' + r.status));
          return data;
        };
    return req(path, options || { method: 'GET' });
  }

  function badgeClass(status) {
    const s = String(status || '').toUpperCase();
    if (['OK', 'CONNECTED_VERIFIED', 'VERIFIED', 'HEALTHY', 'READY', 'ACTIVE'].includes(s)) return 'ok';
    if (['FAIL', 'AUTH_EXPIRED', 'AUTH_EXPIRED_401', 'ERROR', 'DEGRADED'].includes(s)) return 'err';
    return 'warn';
  }

  function badgeLabel(status) {
    const map = {
      CONNECTED_VERIFIED: 'Conectado',
      AUTH_EXPIRED: 'HTTP 401',
      AUTH_EXPIRED_401: 'HTTP 401',
      NEEDS_OWNER: 'Requiere acción',
      NEEDS_AUTH: 'Sin autorizar',
      INSTALLED_LOCAL: 'Instalado',
      NOT_INSTALLED: 'No instalado',
      OFFLINE: 'Sin conexión',
      OK: 'Correcto',
      WARN: 'Aviso',
      FAIL: 'Fallo',
      SKIPPED: 'Omitido',
      HEALTHY: 'Saludable',
      DEGRADED: 'Degradado',
    };
    return map[status] || String(status || 'Estado');
  }

  function stopMicMeter() {
    if (state.micTimer) {
      clearInterval(state.micTimer);
      state.micTimer = null;
    }
    if (state.micStream) {
      try {
        state.micStream.getTracks().forEach((t) => t.stop());
      } catch (_) {}
      state.micStream = null;
    }
    state.micLevel = 0;
  }

  function ensureModal() {
    if (backdrop) return backdrop;
    backdrop = document.createElement('div');
    backdrop.className = 'dive-setup-backdrop';
    backdrop.hidden = true;
    backdrop.setAttribute('role', 'dialog');
    backdrop.setAttribute('aria-modal', 'true');
    backdrop.setAttribute('aria-label', 'Configurar AXX DIVE');
    backdrop.addEventListener('click', (ev) => {
      if (ev.target === backdrop) close();
    });
    document.body.appendChild(backdrop);
    return backdrop;
  }

  function renderCards(d) {
    if (!d) return '<p class="ds-card-detail">Detectando hardware, voz, proveedores y herramientas…</p>';
    const hw = d.hardware || {};
    const mics = (d.microphones || []).length;
    const spks = (d.speakers || []).length;
    const mons = (d.monitors || []).length;
    const olConns = (d.credentials && d.credentials.ollama_cloud) || [];
    const okOl = olConns.filter((c) => c.status === 'CONNECTED_VERIFIED').length;
    const expOl = olConns.filter((c) => c.status === 'AUTH_EXPIRED').length;
    const models = (d.models && d.models.recommended) || {};
    const speech = d.speech || {};
    const tools = d.tools || {};
    const mcp = d.mcp || {};
    const apps = (d.applications || []).filter((a) => a.status === 'installed' || a.status === 'running').length;
    const cap = d.capture || {};
    const cua = d.computer_use || {};
    const perm = d.permissions || {};

    const items = [
      {
        title: 'Hardware',
        status: 'OK',
        detail: `${hw.platform || 'Windows'} · CPU ${hw.cpu_percent != null ? hw.cpu_percent + '%' : '—'} · RAM libre ${hw.ram_available_mb != null ? hw.ram_available_mb + ' MB' : '—'}`,
      },
      {
        title: 'Audio y dispositivos',
        status: mics > 0 && spks > 0 ? 'OK' : 'WARN',
        detail: `${mics} micrófono(s) · ${spks} salida(s) · AEC ${(d.audio_devices && d.audio_devices.aec_verified) ? 'verificado' : 'pendiente físico'}`,
      },
      {
        title: 'Monitores y captura',
        status: cap.occlusion_guard ? 'OK' : 'WARN',
        detail: `${mons || 1} monitor(es) · Win32 GDI/DIB · guardia Z-order ${cap.occlusion_guard ? 'activa' : 'sin verificar'}`,
      },
      {
        title: 'Proveedores y Vault',
        status: expOl > 0 ? 'AUTH_EXPIRED' : (okOl > 0 ? 'CONNECTED_VERIFIED' : 'NEEDS_AUTH'),
        detail: `Ollama Cloud: ${okOl} OK, ${expOl} HTTP 401 · Gemini Native opcional · AX Connect reserva 30%`,
      },
      {
        title: 'Modelos verificados',
        status: models.fast_chat_tools ? 'OK' : 'WARN',
        detail: `R0 REFLEX · Rápido: ${models.fast_chat_tools || '—'} · Visión: ${models.vision_grounding || '—'} · Complejo: ${models.complex_reasoning || '—'}`,
      },
      {
        title: 'ASR y TTS',
        status: speech.faster_whisper ? 'OK' : 'WARN',
        detail: `ASR: ${speech.selected_asr || 'faster-whisper'} · TTS: ${speech.selected_tts || 'windows_sapi'} · LiveKit/Pipecat ${speech.livekit ? 'presente' : 'opcional'}`,
      },
      {
        title: 'Herramientas y MCP',
        status: (tools.count || 0) > 0 || (mcp.connected || 0) > 0 ? 'OK' : 'WARN',
        detail: `${tools.count || 0} herramientas · MCP ${mcp.connected || 0}/${mcp.servers || 0} conectado(s)`,
      },
      {
        title: 'Aplicaciones y CUA',
        status: apps > 0 ? 'OK' : 'WARN',
        detail: `${apps} apps locales detectadas · UIA ${cua.uia_available ? 'lista' : 'no'} · CUA driver ${cua.driver_available ? 'verificado' : 'opcional'}`,
      },
      {
        title: 'Permisos Guardian',
        status: perm.authorization_status === 'ACTIVE' ? 'OK' : 'NEEDS_OWNER',
        detail: `${perm.profile_name || 'AXX LIVE — PERSONAL'} · ${perm.authorization_preset || 'P6'}/${perm.initiative || 'I2'} · auto-concesión desactivada`,
      },
    ];
    return `<div class="ds-grid">${items.map((it) => `
      <div class="ds-card">
        <div class="ds-card-head">
          <span>${esc(it.title)}</span>
          <span class="ds-badge ${badgeClass(it.status)}">${esc(badgeLabel(it.status))}</span>
        </div>
        <div class="ds-card-detail">${esc(it.detail)}</div>
      </div>`).join('')}</div>`;
  }

  function renderCustomControls() {
    if (state.selectedProfile !== 'custom') return '';
    const d = state.discovery || {};
    const catalog = (d.models && d.models.catalog) || [];
    const mics = d.microphones || [];
    const modelOpts = (selected) => catalog.map((m) => `<option value="${esc(m)}" ${m === selected ? 'selected' : ''}>${esc(m)}</option>`).join('');
    const micOpts = `<option value="auto" ${state.custom.input_device === 'auto' ? 'selected' : ''}>Automático del sistema</option>`
      + mics.map((m) => `<option value="${esc(m.name)}" ${m.name === state.custom.input_device ? 'selected' : ''}>${esc(m.name)}</option>`).join('');
    return `
      <div class="ds-custom-grid" data-testid="dive-custom-controls">
        <label class="ds-field">Modelo rápido (chat y herramientas)
          <select data-ds-field="fast_model">${modelOpts(state.custom.fast_model)}</select>
        </label>
        <label class="ds-field">Modelo complejo (razonamiento)
          <select data-ds-field="reasoning_model">${modelOpts(state.custom.reasoning_model)}</select>
        </label>
        <label class="ds-field">Modelo visual (pantalla y grounding)
          <select data-ds-field="vision_model">${modelOpts(state.custom.vision_model)}</select>
        </label>
        <label class="ds-field">Voz TTS
          <select data-ds-field="voice">
            <option value="auto" ${state.custom.voice === 'auto' ? 'selected' : ''}>Automática</option>
            <option value="moss" ${state.custom.voice === 'moss' ? 'selected' : ''}>MOSS local</option>
            <option value="piper" ${state.custom.voice === 'piper' ? 'selected' : ''}>Piper local</option>
          </select>
        </label>
        <label class="ds-field">Micrófono
          <select data-ds-field="input_device">${micOpts}</select>
        </label>
      </div>`;
  }

  function renderAuthAlert() {
    const olConns = (state.discovery && state.discovery.credentials && state.discovery.credentials.ollama_cloud) || [];
    const expired = olConns.filter((c) => c.status === 'AUTH_EXPIRED');
    if (!expired.length) return '';
    return `
      <div class="ds-alert" role="alert" data-testid="dive-auth-alert">
        <div>
          <strong>Reautenticación requerida (HTTP 401):</strong>
          ${esc(expired.map((c) => c.name).join(', '))}. No se oculta ni elimina la credencial; las conexiones verificadas siguen disponibles.
        </div>
        <button type="button" class="ds-btn" data-ds-action="open-providers">Reautenticar en Ajustes</button>
      </div>`;
  }

  function renderPendingAuths() {
    const pending = (state.discovery && state.discovery.pending_authorizations) || [];
    if (!pending.length) return '';
    return `
      <div class="ds-auth-box" data-testid="dive-pending-auth">
        <strong>Requiere tu autorización explícita</strong>
        <ul class="ds-auth-list">
          ${pending.map((p) => `<li><strong>${esc(p.title)}:</strong> ${esc(p.detail)}</li>`).join('')}
        </ul>
      </div>`;
  }

  function renderDiagnostics() {
    const diag = state.diagnostics;
    if (!diag) {
      return `
        <div>
          <p class="ds-card-detail">Pulsa «Ejecutar comprobación» para verificar las 12 categorías de salud y reparar solo ajustes locales seguros y reversibles.</p>
          <button type="button" class="ds-btn primary" data-ds-action="run-diag" ${state.busy ? 'disabled' : ''}>Comprobar y reparar AXX</button>
        </div>`;
    }
    return `
      <div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:10px;">
          <span class="ds-badge ${badgeClass(diag.overall_status)}">${esc(badgeLabel(diag.overall_status))}</span>
          <span class="ds-card-detail">OK: ${diag.summary.ok} · Avisos: ${diag.summary.warn} · Requiere propietario: ${diag.summary.needs_owner} · Auto-reparados: ${diag.summary.auto_repaired}</span>
          <button type="button" class="ds-btn" data-ds-action="run-diag" ${state.busy ? 'disabled' : ''}>Volver a comprobar</button>
        </div>
        <div class="ds-diag-list" data-testid="dive-diag-list">
          ${(diag.checks || []).map((c) => `
            <div class="ds-diag-row">
              <div>
                <strong>${esc(c.title)}</strong>
                <div class="ds-card-detail">${esc(c.detail)}</div>
              </div>
              <span class="ds-badge ${badgeClass(c.status)}">${esc(c.auto_repaired ? 'Reparado' : badgeLabel(c.status))}</span>
            </div>`).join('')}
        </div>
      </div>`;
  }

  function render() {
    const root = ensureModal();
    const theme = state.theme === 'light' ? 'light' : 'dark';
    const profileObj = state.profiles.find((p) => p.id === state.selectedProfile);
    root.innerHTML = `
      <div class="dive-setup-modal" data-theme="${theme}" data-testid="dive-setup-modal">
        <header class="ds-header">
          <div>
            <h2 class="ds-title">Configurar AXX DIVE</h2>
            <p class="ds-subtitle">Configuración unificada: hardware, voz, modelos verificados, captura, MCP y permisos sin veinte menús.</p>
          </div>
          <div class="ds-header-actions">
            <button type="button" class="ds-pill" aria-pressed="${state.tab === 'setup'}" data-ds-tab="setup">Configuración</button>
            <button type="button" class="ds-pill" aria-pressed="${state.tab === 'diagnostics'}" data-ds-tab="diagnostics">Comprobar y reparar</button>
            <button type="button" class="ds-btn" data-ds-action="close" aria-label="Cerrar">Cerrar</button>
          </div>
        </header>
        <div class="ds-body">
          ${renderAuthAlert()}
          ${state.tab === 'setup' ? `
            <section>
              <h3 class="ds-section-title">Perfil de rendimiento</h3>
              <div class="ds-profiles" role="group" aria-label="Perfiles AXX DIVE">
                ${Object.keys(PROFILE_LABELS).map((id) => `
                  <button type="button" class="ds-pill" data-ds-profile="${id}" aria-pressed="${state.selectedProfile === id}">
                    ${esc(PROFILE_LABELS[id])}
                  </button>`).join('')}
              </div>
              <p class="ds-profile-desc">${esc(profileObj ? profileObj.description : 'Cada perfil modifica realmente los modelos, voz y límites efectivos en el backend.')}</p>
              ${renderCustomControls()}
            </section>
            <section>
              <h3 class="ds-section-title">Prueba rápida de voz y DIVE</h3>
              <div class="ds-voice-bar">
                <button type="button" class="ds-btn" data-ds-action="test-mic">Probar micrófono</button>
                <div class="ds-meter" aria-label="Nivel de micrófono"><div class="ds-meter-fill" style="width:${Math.round(state.micLevel * 100)}%"></div></div>
                <button type="button" class="ds-btn" data-ds-action="test-tts">Escuchar muestra de voz</button>
                <button type="button" class="ds-btn" data-ds-action="smoke-test" title="Hace una pregunta corta al modelo que usa LIVE" ${state.busy ? 'disabled' : ''}>Probar DIVE ahora</button>
              </div>
              ${renderSmokeResult()}
              ${renderAutoConfigSummary()}
            </section>
            <section>
              <h3 class="ds-section-title">Control directo sin interrupciones (opcional)</h3>
              <div class="ds-voice-bar">
                <button type="button" class="ds-pill" data-ds-action="toggle-fluid-mode" aria-pressed="${state.frictionlessMode}" ${state.busy ? 'disabled' : ''}>
                  ${state.frictionlessMode ? 'Modo Fluido P6: Activo (volver a Supervisado P2)' : 'Activar Modo Fluido sin confirmaciones (P6)'}
                </button>
              </div>
              <p class="ds-profile-desc">Solo se activa con tu clic explícito. Permite que AXX actúe directo sin pedir permiso en cada paso; gestores de contraseñas, exportación de secretos, compras automáticas, Defender y «detente» permanecen siempre protegidos.</p>
            </section>
            <section>
              <h3 class="ds-section-title">Detección automática del entorno</h3>
              ${renderCards(state.discovery)}
            </section>
            ${renderPendingAuths()}
          ` : renderDiagnostics()}
        </div>
        <footer class="ds-footer">
          <span class="ds-footer-status" data-testid="dive-footer-status">${esc(state.statusMessage || 'Sin auto-concesión · Compras desactivadas · Reserva AX Connect 30%')}</span>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="ds-btn" data-ds-action="refresh" ${state.busy ? 'disabled' : ''}>Detectar de nuevo</button>
            <button type="button" class="ds-btn" data-ds-action="apply" ${state.busy ? 'disabled' : ''}>Aplicar perfil</button>
            <button type="button" class="ds-btn primary" data-ds-action="auto-configure" ${state.busy ? 'disabled' : ''}>Auto-configurar, probar y guardar</button>
          </div>
        </footer>
      </div>`;
    bindEvents(root);
  }

  function bindEvents(root) {
    root.querySelectorAll('[data-ds-profile]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedProfile = btn.getAttribute('data-ds-profile');
        render();
      });
    });
    root.querySelectorAll('[data-ds-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.tab = btn.getAttribute('data-ds-tab');
        if (state.tab === 'diagnostics' && !state.diagnostics) runDiagnostics();
        else render();
      });
    });
    root.querySelectorAll('[data-ds-field]').forEach((el) => {
      el.addEventListener('change', () => {
        state.custom[el.getAttribute('data-ds-field')] = el.value;
      });
    });
    const act = (name, fn) => {
      const el = root.querySelector(`[data-ds-action="${name}"]`);
      if (el) el.addEventListener('click', fn);
    };
    act('close', close);
    act('refresh', loadDiscovery);
    act('apply', applyProfile);
    act('run-diag', runDiagnostics);
    act('test-mic', testMic);
    act('test-tts', testTts);
    act('smoke-test', runSmokeTest);
    act('auto-configure', runAutoConfigure);
    act('toggle-fluid-mode', toggleFluidMode);
    act('open-providers', () => {
      close();
      if (window.Axx && window.Axx.companion && window.Axx.companion.openFeature) window.Axx.companion.openFeature('settings');
    });
  }

  async function loadDiscovery() {
    state.busy = true;
    state.statusMessage = 'Analizando entorno…';
    render();
    try {
      const [disc, profs] = await Promise.all([
        apiFetch(API_BASE + '/discover'),
        apiFetch(API_BASE + '/profiles'),
      ]);
      state.discovery = disc;
      state.profiles = (profs && profs.profiles) || [];
      const rec = (disc && disc.models && disc.models.recommended) || {};
      if (!state.custom.fast_model) state.custom.fast_model = rec.fast_chat_tools || '';
      if (!state.custom.reasoning_model) state.custom.reasoning_model = rec.complex_reasoning || '';
      if (!state.custom.vision_model) state.custom.vision_model = rec.vision_grounding || '';
      state.statusMessage = 'Detección completada. Revisa y aplica en un solo paso.';
    } catch (err) {
      state.statusMessage = 'No se pudo detectar el entorno: ' + (err.message || err);
    } finally {
      state.busy = false;
      render();
    }
  }

  async function toggleFluidMode() {
    const next = !state.frictionlessMode;
    state.busy = true;
    state.statusMessage = next ? 'Activando Modo Fluido (P6) con confirmación del propietario…' : 'Volviendo a Modo Supervisado (P2)…';
    render();
    try {
      const res = await apiFetch(API_BASE + '/frictionless-mode', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          enabled: next,
          owner_confirmed: true,
          acceptance_ref: 'owner_dive_setup_fluid_toggle',
        }),
      });
      state.frictionlessMode = Boolean(res && res.enabled);
      state.statusMessage = state.frictionlessMode
        ? 'Modo Fluido (P6) activo: AXX actúa sin fricción manteniendo contraseñas, pagos y «detente» protegidos.'
        : 'Modo Supervisado (P2) restaurado.';
    } catch (err) {
      state.statusMessage = 'No se pudo actualizar Modo Fluido: ' + (err.message || err);
    } finally {
      state.busy = false;
      render();
    }
  }

  async function applyProfile() {
    state.busy = true;
    state.statusMessage = 'Aplicando perfil ' + (PROFILE_LABELS[state.selectedProfile] || state.selectedProfile) + '…';
    render();
    try {
      const payload = {
        profile_id: state.selectedProfile,
        overrides: state.selectedProfile === 'custom' ? { ...state.custom } : {},
      };
      const res = await apiFetch(API_BASE + '/apply', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      state.statusMessage = res.applied
        ? `Perfil "${PROFILE_LABELS[state.selectedProfile]}" aplicado (${(res.applied_changes || []).length} cambio(s)). Permisos sensibles intactos.`
        : 'No se aplicaron cambios.';
    } catch (err) {
      state.statusMessage = 'Error al aplicar configuración: ' + (err.message || err);
    } finally {
      state.busy = false;
      render();
    }
  }

  async function runDiagnostics() {
    state.busy = true;
    state.statusMessage = 'Comprobando las 12 categorías…';
    render();
    try {
      state.diagnostics = await apiFetch(API_BASE + '/diagnose-repair', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ apply_repairs: true }),
      });
      state.statusMessage = `Diagnóstico listo: ${state.diagnostics.overall_status} (${state.diagnostics.summary.auto_repaired} auto-reparado(s)).`;
    } catch (err) {
      state.statusMessage = 'Error en diagnóstico: ' + (err.message || err);
    } finally {
      state.busy = false;
      render();
    }
  }

  async function testMic() {
    stopMicMeter();
    state.statusMessage = 'Comprobando micrófono…';
    render();
    try {
      const back = await apiFetch(API_BASE + '/voice-test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: 'mic', input_device: state.custom.input_device }),
      });
      state.statusMessage = back.mic && back.mic.ok
        ? `Micrófono activo (${back.mic.device_name || 'predeterminado'}, RMS=${back.mic.rms}).`
        : 'Micrófono sin señal en backend; revisa permisos.';
    } catch (err) {
      state.statusMessage = 'Error probando micrófono: ' + (err.message || err);
    }
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        state.micStream = stream;
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const src = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        src.connect(analyser);
        const buf = new Uint8Array(analyser.frequencyBinCount);
        const started = Date.now();
        state.micTimer = setInterval(() => {
          analyser.getByteTimeDomainData(buf);
          let sum = 0;
          for (let i = 0; i < buf.length; i++) {
            const v = (buf[i] - 128) / 128;
            sum += v * v;
          }
          state.micLevel = Math.min(1, Math.sqrt(sum / buf.length) * 4);
          const fill = backdrop && backdrop.querySelector('.ds-meter-fill');
          if (fill) fill.style.width = Math.round(state.micLevel * 100) + '%';
          if (Date.now() - started > 4000) {
            stopMicMeter();
            try { ctx.close(); } catch (_) {}
          }
        }, 100);
      } catch (_) {}
    }
    render();
  }

  function renderSmokeResult() {
    const s = state.smokeResult;
    if (!s || !Array.isArray(s.checks) || !s.checks.length) return '';
    return `<div class="ds-smoke-strip" data-testid="dive-smoke-strip">
      ${s.checks.map((c) => `
        <span class="ds-badge ${badgeClass(c.status)}" title="${esc(c.detail)}">
          ${esc(c.title)}${c.latency_ms != null ? ' · ' + esc(c.latency_ms) + ' ms' : ''}
        </span>`).join('')}
    </div>`;
  }

  async function runSmokeTest() {
    state.busy = true;
    state.statusMessage = 'Ejecutando prueba rápida de DIVE…';
    render();
    try {
      const res = await apiFetch(API_BASE + '/smoke-test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ run_cloud: true }),
      });
      state.smokeResult = res;
      state.statusMessage = res.ok
        ? `Prueba terminada en ${(res.duration_ms / 1000).toFixed(1)} s. ` + (res.attention ? `${res.attention} punto${res.attention === 1 ? '' : 's'} por revisar.` : 'Todo respondió.')
        : 'La prueba DIVE detectó un fallo; revisa las etiquetas.';
    } catch (err) {
      state.statusMessage = 'Error en prueba DIVE: ' + (err.message || err);
    } finally {
      state.busy = false;
      render();
    }
  }

  function renderAutoConfigSummary() {
    const r = state.autoConfigResult;
    if (!r || !r.optimal_combination) return '';
    const opt = r.optimal_combination;
    return `<div class="ds-auto-card" data-testid="dive-auto-summary">
      <strong>${r.saved ? 'Configuración guardada' : 'Configuración sin guardar'}</strong>
      <div class="ds-card-detail">
        Tu misma voz en su versión rápida · Conversar y ver la pantalla: ${esc(opt.fast_direct_model)} · Tareas: ${esc(opt.fast_tools_model)} · Razonar: ${esc(opt.reasoning_model)}
      </div>
    </div>`;
  }

  async function runAutoConfigure() {
    state.busy = true;
    state.statusMessage = 'Eligiendo, probando y guardando…';
    render();
    try {
      const res = await apiFetch(API_BASE + '/auto-configure', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ run_cloud: false }),
      });
      state.autoConfigResult = res;
      if (res.smoke_test) state.smokeResult = res.smoke_test;
      if (window.Axx && window.Axx.liveConversation && res.fast_voice) {
        window.Axx.liveConversation.fastVoice = true;
      }
      state.selectedProfile = 'recommended';
      state.statusMessage = res.ok
        ? 'Configuración elegida, probada y guardada. Tu voz sigue siendo la misma, en su versión rápida.'
        : 'Hay avisos: mira arriba lo que no contestó.';
    } catch (err) {
      state.statusMessage = 'Error en auto-configuración: ' + (err.message || err);
    } finally {
      state.busy = false;
      render();
    }
  }

  // The voice the owner chose in AXX, not a Windows one that speaks English.
  function testTts() {
    window.Axx.companion._forceVoiceReplyOnce = true;
    state.statusMessage = window.Axx.companion.speakReply('Hola, te escucho y así te hablo.') === false
      ? 'AXX tiene las respuestas en silencio.' : 'Así suena mi voz.';
    render();
  }

  function open(opts) {
    const o = opts || {};
    state.theme = o.theme === 'light' ? 'light' : (document.body.dataset.uiTheme === 'light' ? 'light' : 'dark');
    state.tab = o.tab === 'diagnostics' ? 'diagnostics' : 'setup';
    state.open = true;
    const root = ensureModal();
    root.hidden = false;
    render();
    if (state.tab === 'diagnostics') runDiagnostics();
    else loadDiscovery();
  }

  function close() {
    stopMicMeter();
    state.open = false;
    if (backdrop) backdrop.hidden = true;
  }

  window.Axx = window.Axx || {};
  window.Axx.diveSetup = {
    open,
    close,
    refresh: loadDiscovery,
    diagnose: runDiagnostics,
    getState: () => ({ ...state }),
  };
})();
