/* Consola: the owner's CMD and PowerShell inside AXX. The shells live in the backend; this only shows them and types.
 * One component for the Notch and for the folder of a Space. */
(() => {
  'use strict';
  const A = window.Axx = window.Axx || {};
  const base = '/axx-api/workspaces/v1/consoles', KEY = 'axx.console.v1', SHELLS = {powershell: 'PowerShell', cmd: 'CMD'};
  const PATHS = {folder: 'M3 6h6l2 2h10v11H3z', up: 'M12 19V5M6 11l6-6 6 6', window: 'M4 5h16v14H4zM4 9h16', stop: 'M7 7h10v10H7z', run: 'M8 5l11 7-11 7z', close: 'M6 6l12 12M18 6L6 18', plus: 'M12 5v14M5 12h14', copy: 'M8 8h12v12H8zM4 16V4h12'};
  const shown = new Map(), typed = [];  // what was typed is kept only while AXX is open: it can hold passwords
  const saved = (() => { try { const v = JSON.parse(localStorage.getItem(KEY) || '{}'); return {shell: SHELLS[v.shell] ? v.shell : 'powershell', path: typeof v.path === 'string' ? v.path : ''}; } catch { return {shell: 'powershell', path: ''}; } })();
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* preference only */ } };
  const call = (method, path, body) => A.backendRequest(method, base + path, body);
  const said = error => String(error?.message || error || '').replace(/^Error: /, '') || 'La consola no respondió.';
  const el = (tag, cls = '', text = '') => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS(svg.namespaceURI, 'path');
    for (const [k, v] of Object.entries({viewBox: '0 0 24 24', width: 15, height: 15, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true'})) svg.setAttribute(k, String(v));
    p.setAttribute('d', PATHS[name]); svg.append(p); return svg;
  }
  function button(label, name, fn, text = false) {
    const b = el('button', 'axx-con-btn'); b.type = 'button'; b.title = label; if (!text) b.setAttribute('aria-label', label);
    if (name) b.append(icon(name)); if (text) b.append(el('span', '', label)); b.addEventListener('click', fn); return b;
  }
  const short = path => { const parts = String(path || '').split('\\').filter(Boolean); return parts.length > 2 ? '…\\' + parts.slice(-2).join('\\') : path; };

  /** `space` fixes the folder to the one of that Space. */
  function create({space = ''} = {}) {
    let id = '', timer = 0, picking = false, at = -1, draft = '', note = '', flight = false, lastSize = '', resizeTimer = 0, ro = null;
    const root = el('section', 'axx-con'); root.setAttribute('aria-label', 'Consola');
    const bar = el('div', 'axx-con-bar'), tabs = el('div', 'axx-con-tabs'), log = el('div', 'axx-con-log'), pick = el('div', 'axx-con-pick'), form = el('form', 'axx-con-form');
    tabs.setAttribute('role', 'group'); tabs.setAttribute('aria-label', 'Consolas abiertas');
    log.tabIndex = 0; log.setAttribute('role', 'log'); log.setAttribute('aria-label', 'Salida de la consola');
    const mark = el('span', 'axx-con-mark', '›'), field = el('textarea'), go = button('Ejecutar', 'run', () => {}), halt = button('Detener', 'stop', stop);
    field.rows = 1; field.spellcheck = false; field.autocapitalize = 'off'; field.autocomplete = 'off'; field.setAttribute('aria-label', 'Comando');
    go.type = 'submit'; mark.setAttribute('aria-hidden', 'true'); form.append(mark, field, halt, go);
    const say = el('p', 'axx-con-say'); say.setAttribute('role', 'status');
    const meta = el('span', 'axx-con-meta');
    root.append(bar, tabs, pick, log, form, say);

    const state = () => shown.get(id) || null;
    function tell(text = '') { note = text; say.textContent = text; say.hidden = !text; }
    function syncSize() {
      if (!id || !log.isConnected || !log.clientWidth) return;
      const cols = Math.max(20, Math.min(400, Math.floor((log.clientWidth - 28) / 8)));
      const rows = Math.max(5, Math.min(120, Math.floor((log.clientHeight - 24) / 20)));
      const key = id + ':' + cols + 'x' + rows;
      if (key === lastSize) return;
      lastSize = key;
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => { if (id) void call('POST', '/' + id + '/resize', {cols, rows}).catch(() => {}); }, 250);
    }

    function head() {
      const s = state(), kinds = el('div', 'axx-con-kinds'); kinds.setAttribute('role', 'group'); kinds.setAttribute('aria-label', 'Tipo de consola');
      for (const [key, name] of Object.entries(SHELLS)) {
        const b = el('button', '', name); b.type = 'button'; b.setAttribute('aria-pressed', String((s?.shell || saved.shell) === key));
        b.addEventListener('click', () => { if (state()?.shell === key) return; saved.shell = key; save(); const same = [...shown.values()].find(c => c.shell === key && c.space === space); same ? show(same.id) : open(state()?.cwd || saved.path); });
        kinds.append(b);
      }
      const where = button(short(s?.cwd || saved.path) || 'Elegir carpeta', 'folder', () => { picking ? closePick() : browse(state()?.cwd || saved.path); }, true);
      where.classList.add('axx-con-where'); where.title = 'Cambiar de carpeta · ' + (s?.cwd || saved.path || ''); where.setAttribute('aria-expanded', String(picking));
      const parts = [];
      if (s?.pid) parts.push('PID ' + s.pid);
      if (s?.exit_code != null) parts.push('salida ' + s.exit_code);
      meta.textContent = parts.join(' · ');
      meta.dataset.error = String(s?.exit_code != null && s.exit_code !== 0);
      meta.hidden = !parts.length;
      bar.replaceChildren(kinds, where, meta,
        button('Nueva consola', 'plus', () => open(state()?.cwd || saved.path)),
        button('Copiar la salida', 'copy', () => navigator.clipboard?.writeText(log.innerText).then(() => tell('Copiado.'), () => tell('Windows no dejó copiar.'))),
        button('Abrir en una ventana de Windows', 'window', () => id && call('POST', '/' + id + '/window', {}).catch(e => tell(said(e)))),
        button('Cerrar esta consola', 'close', close));
      const all = [...shown.values()].filter(c => c.space === space);
      tabs.hidden = all.length < 2;
      tabs.replaceChildren(...all.map(c => { const b = el('button', '', SHELLS[c.shell] + ' · ' + (String(c.cwd).split('\\').filter(Boolean).pop() || c.cwd)); b.type = 'button'; b.setAttribute('aria-pressed', String(c.id === id)); b.dataset.busy = String(c.busy); b.addEventListener('click', () => show(c.id)); return b; }));
    }

    function line(item) {
      const s = state(), row = el('div', 'axx-con-line'); row.dataset.kind = item.kind;
      if (item.stream) row.dataset.stream = item.stream;
      if (item.kind === 'command') row.append(el('span', 'axx-con-cwd', (s.shell === 'powershell' ? 'PS ' : '') + short(item.cwd) + '> '), document.createTextNode(item.text));
      else row.textContent = item.text.replace(/\n+$/, '');
      return row;
    }
    function paint(all = false) {
      const s = state(); if (!s) { log.replaceChildren(); return; }
      const end = all || log.scrollHeight - log.scrollTop - log.clientHeight < 40;
      if (all) { log.replaceChildren(); s.rows = new Map(); s.fresh = new Set(s.items.keys()); }
      for (const seq of s.fresh) { const row = line(s.items.get(seq)), old = s.rows.get(seq); old ? old.replaceWith(row) : log.append(row); s.rows.set(seq, row); }
      s.fresh.clear();
      for (const seq of s.items.keys()) { if (seq >= s.first) break; s.items.delete(seq); s.rows.get(seq)?.remove(); s.rows.delete(seq); }
      if (end) log.scrollTop = log.scrollHeight;
    }
    function controls() {
      const s = state(), busy = Boolean(s?.busy && s.open);
      root.dataset.busy = String(busy); halt.hidden = !busy; field.disabled = Boolean(s && !s.open);
      field.placeholder = !s ? 'Abriendo…' : !s.open ? 'La consola se cerró. Abre otra con +.' : busy ? 'Trabajando… si te pregunta algo, responde aquí' : 'Escribe un comando y pulsa Enter';
    }
    function take(r) {
      const old = shown.get(r.id), s = old || {id: r.id, items: new Map(), rows: new Map(), fresh: new Set(), rev: 0, space};
      const moved = !old || s.cwd !== r.cwd || s.busy !== r.busy || s.open !== r.open || s.exit_code !== r.exit_code || s.pid !== r.pid;
      Object.assign(s, {shell: r.shell, pid: r.pid, cwd: r.cwd, busy: r.busy, open: r.open, exit_code: r.exit_code, rev: r.rev, first: r.first}); shown.set(r.id, s);
      for (const i of r.items || []) { s.items.set(i.seq, i); s.fresh.add(i.seq); }
      return moved;
    }
    async function read() {
      if (!id || flight) return; flight = true; const mine = id;
      try { const r = await call('GET', '/' + mine + '?since=' + (state()?.rev || 0)); if (mine === id) { const moved = take(r); paint(); if (moved) { if (!space && r.cwd) { saved.path = r.cwd; save(); } head(); } controls(); } }
      catch (e) { if (mine === id) { shown.delete(mine); id = ''; tell(said(e)); head(); controls(); } }
      finally { flight = false; }
    }
    function beat() { clearTimeout(timer); timer = setTimeout(async () => { if (!root.isConnected) return; if (!document.hidden) await read(); beat(); }, state()?.busy ? 150 : 700); }
    function show(next) { id = next; const s = state(); if (s) { saved.shell = s.shell; save(); } picking = false; pick.hidden = true; log.hidden = false; tell(); head(); paint(true); controls(); beat(); field.focus({preventScroll: true}); }
    async function open(path = '') {
      tell();
      try { const r = await call('POST', '', {shell: saved.shell, ...(space ? {space_id: space} : {path})}); take(r); show(r.id); }
      catch (e) { if (path && !space && /carpeta/.test(said(e))) { saved.path = ''; save(); return open(''); } tell(said(e)); head(); }
    }
    async function close() {
      if (!id) return; const old = id;
      await call('POST', '/' + old + '/close', {}).catch(() => {}); shown.delete(old); id = '';
      const next = [...shown.values()].filter(c => c.space === space).pop(); next ? show(next.id) : (log.replaceChildren(), open(saved.path));
    }
    async function send(text) {
      const s = state(); if (!s || !text.trim() && !s.busy) return;
      tell();
      if (!s.busy && /^(cls|clear|clear-host)$/i.test(text.trim())) { s.items.clear(); s.fresh.clear(); log.replaceChildren(); return; }
      try { await call('POST', '/' + id + '/input', {text}); s.busy = true; log.scrollTop = log.scrollHeight; await read(); beat(); } catch (e) { tell(said(e)); field.value = text; }
    }
    async function stop() { if (id) try { await call('POST', '/' + id + '/stop', {}); await read(); } catch (e) { tell(said(e)); } field.focus({preventScroll: true}); }

    function closePick() { picking = false; pick.hidden = true; log.hidden = false; head(); }
    async function browse(path) {
      let r; try { r = await call('GET', '/folders' + (path ? '?path=' + encodeURIComponent(path) : '')); } catch (e) { if (path) return browse(''); tell(said(e)); return; }
      picking = true; log.hidden = true; pick.hidden = false; head();
      const top = el('div', 'axx-con-bar'), list = el('div', 'axx-con-folders'); list.setAttribute('role', 'group'); list.setAttribute('aria-label', 'Carpetas');
      if (r.path) top.append(button(r.parent ? 'Subir a ' + r.parent : 'Ver los lugares', 'up', () => browse(r.parent)));
      top.append(el('strong', 'axx-con-path', r.path || '¿En qué carpeta trabajas?'));
      if (r.path) { const use = button('Usar esta carpeta', '', () => enter(r.path), true); use.classList.add('axx-con-main'); top.append(use); }
      for (const f of r.folders) { const b = button(f.name, 'folder', () => browse(f.path), true); list.append(b); }
      if (!r.folders.length) list.append(el('p', 'axx-con-say', 'No hay carpetas dentro.'));
      pick.replaceChildren(top, list); pick.querySelector('.axx-con-main, button')?.focus({preventScroll: true});
    }
    async function enter(path) {
      const s = state(); closePick(); if (!space) { saved.path = path; save(); }
      if (!s?.open || s.busy) return open(path);
      await send(s.shell === 'cmd' ? 'cd /d "' + path + '"' : "Set-Location -LiteralPath '" + path.replace(/'/g, "''") + "'"); field.focus({preventScroll: true});
    }

    form.addEventListener('submit', event => { event.preventDefault(); const text = field.value; const s = state(); if (text.trim() && !(s?.busy && s.items.size) && typed.at(-1) !== text) typed.push(text); at = -1; field.value = ''; size(); send(text); });
    const size = () => { field.rows = Math.min(6, field.value.split('\n').length); };
    field.addEventListener('input', size);
    field.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit(); }
      else if (event.key === 'c' && event.ctrlKey && field.selectionStart === field.selectionEnd && state()?.busy) { event.preventDefault(); stop(); }
      else if ((event.key === 'ArrowUp' || event.key === 'ArrowDown') && !field.value.includes('\n') && typed.length) {
        event.preventDefault(); if (at < 0) { if (event.key === 'ArrowDown') return; draft = field.value; at = typed.length; }
        at += event.key === 'ArrowUp' ? -1 : 1; at = Math.max(0, at); if (at >= typed.length) { at = -1; field.value = draft; } else field.value = typed[at];
      }
    });
    root.addEventListener('keydown', event => { if (event.key === 'Escape' && picking) { event.preventDefault(); event.stopPropagation(); closePick(); field.focus(); } });
    pick.hidden = true; tell(); head(); controls();
    return {
      root,
      async mount(host) {
        host.append(root);
        if (!ro && typeof ResizeObserver !== 'undefined') { ro = new ResizeObserver(syncSize); ro.observe(log); }
        if (id && state()) { head(); paint(true); controls(); beat(); syncSize(); return; }
        const mine = [...shown.values()].filter(c => c.space === space), alive = await call('GET', '').catch(() => ({consoles: []}));
        for (const c of mine) if (!alive.consoles.some(a => a.id === c.id)) shown.delete(c.id);
        const last = [...shown.values()].filter(c => c.space === space).pop(); last ? show(last.id) : await open(saved.path);
        syncSize();
      }
    };
  }
  const link = el('link'); link.rel = 'stylesheet'; link.href = 'scripts/notch/console.css'; document.head?.append(link);
  A.console = {create};
})();
