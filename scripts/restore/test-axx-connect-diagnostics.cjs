// PROJECT RESTORE G1: the AX Connect card states why the engine is unusable (no runtime, empty or stale
// catalog) instead of showing a silent "disconnected", and the model test stays disabled without models.
// Runs the real 1.AXX/scripts/axx-connect.js in a VM with a minimal DOM; no backend, model or desktop effects.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict'), path = require('node:path');
const root = path.resolve(__dirname, '..', '..');
const elements = new Map();
function element(id) {
    const el = {id, textContent: '', hidden: false, disabled: false, value: '', innerHTML: '', children: [], onclick: null, onchange: null,
        classList: {toggle() {}, add() {}, remove() {}, contains() { return false; }},
        append(...items) { this.children.push(...items); }, replaceChildren(...items) { this.children = items; },
        addEventListener() {}, setAttribute() {}, querySelector() { return null; }, querySelectorAll() { return []; }, closest() { return element(null); }};
    return el;
}
const document = {getElementById(id) { if (!elements.has(id)) elements.set(id, element(id)); return elements.get(id); },
    createElement() { return element(null); }, addEventListener() {}, querySelector() { return null; }};
let engine = {};
const Axx = {isNative: () => true, companion: {data: {prefs: {provider: 'chatgpt', model: ''}, todos: []}, brain: {}, save() {}, syncProvider() {}},
    BrainClient: function () {}, backendRequest: async (method, url) => {
        if (url.endsWith('status?engine=1')) return {engine, executor: 'ready'};
        if (url.endsWith('history')) return [];
        return {};
    }};
Axx.BrainClient.prototype.connect = async () => {}; Axx.BrainClient.prototype.chat = async () => ({});
const context = {window: {Axx, addEventListener() {}}, document, Axx, console, setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
    crypto: {randomUUID: () => 'id'}, Option: function (t, v) { return {textContent: t, value: v}; }};
context.window.window = context.window;
vm.runInNewContext(fs.readFileSync(path.join(root, '1.AXX/scripts/axx-connect.js'), 'utf8'), context);
const status = () => document.getElementById('axx-connect-status').textContent;
const verify = () => document.getElementById('axx-connect-verify');
(async () => {
    assert.equal(typeof Axx.companion.refreshChatGPTUI, 'function', 'refreshChatGPTUI must be installed');
    engine = {state: 'disconnected', authenticated: false, models: [], runtime: {available: false},
        error: {code: 'RUNTIME_MISSING', message: 'x'}, diagnostic: 'No se encontró codex.exe. Define AXX_CODEX_PATH.'};
    await Axx.companion.refreshChatGPTUI();
    assert.match(status(), /AXX_CODEX_PATH/); assert.equal(verify().disabled, true);
    engine = {state: 'authenticated', authenticated: true, models: [], catalog_state: 'unavailable', runtime: {version: '0.160.0'},
        diagnostic: 'Catálogo de modelos no disponible: fixture.'};
    await Axx.companion.refreshChatGPTUI();
    assert.match(status(), /Catálogo de modelos no disponible/); assert.match(status(), /Codex 0\.160\.0/); assert.equal(verify().disabled, true);
    engine = {state: 'authenticated', authenticated: true, models: ['gpt-6.1-sol'], catalog_state: 'fresh', runtime: {version: '0.178.0'}, diagnostic: null};
    await Axx.companion.refreshChatGPTUI();
    assert.doesNotMatch(status(), /—/); assert.equal(verify().disabled, false);
    console.log('AXX_CONNECT_DIAGNOSTICS_PASS (runtime missing, empty catalog, healthy catalog)');
})().catch(error => { console.error(error); process.exit(1); });
