/* Presentation preferences only. Connect keeps ownership of sessions and permissions. */
(function (A) {
  'use strict';
  const KEY = 'axx.notch.agent-widgets.v1', IDS = ['codex', 'claude', 'antigravity'];
  // Defaults equal the colours in backend/mobile/widgets.py; the rest are optional alternatives.
  const palette = { green: '#10A37F', terracotta: '#D97757', blue: '#4285F4', violet: '#7C5CFF', amber: '#E0A83A', cyan: '#22B8CF' };
  const defaults = { density: 'comfortable', showPlan: true, showIntro: false, planFirst: false, order: IDS, colors: { codex: 'green', claude: 'terracotta', antigravity: 'blue' } };
  function clean(raw = {}) {
    const order = Array.isArray(raw.order) ? [...new Set(raw.order.filter(id => IDS.includes(id)))] : [];
    return { density: raw.density === 'compact' ? 'compact' : 'comfortable', showPlan: raw.showPlan !== false, showIntro: raw.showIntro === true, planFirst: raw.planFirst === true,
      order: [...order, ...IDS.filter(id => !order.includes(id))], colors: Object.fromEntries(IDS.map(id => [id, palette[raw.colors?.[id]] ? raw.colors[id] : defaults.colors[id]])) };
  }
  let value = clean();
  try { const raw = localStorage.getItem(KEY); if (raw?.length < 8000) value = clean(JSON.parse(raw)); } catch {}
  function get() { return structuredClone(value); }
  function set(patch) {
    const next = clean({ ...value, ...patch, colors: { ...value.colors, ...patch.colors } });
    try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { return false; }
    value = next; window.dispatchEvent(new Event('axx-agent-widgets')); return true;
  }
  function accent(node, provider) { node.dataset.provider = provider; node.style.setProperty('--agent-accent', palette[value.colors[provider]]); }
  function el(tag, cls, text) { const node = document.createElement(tag); node.className = cls || ''; if (text) node.textContent = text; return node; }
  function controls() {
    const root = el('details', 'notch-widget-editor'); root.append(el('summary', '', 'Personalizar widgets'));
    const body = el('div', 'notch-widget-editor-body'); root.append(body);
    const status = el('span', 'notch-muted'); status.setAttribute('role', 'status');
    const fields = [];
    function save(patch) { status.textContent = set(patch) ? 'Cambios guardados' : 'No se pudieron guardar los cambios.'; }
    function select(key, title, options, provider) {
      const label = el('label', 'notch-widget-field', title), input = el('select', 'notch-field'); input.setAttribute('aria-label', title);
      for (const [id, name] of options) input.add(new Option(name, id));
      input.onchange = () => save(provider ? { colors: { [provider]: input.value } } : { [key]: input.value });
      label.append(input); body.append(label); fields.push({ input, key, provider });
    }
    select('density', 'Densidad de widgets', [['comfortable', 'Cómoda'], ['compact', 'Compacta']]);
    for (const [key, title] of [['showPlan', 'Mostrar widget del plan'], ['showIntro', 'Mostrar presentación'], ['planFirst', 'Plan antes de la conversación']]) {
      const label = el('label', 'notch-widget-field', title), input = el('input'); input.type = 'checkbox'; input.onchange = () => save({ [key]: input.checked }); label.append(input); body.append(label); fields.push({ input, key });
    }
    for (const [id, name] of [['codex', 'Codex'], ['claude', 'Claude'], ['antigravity', 'Antigravity']]) select('colors', 'Color de ' + name, [['green', 'Verde'], ['terracotta', 'Terracota'], ['blue', 'Azul'], ['violet', 'Violeta'], ['amber', 'Ámbar'], ['cyan', 'Cian']], id);
    const order = el('div', 'notch-widget-order'); body.append(el('span', 'notch-eyebrow', 'ORDEN DE LOS AGENTES'), order);
    function sync() {
      for (const { input, key, provider } of fields) { if (input.type === 'checkbox') input.checked = value[key]; else input.value = provider ? value.colors[provider] : value[key]; }
      const focusId = document.activeElement?.dataset.moveProvider;
      order.replaceChildren();
      value.order.forEach((id, index) => {
        const row = el('div', 'notch-row-between'); accent(row, id); row.append(el('span', '', { codex: 'Codex', claude: 'Claude', antigravity: 'Antigravity' }[id]));
        const move = el('button', 'notch-mode-link', index ? 'Subir' : 'Primero'); move.type = 'button'; move.disabled = !index; move.dataset.moveProvider = id; move.setAttribute('aria-label', 'Subir ' + id);
        move.onclick = () => { const next = [...value.order]; [next[index - 1], next[index]] = [next[index], next[index - 1]]; save({ order: next }); };
        row.append(move); order.append(row);
      });
      if (focusId) { const target = order.querySelector(`[data-move-provider="${focusId}"]`); (target?.disabled ? order.querySelector('button:not(:disabled)') : target)?.focus(); }
    }
    const reset = el('button', 'notch-mode-link', 'Restablecer diseño de agentes'); reset.type = 'button'; reset.onclick = () => save(structuredClone(defaults)); body.append(reset, status);
    window.addEventListener('axx-agent-widgets', sync); sync(); return root;
  }
  window.addEventListener('storage', event => { if (event.key !== KEY) return; try { value = clean(event.newValue?.length < 8000 ? JSON.parse(event.newValue) : {}); window.dispatchEvent(new Event('axx-agent-widgets')); } catch {} });
  A.agentWidgets = { get, set, accent, controls };
})(window.Axx || (window.Axx = {}));
