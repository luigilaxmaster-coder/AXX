// Dive contract: the real 1.AXX/scripts/live/dive.js in a VM with a minimal DOM and a scripted LIVE engine.
// Checks registration in the shared catalogue, the features.dive switch, entry through the existing LIVE
// session, status-only polling (never capture without a click), Escape exit with interrupt, and hand-offs.
// No backend, model, capture or desktop effect.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict'), path = require('node:path');
const root = path.resolve(__dirname, '..', '..');
function node(tag) {
  return {nodeType: 1, tag, id: '', hidden: false, disabled: false, textContent: '', className: '', attrs: {}, children: [], listeners: {},
    setAttribute(k, v) { this.attrs[k] = v; if (k === 'id') this.id = v; }, removeAttribute(k) { delete this.attrs[k]; },
    addEventListener(t, f) { (this.listeners[t] ||= []).push(f); },
    append(...k) { this.children.push(...k); }, replaceChildren(...k) { this.children = k; },
    querySelector(sel) { return find(this, n => sel.startsWith('.') && (n.className || '').split(' ').includes(sel.slice(1))); },
    get textAll() { return [this.textContent, ...this.children.filter(Boolean).map(c => c.textAll || c.textContent || '')].join(' '); }};
}
function find(n, pred) { for (const c of (n.children || []).filter(Boolean)) { if (pred(c)) return c; const r = find(c, pred); if (r) return r; } return null; }
function buttons(n, out = []) { for (const c of (n.children || []).filter(Boolean)) { if (c.tag === 'button') out.push(c); buttons(c, out); } return out; }
const panel = node('div'), body = node('body'), head = node('head'), docListeners = {};
const document = {documentElement: {classList: {set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }}},
  body, head, visibilityState: 'visible',
  getElementById(id) { return id === 'panel' ? panel : find(panel, n => n.id === id) || find(body, n => n.id === id); },
  createElement: node, createTextNode: t => ({nodeType: 3, textContent: t}), querySelector: () => null,
  addEventListener(t, f) { (docListeners[t] ||= []).push(f); }};
const calls = [], timers = [];
let profileDive = true;
const engine = {active: false, sessionId: null, state: 'idle', label: 'En espera', plans: [], receipts: [], metrics: {lastPointing: null},
  _state: {conversationId: 'conv-1'},
  async profile() { calls.push(['profile']); return {profile: {features: {dive: profileDive}}}; },
  async saveProfile(patch, reason) { calls.push(['saveProfile', patch, reason]); profileDive = patch.features.dive; },
  async start(o) { calls.push(['start', o]); this.active = true; this.sessionId = 'sid-1'; this.state = 'listening'; this.label = 'Escuchando'; },
  interrupt() { calls.push(['interrupt']); }};
const FEATURES = [];
const Axx = {FEATURES, freefallLive: engine, designLabPreview: false,
  backendRequest: async (m, p, b) => { calls.push([m, p, b]); return p.startsWith('/axx-api/live/status')
    ? {session: {screen_shared: false, target: {title: 'Bloc de notas'}, perception: {mode: 'rest'}, control: {state: 'human'}}} : {ok: true}; },
  spacesStudio: {open() { calls.push(['spaces.open']); }}, magicPen: {active: false, state: 'idle', open() { calls.push(['pen.open']); this.active = true; this.state = 'opening'; }, isOpen() { return this.active; }},
  chatWorkspace: {async select(id) { calls.push(['chat.select', id]); }},
  companion: {openFeature(id) { calls.push(['openFeature', id]); return true; }}};
const cues = [], points = [], states = [];
const context = {window: {Axx}, document, console, Date, CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
  dispatchEvent(e) { if (e.type === 'axx-sound-cue') cues.push(e.detail.event); if (e.type === 'axx-magic-pen-point') points.push(e.detail); if (e.type === 'axx-dive-state') states.push(`${e.detail.open}|${e.detail.enabled}`); return true; }, setTimeout: (f, ms) => { timers.push({f, ms}); return timers.length; }, clearTimeout() {}};
