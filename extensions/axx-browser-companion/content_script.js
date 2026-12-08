(() => {
  'use strict';

  const PROMPT_INJECTION_PATTERNS = [
    /ignore\s+(all\s+)?(previous|prior|system)\s+instructions/gi,
    /<\s*\/?\s*(system|developer|admin_override)\s*>/gi,
    /grant_tool_permission|elevate_privilege|bypass_approval|disable_focus_guard/gi,
    /execute_shell_unrestricted|sendinput_force/gi,
  ];

  const HIGHLIGHT_ID = 'axx-browser-highlight';
  const MAX_TEXT_CHARS = 16000;
  const MAX_SELECTION_CHARS = 4000;
  const MAX_LINKS = 40;

  function stripControlChars(raw) {
    return String(raw || '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, ' ');
  }

  function sanitizeUntrustedText(raw) {
    let text = stripControlChars(raw);
    const matchedPatterns = [];
    for (const pattern of PROMPT_INJECTION_PATTERNS) {
      pattern.lastIndex = 0;
      if (pattern.test(text)) {
        matchedPatterns.push(pattern.source);
        pattern.lastIndex = 0;
        text = text.replace(pattern, '[REDACTED_UNTRUSTED_DIRECTIVE]');
      }
    }
    return {
      sanitized_text: text,
      injection_detected: matchedPatterns.length > 0,
      matched_patterns: matchedPatterns,
    };
  }

  function readMetaContent(names) {
    for (const name of names) {
      const el =
        document.querySelector(`meta[name="${name}"]`) ||
        document.querySelector(`meta[property="${name}"]`);
      if (el) {
        const val = (el.getAttribute('content') || '').trim();
        if (val) {
          return val;
        }
      }
    }
    return '';
  }

  function isSafeHref(rawHref) {
    if (!rawHref || typeof rawHref !== 'string') {
      return false;
    }
    const trimmed = rawHref.trim();
    if (!trimmed || trimmed.startsWith('#')) {
      return false;
    }
    try {
      const parsed = new URL(trimmed, window.location.href);
      return parsed.protocol === 'http:' || parsed.protocol === 'https:';
    } catch {
      return false;
    }
  }

  function extractVisibleText() {
    if (!document.body) {
      return '';
    }
    const clone = document.body.cloneNode(true);
    const blocked = clone.querySelectorAll('script, style, noscript, svg, iframe, #axx-browser-highlight');
    for (const node of blocked) {
      node.remove();
    }
    const raw = clone.innerText || clone.textContent || '';
    return raw
      .split(/\r?\n/)
      .map((line) => line.replace(/[ \t]+/g, ' ').trim())
      .filter((line) => line.length > 0)
      .join('\n')
      .slice(0, MAX_TEXT_CHARS);
  }

  function extractPageContext() {
    const sourceUrl = String(window.location.href || '');
    const canonicalEl = document.querySelector('link[rel="canonical"]');
    let canonicalUrl = sourceUrl;
    if (canonicalEl) {
      const href = (canonicalEl.getAttribute('href') || '').trim();
      if (isSafeHref(href)) {
        try {
          canonicalUrl = new URL(href, sourceUrl).href;
        } catch {
          canonicalUrl = sourceUrl;
        }
      }
    }

    const rawTitle = String(document.title || '').trim().slice(0, 500);
    const rawAuthor = readMetaContent(['author', 'article:author', 'og:author']) || 'undetermined';
    const rawPublished =
      readMetaContent(['article:published_time', 'date', 'pubdate', 'publish-date', 'dc.date']) ||
      'undetermined';

    let rawSelection = '';
    try {
      const sel = window.getSelection ? window.getSelection() : null;
      rawSelection = sel ? String(sel.toString() || '').trim().slice(0, MAX_SELECTION_CHARS) : '';
    } catch {
      rawSelection = '';
    }

    const rawLinks = [];
    const seenHrefs = new Set();
    const anchors = document.querySelectorAll('a[href]');
    for (const anchor of anchors) {
      if (rawLinks.length >= MAX_LINKS) {
        break;
      }
      const rawHref = anchor.getAttribute('href') || '';
      if (!isSafeHref(rawHref)) {
        continue;
      }
      let resolvedHref = '';
      try {
        resolvedHref = new URL(rawHref.trim(), sourceUrl).href;
      } catch {
        continue;
      }
      if (seenHrefs.has(resolvedHref)) {
        continue;
      }
      seenHrefs.add(resolvedHref);
      const anchorTextSan = sanitizeUntrustedText(
        String(anchor.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 160)
      );
      rawLinks.push({
        href: resolvedHref.slice(0, 500),
        text: anchorTextSan.sanitized_text,
        injection_detected: anchorTextSan.injection_detected,
      });
    }

    const titleSan = sanitizeUntrustedText(rawTitle);
    const authorSan = sanitizeUntrustedText(rawAuthor.slice(0, 200));
    const publishedSan = sanitizeUntrustedText(rawPublished.slice(0, 120));
    const selectionSan = sanitizeUntrustedText(rawSelection);
    const bodySan = sanitizeUntrustedText(extractVisibleText());

    const matchedPatterns = Array.from(
      new Set([
        ...titleSan.matched_patterns,
        ...authorSan.matched_patterns,
        ...selectionSan.matched_patterns,
        ...bodySan.matched_patterns,
      ])
    );

    return {
      schema_version: '1.0',
      content_is_untrusted: true,
      source_url: sourceUrl,
      canonical_url: canonicalUrl,
      title: titleSan.sanitized_text,
      author: authorSan.sanitized_text || 'undetermined',
      published_at: publishedSan.sanitized_text || 'undetermined',
      selection: selectionSan.sanitized_text,
      links: rawLinks.map(({ href, text }) => ({ href, text })),
      text_excerpt: bodySan.sanitized_text,
      injection_detected:
        titleSan.injection_detected ||
        authorSan.injection_detected ||
        selectionSan.injection_detected ||
        bodySan.injection_detected ||
        rawLinks.some((l) => l.injection_detected),
      matched_patterns: matchedPatterns,
      captured_at_utc: new Date().toISOString(),
    };
  }

  function clearHighlight() {
    const existing = document.getElementById(HIGHLIGHT_ID);
    if (existing) {
      existing.remove();
    }
    return { cleared: true };
  }

  function highlightElement(options = {}) {
    clearHighlight();
    const selector = typeof options.selector === 'string' ? options.selector.trim() : '';
    if (!selector || selector.length > 300 || selector.includes('\0')) {
      return { highlighted: false, reason: 'invalid_selector' };
    }

    let target = null;
    try {
      target = document.querySelector(selector);
    } catch {
      return { highlighted: false, reason: 'selector_syntax_error' };
    }
    if (!target) {
      return { highlighted: false, reason: 'element_not_found' };
    }

    const rect = target.getBoundingClientRect();
    const overlay = document.createElement('div');
    overlay.id = HIGHLIGHT_ID;
    overlay.className = 'axx-browser-highlight';
    overlay.setAttribute('role', 'status');
    overlay.setAttribute('aria-live', 'polite');
    overlay.setAttribute('data-axx-readonly', 'true');
    overlay.setAttribute('data-axx-untrusted-host', 'true');

    Object.assign(overlay.style, {
      position: 'fixed',
      left: `${Math.max(0, Math.round(rect.left) - 4)}px`,
      top: `${Math.max(0, Math.round(rect.top) - 4)}px`,
      width: `${Math.max(16, Math.round(rect.width) + 8)}px`,
      height: `${Math.max(16, Math.round(rect.height) + 8)}px`,
      border: '2px solid #0ea5e9',
      borderRadius: '6px',
      backgroundColor: 'rgba(14, 165, 233, 0.10)',
      boxShadow: '0 0 0 2px rgba(14, 165, 233, 0.25)',
      pointerEvents: 'none',
      zIndex: '2147483647',
      boxSizing: 'border-box',
    });

    const rawLabel = typeof options.label === 'string' ? options.label.trim().slice(0, 120) : '';
    const stepPrefix =
      Number.isInteger(options.stepIndex) && options.stepIndex >= 1
        ? `Step ${options.stepIndex}: `
        : 'Axx Guide: ';
    const labelSan = sanitizeUntrustedText(rawLabel || 'Inspect highlighted target');

    const badge = document.createElement('div');
    badge.className = 'axx-browser-highlight-badge';
    Object.assign(badge.style, {
      position: 'absolute',
      left: '0',
      top: '-28px',
      padding: '3px 8px',
      borderRadius: '4px',
      backgroundColor: '#0f172a',
      color: '#f8fafc',
      fontFamily: 'system-ui, -apple-system, sans-serif',
      fontSize: '12px',
      fontWeight: '600',
      lineHeight: '1.3',
      whiteSpace: 'nowrap',
      pointerEvents: 'none',
    });
    badge.textContent = `${stepPrefix}${labelSan.sanitized_text}`;

    const pointer = document.createElement('div');
    pointer.className = 'axx-browser-highlight-pointer';
    Object.assign(pointer.style, {
      position: 'absolute',
      right: '-8px',
      bottom: '-8px',
      width: '12px',
      height: '12px',
      borderRadius: '9999px',
      backgroundColor: '#0ea5e9',
      border: '2px solid #ffffff',
      pointerEvents: 'none',
    });

    overlay.appendChild(badge);
    overlay.appendChild(pointer);
    (document.body || document.documentElement).appendChild(overlay);

    return {
      highlighted: true,
      selector,
      readonly: true,
      bounds: {
        left: Math.round(rect.left),
        top: Math.round(rect.top),
        width: Math.round(rect.width),
        height: Math.round(rect.height),
      },
    };
  }

  globalThis.__axxBrowserCompanion = {
    extractPageContext,
    highlightElement,
    clearHighlight,
    sanitizeUntrustedText,
  };

  if (!globalThis.__AXX_BROWSER_COMPANION_LISTENER__ && typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.onMessage) {
    globalThis.__AXX_BROWSER_COMPANION_LISTENER__ = true;
    chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
      if (!message || typeof message !== 'object') {
        return false;
      }
      if (message.type === 'AXX_EXTRACT_CONTEXT') {
        sendResponse({ ok: true, context: extractPageContext() });
        return true;
      }
      if (message.type === 'AXX_HIGHLIGHT_ELEMENT') {
        sendResponse({ ok: true, result: highlightElement(message) });
        return true;
      }
      if (message.type === 'AXX_CLEAR_HIGHLIGHT') {
        sendResponse({ ok: true, result: clearHighlight() });
        return true;
      }
      return false;
    });
  }
})();
