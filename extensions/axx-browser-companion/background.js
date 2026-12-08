(() => {
  'use strict';

  const NATIVE_HOST_NAME = 'com.axx.nexus.browser';
  const DEFAULT_BRIDGE_URL = 'http://127.0.0.1:8787/axx-api/agents/v1/nexus/maturity/extract-article';
  const BLOCKED_HOSTNAMES = new Set([
    'metadata.google.internal',
    'metadata.azure.internal',
    '169.254.169.254',
    '0.0.0.0',
    '[::]',
    '::',
  ]);

  function isPrivateOrMetadataHost(hostname) {
    const host = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
    if (!host) {
      return { blocked: true, reason: 'empty_host' };
    }
    if (BLOCKED_HOSTNAMES.has(host)) {
      return { blocked: true, reason: 'blocked_metadata_or_unspecified_host' };
    }
    if (host.endsWith('.internal') || host.endsWith('.local')) {
      return { blocked: true, reason: 'blocked_internal_suffix' };
    }
    const ipv4Match = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
    if (ipv4Match) {
      const octets = ipv4Match.slice(1).map((n) => Number(n));
      if (octets.some((n) => n < 0 || n > 255)) {
        return { blocked: true, reason: 'invalid_ipv4' };
      }
      const [a, b] = octets;
      if (a === 127) {
        return { blocked: false, isLoopback: true };
      }
      if (a === 10 || a === 0 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 169 && b === 254)) {
        return { blocked: true, reason: 'blocked_private_or_link_local_ipv4' };
      }
    }
    if (host === 'localhost' || host === '::1') {
      return { blocked: false, isLoopback: true };
    }
    if (host.startsWith('fe80:') || host.startsWith('fc') || host.startsWith('fd')) {
      return { blocked: true, reason: 'blocked_private_ipv6' };
    }
    return { blocked: false, isLoopback: false };
  }

  function normalizeOriginList(items) {
    if (!Array.isArray(items)) {
      return [];
    }
    const normalized = [];
    for (const raw of items) {
      const s = String(raw || '').trim();
      if (!s) {
        continue;
      }
      try {
        normalized.push(new URL(s).origin);
      } catch {
        normalized.push(s.toLowerCase());
      }
    }
    return normalized;
  }

  function validateOriginPolicy(rawUrl, policy = {}) {
    if (typeof rawUrl !== 'string' || !rawUrl.trim()) {
      return { allowed: false, reason: 'missing_url' };
    }
    let parsed;
    try {
      parsed = new URL(rawUrl.trim());
    } catch {
      return { allowed: false, reason: 'invalid_url' };
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return { allowed: false, reason: `blocked_scheme:${parsed.protocol}` };
    }
    if (parsed.username || parsed.password) {
      return { allowed: false, reason: 'credentials_in_url_blocked' };
    }

    const hostCheck = isPrivateOrMetadataHost(parsed.hostname);
    if (hostCheck.blocked) {
      return { allowed: false, reason: hostCheck.reason, origin: parsed.origin };
    }

    const allowlist = normalizeOriginList(policy.allowlist || []);
    const blocklist = normalizeOriginList(policy.blocklist || []);
    const originLower = parsed.origin.toLowerCase();
    const hostLower = parsed.hostname.toLowerCase();

    if (blocklist.includes(originLower) || blocklist.includes(hostLower)) {
      return { allowed: false, reason: 'origin_in_blocklist', origin: parsed.origin };
    }

    const explicitlyAllowlisted = allowlist.includes(originLower) || allowlist.includes(hostLower);
    if (hostCheck.isLoopback && !policy.allowLoopback && !explicitlyAllowlisted) {
      return { allowed: false, reason: 'loopback_requires_explicit_allowlist', origin: parsed.origin };
    }

    if (allowlist.length > 0 && !explicitlyAllowlisted) {
      return { allowed: false, reason: 'origin_not_in_allowlist', origin: parsed.origin };
    }

    return { allowed: true, origin: parsed.origin, hostname: parsed.hostname };
  }

  function validateBridgeUrl(rawUrl) {
    let parsed;
    try {
      parsed = new URL(String(rawUrl || DEFAULT_BRIDGE_URL).trim());
    } catch {
      throw new Error('Invalid Axx bridge URL');
    }
    const host = parsed.hostname.toLowerCase().replace(/^\[|\]$/g, '');
    if (parsed.protocol !== 'http:' || !['127.0.0.1', 'localhost', '::1'].includes(host) || !parsed.port) {
      throw new Error('Bridge URL must be a literal loopback HTTP origin with explicit port');
    }
    if (parsed.username || parsed.password) {
      throw new Error('Bridge URL must not contain credentials');
    }
    if (!parsed.pathname.startsWith('/axx-api/')) {
      throw new Error('Bridge URL path must target /axx-api/');
    }
    return parsed.href;
  }

  function buildTypedBridgePayload(pageContext, question = '') {
    if (!pageContext || typeof pageContext !== 'object') {
      throw new Error('pageContext must be an object');
    }
    return {
      schema_version: '1.0',
      content_is_untrusted: true,
      source_url: String(pageContext.source_url || ''),
      canonical_url: String(pageContext.canonical_url || ''),
      title: String(pageContext.title || ''),
      author: String(pageContext.author || 'undetermined'),
      published_at: String(pageContext.published_at || 'undetermined'),
      selection: String(pageContext.selection || ''),
      links: Array.isArray(pageContext.links) ? pageContext.links.slice(0, 40) : [],
      text_excerpt: String(pageContext.text_excerpt || ''),
      question: String(question || '').slice(0, 500),
      html: '',
    };
  }

  async function sendViaNativeMessaging(message) {
    if (typeof chrome === 'undefined' || !chrome.runtime || typeof chrome.runtime.connectNative !== 'function') {
      throw new Error('chrome.runtime.connectNative is unavailable');
    }
    return new Promise((resolve, reject) => {
      let settled = false;
      const port = chrome.runtime.connectNative(NATIVE_HOST_NAME);
      const timer = setTimeout(() => {
        if (!settled) {
          settled = true;
          try {
            port.disconnect();
          } catch {}
          reject(new Error('Native messaging host timeout'));
        }
      }, 8000);

      port.onMessage.addListener((response) => {
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          try {
            port.disconnect();
          } catch {}
          resolve(response);
        }
      });

      port.onDisconnect.addListener(() => {
        if (!settled) {
          settled = true;
          clearTimeout(timer);
          const err = chrome.runtime.lastError ? chrome.runtime.lastError.message : 'Native host disconnected';
          reject(new Error(err));
        }
      });

      port.postMessage(message);
    });
  }

  async function sendViaLoopbackBridge({ bridgeUrl, bearerToken, pageContext, question, policy }) {
    const originCheck = validateOriginPolicy(pageContext && pageContext.source_url, policy);
    if (!originCheck.allowed) {
      throw new Error(`Origin isolation rejected page: ${originCheck.reason}`);
    }
    const targetUrl = validateBridgeUrl(bridgeUrl || DEFAULT_BRIDGE_URL);
    const token = String(bearerToken || '').trim();
    if (!token) {
      throw new Error('Authenticated loopback bridge requires a Bearer token');
    }
    const typed = buildTypedBridgePayload(pageContext, question);
    const body = {
      source_url: typed.source_url,
      question: typed.question,
      html: `<article><h1>${escapeHtml(typed.title)}</h1><p>${escapeHtml(typed.text_excerpt)}</p></article>`,
    };
    const resp = await fetch(targetUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      throw new Error(`Axx bridge HTTP ${resp.status}`);
    }
    return await resp.json();
  }

  function escapeHtml(text) {
    return String(text || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  async function getActiveTab() {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tabs || tabs.length === 0) {
      throw new Error('No active tab found');
    }
    return tabs[0];
  }

  async function loadPolicyFromStorage() {
    if (typeof chrome === 'undefined' || !chrome.storage || !chrome.storage.local) {
      return { allowlist: [], blocklist: [], allowLoopback: false };
    }
    const stored = await chrome.storage.local.get(['axxAllowlist', 'axxBlocklist', 'axxAllowLoopback']);
    return {
      allowlist: Array.isArray(stored.axxAllowlist) ? stored.axxAllowlist : [],
      blocklist: Array.isArray(stored.axxBlocklist) ? stored.axxBlocklist : [],
      allowLoopback: Boolean(stored.axxAllowLoopback),
    };
  }

  async function ensureContentScriptAndSend(tabId, payload) {
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ['content_script.js'],
    });
    return await chrome.tabs.sendMessage(tabId, payload);
  }

  globalThis.__axxBackground = {
    NATIVE_HOST_NAME,
    DEFAULT_BRIDGE_URL,
    validateOriginPolicy,
    validateBridgeUrl,
    buildTypedBridgePayload,
    sendViaNativeMessaging,
    sendViaLoopbackBridge,
  };

  if (typeof chrome !== 'undefined' && chrome.sidePanel && typeof chrome.sidePanel.setPanelBehavior === 'function') {
    chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
  }

  if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.onMessage) {
    chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
      if (!message || typeof message !== 'object') {
        return false;
      }

      (async () => {
        const storedPolicy = await loadPolicyFromStorage();
        const policy = {
          allowlist: Array.isArray(message.allowlist) ? message.allowlist : storedPolicy.allowlist,
          blocklist: Array.isArray(message.blocklist) ? message.blocklist : storedPolicy.blocklist,
          allowLoopback:
            typeof message.allowLoopback === 'boolean' ? message.allowLoopback : storedPolicy.allowLoopback,
        };

        if (message.type === 'AXX_CHECK_ORIGIN') {
          sendResponse({ ok: true, check: validateOriginPolicy(message.url, policy) });
          return;
        }

        const tab = await getActiveTab();
        const originCheck = validateOriginPolicy(tab.url || '', policy);
        if (!originCheck.allowed) {
          sendResponse({ ok: false, error: `Origin blocked: ${originCheck.reason}`, check: originCheck });
          return;
        }

        if (message.type === 'AXX_PANEL_EXTRACT') {
          const res = await ensureContentScriptAndSend(tab.id, { type: 'AXX_EXTRACT_CONTEXT' });
          sendResponse({ ok: true, context: res && res.context ? res.context : res, originCheck });
          return;
        }

        if (message.type === 'AXX_PANEL_HIGHLIGHT') {
          const res = await ensureContentScriptAndSend(tab.id, {
            type: 'AXX_HIGHLIGHT_ELEMENT',
            selector: String(message.selector || ''),
            label: String(message.label || ''),
            stepIndex: Number.isInteger(message.stepIndex) ? message.stepIndex : undefined,
          });
          sendResponse({ ok: true, result: res && res.result ? res.result : res });
          return;
        }

        if (message.type === 'AXX_PANEL_CLEAR_HIGHLIGHT') {
          const res = await ensureContentScriptAndSend(tab.id, { type: 'AXX_CLEAR_HIGHLIGHT' });
          sendResponse({ ok: true, result: res && res.result ? res.result : res });
          return;
        }

        if (message.type === 'AXX_PANEL_SEND_TO_BRIDGE') {
          const mode = message.mode === 'native' ? 'native' : 'http';
          const ctx = message.pageContext;
          if (!ctx || typeof ctx !== 'object') {
            sendResponse({ ok: false, error: 'Missing pageContext' });
            return;
          }
          const ctxOriginCheck = validateOriginPolicy(ctx.source_url, policy);
          if (!ctxOriginCheck.allowed) {
            sendResponse({ ok: false, error: `Origin blocked: ${ctxOriginCheck.reason}` });
            return;
          }
          if (mode === 'native') {
            const nativeResp = await sendViaNativeMessaging({
              schema_version: '1.0',
              type: 'extract_context',
              origin: ctxOriginCheck.origin,
              allowlist: policy.allowlist,
              allow_loopback: policy.allowLoopback,
              payload: buildTypedBridgePayload(ctx, message.question || ''),
            });
            sendResponse({ ok: true, mode: 'native', response: nativeResp });
            return;
          }
          const httpResp = await sendViaLoopbackBridge({
            bridgeUrl: message.bridgeUrl,
            bearerToken: message.bearerToken,
            pageContext: ctx,
            question: message.question || '',
            policy,
          });
          sendResponse({ ok: true, mode: 'http', response: httpResp });
          return;
        }

        sendResponse({ ok: false, error: 'Unsupported message type' });
      })().catch((err) => {
        sendResponse({ ok: false, error: err && err.message ? err.message : String(err) });
      });

      return true;
    });
  }
})();
