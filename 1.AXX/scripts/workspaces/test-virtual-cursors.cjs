/** Browser contract for event-correlated visible virtual cursors. */
const path = require('node:path');
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const bundledRequire = createRequire(path.join(process.env.USERPROFILE,
  '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'));
const { chromium } = bundledRequire('playwright');

async function main() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.AXX_TEST_CHROMIUM || path.join(process.env.LOCALAPPDATA,
      'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe'),
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
    await page.setContent('<!doctype html><html><head></head><body></body></html>');
    await page.addStyleTag({ path: path.join(__dirname, '..', 'evolution-theme.css') });
    await page.addScriptTag({ path: path.join(__dirname, 'virtual-cursors.js') });

    const result = await page.evaluate(async () => {
      const overlay = new window.AxxVirtualCursors.VirtualCursorOverlay();
      const base = {
        cursor_id: 'forge-op-123', agent_id: 'FORGE', workspace_id: 'host', run_id: 'run-123',
        correlating_event_id: 'exec:op-123:pending', fencing_token: 7,
        lease_id: 'window-lease-1', observation_id: 'obs-123', surface_type: 'desktop',
        x: 120, y: 80, action_state: 'click',
      };
      const position = (node) => {
        const matrix = new DOMMatrixReadOnly(getComputedStyle(node).transform);
        return { x: matrix.m41, y: matrix.m42 };
      };
      overlay.applyTelemetryFrame({ ...base, event_type: 'tool.progress' });
      const node = document.querySelector('.axx-virtual-cursor[data-cursor-id="forge-op-123"]');
      const working = {
        exists: !!node?.isConnected,
        layerHiddenFromAccessibility: document.querySelector('.axx-virtual-cursor-layer')?.getAttribute('aria-hidden'),
        position: node ? position(node) : null,
        eventType: node?.dataset.eventType,
        agent: node?.dataset.agentId,
        tag: node?.querySelector('.axx-virtual-cursor-tag')?.textContent,
        ringWidth: node ? getComputedStyle(node.querySelector('.axx-virtual-cursor-ring')).width : null,
      };

      let rejectedMissing = false;
      try { overlay.applyTelemetryFrame({ ...base, correlating_event_id: '', event_type: 'tool.progress' }); }
      catch (_) { rejectedMissing = true; }
      let rejectedMalformed = false;
      try { overlay.applyTelemetryFrame({ ...base, correlating_event_id: { event: 'fake' }, event_type: 'tool.progress' }); }
      catch (_) { rejectedMalformed = true; }

      overlay.applyTelemetryFrame({ ...base, event_type: 'tool.dispatched', x: 140, y: 90, action_state: 'verified' });
      await new Promise((resolve) => setTimeout(resolve, 140));
      const verifiedNode = document.querySelector('.axx-virtual-cursor[data-cursor-id="forge-op-123"]');
      const verified = {
        eventType: verifiedNode?.dataset.eventType,
        state: verifiedNode?.dataset.actionState,
        position: verifiedNode ? position(verifiedNode) : null,
        count: document.querySelectorAll('.axx-virtual-cursor').length,
      };
      const metrics = { accepted: overlay.accepted, rejected: overlay.rejected };
      overlay.dispose();
      return { working, verified, rejectedMissing, rejectedMalformed, metrics,
        removedOnDispose: !document.querySelector('.axx-virtual-cursor-layer') };
    });

    assert.equal(result.working.exists, true);
    assert.equal(result.working.layerHiddenFromAccessibility, 'true');
    assert.deepEqual(result.working.position, { x: 120, y: 80 });
    assert.equal(result.working.eventType, 'tool.progress');
    assert.equal(result.working.agent, 'FORGE');
    assert.equal(result.working.tag, 'FORGE · click');
    assert.equal(result.working.ringWidth, '26px');
    assert.equal(result.rejectedMissing, true);
    assert.equal(result.rejectedMalformed, true);
    assert.equal(result.verified.eventType, 'tool.dispatched');
    assert.equal(result.verified.state, 'verified');
    assert.deepEqual(result.verified.position, { x: 140, y: 90 });
    assert.equal(result.verified.count, 1);
    assert.deepEqual(result.metrics, { accepted: 2, rejected: 2 });
    assert.equal(result.removedOnDispose, true);
    console.log('PASS: real correlated working and verified cursor frames render; missing/malformed events reject.');
  } finally {
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
