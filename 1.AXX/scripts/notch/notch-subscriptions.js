/* Read-only provider plans. The existing Connect service owns every query. */
(function (Axx) {
  'use strict';
  const names = { codex: 'Codex', claude: 'Claude Code', antigravity: 'Antigravity' };
  function el(tag, cls, text) { const node = document.createElement(tag); node.className = cls || ''; if (text !== undefined) node.textContent = text; return node; }
  function createSurface(onOpen) {
    const root = el('section', 'notch-subscriptions'); root.setAttribute('aria-label', 'Planes de tus coding agents');
    const heading = el('div', 'notch-row-between'); const refresh = el('button', 'notch-mode-link', 'Actualizar'); refresh.type = 'button'; refresh.setAttribute('aria-label', 'Actualizar planes de los agentes');
    const title=el('div','notch-agent-title');title.append(el('span','notch-eyebrow','TU EQUIPO'),el('h2','','Un espacio. Tres agentes.'));
    heading.append(title, refresh);
    const list = el('div', 'notch-provider-list'); const status = el('p', 'notch-muted notch-subscription-status'); status.setAttribute('role', 'status');
    root.append(heading, list, status);
    const widgets=Axx.agentWidgets?.controls();if(widgets)root.append(widgets);
    let data = [], at = 0, pending = false, visible = false, privacy = false, selectedProvider = 'codex';
    function render() {
      list.replaceChildren();
      if (privacy) { list.append(el('p', 'notch-muted', 'Los planes están ocultos por tu configuración de privacidad.')); return; }
      const prefs=Axx.agentWidgets?.get()||{order:Object.keys(names),showPlan:true};root.dataset.widgetDensity=prefs.density||'comfortable';
      for (const provider of prefs.order) {
        const row = data.find(item => item.provider === provider);
        const card = el('article', 'notch-provider-card'); card.dataset.provider = provider;
        Axx.agentWidgets?.accent(card,provider);
        const identity = el('button', 'notch-provider-identity'); identity.type = 'button'; identity.setAttribute('aria-label', 'Ver plan de ' + names[provider]); identity.setAttribute('aria-expanded', String(selectedProvider === provider));
        identity.addEventListener('click', () => { selectedProvider = provider; render(); root.querySelector(`[data-provider="${provider}"] .notch-provider-identity`)?.focus(); });
        const monogram = el('span', 'notch-provider-dot', ''); monogram.setAttribute('aria-hidden', 'true');
        const copy = el('div','notch-provider-copy'); copy.append(el('strong', '', names[provider]), el('span', 'notch-muted', prefs.showPlan?(row?.plan ? `Plan ${row.plan}` : 'Plan no informado'):'Cliente oficial'));
        const connection = el('span', 'notch-badge-chip', !row ? pending ? 'Consultando' : 'Sin datos' : row.stale ? 'Dato anterior' : row.connection === 'connected' ? 'Conectado' : row.connection === 'reachable' ? 'CLI disponible' : row.connection === 'reported' ? 'Estado recibido' : row.connection === 'disconnected' ? 'Sin sesión' : 'Sin sincronizar');
        identity.append(monogram, copy, connection); card.append(identity);
        const isSelected = selectedProvider === provider;
        card.dataset.expanded = String(isSelected);
        const windows = row?.windows || [];
        if (windows.length && isSelected && prefs.showPlan) {
          const allowances = el('div', 'notch-provider-allowances');
          for (const win of windows) {
            const pct = win.remaining_percent; const percent=Number.isFinite(pct)&&pct>=0&&pct<=100;
            const amount=win.remaining_amount; if(!percent&&(!Number.isFinite(amount)||amount<0))continue;
            const labels={'gemini-5h':'Gemini · 5 horas','gemini-weekly':'Gemini · semanal','3p-5h':'Claude y GPT · 5 horas','3p-weekly':'Claude y GPT · semanal'};
            const allowance = el('div'); const label = labels[win.label] || win.label || (win.window_minutes === 300 ? '5 horas' : win.window_minutes === 10080 ? 'Semanal' : 'Cuota del proveedor');
            const suffix=win.disabled?'deshabilitada':win.expired?'último saldo':'disponible';
            const caption = el('div', 'notch-row-between'); caption.append(el('span', '', label), el('strong', '', percent?`${pct}% · ${suffix}`:`${amount.toLocaleString()} · ${suffix}`));
            allowance.append(caption);
            if(percent){const meter = el('meter'); meter.min = 0; meter.max = 100; meter.value = pct; meter.setAttribute('aria-label', `${names[provider]} · ${label}`);allowance.append(meter);}
            if(win.disabled)allowance.append(el('small','notch-muted','Cuota deshabilitada por el proveedor'));
            if(win.expired)allowance.append(el('small','notch-muted','Ventana finalizada · espera un nuevo estado del cliente'));
            if (win.resets_at && Number.isFinite(win.resets_at)) allowance.append(el('small', 'notch-muted', 'Reinicia ' + new Date(win.resets_at * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' })));
            allowances.append(allowance);
          }
          card.append(allowances);
        } else if (isSelected && prefs.showPlan) {
          card.append(el('p', 'notch-muted', row?.reason || (pending ? 'Comprobando el cliente oficial…' : 'No se pudo consultar el cliente. Vuelve a actualizar.')));
        }
        const foot = el('div', 'notch-row-between');
        const checked = row?.quota_checked_at || row?.checked_at;
        foot.append(el('small', 'notch-muted', checked ? `${row.verification === 'client_report' || row.quota_source ? 'Cliente' : 'Consulta'} · ${new Date(checked * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'Sin datos verificables'));
        const actions = el('div', 'notch-actions-row');
        if (provider !== 'codex' && isSelected) {
          const setup = el('button', 'notch-mode-link', 'Sincronizar'); setup.type = 'button'; setup.setAttribute('aria-label', `Sincronizar estado de ${names[provider]}`);
          setup.addEventListener('click', async () => {
            setup.disabled = true;
            try {
              const result = await Axx.backendRequest('POST', '/axx-api/connect/subscriptions/setup', {provider});
              card.querySelector('.notch-subscription-setup')?.remove();
              const details = el('div', 'notch-subscription-setup');
              details.append(el('p', 'notch-muted', result.instructions));
              const copy = el('button', 'notch-pill-btn', 'Copiar conexión'); copy.type = 'button';
              copy.addEventListener('click', async () => { try { await navigator.clipboard.writeText(JSON.stringify(result.configuration, null, 2)); copy.textContent = 'Conexión copiada'; } catch { status.textContent = 'Abre Configuración avanzada para copiar el bloque de conexión.'; } });
              const advanced = el('details'); advanced.append(el('summary', '', 'Configuración avanzada'), el('p', 'notch-muted', result.instructions), el('p', 'notch-muted', result.settings_file));
              const code = el('pre', '', JSON.stringify(result.configuration, null, 2)); code.tabIndex = 0;
              advanced.append(code); details.append(copy, advanced); card.append(details);
            } catch { status.textContent = 'No se pudo preparar la conexión. Vuelve a actualizar.'; }
            finally { setup.disabled = false; }
          }); actions.append(setup);
        }
        const open = el('button', 'notch-mode-link', 'Abrir chat'); open.type = 'button'; open.setAttribute('aria-label', `Abrir chat de ${names[provider]}`); open.addEventListener('click', () => onOpen(provider)); actions.append(open); foot.append(actions); card.append(foot); list.append(card);
      }
    }
    window.addEventListener('axx-agent-widgets',()=>{const focused=document.activeElement?.closest('.notch-provider-card')?.dataset.provider;render();if(focused)root.querySelector(`[data-provider="${focused}"] .notch-provider-identity`)?.focus();});
    async function load(force = false) {
      if (pending || privacy) return; pending = true; refresh.disabled = true; status.textContent = 'Consultando tus clientes…';
      try {
        const results = await Promise.allSettled(Object.keys(names).map(async provider => {
          const query = '/axx-api/connect/subscriptions?provider=' + encodeURIComponent(provider) + (force ? '&refresh=1' : '');
          const response = await Axx.backendRequest('GET', query);
          if (response.provider !== provider) throw Error('Invalid subscription');
          data = [...data.filter(row => row.provider !== provider), response]; render();
          return response;
        }));
        if (results.every(result => result.status === 'rejected')) throw Error('Unavailable');
        for (let index = 0; index < results.length; index++) if (results[index].status === 'rejected') data = data.map(row => row.provider === Object.keys(names)[index] ? { ...row, stale: true } : row);
        at = Date.now(); status.textContent = 'El saldo pertenece al plan; una ventana de 5 horas no equivale a horas de conversación.';
      } catch { at = Date.now(); data = data.map(row => ({ ...row, stale: true })); status.textContent = 'No se pudo actualizar. Los últimos datos se conservan como anteriores.'; }
      finally { pending = false; refresh.disabled = false; render(); }
    }
    refresh.addEventListener('click', () => void load(true)); render();
    return { root, show(host, privateMode = false) { visible = true; const changed = privacy !== privateMode; privacy = privateMode; host.append(root); if (changed) render(); if (!privacy && Date.now() - at > 60000) void load(); }, hide() { visible = false; }, tick() { if (visible && Date.now() - at > 60000) void load(); } };
  }
  Axx.notchSubscriptions = { createSurface };
})(window.Axx || (window.Axx = {}));
