'use strict';

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');

const bundled = createRequire(
  path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json')
);
const { chromium } = bundled('playwright');

const AxxCodeDiff = require('./code-studio/code-diff.js');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ttf': 'font/ttf',
  '.woff2': 'font/woff2',
};

function startStaticServer(rootDir) {
  const server = http.createServer((req, res) => {
    const clean = decodeURIComponent((req.url || '/').split('?')[0]);
    const rel = clean === '/' ? 'Axx.html' : clean.replace(/^\/+/, '');
    const filePath = path.resolve(rootDir, rel);
    if (!filePath.startsWith(rootDir) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404).end('Not found');
      return;
    }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(filePath).toLowerCase()] || 'application/octet-stream' });
    fs.createReadStream(filePath).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

function testUnitCodeDiffSession() {
  const shaA = crypto.createHash('sha256').update('a').digest('hex');
  const shaB = crypto.createHash('sha256').update('b').digest('hex');
  const pktSha = crypto.createHash('sha256').update('pkt').digest('hex');
  const session = AxxCodeDiff.createHunkReviewSession({
    packet: {
      packet_sha256: pktSha,
      project_id: 'proj-unit',
      base_commit: 'abc123',
      branch: 'main',
      files: [
        { path: 'a.py', sha256: shaA, content: 'x = 1\ny = 2\n' },
        { path: 'b.py', sha256: shaB, content: 'z = 3\n' },
      ],
    },
    file_edits: [
      {
        path: 'a.py',
        expected_base_sha256: shaA,
        hunks: [
          { old_text: 'x = 1', new_text: 'x = 10' },
          { old_text: 'y = 2', new_text: 'y = 20' },
        ],
      },
      {
        path: 'b.py',
        expected_base_sha256: shaB,
        hunks: [{ old_text: 'z = 3', new_text: 'z = 30' }],
      },
    ],
  });

  const payload = session.toggleHunk('a.py', 1, false);
  assert.deepEqual(payload.accept_hunks['a.py'], [0]);
  assert.deepEqual(payload.accept_hunks['b.py'], [0]);
  assert.equal(payload.packet_sha256, pktSha);

  session.setChangeSet({
    changeset_id: 'cs-unit-1',
    project_id: 'proj-unit',
    status: 'proposed',
    files: [{ path: 'a.py', base_sha256: shaA, proposed_sha256: shaB }],
  });
  assert.equal(session.getState().canApply, false, 'Apply must be blocked without explicit user confirmation');
  session.setConfirmation(true);
  assert.equal(session.getState().canApply, true, 'Apply unlocks only after explicit confirmation');
  session.toggleHunk('a.py', 1, true);
  assert.equal(session.getState().canApply, false, 'Toggling hunks must invalidate prior confirmation and changeset');
  console.log('ok   unit: AxxCodeDiff CAS hunk session & confirmation gate');
}

