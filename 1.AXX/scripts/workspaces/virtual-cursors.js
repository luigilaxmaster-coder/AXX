/**
 * AXX Background Workspaces — Event-Correlated Virtual Cursor Renderer (PR-15 / I-10).
 * Only renders virtual cursor positions backed by verified tool execution events.
 * Every node represents a real dispatched action with Act identity, observation, lease and fencing.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.AxxVirtualCursors = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const ALLOWED_EVENT_TYPES = new Set(['tool.dispatched', 'tool.progress', 'tool.completed']);
  const MAX_CURSORS = 64;
  const REMOVE_AFTER_COMPLETED_MS = 1400;
  const HOST_SURFACES = new Set(['screen', 'desktop', 'window']);

  function finiteNumber(value, fallback) {
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  }

  function safeText(value, limit) {
    return String(value == null ? '' : value).replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, limit || 80);
  }

  class VirtualCursorOverlay {
    constructor(options) {
      this.cursors = new Map();
      this.options = options || {};
      this.doc = this.options.document || (typeof document !== 'undefined' ? document : null);
      this.win = this.options.window || (typeof window !== 'undefined' ? window : null);
      this.maxCursors = MAX_CURSORS;
      this.layer = null;
      this.nodes = new Map();
      this.rejected = 0;
      this.accepted = 0;
      this.removed = 0;
      this.cancelled = 0;
      this._onViewport = () => this.repositionAll();
      if (this.win && typeof this.win.addEventListener === 'function') {
        this.win.addEventListener('resize', this._onViewport);
        this.win.addEventListener('orientationchange', this._onViewport);
      }
      if (this.doc && typeof this.doc.addEventListener === 'function') {
        this.doc.addEventListener('visibilitychange', () => {
          if (this.doc.hidden) this.clear({ keepLayer: true });
        });
      }
    }

    _ensureLayer() {
      if (!this.doc || !this.doc.body) return null;
      if (this.layer && this.layer.isConnected) return this.layer;
      const layer = this.doc.createElement('div');
      layer.className = 'axx-virtual-cursor-layer';
      layer.setAttribute('aria-hidden', 'true');
      layer.style.cssText = 'position:fixed;inset:0;pointer-events:none;overflow:hidden;z-index:2147482000;contain:layout style;';
      this.doc.body.appendChild(layer);
      this.layer = layer;
      return layer;
    }

    _viewport() {
      if (!this.win) return { width: 1024, height: 768, dpr: 1 };
      const width = Math.max(1, Number(this.win.innerWidth) || 1024);
      const height = Math.max(1, Number(this.win.innerHeight) || 768);
      const dpr = Math.max(1, Number(this.win.devicePixelRatio) || 1);
      return { width, height, dpr };
    }

    _project(state) {
      const view = this._viewport();
      let x = finiteNumber(state.x, 0);
      let y = finiteNumber(state.y, 0);
      // Optional surface dimensions map raw capture coordinates (logical pixels) into CSS pixels.
      const sw = finiteNumber(state.surface_width, 0);
      const sh = finiteNumber(state.surface_height, 0);
      if (sw > 0 && sh > 0) {
        x = (x / sw) * view.width;
        y = (y / sh) * view.height;
      } else if (HOST_SURFACES.has(state.surface_type) && view.dpr > 1) {
        // Host UIA/CUA coordinates are physical pixels (per-monitor DPI aware worker); CSS pixels divide by DPR.
        x = x / view.dpr;
        y = y / view.dpr;
      }
      const margin = 2;
      x = Math.min(view.width - margin, Math.max(margin, x));
      y = Math.min(view.height - margin, Math.max(margin, y));
      return { x, y };
    }

    _renderNode(state) {
      const layer = this._ensureLayer();
      if (!layer || !this.doc) return null;
      let node = this.nodes.get(state.cursor_id);
      if (!node || !node.isConnected) {
        node = this.doc.createElement('div');
        node.className = 'axx-virtual-cursor';
        const ring = this.doc.createElement('div');
        ring.className = 'axx-virtual-cursor-ring';
        const tag = this.doc.createElement('div');
        tag.className = 'axx-virtual-cursor-tag';
        node.append(ring, tag);
        layer.appendChild(node);
        this.nodes.set(state.cursor_id, node);
      }
      node.dataset.cursorId = safeText(state.cursor_id, 120);
      node.dataset.agentId = safeText(state.agent_id || 'AXX', 80);
      node.dataset.correlatingEventId = safeText(state.correlating_event_id, 160);
      node.dataset.eventType = safeText(state.event_type, 40);
      node.dataset.actionState = safeText(state.action_state, 60);
      node.dataset.fencingToken = String(Number(state.fencing_token) || 0);
      node.dataset.leaseId = safeText(state.lease_id || '', 120);
      node.dataset.observationId = safeText(state.observation_id || '', 120);
      node.dataset.surfaceType = safeText(state.surface_type || 'desktop', 60);
      node.dataset.runId = safeText(state.run_id || '', 120);
      node.dataset.workspaceId = safeText(state.workspace_id || '', 120);
      node.dataset.dpr = String(this._viewport().dpr);
      node.title = [state.agent_id || 'AXX', state.action_state || 'dispatched',
        state.observation_id ? 'obs:' + state.observation_id : '',
        state.lease_id ? 'lease:' + state.lease_id : ''].filter(Boolean).join(' · ');
      const pos = this._project(state);
      node.style.transform = 'translate3d(' + pos.x.toFixed(2) + 'px,' + pos.y.toFixed(2) + 'px,0)';
      const tag = node.querySelector('.axx-virtual-cursor-tag');
      if (tag) tag.textContent = safeText(state.agent_id || 'AXX', 40) + ' · ' + safeText(state.action_state || 'dispatched', 32);
      node.dataset.completedAt = state._completedAt ? String(state._completedAt) : '';
      return node;
    }

    applyTelemetryFrame(frame) {
      if (!frame || typeof frame.correlating_event_id !== 'string' || !frame.correlating_event_id.trim()
          || !ALLOWED_EVENT_TYPES.has(frame.event_type)) {
        this.rejected += 1;
        throw new Error('Virtual cursor frame rejected (I-10): missing real correlating tool event');
      }
      if (typeof frame.cursor_id !== 'string' || !frame.cursor_id.trim()) {
        this.rejected += 1;
        throw new Error('Virtual cursor frame rejected (I-10): cursor_id required');
      }
      const state = {
        cursor_id: frame.cursor_id,
        agent_id: frame.agent_id,
        workspace_id: frame.workspace_id,
        run_id: frame.run_id,
        correlating_event_id: frame.correlating_event_id,
        event_type: frame.event_type,
        fencing_token: frame.fencing_token,
        lease_id: frame.lease_id,
        observation_id: frame.observation_id,
        surface_type: frame.surface_type,
        surface_width: frame.surface_width,
        surface_height: frame.surface_height,
        seq: frame.seq,
        x: finiteNumber(frame.x, 0),
        y: finiteNumber(frame.y, 0),
        action_state: frame.action_state || 'idle',
        _completedAt: frame.event_type === 'tool.completed' ? Date.now() : null,
      };
      if (this.cursors.size >= this.maxCursors && !this.cursors.has(state.cursor_id)) {
        // Bounded renderer: evict the oldest cursor under backpressure instead of growing unbounded.
        const oldest = this.cursors.keys().next().value;
        if (oldest !== undefined) this.cancel(oldest);
      }
      this.cursors.set(state.cursor_id, state);
      this.accepted += 1;
      this._renderNode(state);
      if (state.event_type === 'tool.completed') {
        const cursorId = state.cursor_id;
        const timer = (this.win && typeof this.win.setTimeout === 'function')
          ? this.win.setTimeout.bind(this.win) : setTimeout;
        this._removeTimer = timer(() => {
          if (this.cursors.get(cursorId) === state) this.cancel(cursorId, { count: false });
        }, REMOVE_AFTER_COMPLETED_MS);
      }
      return state;
    }

    applyTelemetryBatch(frames) {
      if (!Array.isArray(frames)) return { applied: 0, rejected: 0 };
      let applied = 0;
      let rejected = 0;
      for (const frame of frames.slice(0, this.maxCursors)) {
        try { this.applyTelemetryFrame(frame); applied += 1; }
        catch (_) { rejected += 1; }
      }
      return { applied, rejected };
    }

    cancel(cursorId, options) {
      this.cursors.delete(cursorId);
      const node = this.nodes.get(cursorId);
      if (node && node.isConnected) node.remove();
      this.nodes.delete(cursorId);
      if (!options || options.count !== false) this.cancelled += 1;
    }

    clear(options) {
      for (const cursorId of Array.from(this.cursors.keys())) this.cancel(cursorId, { count: false });
      for (const [, node] of Array.from(this.nodes.entries())) {
        if (node && node.isConnected) node.remove();
      }
      this.nodes.clear();
      if (!options || !options.keepLayer) {
        if (this.layer && this.layer.isConnected) this.layer.remove();
        this.layer = null;
      }
    }

    repositionAll() {
      for (const state of this.cursors.values()) {
        const node = this.nodes.get(state.cursor_id);
        if (!node || !node.isConnected) continue;
        const pos = this._project(state);
        node.style.transform = 'translate3d(' + pos.x.toFixed(2) + 'px,' + pos.y.toFixed(2) + 'px,0)';
        node.dataset.dpr = String(this._viewport().dpr);
      }
    }

    dispose() {
      if (this.win && typeof this.win.removeEventListener === 'function') {
        this.win.removeEventListener('resize', this._onViewport);
        this.win.removeEventListener('orientationchange', this._onViewport);
      }
      this.clear();
    }
  }

  return { VirtualCursorOverlay, MAX_CURSORS, ALLOWED_EVENT_TYPES };
});
