/* Consola: the owner's CMD and PowerShell inside AXX. The shells live in the backend; this only shows them and types.
 * One component for the Notch and for the folder of a Space. */
(() => {
  'use strict';
  const A = window.Axx = window.Axx || {};
  const base = '/axx-api/workspaces/v1/consoles', KEY = 'axx.console.v1', SHELLS = {powershell: 'PowerShell', cmd: 'CMD'};
  const PATHS = {folder: 'M3 6h6l2 2h10v11H3z', up: 'M12 19V5M6 11l6-6 6 6', window: 'M4 5h16v14H4zM4 9h16', stop: 'M7 7h10v10H7z', run: 'M8 5l11 7-11 7z', close: 'M6 6l12 12M18 6L6 18', plus: 'M12 5v14M5 12h14', copy: 'M8 8h12v12H8zM4 16V4h12'};
  const surfaces = new Map();
  let modules;
  function loadTerminal() {
    if (!modules) modules = Promise.all([
      import('../vendor/xterm/xterm.js'), import('../vendor/xterm/addon-fit.js'),
      new Promise((resolve, reject) => {
        const link = el('link'); link.rel = 'stylesheet'; link.href = 'scripts/vendor/xterm/xterm.css';
        link.onload = resolve; link.onerror = () => reject(Error('Faltan los estilos de terminal.'));
        document.head.append(link);
      })
    ]).catch(e => { modules = null; throw e; });
    return modules;
  }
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
    if (surfaces.has(space)) return surfaces.get(space);
    const shown = new Map();
    let id = '', picking = false, opening = false, resizeTimer, mounting;
    const root = el('section', 'axx-con'); root.setAttribute('aria-label', 'Consola');
    const bar = el('div', 'axx-con-bar'), tabs = el('div', 'axx-con-tabs');
    const log = el('div', 'axx-con-log'), pick = el('div', 'axx-con-pick');
    tabs.setAttribute('role', 'group'); tabs.setAttribute('aria-label', 'Consolas abiertas');
    const say = el('p', 'axx-con-say'); say.setAttribute('role', 'status');
    root.append(bar, tabs, pick, log, say);
    const state = () => shown.get(id);
    const visible = s => !!s && s === state() && !picking && log.clientWidth && log.clientHeight;
    function tell(text = '') { say.textContent = text; say.hidden = !text; }
    function focus() { if (visible(state())) state()?.term.focus(); }

    function fit(s) {
      if (!visible(s) || !s.open) return;
      const dim = s.fit.proposeDimensions();
      if (!dim) return;
      const cols = Math.min(400, Math.max(20, dim.cols)), rows = Math.min(120, Math.max(5, dim.rows));
      if (cols !== s.term.cols || rows !== s.term.rows) s.term.resize(cols, rows);
      if ((cols === s.cols && rows === s.rows) || s.resizing) return;
      s.resizing = true;
      call('POST', '/' + s.id + '/resize', {cols, rows}).then(() => {
        s.cols = cols; s.rows = rows;
        if (s.term.cols !== cols || s.term.rows !== rows) requestAnimationFrame(() => fit(s));
      }).catch(e => { if (visible(s)) tell(said(e)); }).finally(() => { s.resizing = false; });
    }
    new ResizeObserver(() => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => { if (state()) { fit(state()); follow(state()); } }, 65);
    }).observe(log);

    function copy(s) {
      if (!s) return;
      const buf = s.term.buffer.active;
      const text = s.term.getSelection() || Array.from({length: buf.length}, (_, i) =>
        buf.getLine(i)?.translateToString(true) || '').join('\n').trimEnd();
      if (!navigator.clipboard) return tell('El portapapeles no está disponible.');
      navigator.clipboard.writeText(text).catch(() => tell('Windows no dejó copiar.'));
      focus();
    }
    function head() {
      const s = state(), kinds = el('div', 'axx-con-kinds'); kinds.setAttribute('role', 'group'); kinds.setAttribute('aria-label', 'Tipo de consola');
      for (const [key, name] of Object.entries(SHELLS)) {
        const b = el('button', '', name); b.type = 'button'; b.setAttribute('aria-pressed', String((s?.shell || saved.shell) === key));
        b.addEventListener('click', () => { if (state()?.shell === key && state().open) return focus(); saved.shell = key; save(); const same = [...shown.values()].find(c => c.shell === key && c.open); same ? show(same.id) : open(state()?.cwd || saved.path); });
        kinds.append(b);
      }
      const where = button(short(s?.cwd || saved.path) || 'Elegir carpeta', 'folder', () => { picking ? closePick() : browse(state()?.cwd || saved.path); }, true);
      where.classList.add('axx-con-where'); where.setAttribute('aria-expanded', String(picking));
      where.title = 'Abrir otra consola en una carpeta · ' + (s?.cwd || saved.path || '');
      bar.replaceChildren(kinds, where,
        button('Nueva consola', 'plus', () => open(state()?.cwd || saved.path)),
        button('Copiar selección o salida', 'copy', () => copy(state())),
        button('Detener (Ctrl+C)', 'stop', () => { if (state()) input(state(), '\x03'); focus(); }),
        button('Abrir en una ventana de Windows', 'window', () => id && call('POST', '/' + id + '/window', {}).catch(e => tell(said(e)))),
        button('Cerrar esta consola', 'close', close));
      if (space) { where.disabled = true; where.title = 'Carpeta del Space · ' + (s?.cwd || ''); }
      const all = [...shown.values()];
      tabs.hidden = all.length < 2;
      tabs.replaceChildren(...all.map((c, i) => {
        const b = el('button', '', (i + 1) + ' · ' + SHELLS[c.shell] + (c.open ? '' : ' (cerrada)'));
        b.type = 'button'; b.title = c.cwd + ' · PID ' + c.pid;
        b.setAttribute('aria-pressed', String(c.id === id));
        b.addEventListener('click', () => show(c.id)); return b;
      }));
    }

    // Only one request in flight per direction. Never replay an ambiguous input failure.
    async function input(s, data) {
      if (!s.open || s.closing || A.designLabPreview) return;
      if (s.pending.length + data.length > 1048576) return tell('Entrada demasiado larga. Pega en partes más pequeñas.');
      s.pending += data;
      if (s.writing) return;
      s.writing = true;
      try {
        while (s.pending && !s.closing) {
          let end = Math.min(8192, s.pending.length);
          if (end < s.pending.length && /[\uD800-\uDBFF]/.test(s.pending[end - 1])) end--;
          const text = s.pending.slice(0, end); s.pending = s.pending.slice(end);
          await call('POST', '/' + s.id + '/input', {text});
        }
      } catch (e) { s.pending = ''; if (s === state()) tell(said(e)); }
      finally { s.writing = false; }
    }

    async function follow(s) {
      if (s.reading || !visible(s) || !s.open) return;
      s.reading = true;
      try {
        while (!s.closing && s.open && visible(s) && !document.hidden) {
          const r = await call('GET', '/' + s.id + '?since=' + s.rev + '&follow=1');
          if (s.closing) break;
          if (r.first > s.rev + 1) {
            s.term.reset();
            if (s === state()) tell('Se perdió parte de la salida mientras la pestaña estaba oculta.');
          }
          if (r.data) await new Promise(done => s.term.write(r.data, done));
          s.rev = r.rev; s.open = r.open;
          if (!s.open && s === state()) { s.exit_code = r.exit_code; head(); status(s); }
        }
      } catch (e) {
        if (visible(s)) {
          tell(said(e));
          if (!/cerró/.test(said(e))) setTimeout(() => follow(s), 900);
          else { s.open = false; head(); }
        }
      } finally { s.reading = false; }
    }

    function palette() {
      return document.body.dataset.uiTheme === 'light'
        ? {background: '#f8f9fd', foreground: '#202634', cursor: '#364fa0', selectionBackground: '#bccdf5'}
        : {background: '#0b0e14', foreground: '#e2e7f2', cursor: '#b0baf0', selectionBackground: '#374569'};
    }
    async function attach(s) {
      const [{Terminal}, {FitAddon}] = await loadTerminal();
      s.term = new Terminal({
        cols: s.cols, rows: s.rows, fontFamily: 'Consolas, "Cascadia Mono", monospace',
        fontSize: 14, lineHeight: 1.12, scrollback: 5000, cursorStyle: 'block',
        cursorBlink: !matchMedia('(prefers-reduced-motion: reduce)').matches,
        theme: palette(),
        minimumContrastRatio: 4.5, allowProposedApi: false
      });
      s.fit = new FitAddon(); s.term.loadAddon(s.fit);
      s.view = el('div', 'axx-con-screen');
      s.view.style.background = s.term.options.theme.background;
      log.replaceChildren(s.view);
      s.term.open(s.view);
      s.term.textarea.setAttribute('aria-label', 'Terminal ' + SHELLS[s.shell]);
      s.term.onData(data => input(s, data));
      s.term.attachCustomKeyEventHandler(e => {
        if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.key === 'F6') {
          e.preventDefault(); bar.querySelector('[aria-pressed="true"]')?.focus(); return false;
        }
        if (e.type !== 'keydown' || !e.ctrlKey || e.altKey) return true;
        if (e.key.toLowerCase() === 'c' && (e.shiftKey || s.term.hasSelection())) {
          e.preventDefault(); copy(s); s.term.clearSelection(); return false;
        }
        if (e.key.toLowerCase() === 'v') {
          if (e.shiftKey && navigator.clipboard) {
            e.preventDefault();
            navigator.clipboard.readText().then(text => { if (visible(s)) s.term.paste(text); })
              .catch(() => tell('Windows no dejó pegar.'));
          }
          return false;
        }
        return true;
      });
      if (s.data) s.term.write(s.data);
      delete s.data;
    }
    function status(s) {
      tell(s.open ? '' : 'Proceso terminado' + (s.exit_code != null ? ' (' + s.exit_code + ')' : '') + '. Pulsa + para abrir otra consola.');
    }
    function show(next) {
      id = next; const s = state(); saved.shell = s.shell; save();
      picking = false; pick.hidden = true; log.hidden = false;
      if (s.view.parentNode !== log) log.replaceChildren(s.view);
      const theme = palette();
      if (s.term.options.theme.background !== theme.background) {
        s.term.options.theme = theme; s.view.style.background = theme.background;
      }
      head(); status(s); fit(s); focus(); follow(s);
    }
    async function open(path = '') {
      if (opening || A.designLabPreview) return;
      opening = true; tell('Abriendo terminal…');
      let s;
      try {
        await loadTerminal();
        const request = {shell: saved.shell, backend: 'conpty',
          ...(space ? {space_id: space} : {path})};
        try { s = await call('POST', '', request); }
        catch (e) {
          if (space || !path || !/carpeta/.test(said(e))) throw e;
          saved.path = ''; save(); s = await call('POST', '', {...request, path: ''});
        }
        if (s.backend !== 'conpty') throw Error('Actualiza el backend de AXX para activar la terminal interactiva.');
        s.pending = '';
        await attach(s);
        shown.set(s.id, s); show(s.id);
        if (!space) { saved.path = s.cwd; save(); }
      } catch (e) {
        s?.term?.dispose();
        if (s?.id) await call('POST', '/' + s.id + '/close', {}).catch(() => {});
        if (state()) log.replaceChildren(state().view);
        tell(said(e)); head();
      } finally { opening = false; }
    }
    async function close() {
      const s = state(); if (!s || s.closing || opening) return;
      s.closing = true;
      try { await call('POST', '/' + s.id + '/close', {}); }
      catch (e) { if (!/cerró/.test(said(e))) { s.closing = false; tell(said(e)); follow(s); return; } }
      shown.delete(s.id); s.term.dispose();
      if (state()) { head(); return; }
      id = ''; log.replaceChildren();
      if (shown.size) show([...shown.keys()].pop());
      else {
        closePick();
        tell('Consola cerrada. Pulsa + para abrir otra.');
        bar.querySelector('[aria-label="Nueva consola"]')?.focus();
      }
    }

    function closePick() { picking = false; pick.hidden = true; log.hidden = false; head(); focus(); }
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
    function enter(path) {
      // Never type a constructed cd command into a running editor, password prompt or shell.
      closePick(); open(path);
    }

    for (const event of ['keydown', 'keyup', 'keypress']) log.addEventListener(event, e => e.stopPropagation());
    log.addEventListener('mousedown', e => { if (e.target === log || e.target === state()?.view) focus(); });
    root.addEventListener('keydown', event => {
      if (event.key === 'Escape' && picking) { event.preventDefault(); event.stopPropagation(); closePick(); focus(); }
    });
    document.addEventListener('visibilitychange', () => { if (!document.hidden && state()) follow(state()); });
    pick.hidden = true; tell(); head();
    const surface = {
      root, focus,
      async mount(host) {
        if (A.designLabPreview) return;
        host.append(root);
        if (state()) { show(id); return; }
        if (!mounting) mounting = open(saved.path).finally(() => { mounting = null; });
        await mounting;
      }
    };
    surfaces.set(space, surface);
    return surface;
  }
  const link = el('link'); link.rel = 'stylesheet'; link.href = 'scripts/notch/console.css'; document.head?.append(link);
  A.console = {create};
})();
