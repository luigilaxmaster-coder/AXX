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
    dataset: {},
    style: {},
    children: [],
    attrs: {},
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = [...items]; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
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
      if (url.endsWith('/overview')) return { total_capabilities: 2, extensions_installed: 1 };
      if (url.endsWith('/capabilities')) {
        return {
          capabilities: [
            { capability_id: 'c1', provider_id: 'ollama', category: 'intelligence', title: 'Ollama Cloud', transport: 'openai_compat', health_status: 'verified', native_vs_tool: 'native_model', paused: false },
            { capability_id: 'c2', provider_id: 'obsidian', category: 'knowledge', title: 'Obsidian Vault', transport: 'local_files', health_status: 'available', native_vs_tool: 'tool_adapter', paused: false },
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
assert(features.some(f => f.id === 'universal-connections'), 'Feature registered in Axx.FEATURES');

uc.refresh().then(() => {
  uc.setCategory('knowledge');
  uc.setProfile('private_local');
  assert(settingsView.children.length === 1, 'Connection center mounted into #view-settings');
  console.log('UNIVERSAL_CONNECTIONS_UI_PASS');
}).catch(err => {
  console.error(err);
  process.exit(1);
});
