/* The work screen of each Act: the file, page or run it really has open, from the record of its Space's last mission.
 * One component for the Notch and for the full Spaces view. Nothing here is invented: no record, no screen. */
(() => {
  'use strict';
  const A = window.Axx = window.Axx || {};
  const base = '/axx-api/workspaces/v1/spaces';
  const ICON = {
    doc: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6', image: 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01', search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14M16 16l5 5',
    globe: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18', run: 'M4 5h16v14H4zM7 9l3 3-3 3M12 15h5', folder: 'M3 6h6l2 2h10v11H3z', chat: 'M4 5h16v11H9l-5 4z'
  };
  const APP = {text: 'doc', read_file: 'doc', write_file: 'doc', image: 'image', web_search: 'search', web_read: 'globe', run_python: 'run', list_files: 'folder', ask_act: 'chat', console: 'run', opencode: 'run', ask_model: 'chat', helpers: 'search', connection: 'globe'};
  const DID = {read_file: 'Leyó', write_file: 'Escribió', run_python: 'Ejecutó', web_search: 'Buscó', web_read: 'Abrió', list_files: 'Revisó la carpeta', ask_act: 'Preguntó a', measure: 'Midió', console: 'Ejecutó en su consola', opencode: 'Encargó a OpenCode', ask_model: 'Consultó a otro modelo', helpers: 'Miró qué ayudas tiene', connection: 'Usó la conexión'};
  const STATE = {running: 'Trabajando', done: 'Terminó', failed: 'Se detuvo', stopped: 'Se detuvo', blocked: 'No pudo empezar', waiting: 'Espera su turno'};
  const EMPTY = {running: 'Pensando el primer paso…', waiting: 'Espera su turno', blocked: 'Otro Act no terminó su parte', done: 'Terminó sin dejar archivos', failed: 'Se detuvo antes de abrir nada', stopped: 'Se detuvo antes de abrir nada'};
  const rows = new Map(), full = new Map(), picked = new Map();
  let flight = null, at = 0, seen = '';

  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  function icon(kind) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS(svg.namespaceURI, 'path');
    for (const [k, v] of Object.entries({viewBox: '0 0 24 24', width: 12, height: 12, fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true'})) svg.setAttribute(k, String(v));
    p.setAttribute('d', ICON[APP[kind]] || ICON.doc); svg.append(p); return svg;
  }
  // The record keeps the first 600 characters of a result, so its JSON is often cut: read the field, not the document.
  const every = (key, text) => [...String(text || '').matchAll(new RegExp('"' + key + '": "((?:[^"\\\\]|\\\\.)*)', 'g'))]
    .map(m => { try { return JSON.parse('"' + m[1].replace(/\\u[0-9a-f]{0,3}$/i, '') + '"'); } catch { return ''; } }).filter(Boolean);
  function words(kind, text) {
    const failed = every('error', text)[0]; if (failed) return failed;
    if (kind === 'web_search') return every('title', text).map(t => '• ' + t).join('\n');
    if (kind === 'web_read') return [every('title', text)[0], every('content', text)[0]].filter(Boolean).join('\n\n');
    if (kind === 'run_python') return [every('stdout', text)[0], every('stderr', text)[0]].filter(Boolean).join('\n') || 'Terminó sin escribir nada.';
    if (kind === 'list_files') return (String(text).match(/"files": \[(.*?)(\]|$)/s)?.[1].match(/"[^"]+"/g) || []).map(f => plain(f.slice(1, -1))).join('\n');
    if (kind === 'ask_act') return every('answer', text)[0] || '';
    if (kind === 'console') return every('output', text)[0] || 'Terminó sin escribir nada.';
    if (kind === 'opencode' || kind === 'ask_model') return every('answer', text)[0] || '';
    if (kind === 'helpers') return every('title', text).map(t => '• ' + t).join('\n') || 'Sin conexiones activadas.';
    if (kind === 'connection') return every('text', text).join('\n') || String(text || '').slice(0, 1200);
    return every('text', text)[0] || '';
  }
  const stateOf = (row, act) => act.state === 'running' && !/^(RUNNING|STARTING|UNCERTAIN)$/.test(row.status) ? 'stopped' : act.state;
  // The copy of an owner's file carries an identity in front of its name, so that it never replaces another.
  const plain = name => String(name || '').replace(/(^|[\\/])[0-9a-f]{32}-/g, '$1');
  const file = name => plain(name).split(/[\\/]/).pop();

  function screen(row, act, big = false) {
    const s = act.screen, state = stateOf(row, act), node = el('span', 'axx-screen');
    Object.assign(node.dataset, {state, kind: s?.kind || 'none', big: String(big)});
    if (!s) { node.append(el('span', 'axx-screen-empty', EMPTY[state])); return node; }
    const bar = el('span', 'axx-screen-bar'), body = el('span', 'axx-screen-body');
    bar.append(icon(s.kind), el('span', '', (row.elsewhere && !big ? 'En equipo · ' : '') + ((big ? plain(s.title) : file(s.title)) || DID[s.kind] || 'Paso'))); node.append(bar, body);
    if (s.kind === 'image') { const img = el('img'); img.alt = big ? 'Imagen ' + file(s.title) + ', hecha por ' + act.act_id : ''; img.src = 'data:' + s.mime + ';base64,' + s.base64; body.append(img); }
    else body.textContent = (s.kind === 'console' ? '> ' + s.title + '\n' : '') + ((s.kind === 'text' ? s.text + (s.truncated && big ? '\n…' : '') : words(s.kind, s.text)) || (s.ok === false ? 'Este paso falló.' : 'Sin texto que mostrar.'));
    return node;
  }
  // Who to show when there is room for one: whoever works now, else who left something of its own.
  const lead = row => row.acts.find(a => stateOf(row, a) === 'running') || row.acts.find(a => a.screen?.kind === 'image')
    || row.acts.find(a => a.screen && !['ATLAS', 'SENTINEL'].includes(a.act_id)) || row.acts.find(a => a.screen) || null;

  const of = id => rows.get(id) || null;
  /** The own Space of an Act, without missions, shows the last thing that Act did in a team, and says so. Any other Space shows only its own work. */
  function rowFor(space) {
    const own = of(space.space_id); if (own || (space.display_name || space.owner_act_id) !== space.owner_act_id) return own;
    const [last] = [...rows.values()].filter(r => r.acts.some(a => a.act_id === space.owner_act_id && a.screen)).sort((a, b) => b.at - a.at);
    return last ? {...last, elsewhere: last.instruction, acts: last.acts.filter(a => a.act_id === space.owner_act_id)} : null;
  }
  function mini(space) { const row = rowFor(space), act = row && lead(row); return act ? screen(row, act) : null; }

  /** The chosen Act's screen, large; the rest of the team in small, to switch; and its last steps. */
  function stage(space, redraw) {
    const id = space.space_id, brief = rowFor(space); if (!brief?.acts.length) return null;
    const row = !brief.elsewhere && full.get(id)?.mission_id === brief.mission_id ? {...full.get(id), status: brief.status} : brief;
    const act = row.acts.find(a => a.act_id === picked.get(id)) || row.acts.find(a => a.act_id === lead(row)?.act_id) || row.acts[0], state = stateOf(row, act);
    const box = el('section', 'axx-screens'); box.setAttribute('aria-label', 'Pantallas de trabajo');
    const view = screen(row, act, true); view.tabIndex = 0; view.setAttribute('role', 'region'); view.setAttribute('aria-label', 'Pantalla de ' + act.act_id);
    const line = el('p', 'axx-screen-line'); line.append(el('strong', '', act.act_id), el('em', '', STATE[state] || state), el('span', '', brief.elsewhere ? 'en equipo · ' + brief.elsewhere : act.goal)); line.dataset.state = state;
    if (row.acts.length > 1) {
      const team = el('div', 'axx-screen-team'); team.setAttribute('role', 'group'); team.setAttribute('aria-label', 'Elegir la pantalla de un Act');
      for (const a of row.acts) {
        const b = el('button', 'axx-screen-pick'); b.type = 'button'; b.setAttribute('aria-pressed', String(a === act)); b.setAttribute('aria-label', 'Ver la pantalla de ' + a.act_id + ' · ' + (STATE[stateOf(row, a)] || a.state));
        b.append(screen(row, a), el('span', '', a.act_id)); b.addEventListener('click', () => { picked.set(id, a.act_id); redraw(); }); team.append(b);
      }
      box.append(team);
    }
    box.append(view, line);
    const hand = controls(space, row, act); if (hand) box.append(hand);
    if (act.steps.length) box.append(steps(act, 5));
    return box;
  }
  const did = s => (DID[s.tool] || 'Usó ' + s.tool) + (s.on && s.tool !== 'list_files' ? ' ' + plain(s.on) : '') + (s.ok ? '' : ' · no salió');
  /** What the Act did, newest first. With `open`, each step unfolds what came out of it. */
  function steps(act, count, open = null) {
    const list = el('ol', 'axx-screen-steps'); list.setAttribute('aria-label', 'Últimos pasos de ' + act.act_id);
    for (const s of act.steps.slice(-count).reverse()) {
      const li = el('li'), when = Date.parse(s.at), text = open ? words(s.tool, s.said) : ''; li.dataset.ok = String(s.ok);
      const line = [icon(s.tool), el('span', '', did(s)), el('time', '', when ? new Date(when).toLocaleTimeString() : '')];
      if (text) {
        const more = el('details'), head = el('summary'); head.append(...line); more.open = open.has(s.at);
        more.addEventListener('toggle', () => { more.open ? open.add(s.at) : open.delete(s.at); });
        more.append(head, el('pre', '', text)); li.append(more);
      } else li.append(...line);
      list.append(li);
    }
    return list;
  }

  /* The owner speaks to one Act, takes its work in hand and gives it back, or answers what it asks. Kept as one element so that what he types survives a refresh. */
  const made = new Map();
  function controls(space, row, act) {
    const state = stateOf(row, act);
    if (row.elsewhere || !/^(RUNNING|PAUSED)$/.test(row.status) || !['running', 'waiting'].includes(state)) return null;
    const key = row.mission_id + ':' + act.act_id; let c = made.get(key);
    if (!c) { if (made.size > 40) made.clear(); made.set(key, c = build(space.space_id, row.mission_id, act.act_id)); }
    c.update(act); const typing = document.activeElement === c.field;
    if (typing) queueMicrotask(() => { if (c.field.isConnected && document.activeElement !== c.field) c.field.focus({preventScroll: true}); });
    return c.root;
  }
  function build(sid, mission, act) {
    const root = el('div', 'axx-hand'), ask = el('div', 'axx-hand-ask'), form = el('form', 'axx-hand-form'), field = el('input'), say = el('p', 'axx-hand-say');
    let held = false, taking = false, busy = false, note = '', pending = null;
    const push = (text, cls = '') => { const b = el('button', 'axx-hand-btn ' + cls, text); b.type = 'button'; return b; };
    const send = push('Enviar'), take = push('Tomar control', 'axx-hand-take'), yes = push('Permitir', 'axx-hand-main'), no = push('No');
    send.type = 'submit'; field.type = 'text'; field.maxLength = 4000; field.autocomplete = 'off'; field.placeholder = 'Dile algo a ' + act + '…'; field.setAttribute('aria-label', 'Mensaje para ' + act);
    say.setAttribute('role', 'status'); form.append(field, send, take); ask.append(el('span'), yes, no); root.append(ask, form, say);
    const act_ = async (fn, done) => { if (busy) return; busy = true; root.setAttribute('aria-busy', 'true'); try { await fn(); note = done; } catch (e) { note = String(e?.message || e).replace(/^Error: /, ''); } busy = false; root.removeAttribute('aria-busy'); paint(); };
    const direct = (action, text = '') => A.backendRequest('POST', base + '/' + sid + '/run-direct', {mission_id: mission, act_id: act, action, ...(text ? {text} : {})}).then(r => { held = r?.held === true; taking = r?.taking === true; });
    form.addEventListener('submit', ev => { ev.preventDefault(); const text = field.value.trim(); if (text) void act_(async () => { await direct('tell', text); field.value = ''; }, held ? 'Guardado: lo leerá cuando se lo devuelvas.' : 'Se lo dije: lo leerá en su próximo paso.'); });
    take.addEventListener('click', () => void act_(async () => { const text = field.value.trim(); await direct(held ? 'give' : 'take', held ? text : ''); if (!held) field.value = ''; root.dispatchEvent(new CustomEvent('axx-hand', {bubbles: true, detail: {act, held}})); }, ''));
    yes.addEventListener('click', () => { const id = pending?.operation_id; if (id) void act_(async () => { await A.backendRequest('POST', '/axx-api/commands/execute', {operation_id: id, approved: true}); pending = null; }, 'Permitido.'); });
    no.addEventListener('click', () => { const id = pending?.operation_id; if (id) void act_(async () => { await A.backendRequest('POST', '/axx-api/commands/cancel', {operation_id: id}); pending = null; }, 'No se hizo.'); });
    function paint() {
      root.dataset.held = String(held); ask.hidden = !pending;
      if (pending) ask.firstChild.textContent = act + ' quiere usar «' + pending.title + '» con ' + JSON.stringify(pending.inputs || {}).slice(0, 400);
      take.disabled = taking;
      take.textContent = taking ? 'Esperando el fin del paso…' : held ? 'Devolver a ' + act : 'Tomar control'; take.setAttribute('aria-pressed', String(held));
      say.textContent = note || (held ? 'Tú tienes el control. ' + act + ' está en pausa. Cambia lo que quieras en su carpeta y devuélveselo.' : ''); say.hidden = !say.textContent;
    }
    paint();
    return {root, field, update(now) { if (busy) return; const h = now.held === true, p = now.pending || null; if (h === held && p?.operation_id === pending?.operation_id && taking === !!now.taking) return; taking = !!now.taking; if (h !== held || p) note = ''; held = h; pending = p; paint(); }};
  }

  /* A file of a Space, opened: what an Act delivered or what the owner put in. */
  let sheet = null;
  async function openFile(sid, name) {
    if (!sheet) {
      sheet = el('dialog', 'axx-file'); sheet.append(el('header'), el('div', 'axx-file-body')); document.body.append(sheet);
      sheet.addEventListener('click', ev => { if (ev.target === sheet) sheet.close(); });
      sheet.addEventListener('keydown', ev => { ev.stopPropagation(); if (ev.key === 'Escape') { ev.preventDefault(); sheet.close(); } });
    }
    const [head, body] = sheet.children, title = el('strong', '', 'Abriendo…'), say = el('p', 'axx-file-say'), push = (text, fn) => { const b = el('button', 'axx-hand-btn', text); b.type = 'button'; b.addEventListener('click', fn); return b; };
    say.setAttribute('role', 'status');
    const reveal = push('Ver en su carpeta', () => A.backendRequest('POST', base + '/' + sid + '/reveal', {name}).then(() => sheet.close(), e => { say.textContent = String(e?.message || e); }));
    head.replaceChildren(title, reveal, push('Cerrar', () => sheet.close())); body.replaceChildren(say); if (!sheet.open) sheet.showModal();
    try {
      const f = await A.backendRequest('GET', base + '/' + sid + '/file?name=' + encodeURIComponent(name));
      title.textContent = f.name; sheet.setAttribute('aria-label', f.name);
      if (f.kind === 'image') { const img = el('img'); img.alt = f.name; img.src = 'data:' + f.mime + ';base64,' + f.base64; body.replaceChildren(img); }
      else if (f.kind === 'text') body.replaceChildren(el('pre', '', f.text || 'El archivo está vacío.'));
      else if (f.kind === 'directory') body.replaceChildren(el('pre', '', f.entries.join('\n') + (f.total > f.entries.length ? '\n… y ' + (f.total - f.entries.length) + ' más' : '')));
      else say.textContent = 'AXX no puede mostrar este tipo de archivo aquí (' + Math.max(1, Math.round(f.size / 1024)).toLocaleString('es') + ' KB). Ábrelo desde su carpeta.';
    } catch (e) { title.textContent = file(name); say.textContent = String(e?.message || e); }
  }
  function fileButton(sid, path, name = file(path)) {
    const b = el('button', 'axx-file-link', name); b.type = 'button'; b.title = 'Abrir ' + name; b.setAttribute('aria-label', 'Abrir ' + name); b.prepend(icon(/\.(png|jpe?g|webp|gif|svg)$/i.test(name) ? 'image' : 'text'));
    b.addEventListener('click', ev => { ev.stopPropagation(); void openFile(sid, path); }); return b;
  }
  function files(sid, artifacts) {
    const paths = (artifacts || []).map(a => typeof a === 'string' ? a : a?.path || a?.name).filter(Boolean); if (!paths.length) return null;
    const box = el('div', 'axx-files'); box.setAttribute('role', 'group'); box.setAttribute('aria-label', 'Entregables'); box.append(...paths.map(p => fileButton(sid, p))); return box;
  }

  /* What the owner lets his Acts use. Off until he turns it on; then it is remembered. */
  const GRANT_KEY = 'axx.spaces.grants';
  const granted = () => { try { const g = JSON.parse(localStorage.getItem(GRANT_KEY) || '{}'); return g.tools === true ? {tools: true, ...(g.console === true ? {console: true} : {})} : {}; } catch { return {}; } };
  function grants(changed = () => {}) {
    const box = el('div', 'axx-grants'), now = granted(), pair = {};
    for (const [key, text] of [['tools', 'Usar herramientas: archivos, web, código y vídeo, solo en la carpeta de este Space'],
      ['console', 'Consola, OpenCode, otros modelos y tus conexiones MCP. Cada Act decide cuándo usarlos']]) {
      const label = el('label', 'axx-grant'), check = pair[key] = el('input'); check.type = 'checkbox'; check.checked = now[key] === true; label.append(check, el('span', '', text)); box.append(label);
      check.addEventListener('change', () => {
        if (key === 'console' && check.checked) pair.tools.checked = true; if (key === 'tools' && !check.checked) pair.console.checked = false;
        try { localStorage.setItem(GRANT_KEY, JSON.stringify({tools: pair.tools.checked, console: pair.console.checked})); } catch { /* asked again next time */ } changed();
      });
    }
    return box;
  }

  /** Resolves to true when something on a screen changed. */
  async function refresh(id = '') {
    if (!flight && Date.now() - at > 1500) flight = A.backendRequest('GET', base + '/screens').then(r => {
      at = Date.now(); rows.clear(); for (const row of r?.screens || []) rows.set(row.space_id, row);
    }).catch(() => {}).finally(() => { flight = null; });  // a failure keeps what was last seen
    await flight;
    const row = of(id);
    if (row && (row.status === 'RUNNING' || full.get(id)?.mission_id !== row.mission_id || full.get(id)?.status !== row.status)) {
      const r = await A.backendRequest('GET', base + '/' + id + '/screen').catch(() => null);
      if (r?.screens?.[0]) { full.clear(); full.set(id, r.screens[0]); }
    }
    const now = JSON.stringify([[...rows.values()], full.get(id) || null]), changed = now !== seen; seen = now; return changed;
  }
  document.head?.append(Object.assign(el('link'), {rel: 'stylesheet', href: 'scripts/spaces/act-screens.css'}));
  /** The mission of a Space as its desktop shows it: every Act, whole. */
  const team = space => { const brief = rowFor(space), own = full.get(space.space_id); return brief && !brief.elsewhere && own?.mission_id === brief.mission_id ? {...own, status: brief.status} : brief; };
  A.actScreens = {of, mini, stage, refresh, words, team, screen, steps, controls, stateOf, STATE, granted, grants, fileButton, files};
})();
