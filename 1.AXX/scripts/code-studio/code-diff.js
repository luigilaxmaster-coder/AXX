/**
 * AXX Code Studio — CodeChangeSet Diff Reviewer, Multi-File Hunk CAS Session & Rollback Controller (PR-13 / CODE-03).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.AxxCodeDiff = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function summarizeChangeSet(changeset) {
    if (!changeset || !Array.isArray(changeset.files)) {
      throw new Error('Invalid CodeChangeSet');
    }
    return {
      changeset_id: changeset.changeset_id,
      agent_id: changeset.agent_id,
      branch: changeset.branch,
      status: changeset.status,
      file_count: changeset.files.length,
      files: changeset.files.map((f) => ({
        path: f.path,
        base_sha256: f.base_sha256,
        proposed_sha256: f.proposed_sha256,
        encoding: f.encoding,
        line_ending: f.line_ending || 'LF',
      })),
    };
  }

  function parseUnifiedDiffHunks(diffText) {
    const text = String(diffText || '').replace(/\r\n/g, '\n');
    if (!text.trim()) return [];
    const lines = text.split('\n');
    const hunks = [];
    let current = null;
    for (const line of lines) {
      if (line.startsWith('--- ') || line.startsWith('+++ ')) continue;
      if (line.startsWith('@@ ')) {
        if (current) hunks.push(current);
        current = { index: hunks.length, header: line, lines: [] };
        continue;
      }
      if (!current) continue;
      if (line.startsWith('+')) {
        current.lines.push({ type: 'add', text: line });
      } else if (line.startsWith('-')) {
        current.lines.push({ type: 'del', text: line });
      } else if (line.startsWith('\\')) {
        current.lines.push({ type: 'meta', text: line });
      } else {
        current.lines.push({ type: 'ctx', text: line });
      }
    }
    if (current) hunks.push(current);
    return hunks;
  }

  function buildHunksFromText(oldText, newText) {
    const a = String(oldText ?? '').replace(/\r\n/g, '\n');
    const b = String(newText ?? '').replace(/\r\n/g, '\n');
    if (a === b) return [];
    const aLines = a.split('\n');
    const bLines = b.split('\n');
    let start = 0;
    while (start < aLines.length && start < bLines.length && aLines[start] === bLines[start]) {
      start++;
    }
    let aEnd = aLines.length - 1;
    let bEnd = bLines.length - 1;
    while (aEnd >= start && bEnd >= start && aLines[aEnd] === bLines[bEnd]) {
      aEnd--;
      bEnd--;
    }
    // Expand 1 line of context if needed so old_text is non-empty and unique
    let ctxStart = start;
    let ctxAEnd = aEnd;
    let ctxBEnd = bEnd;
    let oldSlice = aLines.slice(ctxStart, ctxAEnd + 1).join('\n');
    let newSlice = bLines.slice(ctxStart, ctxBEnd + 1).join('\n');
    if (!oldSlice || (a.indexOf(oldSlice) !== a.lastIndexOf(oldSlice))) {
      while (( !oldSlice || a.indexOf(oldSlice) !== a.lastIndexOf(oldSlice) ) && (ctxStart > 0 || ctxAEnd < aLines.length - 1)) {
        if (ctxStart > 0) ctxStart--;
        if (ctxAEnd < aLines.length - 1) { ctxAEnd++; ctxBEnd++; }
        oldSlice = aLines.slice(ctxStart, ctxAEnd + 1).join('\n');
        newSlice = bLines.slice(ctxStart, ctxBEnd + 1).join('\n');
      }
    }
    if (!oldSlice) return [];
    return [{ old_text: oldSlice, new_text: newSlice }];
  }

  function getVerdictInfo(reviews) {
    const list = Array.isArray(reviews) ? reviews : [];
    const latest = list.length ? list[list.length - 1] : null;
    const raw = latest?.verdict || 'pending';
    if (raw === 'approved') {
      return {
        state: 'approved',
        label: 'QA: Aprobado',
        reviewer_id: latest.reviewer_id || '',
        model: latest.model || '',
        summary: latest.summary || '',
      };
    }
    if (raw === 'changes') {
      return {
        state: 'changes',
        label: 'QA: Cambios requeridos',
        reviewer_id: latest.reviewer_id || '',
        model: latest.model || '',
        summary: latest.summary || '',
      };
    }
    return {
      state: 'pending',
      label: 'QA: Pendiente',
      reviewer_id: latest?.reviewer_id || '',
      model: latest?.model || '',
      summary: latest?.summary || '',
    };
  }

  function createHunkReviewSession({ packet, file_edits, preview, changeset, reviews } = {}) {
    const pktFiles = new Map(((packet && packet.files) || []).map((f) => [f.path, f]));
    const packetSha = String(packet?.packet_sha256 || preview?.packet_sha256 || '');
    const normalizedEdits = (Array.isArray(file_edits) ? file_edits : []).map((edit) => {
      const pktFile = pktFiles.get(edit.path);
      const expectedSha = edit.expected_base_sha256 || pktFile?.sha256 || '';
      const hunks = Array.isArray(edit.hunks) ? edit.hunks.map((h) => ({ old_text: h.old_text, new_text: h.new_text })) : [];
      return {
        path: edit.path,
        expected_base_sha256: expectedSha,
        ...(hunks.length ? { hunks } : { new_content: String(edit.new_content ?? '') }),
      };
    });

    const acceptMap = {};
    const collapsedMap = {};
    const previewByPath = new Map();

    for (const edit of normalizedEdits) {
      const count = Array.isArray(edit.hunks) && edit.hunks.length ? edit.hunks.length : 1;
      acceptMap[edit.path] = Array.from({ length: count }, (_, idx) => idx);
      collapsedMap[edit.path] = false;
    }

    let currentChangeset = changeset || null;
    let currentReviews = Array.isArray(reviews) ? reviews.slice() : [];
    let currentTestReceipt = null;
    let userConfirmedApply = false;
    let acceptedEdits = normalizedEdits.slice();

    function applyPreviewResponse(nextPreview) {
      if (!nextPreview || typeof nextPreview !== 'object') return;
      if (nextPreview.packet_sha256 && packetSha && nextPreview.packet_sha256 !== packetSha) {
        throw new Error('CAS packet_sha256 mismatch in hunk preview response');
      }
      previewByPath.clear();
      for (const filePrev of nextPreview.files || []) {
        const parsedHunks = parseUnifiedDiffHunks(filePrev.diff);
        previewByPath.set(filePrev.path, {
          ...filePrev,
          parsedHunks,
        });
        if (Array.isArray(filePrev.accepted_hunks)) {
          acceptMap[filePrev.path] = filePrev.accepted_hunks.slice().sort((a, b) => a - b);
        }
      }
      if (Array.isArray(nextPreview.accepted_edits)) {
        acceptedEdits = nextPreview.accepted_edits.map((e) => {
          const orig = normalizedEdits.find((x) => x.path === e.path);
          return {
            ...e,
            expected_base_sha256: e.expected_base_sha256 || orig?.expected_base_sha256 || '',
          };
        });
      }
      userConfirmedApply = false;
    }

    if (preview) {
      applyPreviewResponse(preview);
    }

    function buildHunkPreviewPayload() {
      const accept_hunks = {};
      for (const edit of normalizedEdits) {
        accept_hunks[edit.path] = (acceptMap[edit.path] || []).slice().sort((a, b) => a - b);
      }
      return {
        packet_sha256: packetSha,
        file_edits: normalizedEdits.map((e) => ({ ...e })),
        accept_hunks,
      };
    }

    function toggleHunk(path, hunkIndex, explicitAccepted) {
      const edit = normalizedEdits.find((e) => e.path === path);
      if (!edit) throw new Error(`Unknown file in review session: ${path}`);
      const count = Array.isArray(edit.hunks) && edit.hunks.length ? edit.hunks.length : 1;
      if (!Number.isInteger(hunkIndex) || hunkIndex < 0 || hunkIndex >= count) {
        throw new Error(`Invalid hunk index ${hunkIndex} for ${path}`);
      }
      const set = new Set(acceptMap[path] || []);
      const next = explicitAccepted === undefined ? !set.has(hunkIndex) : Boolean(explicitAccepted);
      if (next) set.add(hunkIndex);
      else set.delete(hunkIndex);
      acceptMap[path] = [...set].sort((a, b) => a - b);
      userConfirmedApply = false;
      if (currentChangeset && currentChangeset.status === 'proposed') {
        currentChangeset = null;
        currentReviews = [];
      }
      return buildHunkPreviewPayload();
    }

    function toggleFileAll(path, accepted) {
      const edit = normalizedEdits.find((e) => e.path === path);
      if (!edit) throw new Error(`Unknown file in review session: ${path}`);
      const count = Array.isArray(edit.hunks) && edit.hunks.length ? edit.hunks.length : 1;
      acceptMap[path] = accepted ? Array.from({ length: count }, (_, i) => i) : [];
      userConfirmedApply = false;
      if (currentChangeset && currentChangeset.status === 'proposed') {
        currentChangeset = null;
        currentReviews = [];
      }
      return buildHunkPreviewPayload();
    }

    function toggleCollapse(path) {
      collapsedMap[path] = !collapsedMap[path];
      return collapsedMap[path];
    }

    function setCollapsed(path, collapsed) {
      collapsedMap[path] = Boolean(collapsed);
    }

    function setConfirmation(confirmed) {
      userConfirmedApply = Boolean(confirmed);
    }

    function setChangeSet(cs) {
      currentChangeset = cs || null;
      if (!cs || cs.status !== 'proposed') {
        userConfirmedApply = false;
      }
    }

    function setTestReceipt(receipt) {
      currentTestReceipt = receipt || null;
    }

    function addReview(review) {
      if (review && typeof review === 'object') {
        currentReviews = [...currentReviews, review];
      }
    }

    function buildProposePayload({ changeset_id, workspace_id, agent_id = 'user', test_report_refs, approval_operation_id } = {}) {
      if (!packetSha) throw new Error('CAS packet_sha256 is required to propose a changeset');
      const editsToPropose = acceptedEdits.filter((e) => {
        if (Array.isArray(e.hunks)) return e.hunks.length > 0;
        return typeof e.new_content === 'string';
      });
      if (!editsToPropose.length) {
        throw new Error('Selecciona al menos un hunk antes de proponer el ChangeSet.');
      }
      for (const e of editsToPropose) {
        if (!e.expected_base_sha256) {
          throw new Error(`Missing expected_base_sha256 CAS digest for ${e.path}`);
        }
      }
      const project_id = packet?.project_id || currentChangeset?.project_id || '';
      return {
        changeset_id: changeset_id || ('cs-' + Date.now().toString(36)),
        project_id,
        workspace_id: workspace_id || project_id,
        agent_id,
        base_commit: packet?.base_commit || currentChangeset?.base_commit || 'HEAD',
        branch: packet?.branch || currentChangeset?.branch || 'main',
        packet_sha256: packetSha,
        file_edits: editsToPropose,
        ...(Array.isArray(test_report_refs) && test_report_refs.length ? { test_report_refs } : {}),
        ...(approval_operation_id ? { approval_operation_id } : {}),
      };
    }

    function getState() {
      let acceptedCount = 0;
      let totalHunks = 0;
      const files = normalizedEdits.map((edit) => {
        const count = Array.isArray(edit.hunks) && edit.hunks.length ? edit.hunks.length : 1;
        const accepted = (acceptMap[edit.path] || []).slice().sort((a, b) => a - b);
        const acceptedSet = new Set(accepted);
        const rejected = [];
        for (let i = 0; i < count; i++) {
          if (!acceptedSet.has(i)) rejected.push(i);
        }
        acceptedCount += accepted.length;
        totalHunks += count;
        const prev = previewByPath.get(edit.path);
        const parsedHunks = prev?.parsedHunks || [];
        const hunkItems = (Array.isArray(edit.hunks) && edit.hunks.length ? edit.hunks : [null]).map((rawHunk, idx) => {
          const acceptedPos = accepted.indexOf(idx);
          const matchingParsed = acceptedPos >= 0 ? parsedHunks[acceptedPos] : null;
          let fallbackLines = [];
          if (!matchingParsed && rawHunk) {
            fallbackLines = [
              ...String(rawHunk.old_text || '').split('\n').map((l) => ({ type: 'del', text: '-' + l })),
              ...String(rawHunk.new_text || '').split('\n').map((l) => ({ type: 'add', text: '+' + l })),
            ];
          }
          return {
            index: idx,
            accepted: acceptedSet.has(idx),
            header: matchingParsed?.header || `@@ Hunk #${idx + 1} @@`,
            lines: matchingParsed?.lines?.length ? matchingParsed.lines : fallbackLines,
            old_text: rawHunk?.old_text || '',
            new_text: rawHunk?.new_text || '',
          };
        });
        return {
          path: edit.path,
          expected_base_sha256: edit.expected_base_sha256,
          preview_sha256: prev?.preview_sha256 || '',
          diff: prev?.diff || '',
          changed: prev ? Boolean(prev.changed) : accepted.length > 0,
          collapsed: Boolean(collapsedMap[edit.path]),
          accepted_hunks: accepted,
          rejected_hunks: rejected,
          total_hunks: count,
          hunks: hunkItems,
        };
      });

      const verdict = getVerdictInfo(currentReviews);
      const canPropose = acceptedCount > 0 && (!currentChangeset || currentChangeset.status === 'rolled_back');
      const canApply = Boolean(
        currentChangeset &&
        currentChangeset.changeset_id &&
        currentChangeset.status === 'proposed' &&
        acceptedCount > 0 &&
        userConfirmedApply === true
      );
      const canRollback = Boolean(
        currentChangeset &&
        currentChangeset.changeset_id &&
        currentChangeset.status === 'applied'
      );

      return {
        packet_sha256: packetSha,
        project_id: packet?.project_id || currentChangeset?.project_id || '',
        base_commit: packet?.base_commit || currentChangeset?.base_commit || 'HEAD',
        branch: packet?.branch || currentChangeset?.branch || 'main',
        files,
        accept_hunks: Object.fromEntries(files.map((f) => [f.path, f.accepted_hunks])),
        accepted_edits: acceptedEdits,
        accepted_count: acceptedCount,
        total_hunks: totalHunks,
        files_changed: files.filter((f) => f.changed).length,
        changeset: currentChangeset,
        reviews: currentReviews.slice(),
        verdict,
        testReceipt: currentTestReceipt,
        userConfirmedApply,
        canPropose,
        canApply,
        canRollback,
      };
    }

    return {
      getState,
      toggleHunk,
      toggleFileAll,
      toggleCollapse,
      setCollapsed,
      buildHunkPreviewPayload,
      applyPreviewResponse,
      buildProposePayload,
      setConfirmation,
      setChangeSet,
      setTestReceipt,
      addReview,
    };
  }

  return {
    summarizeChangeSet,
    parseUnifiedDiffHunks,
    buildHunksFromText,
    getVerdictInfo,
    createHunkReviewSession,
  };
});