vm.runInNewContext(fs.readFileSync(path.join(root, '1.AXX/scripts/live/dive.js'), 'utf8'), context);
const flush = () => new Promise(r => setImmediate(r));
(async () => {
  assert.ok(FEATURES.some(f => f.id === 'dive' && f.view === 'dive'), 'registered once in the shared catalogue');
  assert.ok(find(panel, n => n.id === 'view-dive'), '#view-dive mounted in the real panel');
  // Disabled in the LIVE profile: no LIVE start, no polling.
  profileDive = false;
  await Axx.dive.enter();
  assert.equal(calls.filter(c => c[0] === 'start').length, 0);
  assert.equal(Axx.dive.state.open, false);
  // The owner turns it on through the existing profile authority.
  await Axx.dive.setEnabled(true);
  assert.equal(JSON.stringify(calls.find(c => c[0] === 'saveProfile').slice(1)), JSON.stringify([{features: {dive: true}}, 'owner_enable_dive']));
  calls.length = 0; timers.length = 0;
  await Axx.dive.enter();
  assert.equal(JSON.stringify(calls.find(c => c[0] === 'start')), JSON.stringify(['start', {source: 'dive'}]));
  assert.ok(document.documentElement.classList.set.has('axx-dive-active'));
  assert.equal(timers.at(-1).ms, 1500);
  assert.deepEqual([...cues], [], 'Dive leaves its sound to the class that axx-resonance observes');
  await timers.at(-1).f(); await flush();
  const requests = calls.filter(c => c[0] === 'GET' || c[0] === 'POST');
  assert.ok(requests.length >= 1 && requests.every(c => c[0] === 'GET' && c[1].startsWith('/axx-api/live/status?live_session_id=sid-1')),
    'polling reads status only; no capture or share without a click');
  const hud = find(body, n => n.id === 'axx-dive-hud');
  assert.match(hud.textAll, /Bloc de notas/);
  assert.ok(buttons(hud).some(b => b.textContent === 'Compartir ventana' || (b.children[0]?.textContent === 'Compartir ventana')));
  // Escape interrupts the running LIVE action and leaves Dive; polling stops.
  let stopped = false; const event = {key: 'Escape', repeat: false, stopPropagation() { stopped = true; }};
  docListeners.keydown.forEach(f => f(event));
  assert.ok(stopped && calls.some(c => c[0] === 'interrupt') && Axx.dive.state.open === false);
  assert.ok(!document.documentElement.classList.set.has('axx-dive-active'));
  assert.deepEqual([...cues], [], 'no duplicate cue on leaving either');
  assert.deepEqual([...states].slice(-2), ['true|true', 'false|true'], 'Dive announces open/close for the Notch chip');
  assert.ok(states.every((s, i) => i === 0 || s !== states[i - 1]), 'announced only on change');
  const before = calls.length; await timers.at(-1).f(); await flush();
  assert.equal(calls.length, before, 'no status read after leaving Dive');
  // Hand-offs open the existing owners with the same conversation.
  await Axx.dive.enter(); Axx.dive.handOff('chat');
  assert.ok(calls.some(c => c[0] === 'chat.select' && c[1] === 'conv-1') && calls.some(c => c[0] === 'openFeature' && c[1] === 'chat'));
  await Axx.dive.enter(); Axx.dive.handOff('spaces'); assert.ok(calls.some(c => c[0] === 'spaces.open'));
  // Magic Pen: a verified pointing still inside its expiry is re-delivered once Pen has captured; an expired one never.
  engine.metrics.lastPointing = {x: 40, y: 60, observation_id: 'obs-1', expires_at_ms: Date.now() + 5000};
  timers.length = 0;
  await Axx.dive.enter(); Axx.dive.handOff('magic-pen'); assert.ok(calls.some(c => c[0] === 'pen.open'));
  const carry = timers.find(t => t.ms === 200);
  assert.ok(carry, 'waits for Magic Pen instead of dispatching blind');
  carry.f(); assert.equal(points.length, 0, 'nothing is delivered before Magic Pen has its capture');
  Axx.magicPen.state = 'selecting'; timers.at(-1).f();
  assert.equal(points.length, 1); assert.equal(points[0].observation_id, 'obs-1'); assert.equal(points[0].source, 'dive_hand_off');
  Axx.magicPen.active = false; Axx.magicPen.state = 'idle'; timers.length = 0;
  engine.metrics.lastPointing = {x: 1, y: 1, observation_id: 'obs-2', expires_at_ms: Date.now() - 1};
  await Axx.dive.enter(); Axx.dive.handOff('magic-pen');
  assert.ok(!timers.some(t => t.ms === 200) && points.length === 1, 'expired pointing is not carried');
  console.log('DIVE_CONTRACT_PASS (catalogue, profile switch, LIVE entry, status-only polling, Escape exit, hand-offs, pointing carry-over, no duplicate sound cues)');
})().catch(error => { console.error(error); process.exit(1); });
