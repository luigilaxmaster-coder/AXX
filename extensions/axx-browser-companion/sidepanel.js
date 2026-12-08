(() => {
  'use strict';

  let lastExtractedContext = null;

  function setStatus(message, isError = false) {
    const el = document.getElementById('status-line');
    if (!el) {
      return;
    }
    el.textContent = String(message || '');
    el.className = isError ? 'error' : '';
  }

  function parseAllowlist(raw) {
    return String(raw || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function isSafeDisplayHref(rawHref) {
    try {
      const parsed = new URL(String(rawHref || ''));
      return parsed.protocol === 'http:' || parsed.protocol === 'https:';
    } catch {
      return false;
    }
  }

  function renderExtractedContext(ctx) {
    lastExtractedContext = ctx || null;
    const banner = document.getElementById('quarantine-banner');
    if (banner) {
      if (ctx && (ctx.injection_detected || ctx.injection_quarantined)) {
        banner.textContent =
          'Prompt injection directives detected in untrusted page content and quarantined as inert text.';
        banner.classList.add('visible');
      } else {
        banner.textContent = '';
        banner.classList.remove('visible');
      }
    }

    const setText = (id, value, fallback = '-') => {
      const node = document.getElementById(id);
      if (node) {
        node.textContent = value ? String(value) : fallback;
      }
    };

    setText('out-untrusted', ctx ? `content_is_untrusted=${Boolean(ctx.content_is_untrusted)}` : '-');
    setText('out-title', ctx && ctx.title);
    setText('out-url', ctx && ctx.source_url);
    setText('out-canonical', ctx && ctx.canonical_url);
    setText('out-author', ctx && ctx.author);
    setText('out-published', ctx && ctx.published_at);
    setText('out-selection', ctx && ctx.selection, '(none)');
    setText('out-excerpt', ctx && (ctx.text_excerpt || ctx.article_text), '(none)');

    const linksList = document.getElementById('out-links');
    if (linksList) {
      while (linksList.firstChild) {
        linksList.removeChild(linksList.firstChild);
      }
      const links = ctx && Array.isArray(ctx.links) ? ctx.links : [];
      for (const item of links.slice(0, 40)) {
        if (!item || !isSafeDisplayHref(item.href)) {
          continue;
        }
        const li = document.createElement('li');
        const anchor = document.createElement('a');
        anchor.href = item.href;
        anchor.target = '_blank';
        anchor.rel = 'noopener noreferrer';
        anchor.textContent = item.text ? `${item.text} (${item.href})` : item.href;
        li.appendChild(anchor);
        linksList.appendChild(li);
      }
    }
  }

  function sendRuntimeMessage(payload) {
    if (typeof chrome === 'undefined' || !chrome.runtime || typeof chrome.runtime.sendMessage !== 'function') {
      return Promise.reject(new Error('Extension runtime unavailable outside browser extension context'));
    }
    return chrome.runtime.sendMessage(payload);
  }

  async function handleExtract() {
    setStatus('Extracting active tab context...');
    const allowlist = parseAllowlist(document.getElementById('origin-allowlist')?.value);
    try {
      const resp = await sendRuntimeMessage({ type: 'AXX_PANEL_EXTRACT', allowlist });
      if (!resp || !resp.ok) {
        setStatus((resp && resp.error) || 'Extraction blocked or failed', true);
        return;
      }
      renderExtractedContext(resp.context);
      setStatus('Extracted untrusted page context safely.');
    } catch (err) {
      setStatus(err && err.message ? err.message : String(err), true);
    }
  }

  async function handleSendToBridge() {
    if (!lastExtractedContext) {
      setStatus('Extract active tab context before sending to Axx.', true);
      return;
    }
    const mode = document.getElementById('bridge-mode')?.value || 'native';
    const bridgeUrl = document.getElementById('bridge-url')?.value || '';
    const bearerToken = document.getElementById('bearer-token')?.value || '';
    const question = document.getElementById('question-input')?.value || '';
    const allowlist = parseAllowlist(document.getElementById('origin-allowlist')?.value);

    setStatus(`Forwarding sanitized context via ${mode}...`);
    try {
      const resp = await sendRuntimeMessage({
        type: 'AXX_PANEL_SEND_TO_BRIDGE',
        mode,
        bridgeUrl,
        bearerToken,
        question,
        allowlist,
        pageContext: lastExtractedContext,
      });
      if (!resp || !resp.ok) {
        setStatus((resp && resp.error) || 'Bridge request rejected', true);
        return;
      }
      const data = resp.response || {};
      if (data.injection_quarantined) {
        const banner = document.getElementById('quarantine-banner');
        if (banner) {
          banner.textContent = 'Bridge quarantined prompt-injection patterns in page content.';
          banner.classList.add('visible');
        }
      }
      setStatus(`Bridge (${mode}) completed safely.`);
    } catch (err) {
      setStatus(err && err.message ? err.message : String(err), true);
    }
  }

  async function handleHighlight() {
    const selector = document.getElementById('highlight-selector')?.value || '';
    const label = document.getElementById('highlight-label')?.value || '';
    const allowlist = parseAllowlist(document.getElementById('origin-allowlist')?.value);
    try {
      const resp = await sendRuntimeMessage({
        type: 'AXX_PANEL_HIGHLIGHT',
        selector,
        label,
        stepIndex: 1,
        allowlist,
      });
      if (!resp || !resp.ok) {
        setStatus((resp && resp.error) || 'Highlight rejected', true);
        return;
      }
      setStatus(resp.result && resp.result.highlighted ? 'Visual highlight active.' : 'Target element not found.');
    } catch (err) {
      setStatus(err && err.message ? err.message : String(err), true);
    }
  }

  async function handleClearHighlight() {
    const allowlist = parseAllowlist(document.getElementById('origin-allowlist')?.value);
    try {
      await sendRuntimeMessage({ type: 'AXX_PANEL_CLEAR_HIGHLIGHT', allowlist });
      setStatus('Visual highlight cleared.');
    } catch (err) {
      setStatus(err && err.message ? err.message : String(err), true);
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('btn-extract')?.addEventListener('click', handleExtract);
    document.getElementById('btn-send')?.addEventListener('click', handleSendToBridge);
    document.getElementById('btn-highlight')?.addEventListener('click', handleHighlight);
    document.getElementById('btn-clear-highlight')?.addEventListener('click', handleClearHighlight);
  });

  globalThis.__axxSidepanel = {
    renderExtractedContext,
    setStatus,
    parseAllowlist,
    isSafeDisplayHref,
  };
})();