const installTauriMock = () => {
  const sha256Hex = async (text) => {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
  };

  const disk = {
    'app.py': 'def compute_total(a, b):\n    return a - b\n\ndef format_total(v):\n    return str(v)\n\nx = compu\n',
    'utils.py': 'def greet(name):\n    return "hi " + name\n',
  };
  const snapshots = {};
  const calls = [];
  const changesets = new Map();
  const reviewsByCs = new Map();
  const packets = new Map();
  const drafts = new Map();

  const applyHunksToText = (orig, edit) => {
    let out = String(orig);
    for (const h of edit.hunks || []) {
      const idx = out.indexOf(h.old_text);
      if (idx < 0) throw new Error('Hunk target missing in ' + edit.path);
      out = out.slice(0, idx) + h.new_text + out.slice(idx + h.old_text.length);
    }
    return out;
  };

  const makeUnifiedDiff = (filePath, oldText, newText) => {
    if (oldText === newText) return '';
    const oldLines = oldText.split('\n');
    const newLines = newText.split('\n');
    const out = [`--- a/${filePath}`, `+++ b/${filePath}`];
    const maxLen = Math.max(oldLines.length, newLines.length);
    let inHunk = false;
    for (let i = 0; i < maxLen; i++) {
      const a = oldLines[i];
      const b = newLines[i];
      if (a !== b) {
        if (!inHunk) {
          out.push(`@@ -${i + 1},1 +${i + 1},1 @@`);
          inHunk = true;
        }
        if (a !== undefined) out.push('-' + a);
        if (b !== undefined) out.push('+' + b);
      } else {
        inHunk = false;
      }
    }
    return out.join('\n') + '\n';
  };

  localStorage.setItem(
    'axx.companion.v4',
    JSON.stringify({ version: 4, prefs: { provider: 'bridge', selection_mode: 'manual', apiConnection: 'Ollama local', model: 'qwen3:4b' } })
  );

  const flags = [
    { flag_id: 'code_studio_v1', enabled: true, revision: 1 },
    { flag_id: 'code_execution_v1', enabled: true, revision: 1 },
    { flag_id: 'agent_profiles_v1', enabled: true, revision: 1 },
  ];

  const acts = [
    { agent_id: 'act-dev', name: 'Dev', enabled: true, collaboration: { mention: 'Dev', review_required: true }, intelligence: { model_id: 'qwen3:4b' } },
    { agent_id: 'act-qa', name: 'QA', enabled: true, collaboration: { mention: 'QA' }, intelligence: { model_id: 'qwen3:4b' } },
  ];

  window.__codeStudioMockCalls = calls;
  window.__codeStudioMockDisk = disk;

  const desktop = { workWidth: 1920, workHeight: 1040, spaceLeft: 1660, spaceRight: 260, spaceAbove: 800, spaceBelow: 240 };

  window.__TAURI__ = {
    core: {
      invoke: async (name, args) => {
        if (name === 'native_status') {
          return { native: true, backendReady: true, backendError: null, shortcut: 'Alt+Shift+A', restoreShortcutAvailable: true, alwaysOnTop: true, desktop };
        }
        if (name === 'desktop_layout') return { ...desktop, ...args };
        if (name !== 'backend_request') return null;

        const { method, path: reqPath, body } = args;
        calls.push({ method, path: reqPath, body: body ? structuredClone(body) : null });

        if (reqPath === '/axx-api/agents/v1/flags') return { flags };
        if (reqPath === '/axx-api/agents/v1/profiles') return { profiles: acts, acts };
        if (reqPath === '/axx-api/chat/conversations') {
          return { conversations: [{ id: 'cs-chat', title: 'Code Studio', messages: [], draft: '', updated: Date.now(), mode: 'ask', context: [], links: [] }], groups: [], default_mode: 'ask' };
        }
        if (reqPath.startsWith('/axx-api/chat/conversations?id=')) {
          return { id: 'cs-chat', title: 'Code Studio', messages: [], draft: '', updated: Date.now(), mode: 'ask', context: [], links: [] };
        }
        if (reqPath === '/axx-api/status') return { ready: true, provider: 'Mock', details: { providers: [] } };
        if (reqPath === '/axx-api/providers') return { providers: [{ name: 'Ollama local', kind: 'ollama', model: 'qwen3:4b', enabled: true }] };
        if (reqPath === '/axx-api/models') return { models: ['qwen3:4b'] };

        if (reqPath === '/axx-api/code/v1/projects') {
          return { projects: [{ project_id: 'proj-e2e', project_root_ref: 'C:\\Projects\\e2e-repo' }] };
        }
        if (reqPath === '/axx-api/code/v1/projects/register') {
          return { project_id: 'proj-e2e', project_root: body.project_root };
        }
        if (reqPath.startsWith('/axx-api/code/v1/directory')) {
          return {
            entries: Object.keys(disk).map((p) => ({ name: p, path: p, directory: false })),
          };
        }
        if (reqPath.startsWith('/axx-api/code/v1/drafts')) {
          const url = new URL('http://local' + reqPath);
          const filePath = url.searchParams.get('path');
          if (filePath !== null) {
            const d = drafts.get(filePath);
            return d || { content: null, revision: 0 };
          }
          return { drafts: [] };
        }
        if (reqPath === '/axx-api/code/v1/drafts/save') {
          const prev = drafts.get(body.path) || { revision: 0 };
          const next = { ...body, revision: prev.revision + 1 };
          drafts.set(body.path, next);
          return next;
        }
        if (reqPath.startsWith('/axx-api/code/v1/file-transactions')) return { transactions: [] };
        if (reqPath === '/axx-api/code/v1/lsp/status') return { servers: { python: { installed: true, binary: 'pyright', status: 'live' } } };
        if (reqPath === '/axx-api/code/v1/dap/status') return { adapters: { debugpy: { status: 'ready' } } };
        if (reqPath === '/axx-api/code/v1/lsp/sync') return { lsp_status: 'live', binary: 'pyright', diagnostics: [] };
        if (reqPath.startsWith('/axx-api/code/v1/git/status')) return { head: 'deadbeef', dirty_files: [] };

        if (reqPath === '/axx-api/code/v1/documents/read') {
          const content = disk[body.path];
          if (content === undefined) throw new Error('File not found: ' + body.path);
          return {
            project_id: body.project_id,
            path: body.path,
            content,
            sha256: await sha256Hex(content),
            encoding: 'utf-8',
            line_ending: 'LF',
            read_only_degraded: false,
          };
        }

        if (reqPath === '/axx-api/code/v1/fim-suggest') {
          const pre = String(body.prefix || '');
          const last = pre.split('\n').pop() || '';
          const insertion = last.includes('compu') ? 'te_total' : '';
          return {
            language: body.language || 'python',
            insertion,
            reason: insertion ? 'symbol_prefix_completion' : 'context_indent',
            symbols_considered: 2,
            offline: true,
          };
        }

        if (reqPath === '/axx-api/code/v1/context/build') {
          const files = [];
          for (const sel of body.selections || []) {
            const content = disk[sel.path];
            const sha = await sha256Hex(content);
            if (sel.sha256 && sel.sha256 !== sha) throw new Error('CAS mismatch on context/build for ' + sel.path);
            files.push({
              path: sel.path,
              source_path: sel.path,
              sha256: sha,
              encoding: 'utf-8',
              line_ending: 'LF',
              start_line: 1,
              end_line: content.split('\n').length,
              content,
              complete_file: true,
              redacted: false,
            });
          }
          const packet = {
            schema_version: '1.0',
            project_id: body.project_id,
            act_id: body.act_id || null,
            base_commit: 'deadbeef',
            branch: 'main',
            files,
          };
          packet.packet_sha256 = await sha256Hex(JSON.stringify(packet));
          packets.set(packet.packet_sha256, packet);
          return { context: packet };
        }

        if (reqPath === '/axx-api/code/v1/hunk-preview') {
          const packet = packets.get(body.packet_sha256);
          if (!packet) throw new Error('Unknown CAS packet_sha256: ' + body.packet_sha256);
          const previews = [];
          const accepted_edits = [];
          for (const edit of body.file_edits || []) {
            const pktFile = packet.files.find((f) => f.path === edit.path);
            if (!pktFile) throw new Error('Unselected file: ' + edit.path);
            if (edit.expected_base_sha256 !== pktFile.sha256) throw new Error('CAS expected_base_sha256 mismatch for ' + edit.path);
            const hunks = edit.hunks || [];
            const acc = body.accept_hunks && body.accept_hunks[edit.path] ? body.accept_hunks[edit.path] : hunks.map((_, i) => i);
            const accSet = new Set(acc);
            const selHunks = hunks.filter((_, i) => accSet.has(i));
            const candEdit = { path: edit.path, expected_base_sha256: edit.expected_base_sha256, hunks: selHunks };
            const updated = selHunks.length ? applyHunksToText(pktFile.content, candEdit) : pktFile.content;
            if (selHunks.length) accepted_edits.push(candEdit);
            previews.push({
              path: edit.path,
              accepted_hunks: acc.slice().sort((a, b) => a - b),
              rejected_hunks: hunks.map((_, i) => i).filter((i) => !accSet.has(i)),
              diff: makeUnifiedDiff(edit.path, pktFile.content, updated),
              changed: updated !== pktFile.content,
              preview_sha256: await sha256Hex(updated),
            });
          }
          return {
            packet_sha256: packet.packet_sha256,
            files: previews,
            accepted_edits,
            files_changed: previews.filter((f) => f.changed).length,
          };
        }

        if (reqPath === '/axx-api/code/v1/changesets/propose') {
          if (!body.packet_sha256 || !packets.has(body.packet_sha256)) {
            throw new Error('Missing or invalid CAS packet_sha256 in changesets/propose');
          }
          const filesManifest = [];
          const proposedContents = {};
          for (const edit of body.file_edits || []) {
            const cur = disk[edit.path];
            const curSha = await sha256Hex(cur);
            if (edit.expected_base_sha256 !== curSha) {
              throw new Error(`CAS mismatch in propose for ${edit.path}`);
            }
            const nextText = applyHunksToText(cur, edit);
            const nextSha = await sha256Hex(nextText);
            filesManifest.push({
              path: edit.path,
              base_sha256: curSha,
              proposed_sha256: nextSha,
              encoding: 'utf-8',
              line_ending: 'LF',
            });
            proposedContents[edit.path] = nextText;
          }
          const cs = {
            schema_version: '1.0',
            changeset_id: body.changeset_id,
            project_id: body.project_id,
            workspace_id: body.workspace_id,
            agent_id: body.agent_id || 'user',
            base_commit: body.base_commit || 'deadbeef',
            branch: body.branch || 'main',
            status: 'proposed',
            files: filesManifest,
            packet_sha256: body.packet_sha256,
          };
          changesets.set(cs.changeset_id, { cs, proposedContents });
          return { changeset: cs };
        }

        if (reqPath === '/axx-api/code/v1/tests/run') {
          return {
            receipt: {
              report_id: body.report_id,
              passed: true,
              exit_code: 0,
              stdout_preview: 'Ran 2 tests in 0.01s\nOK',
              stderr_preview: '',
            },
          };
        }

        if (reqPath === '/axx-api/code/v1/changesets/review') {
          const review = {
            review_id: 1,
            changeset_id: body.changeset_id,
            reviewer_id: body.act_id || 'act-qa',
            verdict: 'approved',
            model: 'qwen3:4b',
            summary: 'VEREDICTO: APROBADO. Hunks verificados con CAS.',
          };
          (reviewsByCs.get(body.changeset_id) || reviewsByCs.set(body.changeset_id, []).get(body.changeset_id)).push(review);
          return { review };
        }

        if (reqPath === '/axx-api/code/v1/changesets/apply') {
          const entry = changesets.get(body.changeset_id);
          if (!entry) throw new Error('Unknown changeset: ' + body.changeset_id);
          for (const f of entry.cs.files) {
            const curSha = await sha256Hex(disk[f.path]);
            if (curSha !== f.base_sha256) throw new Error('CAS conflict on apply for ' + f.path);
          }
          for (const f of entry.cs.files) {
            snapshots[f.base_sha256] = disk[f.path];
            disk[f.path] = entry.proposedContents[f.path];
          }
          entry.cs.status = 'applied';
          return { changeset: structuredClone(entry.cs) };
        }

        if (reqPath === '/axx-api/code/v1/changesets/rollback') {
          const entry = changesets.get(body.changeset_id);
          if (!entry) throw new Error('Unknown changeset: ' + body.changeset_id);
          const restored = [];
          for (const f of entry.cs.files) {
            if (!(f.base_sha256 in snapshots)) throw new Error('Missing snapshot for ' + f.path);
            disk[f.path] = snapshots[f.base_sha256];
            restored.push({ path: f.path, restored_sha256: f.base_sha256 });
          }
          entry.cs.status = 'rolled_back';
          return { status: 'rolled_back', changeset_id: entry.cs.changeset_id, files: restored };
        }

        return {};
      },
    },
    event: { listen: async () => () => {} },
  };
};

