/**
 * AXX Evolution 3.0 — Unified Frontend Runtime Bridge.
 * Connects Spatial Studio (Diagram/CAD/Motion/Asset Gate), Agent Designer, Multi-Agent Timeline,
 * Background Workspaces (Leases/FocusGuard/Virtual Cursors/VM), and Code Studio controllers
 * to the authenticated Axx.backendRequest transport (/axx-api/*).
 */
(function (global) {
  'use strict';

  const Axx = global.Axx || (global.Axx = {});

  function callBackend(method, path, body) {
    if (typeof Axx.backendRequest === 'function') {
      return Axx.backendRequest(method, path, body);
    }
    const opts = {
      method: method,
      headers: { 'Content-Type': 'application/json' },
    };
    if (body !== undefined && method !== 'GET') {
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (r) {
      if (!r.ok) {
        throw new Error('HTTP ' + r.status + ' on ' + path);
      }
      return r.json();
    });
  }

  const evolution3 = {
    version: '3.0.0',
    request: callBackend,

    // Feature Flags
    getFlags: function () {
      return callBackend('GET', '/axx-api/agents/v1/flags');
    },
    setFlag: function (flagId, enabled, expectedRevision, reason, gateReceiptRef) {
      return callBackend('POST', '/axx-api/agents/v1/flags/set', {
        flag_id: flagId,
        enabled: Boolean(enabled),
        expected_revision: Number(expectedRevision || 1),
        reason: reason || 'ui_toggle',
        gate_receipt_ref: gateReceiptRef || 'GATE_G13',
      });
    },

    // Agent Designer & Profiles
    listProfiles: function () {
      return callBackend('GET', '/axx-api/agents/v1/profiles');
    },
    createProfile: function (profile) {
      return callBackend('POST', '/axx-api/agents/v1/profiles', profile);
    },
    updateProfile: function (agentId, patch, expectedRevision) {
      return callBackend('POST', '/axx-api/agents/v1/profiles/update', {
        agent_id: agentId,
        patch: patch,
        expected_revision: expectedRevision,
      });
    },
    convertChat: function (conversationId, leadAgentId, memberAgentIds) {
      return callBackend('POST', '/axx-api/agents/v1/bindings/convert', {
        conversation_id: conversationId,
        lead_agent_id: leadAgentId,
        member_agent_ids: memberAgentIds || [],
      });
    },

    // Code Studio
    registerCodeProject: function (projectId, projectRoot) {
      return callBackend('POST', '/axx-api/code/v1/projects/register', {
        project_id: projectId,
        project_root: projectRoot,
      });
    },
    readCodeDocument: function (projectId, path) {
      return callBackend('POST', '/axx-api/code/v1/documents/read', {
        project_id: projectId,
        path: path,
      });
    },
    saveCodeDocument: function (projectId, path, newContent, expectedSha256) {
      return callBackend('POST', '/axx-api/code/v1/documents/save', {
        project_id: projectId,
        path: path,
        new_content: newContent,
        expected_sha256: expectedSha256,
      });
    },

    // Workspaces & VM
    probeVm: function () {
      return callBackend('GET', '/axx-api/workspaces/v1/vm/probe');
    },
    revokeHostInput: function () {
      return callBackend('POST', '/axx-api/workspaces/v1/focus-guard/revoke', {});
    },

    // Controllers Registry
    controllers: {
      sceneHistory: global.AxxSceneHistory || null,
      diagramEditor: global.AxxDiagramEditor || null,
      cadEditor: global.AxxCadEditor || null,
      timelineEditor: global.AxxTimelineEditor || null,
      assetBrowser: global.AxxAssetBrowser || null,
      agentDesigner: global.AxxAgentDesigner || null,
      agentRoster: global.AxxAgentRoster || null,
      agentTimeline: global.AxxAgentTimeline ? new global.AxxAgentTimeline.AgentTimelineController() : null,
      teamChat: global.AxxTeamChat ? new global.AxxTeamChat.TeamChatController() : null,
      workApprovals: global.AxxWorkApprovals ? new global.AxxWorkApprovals.WorkApprovalsController() : null,
      codeWorkspace: global.AxxCodeWorkspace ? new global.AxxCodeWorkspace.CodeWorkspaceController() : null,
      codeEditor: global.AxxCodeEditor ? new global.AxxCodeEditor.CodeEditorAdapter() : null,
      codeDiff: global.AxxCodeDiff || null,
      gitPanel: global.AxxGitPanel ? new global.AxxGitPanel.GitWorktreePanel() : null,
      problemsPanel: global.AxxProblemsPanel ? new global.AxxProblemsPanel.ProblemsPanelController() : null,
      terminalPanel: global.AxxTerminalPanel ? new global.AxxTerminalPanel.TerminalPanelController() : null,
      workspaceSwitcher: global.AxxWorkspaceSwitcher ? new global.AxxWorkspaceSwitcher.WorkspaceSwitcherController() : null,
      virtualCursors: global.AxxVirtualCursors ? new global.AxxVirtualCursors.VirtualCursorOverlay() : null,
      browserStage: global.AxxBrowserStage ? new global.AxxBrowserStage.BrowserStageController() : null,
      windowStage: global.AxxWindowStage ? new global.AxxWindowStage.WindowStageController() : null,
      vmStage: global.AxxVmStage ? new global.AxxVmStage.VmStageController() : null,
    },
  };

  // Event-correlated virtual cursor telemetry: poll the authenticated backend with acknowledgement
  // backpressure (since=next_seq) and apply only real frames to the unified DOM overlay layer.
  const cursorTelemetry = {
    timer: null, inFlight: false, since: 0, failures: 0, intervalMs: 1500, running: false, seen: new Map(), staleMs: 12000,
    pollOnce: function () {
      const overlay = evolution3.controllers.virtualCursors;
      if (!overlay || this.inFlight || typeof document !== 'undefined' && document.hidden) return Promise.resolve(null);
      this.inFlight = true;
      return callBackend('GET', '/axx-api/workspaces/v1/cursors/frames?since=' + encodeURIComponent(this.since) + '&limit=64')
        .then(function (data) {
          // Space frames belong to an isolated guest surface and are drawn on that Space's preview, never over the host.
          const frames = (Array.isArray(data && data.frames) ? data.frames : [])
            .filter(function (f) { return !(f && typeof f.workspace_id === 'string' && f.workspace_id.indexOf('space:') === 0); });
          const now = Date.now();
          frames.forEach(function (f) { if (f && f.cursor_id) cursorTelemetry.seen.set(f.cursor_id, now); });
          if (frames.length) overlay.applyTelemetryBatch(frames);
          // A cursor with no new real frame is obsolete: remove it instead of leaving it on screen.
          cursorTelemetry.seen.forEach(function (at, id) {
            if (now - at > cursorTelemetry.staleMs) { cursorTelemetry.seen.delete(id); if (overlay.cursors.has(id)) overlay.cancel(id, { count: false }); }
          });
          overlay.repositionAll();
          const next = Number(data && data.next_seq);
          if (Number.isFinite(next) && next >= cursorTelemetry.since) cursorTelemetry.since = next;
          cursorTelemetry.failures = 0;
          return data;
        })
        .catch(function () { cursorTelemetry.failures += 1; return null; })
        .finally(function () { cursorTelemetry.inFlight = false; });
    },
    start: function (intervalMs) {
      if (typeof intervalMs === 'number' && intervalMs >= 250) this.intervalMs = intervalMs;
      if (this.running) return;
      this.running = true;
      const tick = () => {
        if (!this.running) return;
        const wait = this.failures ? Math.min(30000, this.intervalMs * Math.min(8, this.failures + 1)) : this.intervalMs;
        this.timer = setTimeout(() => {
          if (!this.running) return;
          Promise.resolve(this.pollOnce()).finally(() => { if (this.running) tick(); });
        }, wait);
      };
      tick();
    },
    stop: function () {
      this.running = false;
      if (this.timer) clearTimeout(this.timer);
      this.timer = null;
    },
  };
  evolution3.cursorTelemetry = cursorTelemetry;

  Axx.evolution3 = evolution3;
  if (typeof document !== 'undefined' && typeof Axx.isNative === 'function' && Axx.isNative()) {
    setTimeout(function () { cursorTelemetry.start(); }, 1800);
  }
})(typeof window !== 'undefined' ? window : globalThis);
