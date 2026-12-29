'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const scriptPath = path.join(__dirname, 'universal-connections.js');
const code = fs.readFileSync(scriptPath, 'utf8');

function makeNode(tag) {
  const node = {
    tagName: tag.toUpperCase(),
    id: '',
    className: '',
    textContent: '',
    value: '',
    innerHTML: '',
    firstChild: null,
    parentNode: null,
    dataset: {},
    style: {},
    children: [],
    attrs: {},
    classList: { toggle() {} },
    append(...items) {
      for (const item of items) {
        if (item && typeof item === 'object') item.parentNode = this;
        this.children.push(item);
      }
    },
    replaceChildren(...items) { this.children = [...items]; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    querySelector() { return null; },
  };
  return node;
}

const settingsView = makeNode('div');
const features = [];
const sandbox = {
  window: {},
  document: {
    getElementById(id) { return id === 'view-settings' ? settingsView : null; },
    createElement(tag) { return makeNode(tag); },
  },
  Axx: {
    FEATURES: features,
    backendRequest: async (method, url) => {
      if (url.endsWith('/overview')) {
        return { total_capabilities: 3, extensions_installed: 1, openapi_specs: 1, a2a_agents: 1, cost_ledger: { total_actual_or_estimated_usd: 0.0 } };
      }
      if (url.endsWith('/capabilities')) {
        return {
          capabilities: [
            { capability_id: 'c1', provider_id: 'ollama', category: 'intelligence', title: 'Ollama Cloud', transport: 'openai_compat', health_status: 'verified', native_vs_tool: 'native_model', paused: false, latency_ms_estimate: 420, input_modalities: ['text'], output_modalities: ['text'], permissions: ['inference:chat'], auth_mode: 'api_key_vault', schema_sha256: 'a1b2c3d4e5f6' },
            { capability_id: 'c2', provider_id: 'obsidian', category: 'knowledge', title: 'Obsidian Vault', transport: 'local_files', health_status: 'available', native_vs_tool: 'tool_adapter', paused: false, latency_ms_estimate: 40, input_modalities: ['text'], output_modalities: ['structured'], permissions: ['obsidian:read'], auth_mode: 'folder_authorization', schema_sha256: 'b2c3d4e5f6a1', icon: { id: 'diamond', color: 'violet' } },
            { capability_id: 'c3', provider_id: 'elevenlabs', category: 'voice', title: 'ElevenLabs TTS', transport: 'websocket', health_status: 'needs_config', native_vs_tool: 'tool_adapter', paused: false, latency_ms_estimate: 210, cost_model: { billable: true } },
          ],
        };
      }
      return { ok: true };
    },
  },
};
sandbox.window.Axx = sandbox.Axx;

// Ensure ZERO localStorage API calls in runtime code (ignore comments).
const codeNoComments = code.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/.*$/gm, '');
assert(!/\blocalStorage\s*[.[]/.test(codeNoComments), 'universal-connections.js must never call localStorage');

vm.runInNewContext(code, sandbox, { filename: scriptPath });

const uc = sandbox.Axx.universalConnections;
assert(uc, 'Axx.universalConnections must be exported');
assert.strictEqual(uc.categories.length, 13, '12 categories + all');
assert.strictEqual(uc.profiles.length, 6, '6 selection profiles');
assert.strictEqual(Object.keys(uc.states).length, 8, '8 real health states');
assert.strictEqual(uc.icons.length, 20, '20 selectable squircle icons');
assert(Array.isArray(uc.brandIcons) && uc.brandIcons.length >= 16, '16+ bespoke brand marks');
assert.strictEqual(uc.colors.length, 10, '10 Apple squircle finishes');
assert(features.some(f => f.id === 'universal-connections'), 'Feature registered in Axx.FEATURES');
assert.strictEqual(typeof uc.openCreateModal, 'function');
assert.strictEqual(typeof uc.closeCreateModal, 'function');
assert.strictEqual(typeof uc.openGoogleMcpModal, 'function');
assert.strictEqual(typeof uc.closeGoogleMcpModal, 'function');
assert.strictEqual(typeof uc.discoverLocal, 'function');
assert.strictEqual(typeof uc.setViewMode, 'function');
assert.strictEqual(typeof uc.setInspectorTab, 'function');

uc.refresh().then(() => {
  uc.setCategory('knowledge');
  uc.setProfile('private_local');
  uc.setViewMode('list');
  uc.setViewMode('grid');
  uc.toggleInspector('c2');
  uc.setInspectorTab('credentials');
  uc.setInspectorTab('appearance');
  uc.setInspectorTab('summary');
  uc.openGoogleMcpModal('google');
  uc.openGoogleMcpModal('mcp');
  uc.closeGoogleMcpModal();
  uc.openCreateModal();
  uc.closeCreateModal();
  assert(settingsView.children.length === 1, 'Connection center mounted into #view-settings');
  console.log('UNIVERSAL_CONNECTIONS_UI_PASS');
}).catch(err => {
  console.error(err);
  process.exit(1);
});