(async () => {
  testUnitCodeDiffSession();

  const rootDir = path.join(__dirname, '..');
  const server = await startStaticServer(rootDir);
  const { port } = server.address();
  const executablePath =
    process.env.AXX_TEST_CHROMIUM ||
    path.join(process.env.LOCALAPPDATA, 'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe');

  const browser = await chromium.launch({ headless: true, executablePath });

  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1040 } });
    page.setDefaultTimeout(20000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));

    await page.addInitScript(installTauriMock);
    await page.goto(`http://127.0.0.1:${port}/Axx.html`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(window.Axx?.codeStudio && window.Axx?.companion && !window.Axx.companion.connecting));

    // 1. Open Code Studio & project
    await page.evaluate(() => Axx.companion.openFeature('agent'));
    await page.getByRole('button', { name: 'Abrir Code Studio', exact: true }).click();
    await page.waitForFunction(() => Axx.codeStudio.editor !== null, null, { timeout: 30000 });

    await page.locator('[data-code="root"]').fill('C:\\Projects\\e2e-repo');
    await page.getByRole('button', { name: 'Abrir proyecto', exact: true }).click();
    await page.locator('[data-code="browser"]').getByRole('button', { name: 'app.py', exact: true }).click();
    await page.waitForFunction(() => Axx.codeStudio.editor.getValue().includes('compute_total'));

    // 2. Inline FIM suggestion + Tab accept
    await page.evaluate(() => {
      const ed = Axx.codeStudio.editor;
      const lines = ed.getValue().split('\n');
      const idx = lines.findIndex((l) => l.includes('x = compu'));
      ed.focus();
      ed.setPosition({ lineNumber: idx + 1, column: lines[idx].length + 1 });
    });
    await page.locator('[data-code="fim-suggest"]').click();
    await page.waitForSelector('[data-code="fim-bar"]:not([hidden])');
    const fimPreview = await page.textContent('[data-code="fim-preview"]');
    assert(fimPreview && fimPreview.includes('te_total'), `Expected FIM insertion preview, got: ${fimPreview}`);

    await page.keyboard.press('Tab');
    await page.waitForFunction(() => Axx.codeStudio.editor.getValue().includes('x = compute_total'));
    assert.equal(await page.locator('[data-code="fim-bar"]').isVisible(), false, 'FIM bar should close after Tab accept');

    // Reset and also verify click-accept on FIM bar + toolbar Revisar hunks CAS button
    page.once('dialog', (d) => d.accept());
    await page.locator('[data-code="reload"]').click();
    await page.waitForFunction(() => Axx.codeStudio.editor.getValue().includes('x = compu'));

    await page.evaluate(() => {
      const ed = Axx.codeStudio.editor;
      const lines = ed.getValue().split('\n');
      const idx = lines.findIndex((l) => l.includes('x = compu'));
      ed.focus();
      ed.setPosition({ lineNumber: idx + 1, column: lines[idx].length + 1 });
    });
    await page.locator('[data-code="fim-suggest"]').click();
    await page.waitForSelector('[data-code="fim-bar"]:not([hidden])');
    await page.locator('[data-code="fim-accept"]').click();
    await page.waitForFunction(() => Axx.codeStudio.editor.getValue().includes('x = compute_total'));
    console.log('ok   e2e: inline FIM suggestion (Tab & click accept) in Monaco');

    // Toolbar "Revisar hunks CAS" builds context + previews dirty buffer hunk cleanly
    await page.locator('[data-code="hunk-review"]').click();
    await page.waitForSelector('[data-code="hunk-drawer"]:not([hidden])');
    assert.equal(await page.locator('.axx-hunk-file').count(), 1);
    await page.locator('[data-code="hunk-close"]').click();
    assert.equal(await page.locator('[data-code="hunk-drawer"]').isVisible(), false);

    // Reset app.py clean buffer so disk matches before CAS multi-file review
    page.once('dialog', (d) => d.accept());
    await page.locator('[data-code="reload"]').click();
    await page.waitForFunction(() => Axx.codeStudio.editor.getValue().includes('x = compu'));

    // 3. Build multi-file context & open interactive hunk review across 2 files
    await page.evaluate(async () => {
      const api = (m, p, b) => Axx.backendRequest(m, '/axx-api/code/v1/' + p, b);
      const { context } = await api('POST', 'context/build', {
        project_id: 'proj-e2e',
        selections: [{ path: 'app.py' }, { path: 'utils.py' }],
      });
      const appFile = context.files.find((f) => f.path === 'app.py');
      const utilsFile = context.files.find((f) => f.path === 'utils.py');
      await Axx.codeStudio.openHunkReview({
        packet: context,
        file_edits: [
          {
            path: 'app.py',
            expected_base_sha256: appFile.sha256,
            hunks: [
              { old_text: 'return a - b', new_text: 'return a + b' },
              { old_text: 'return str(v)', new_text: 'return f"{v}"' },
            ],
          },
          {
            path: 'utils.py',
            expected_base_sha256: utilsFile.sha256,
            hunks: [{ old_text: 'return "hi " + name', new_text: 'return f"hello {name}"' }],
          },
        ],
      });
    });

    await page.waitForSelector('[data-code="hunk-drawer"]:not([hidden])');
    const fileCards = await page.locator('.axx-hunk-file').count();
    const hunkCards = await page.locator('.axx-hunk-card').count();
    assert.equal(fileCards, 2, 'Expected 2 collapsible per-file diff cards');
    assert.equal(hunkCards, 3, 'Expected 3 hunk cards across 2 files');

    // Collapsible file card toggle
    await page.locator('.axx-hunk-file[data-path="utils.py"] > summary').click();
    assert.equal(await page.locator('.axx-hunk-file[data-path="utils.py"]').evaluate((el) => el.open), false);
    await page.locator('.axx-hunk-file[data-path="utils.py"] > summary').click();
    assert.equal(await page.locator('.axx-hunk-file[data-path="utils.py"]').evaluate((el) => el.open), true);

    // Verify CAS digests rendered in UI
    const casInfo = await page.evaluate(() => ({
      packetSha: document.querySelector('[data-packet-sha256]')?.dataset.packetSha256 || '',
      baseShas: [...document.querySelectorAll('[data-base-sha256]')].map((el) => el.dataset.baseSha256),
    }));
    assert.equal(casInfo.packetSha.length, 64, 'CAS packet_sha256 must be bound in drawer');
    assert.equal(casInfo.baseShas.length, 2, 'Both files must display expected_base_sha256');
    assert(casInfo.baseShas.every((s) => s.length === 64));

    // 4. Selective hunk Reject toggle -> updates /axx-api/code/v1/hunk-preview
    const rejectBtn = page.locator('.axx-hunk-file[data-path="app.py"] .axx-hunk-card[data-hunk-index="1"] [data-hunk-action="reject"]');
    await rejectBtn.click();
    await page.waitForFunction(() => {
      const btn = document.querySelector('.axx-hunk-file[data-path="app.py"] .axx-hunk-card[data-hunk-index="1"] [data-hunk-action="reject"]');
      return btn?.getAttribute('aria-pressed') === 'true';
    });

    const previewCall = await page.evaluate(() => {
      const list = window.__codeStudioMockCalls.filter((c) => c.path === '/axx-api/code/v1/hunk-preview');
      return list[list.length - 1];
    });
    assert.deepEqual(previewCall.body.accept_hunks['app.py'], [0], 'Rejected hunk #1 must be excluded from accept_hunks');
    assert.deepEqual(previewCall.body.accept_hunks['utils.py'], [0], 'Accepted hunk in utils.py must remain');
    console.log('ok   e2e: multi-file collapsible diff cards + selective hunk Accept/Reject + CAS binding');

    // 5. Propose -> Test -> QA Review -> Explicit Confirmation Gate (zero auto-apply!)
    await page.locator('[data-code="hunk-propose"]').click();
    await page.waitForFunction(() => Axx.codeStudio.getHunkReviewState()?.changeset?.status === 'proposed');

    await page.locator('[data-code="hunk-run-tests"]').click();
    await page.waitForSelector('[data-code="hunk-test-badge"]:not([hidden])');
    assert.equal(await page.getAttribute('[data-code="hunk-test-badge"]', 'data-passed'), 'true');

    await page.locator('[data-code="hunk-qa-review"]').click();
    await page.waitForFunction(() => document.querySelector('[data-code="qa-verdict"]')?.dataset.verdict === 'approved');
    const qaText = await page.textContent('[data-code="qa-verdict"]');
    assert(qaText && qaText.includes('Aprobado'), `Expected QA approved badge, got: ${qaText}`);

    const applyCallsBeforeConfirm = await page.evaluate(
      () => window.__codeStudioMockCalls.filter((c) => c.path === '/axx-api/code/v1/changesets/apply').length
    );
    assert.equal(applyCallsBeforeConfirm, 0, 'Must NEVER auto-apply before explicit user confirmation');
    assert.equal(await page.locator('[data-code="hunk-apply"]').isDisabled(), true, 'Apply button must stay disabled before confirmation checkbox');

    // Explicit user confirmation + Apply click
    await page.locator('[data-code="hunk-confirm-check"]').check();
    assert.equal(await page.locator('[data-code="hunk-apply"]').isDisabled(), false, 'Apply button unlocks after explicit confirmation');
    await page.locator('[data-code="hunk-apply"]').click();
    await page.waitForFunction(() => Axx.codeStudio.getHunkReviewState()?.changeset?.status === 'applied');

    const diskAfterApply = await page.evaluate(() => ({ ...window.__codeStudioMockDisk }));
    assert(diskAfterApply['app.py'].includes('return a + b'), 'Accepted hunk #0 must be applied to app.py');
    assert(diskAfterApply['app.py'].includes('return str(v)'), 'Rejected hunk #1 must NOT be applied to app.py');
    assert(diskAfterApply['utils.py'].includes('return f"hello {name}"'), 'Accepted hunk in utils.py must be applied');
    console.log('ok   e2e: explicit confirmation gate blocks auto-apply; apply writes only accepted hunks');

    // 6. Clean Rollback flow
    assert.equal(await page.locator('[data-code="hunk-rollback"]').isDisabled(), false, 'Rollback must be enabled after apply');
    await page.locator('[data-code="hunk-rollback"]').click();
    await page.waitForFunction(() => Axx.codeStudio.getHunkReviewState()?.changeset?.status === 'rolled_back');

    const diskAfterRollback = await page.evaluate(() => ({ ...window.__codeStudioMockDisk }));
    assert(diskAfterRollback['app.py'].includes('return a - b'), 'Rollback must restore app.py original content');
    assert(diskAfterRollback['utils.py'].includes('return "hi " + name'), 'Rollback must restore utils.py original content');
    console.log('ok   e2e: rollback restores exact pre-apply CAS snapshot');

    // 7. Zero horizontal overflow in dark & light themes + zero page errors
    for (const theme of ['dark', 'light']) {
      await page.evaluate((t) => Axx.interfaceTheme?.apply?.(t), theme);
      await page.waitForFunction((color) => {
        const surface = document.querySelector('[data-code="editor"] .monaco-editor-background');
        return surface && getComputedStyle(surface).backgroundColor === color;
      }, theme === 'dark' ? 'rgb(19, 24, 33)' : 'rgb(250, 251, 253)');
      const overflow = await page.evaluate(() => {
        const panel = document.getElementById('panel');
        return {
          docOverflow: document.documentElement.scrollWidth - window.innerWidth,
          panelOverflow: panel ? panel.scrollWidth - panel.clientWidth : 0,
        };
      });
      assert(overflow.docOverflow <= 1, `Horizontal document overflow in ${theme}: ${overflow.docOverflow}`);
      assert(overflow.panelOverflow <= 1, `Horizontal panel overflow in ${theme}: ${overflow.panelOverflow}`);
    }

    assert.deepStrictEqual(errors, [], `Uncaught page errors: ${errors.join('; ')}`);
    console.log('ok   e2e: zero horizontal overflow (light/dark) and zero page errors');
    console.log('\nPASS: test-code-studio-ui-e2e');
  } finally {
    await browser.close();
    server.close();
  }
})();
