/* The desktop of a Space: one window per Act with what it is doing right now, plus the owner's console in the same folder.
 * It is one element that stays in place while Spaces refreshes, so windows, scroll and half-written messages survive. */
(() => {
  'use strict';
  const A = window.Axx = window.Axx || {}, KEY = 'axx.spaces.desk', CONSOLE = 'Consola', NARROW = 720, GAP = 12, MIN = [280, 220];
  const PATHS = {min: 'M6 18h12', max: 'M5 5h14v14H5z', close: 'M6 6l12 12M18 6L6 18', console: 'M4 5h16v14H4zM8 10l3 2.5L8 15M13 15h4', tidy: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'};
  const el = (tag, cls = '', text = '') => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS(svg.namespaceURI, 'path');
    for (const [k, v] of Object.entries({viewBox: '0 0 24 24', width: 15, height: 15, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true'})) svg.setAttribute(k, String(v));
    p.setAttribute('d', PATHS[name]); svg.append(p); return svg;
  }
  const store = {read() { try { const v = JSON.parse(localStorage.getItem(KEY) || '{}'); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch { return {}; } },
    write(id, places) { try { const all = this.read(); delete all[id]; localStorage.setItem(KEY, JSON.stringify(Object.fromEntries([...Object.entries(all).slice(-30), [id, places]]))); } catch { /* the layout is only a preference */ } }};

  function create() {
    const root = el('div', 'axx-desk'), area = el('div', 'axx-desk-area'), bar = el('div', 'axx-desk-bar');
    const panes = ['Escritorio', 'Consola', 'Chat', 'Actividad', 'Archivos', 'Control'];
    const drafts = new Map(), sending = new Set();
    let context = {};
    const wins = new Map(); let space = null, places = {}, front = 1, look = null;
    area.setAttribute('role', 'group'); area.setAttribute('aria-label', 'Escritorio del Space'); bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-label', 'Ventanas'); root.append(area, bar);
    const narrow = () => area.clientWidth < NARROW, keep = () => store.write(space.space_id, places);
    const place = name => (places[name] ||= {});

    /** Windows he has not moved share the desktop in tiles; a moved one stays where he left it, always reachable. */
    function arrange() {
      if (!area.isConnected || !area.clientWidth) return;
      const W = area.clientWidth, H = area.clientHeight, small = narrow(), shown = [...wins.values()].filter(w => !w.node.hidden); root.dataset.narrow = String(small);
      const free = shown.filter(w => place(w.name).x === undefined && !place(w.name).max), cols = Math.max(1, Math.min(free.length, Math.floor((W - GAP) / (MIN[0] + GAP)), Math.ceil(Math.sqrt(free.length * W / Math.max(H, 1) / 1.35))));
      const rows = Math.ceil(free.length / cols) || 1, h = Math.max(MIN[1], Math.floor((H - GAP * (rows + 1)) / rows));
      for (const w of shown) {
        const p = place(w.name), s = w.node.style; w.node.dataset.max = String(!small && p.max === true);
        if (small) { s.cssText = ''; continue; }
        if (p.max) { Object.assign(s, {left: GAP + 'px', top: GAP + 'px', width: W - 2 * GAP + 'px', height: H - 2 * GAP + 'px'}); continue; }
        if (p.x !== undefined) {
          const width = Math.max(MIN[0], Math.min(p.w, W - 2 * GAP)), height = Math.max(MIN[1], Math.min(p.h, H - 2 * GAP));
          Object.assign(s, {left: Math.max(0, Math.min(p.x, W - width)) + 'px', top: Math.max(0, Math.min(p.y, H - height)) + 'px', width: width + 'px', height: height + 'px'}); continue;
        }
        const i = free.indexOf(w), last = Math.floor(i / cols) === rows - 1, n = last ? free.length - cols * (rows - 1) : cols, cw = Math.floor((W - GAP * (n + 1)) / n);
        Object.assign(s, {left: GAP + (i % cols) * (cw + GAP) + 'px', top: GAP + Math.floor(i / cols) * (h + GAP) + 'px', width: cw + 'px', height: h + 'px'});
      }
    }
    function raise(w) { if (w.node.style.zIndex !== String(front)) w.node.style.zIndex = String(++front); for (const o of wins.values()) o.node.dataset.front = String(o === w); tasks(); }
    function show(w) { place(w.name).min = false; w.node.hidden = false; keep(); arrange(); raise(w); if (narrow()) w.node.scrollIntoView({block: 'start'}); w.head.focus({preventScroll: true}); }
    function hide(w) { place(w.name).min = true; w.node.hidden = true; keep(); arrange(); tasks(); bar.querySelector(`[data-win="${CSS.escape(w.name)}"]`)?.focus({preventScroll: true}); }
    function here(w) { const n = w.node; Object.assign(place(w.name), {x: n.offsetLeft, y: n.offsetTop, w: n.offsetWidth, h: n.offsetHeight, max: false}); }

    function follow(w, ev, move) {
      if (ev.button || narrow() || ev.target.closest('button')) return;
      ev.preventDefault(); raise(w); w.head.focus({preventScroll: true}); here(w); const p = place(w.name), from = {...p}, x = ev.clientX, y = ev.clientY, on = ev.currentTarget; on.setPointerCapture(ev.pointerId);
      const go = e => { move(p, from, e.clientX - x, e.clientY - y); arrange(); };
      const end = () => { on.removeEventListener('pointermove', go); on.removeEventListener('pointerup', end); on.removeEventListener('pointercancel', end); here(w); keep(); };
      on.addEventListener('pointermove', go); on.addEventListener('pointerup', end); on.addEventListener('pointercancel', end);
    }
    const drag = (p, from, dx, dy) => { p.x = Math.max(0, from.x + dx); p.y = Math.max(0, from.y + dy); };
    const size = (p, from, dx, dy) => { p.w = Math.max(MIN[0], from.w + dx); p.h = Math.max(MIN[1], from.h + dy); };

    function win(name) {
      let w = wins.get(name); if (w) return w;
      const node = el('section', 'axx-win'), head = el('header', 'axx-win-head'), title = el('strong', '', name), state = el('span', 'axx-win-state'), body = el('div', 'axx-win-body'), grip = el('i', 'axx-win-grip');
      node.setAttribute('aria-label', 'Ventana de ' + name); head.tabIndex = 0; head.setAttribute('role', 'group'); head.setAttribute('aria-label', 'Ventana de ' + name + '. Muévela con las flechas; con Mayúsculas cambias su tamaño');
      w = {name, node, head, state, body, seen: ''}; wins.set(name, w);
      const push = (label, sign, fn) => { const b = el('button'); b.type = 'button'; b.title = label; b.setAttribute('aria-label', label + ' ' + name); b.append(icon(sign)); b.addEventListener('click', fn); return b; };
      const big = () => { if (narrow()) return; const p = place(name); p.max = !p.max; keep(); arrange(); raise(w); };
      const face = el('span', 'axx-win-face'); w.face = face;
      head.append(face, title, state, push('Minimizar', 'min', () => hide(w)), push('Ampliar o restaurar', 'max', big)); if (name === CONSOLE) head.append(push('Cerrar', 'close', () => { node.remove(); wins.delete(name); tasks(); arrange(); }));
      head.addEventListener('pointerdown', ev => follow(w, ev, drag)); head.addEventListener('dblclick', ev => { if (!ev.target.closest('button')) big(); });
      grip.addEventListener('pointerdown', ev => follow(w, ev, size)); node.addEventListener('pointerdown', () => raise(w));
      head.addEventListener('keydown', ev => {
        const step = {ArrowLeft: [-24, 0], ArrowRight: [24, 0], ArrowUp: [0, -24], ArrowDown: [0, 24]}[ev.key];
        if (ev.target !== head || narrow()) return;
        if (step) { ev.preventDefault(); here(w); (ev.shiftKey ? size : drag)(place(name), {...place(name)}, ...step); arrange(); here(w); keep(); } else if (ev.key === 'Enter') { ev.preventDefault(); big(); }
      });
      node.append(head);
      if (name !== CONSOLE) {
        node.dataset.kind = 'internal';
        const nav = el('div', 'axx-win-nav');
        nav.setAttribute('role', 'group'); nav.setAttribute('aria-label', 'Vistas de ' + name);
        w.pane = panes.includes(place(name).pane) ? place(name).pane : 'Actividad';
        for (const label of panes) {
          const b = el('button', '', label);
          b.type = 'button'; b.dataset.pane = label;
          b.addEventListener('click', () => {
            place(name).pane = w.pane = label; keep(); fill(w, w.row, w.act);
            b.scrollIntoView({block: 'nearest', inline: 'nearest'});
          });
          nav.append(b);
        }
        node.append(nav); w.nav = nav;
      }
      node.append(body, grip); node.hidden = name !== CONSOLE && place(name).min === true; area.append(node); return w;
    }

    function tasks() {
      const was = root.contains(document.activeElement) && document.activeElement.dataset?.win, again = bar.matches(':active');
      if (again) return;
      const list = [...wins.values()].map(w => {
        const b = el('button', 'axx-desk-task'); b.type = 'button'; b.dataset.win = w.name; b.dataset.state = w.state.dataset.state || ''; b.dataset.ask = String(w.ask === true); b.setAttribute('aria-pressed', String(!w.node.hidden));
        b.setAttribute('aria-label', (w.node.hidden ? 'Abrir' : 'Minimizar') + ' la ventana de ' + w.name + (w.ask ? ' · pide tu permiso' : '')); b.append(el('span', '', w.name)); if (w.name === CONSOLE) b.prepend(icon('console'));
        b.addEventListener('click', () => w.node.hidden ? show(w) : w.node.dataset.front === 'true' || narrow() ? hide(w) : raise(w)); return b;
      });
      const tidy = el('button', 'axx-desk-task'); tidy.type = 'button'; tidy.append(icon('tidy'), el('span', '', 'Ordenar')); tidy.setAttribute('aria-label', 'Ordenar las ventanas'); tidy.addEventListener('click', () => { places = {}; keep(); for (const w of wins.values()) w.node.hidden = false; arrange(); tasks(); });
      const term = el('button', 'axx-desk-task'); term.type = 'button'; term.append(icon('console'), el('span', '', 'Mi consola')); term.setAttribute('aria-label', 'Abrir mi consola en esta carpeta'); term.addEventListener('click', openConsole);
      bar.replaceChildren(...list, el('i', 'axx-desk-gap'), ...(wins.has(CONSOLE) || !A.console ? [] : [term]), tidy);
      if (was) bar.querySelector(`[data-win="${CSS.escape(was)}"]`)?.focus({preventScroll: true});
    }
    const consoles = new Map();
    function openConsole() {
      if (!A.console || !space) return; const w = win(CONSOLE); let c = consoles.get(space.space_id); if (!c) consoles.set(space.space_id, c = A.console.create({space: space.space_id}));
      w.state.textContent = 'Windows · permisos del propietario'; show(w); if (!w.body.contains(c.root)) void c.mount(w.body);
    }
    root.addEventListener('axx-hand', ev => { if (ev.detail.held) openConsole(); });  // with the work in his hands he needs a place to work

    function chat(w) {
      const id = space.space_id, key = id + ':' + w.name;
      if (!w.chat) {
        const log = el('div', 'axx-win-thread'), form = el('form', 'axx-win-send');
        log.setAttribute('role', 'log'); log.setAttribute('aria-label', 'Chat con ' + w.name);
        const input = el('input', 'ss-field'), send = el('button', 'ss-btn', 'Enviar');
        input.setAttribute('aria-label', 'Pregunta para ' + w.name); input.maxLength = 4000;
        input.placeholder = 'Pregunta a ' + w.name; input.value = drafts.get(key) || '';
        input.addEventListener('input', () => drafts.set(key, input.value));
        const status = el('span', 'ss-sub'); status.setAttribute('role', 'status');
        form.append(input, send);
        form.addEventListener('submit', async e => {
          e.preventDefault();
          const text = input.value.trim();
          if (!text || sending.has(key) || space.space_id !== id || !context.ask) return;
          sending.add(key); send.disabled = true; status.textContent = 'Esperando a ' + w.name + '…';
          try {
            await context.ask(w.name, text);
            if (drafts.get(key)?.trim() === text) { drafts.delete(key); input.value = ''; }
            status.textContent = '';
          } catch (err) { status.textContent = err.message || String(err); }
          finally {
            sending.delete(key); send.disabled = false;
            if (space.space_id === id && wins.get(w.name) === w) fill(w, w.row, w.act);
          }
        });
        w.chat = {log, form, status};
      }
      const {log, form, status} = w.chat;
      const messages = context.thread(w.name);
      if (w.messages !== messages) {
        w.messages = messages;
        log.replaceChildren(...messages.map(m => el('p', '', m.who + ' · ' + m.content)));
        if (!messages.length) log.append(el('p', 'ss-sub', 'Pregúntale sobre este Space. Para corregir su misión usa Control.'));
        log.scrollTop = log.scrollHeight;
      }
      if (!w.body.contains(form)) w.body.replaceChildren(log, form, status);
    }

    function fill(w, row, act) {
      w.row = row; w.act = act;
      for (const b of w.nav.children) b.setAttribute('aria-pressed', String(b.dataset.pane === w.pane));
      const S = A.actScreens, state = act ? S.stateOf(row, act) : 'idle';
      const hand = act && S.controls(space, row, act), now = JSON.stringify([state, row?.mission_id, act?.goal, act?.screen, act?.steps, !!hand]);
      w.ask = !!act?.pending; w.node.dataset.ask = String(w.ask); w.node.dataset.held = String(act?.held === true);
      w.state.dataset.state = state; w.state.textContent = act?.taking ? 'Cediendo control' : act?.held ? 'En tus manos' : act?.pending ? 'Pide tu permiso' : act ? S.STATE[state] : 'Listo';
      const detail = context.detail, sid = space.space_id;
      const mission = detail?.missions?.find(m => m.mission_id === row?.mission_id);
      const frame = w.pane === 'Escritorio' ? context.frame() : null;
      const signature = JSON.stringify([w.pane, now, act?.console, act?.taking, space.revision, mission?.artifacts, detail?.missions?.length, context.paused, context.active]);
      if (w.pane === 'Chat') { w.seen = ''; chat(w); return; }
      if (signature === w.seen && frame === w.frame && detail?.resources?.length === w.resourceCount) return;
      w.seen = signature; w.frame = frame; w.resourceCount = detail?.resources?.length;
      const note = text => el('p', 'axx-win-rest', text);
      const button = (text, click) => { const b = el('button', 'ss-btn', text); b.type = 'button'; b.addEventListener('click', click); return b; };
      if (w.pane === 'Escritorio') {
        const label = {WINDOW: 'Ventana nativa del equipo', REMOTE: 'Sesión remota', DESKTOP: 'Escritorio vinculado', BROWSER: 'Navegador del Space'}[space.space_type];
        const img = el('img', 'axx-win-frame');
        if (frame) {
          img.alt = 'Última captura · ' + label;
          img.onerror = () => img.replaceWith(note('La captura no se pudo leer.'));
          img.src = frame;
        }
        w.body.replaceChildren(el('p', 'axx-win-goal', 'Ventana interna · ' + (label || 'Space sin escritorio')),
          frame ? img : note('No hay una superficie visual disponible.'),
          ...(label ? [button('Abrir entorno', context.environment)] : []));
        return;
      }
      if (w.pane === 'Consola') {
        const rows = [];
        for (const step of act?.steps || []) if (step.tool === 'console') {
          let text = step.said;
          try {
            const r = JSON.parse(text);
            text = [r.shell, r.pid && 'PID ' + r.pid, r.exit_code != null ? 'Salida ' + r.exit_code : r.ended].filter(Boolean).join(' · ') + '\n' + (r.output || r.error || '');
          } catch { /* the stored event may be truncated */ }
          rows.push((step.on || '') + '\n' + text);
        }
        const live = act?.console;
        if (live) rows.push(live.shell + ' · PID ' + live.pid + '\n' + live.command + '\n' + live.output);
        const log = el('pre', 'axx-win-log', rows.join('\n\n'));
        log.setAttribute('role', 'log');
        w.body.replaceChildren(rows.length ? log : note('Este Act aún no ha ejecutado comandos en la misión.'),
          ...(space.lifecycle_state === 'ARCHIVED' ? [] : [button('Mi consola de Windows', openConsole)]));
        log.scrollTop = log.scrollHeight;
        return;
      }
      if (w.pane === 'Archivos') {
        const delivered = (detail?.missions || []).flatMap(m => m.artifacts || []).filter(f => f.act_id === w.name || (!f.act_id && w.name === space.owner_act_id));
        const files = S.files(sid, [...new Set(delivered.map(f => typeof f === 'string' ? f : f.path || f.name).filter(Boolean))]);
        const resources = (detail?.resources || []).filter(r => r.path).map(r => S.fileButton(sid, r.path));
        w.body.replaceChildren(...(files ? [el('strong', '', 'Entregables de ' + w.name), files] : [note('Sin entregables de este Act.')]),
          ...(resources.length ? [el('strong', '', 'Recursos del Space'), ...resources] : []));
        return;
      }
      if (w.pane === 'Control') {
        if (!hand || !w.body.contains(hand)) w.body.replaceChildren(hand || note('Sin un paso activo que puedas intervenir.'));
        w.body.querySelector('.axx-win-actions')?.remove();
        const actions = el('div', 'axx-win-actions');
        if (context.active) actions.append(button(context.paused ? 'Reanudar misión' : 'Pausar misión', context.pause));
        if (act?.held) actions.append(button('Mi consola de Windows', openConsole));
        w.body.append(actions); return;
      }
      if (!act) { w.body.replaceChildren(el('p', 'axx-win-rest', 'Espera una misión. Escríbela arriba y verás aquí lo que hace.')); return; }
      const top = w.body.querySelector('.axx-screen-body')?.scrollTop || 0, old = w.body.querySelector('.axx-win-steps')?.scrollTop || 0; w.open ||= new Set();
      const view = S.screen(row, act, true); view.tabIndex = 0; view.setAttribute('role', 'region'); view.setAttribute('aria-label', 'Pantalla de ' + act.act_id);
      const goal = el('p', 'axx-win-goal', row.elsewhere ? 'En equipo · ' + row.elsewhere : act.goal); goal.title = act.goal || '';
      const steps = el('div', 'axx-win-steps'); if (act.steps.length) steps.append(S.steps(act, 8, w.open)); steps.hidden = !act.steps.length;
      // The controls stay in the document while they are the same: what he is typing must not blink.
      if (hand && w.body.contains(hand)) { for (const n of [...w.body.children]) if (n !== hand) n.remove(); w.body.prepend(goal, view, steps); } else w.body.replaceChildren(goal, view, steps, ...(hand ? [hand] : []));
      const inner = view.querySelector('.axx-screen-body'); if (inner) inner.scrollTop = top; steps.scrollTop = old;
    }

    return {
      root,
      update(next, faceOf = () => null, data = {}) {
        context = data;
        if (space?.space_id !== next.space_id) { area.replaceChildren(); wins.clear(); places = store.read()[next.space_id] || {}; }
        space = next;
        const current = A.actScreens?.team(space);
        const row = current?.elsewhere ? null : current, acts = new Map((row?.acts || []).map(a => [a.act_id, a]));
        const names = [...new Set([space.owner_act_id, ...(space.member_act_ids || []), ...acts.keys()])];
        for (const [name, w] of wins) if (name !== CONSOLE && !names.includes(name)) { w.node.remove(); wins.delete(name); }
        for (const name of names) { const w = win(name); if (!w.face.childElementCount) { const f = faceOf(name); if (f) w.face.append(f); } fill(w, row, acts.get(name)); }
        look ||= new ResizeObserver(arrange); look.observe(area);
        arrange(); if (!bar.contains(document.activeElement) || bar.querySelectorAll('[data-win]').length !== wins.size) tasks(); else for (const w of wins.values()) { const b = bar.querySelector(`[data-win="${CSS.escape(w.name)}"]`); if (b) { b.dataset.state = w.state.dataset.state || ''; b.dataset.ask = String(w.ask === true); } }
      }
    };
  }
  document.head?.append(Object.assign(el('link'), {rel: 'stylesheet', href: 'scripts/spaces/act-desktop.css'}));
  A.actDesktop = {create};
})();
