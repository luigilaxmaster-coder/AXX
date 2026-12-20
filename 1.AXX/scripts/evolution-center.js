/** AXX Genesis Evolution Center UI — live backend-driven surface (X05).
 * Reads exclusively from authenticated /axx-api/agents/v1/evolution-center/*,
 * /learning/reflexio/*, /memory/everos/*, and /proactive/* endpoints.
 * Never fabricates metrics or auto-approves candidates.
 */
(function initAxxEvolutionCenter(global) {
  'use strict';

  const TABS = [
    { id: 'overview', label: 'Overview' },
    { id: 'experiments', label: 'Experiments' },
    { id: 'learnings', label: 'Learnings' },
    { id: 'memory', label: 'Memory' },
    { id: 'review', label: 'Review' },
  ];

  function esc(text) {
    return String(text ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  class EvolutionCenterController {
    constructor(opts = {}) {
      this.apiFetch = opts.apiFetch || (async (path, init) => {
        const res = await fetch(path, init);
        return res.json();
      });
      this.activeTab = 'overview';
      this.scope = opts.scope || 'default';
      this.state = { overview: null, experiments: [], archive: [], learnings: [], memory: [], needsYou: [] };
      this.container = null;
    }

    async refresh() {
      const [overview, exps, arch, learns, mem, needs] = await Promise.all([
        this.apiFetch('/axx-api/agents/v1/evolution-center/overview'),
        this.apiFetch('/axx-api/agents/v1/evolution-center/experiments'),
        this.apiFetch('/axx-api/agents/v1/evolution-center/archive'),
        this.apiFetch(`/axx-api/agents/v1/learning/reflexio/guidance?scope=${encodeURIComponent(this.scope)}&include_proposed=true`),
        this.apiFetch(`/axx-api/agents/v1/memory/everos/query?scope=${encodeURIComponent(this.scope)}`),
        this.apiFetch('/axx-api/agents/v1/proactive/needs-you?status=pending'),
      ]);
      this.state = {
        overview: overview || {},
        experiments: (exps && exps.experiments) || [],
        archive: (arch && arch.archive) || [],
        learnings: (learns && learns.items) || [],
        memory: (mem && mem.records) || [],
        needsYou: (needs && needs.items) || [],
      };
      if (this.container) this.render(this.container);
      return this.state;
    }

    async setProfile(profile) {
      await this.apiFetch('/axx-api/agents/v1/evolution-center/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile }),
      });
      return this.refresh();
    }

    async setExperimentState(experimentId, state) {
      await this.apiFetch('/axx-api/agents/v1/evolution-center/experiments/state', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ experiment_id: experimentId, state }),
      });
      return this.refresh();
    }

    async forgetLearning(learningId) {
      await this.apiFetch('/axx-api/agents/v1/learning/reflexio/forget', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ learning_id: learningId }),
      });
      return this.refresh();
    }

    render(container) {
      this.container = container;
      const ov = (this.state.overview && this.state.overview.evolution) || {};
      const prof = ov.profile || { profile: 'Eco', cpu_target_pct: 20, ram_target_mib: 768, monthly_api_usd_cap: 20, incremental_usd_authorized: 0 };

      let bodyHtml = '';
      if (this.activeTab === 'overview') {
        bodyHtml = `
          <div class="axx-evo-grid">
            <div class="axx-evo-card">
              <strong>Resource Governor</strong>
              <span class="axx-evo-badge">${esc(prof.profile)}</span>
              <small>CPU target: ${esc(prof.cpu_target_pct)}% · RAM: ${esc(prof.ram_target_mib)} MiB (excl. LLM)</small>
              <small>Monthly cap: $${esc(prof.monthly_api_usd_cap)} · Authorized spend: $${esc(prof.incremental_usd_authorized)}</small>
              <div class="axx-evo-actions">
                <button data-evo-profile="Eco">Eco</button>
                <button data-evo-profile="Equilibrado">Equilibrado</button>
                <button data-evo-profile="Intensivo">Intensivo</button>
              </div>
            </div>
            <div class="axx-evo-card">
              <strong>Experiments &amp; Archive</strong>
              <small>Total experiments: ${this.state.experiments.length}</small>
              <small>MAP-Elites archive cells: ${esc(ov.archive_cells ?? 0)}</small>
              <small>Promoted (human-approved): ${esc(ov.promoted_count ?? 0)}</small>
            </div>
            <div class="axx-evo-card">
              <strong>Safety Boundaries</strong>
              <small>Weight training: ${ov.weight_training_enabled ? 'ENABLED' : 'DISABLED'}</small>
              <small>Isolated code VM: ${ov.isolated_code_sandbox_available ? 'AVAILABLE' : 'UNAVAILABLE (BLOCKED)'}</small>
              <small>Pending Needs You: ${this.state.needsYou.length}</small>
            </div>
          </div>`;
      } else if (this.activeTab === 'experiments') {
        bodyHtml = this.state.experiments.length
          ? `<div class="axx-evo-grid">${this.state.experiments.map(exp => `
              <div class="axx-evo-card" data-exp-id="${esc(exp.experiment_id)}">
                <strong>${esc(exp.title)}</strong>
                <span class="axx-evo-badge" data-state="${esc(exp.status)}">${esc(exp.status)}</span>
                <small>Evaluator: ${esc(exp.evaluator_id)} · Candidates: ${(exp.candidates || []).length}</small>
                <div class="axx-evo-actions">
                  <button data-exp-action="PAUSED" data-exp-id="${esc(exp.experiment_id)}">Pause</button>
                  <button data-exp-action="READY" data-exp-id="${esc(exp.experiment_id)}">Resume</button>
                  <button data-exp-action="CANCELLED" data-exp-id="${esc(exp.experiment_id)}">Cancel</button>
                </div>
              </div>`).join('')}</div>`
          : '<div class="axx-evo-card"><small>No experiments registered yet.</small></div>';
      } else if (this.activeTab === 'learnings') {
        bodyHtml = this.state.learnings.length
          ? `<div class="axx-evo-grid">${this.state.learnings.map(item => `
              <div class="axx-evo-card">
                <strong>${esc(item.subject)}</strong>
                <span class="axx-evo-badge" data-state="${esc(item.status)}">${esc(item.learning_class)} · ${esc(item.status)}</span>
                <small>${esc(item.rule)}</small>
                <small>Scope: ${esc(item.scope)} · Gen: ${esc(item.generation)}</small>
                <div class="axx-evo-actions">
                  <button data-forget-learning="${esc(item.learning_id)}">Forget</button>
                </div>
              </div>`).join('')}</div>`
          : '<div class="axx-evo-card"><small>No corrective learnings in this scope.</small></div>';
      } else if (this.activeTab === 'memory') {
        bodyHtml = this.state.memory.length
          ? `<div class="axx-evo-grid">${this.state.memory.map(rec => `
              <div class="axx-evo-card">
                <strong>${esc(rec.subject)}</strong>
                <span class="axx-evo-badge">${esc(rec.kind)} · rev ${esc(rec.revision)}</span>
                <small>${esc(rec.content)}</small>
              </div>`).join('')}</div>`
          : '<div class="axx-evo-card"><small>No active memory records in this scope.</small></div>';
      } else {
        const reviewCards = this.state.experiments.flatMap(exp =>
          (exp.candidates || []).filter(c => c.status === 'REVIEW_REQUIRED').map(c => ({ exp, c }))
        );
        bodyHtml = reviewCards.length
          ? `<div class="axx-evo-grid">${reviewCards.map(({ exp, c }) => `
              <div class="axx-evo-card">
                <strong>${esc(exp.title)} — ${esc(c.candidate_id)}</strong>
                <span class="axx-evo-badge" data-state="${esc(c.verdict)}">${esc(c.verdict)}</span>
                <small>Score: ${esc(c.mean_score ?? 'N/A')} · SHA: ${esc((c.content_sha256 || '').slice(0, 12))}</small>
                <small>Requires explicit owner approval via CommandService/Guardian.</small>
              </div>`).join('')}</div>`
          : '<div class="axx-evo-card"><small>No candidates awaiting review.</small></div>';
      }

      container.innerHTML = `
        <section class="axx-evo-center" data-surface="evolution-center">
          <header class="axx-evo-head">
            <div>
              <h2>Genesis Evolution Center</h2>
              <p>Supervised learning, memory, declarative experiments, and hash-bound promotion review.</p>
            </div>
            <div class="axx-evo-tabs" role="tablist">
              ${TABS.map(t => `<button role="tab" data-evo-tab="${t.id}" aria-selected="${this.activeTab === t.id}">${t.label}</button>`).join('')}
            </div>
          </header>
          <div class="axx-evo-body">${bodyHtml}</div>
        </section>`;

      container.querySelectorAll('[data-evo-tab]').forEach(btn => {
        btn.addEventListener('click', () => {
          this.activeTab = btn.getAttribute('data-evo-tab');
          this.render(container);
        });
      });
      container.querySelectorAll('[data-evo-profile]').forEach(btn => {
        btn.addEventListener('click', () => this.setProfile(btn.getAttribute('data-evo-profile')));
      });
      container.querySelectorAll('[data-exp-action]').forEach(btn => {
        btn.addEventListener('click', () => this.setExperimentState(btn.getAttribute('data-exp-id'), btn.getAttribute('data-exp-action')));
      });
      container.querySelectorAll('[data-forget-learning]').forEach(btn => {
        btn.addEventListener('click', () => this.forgetLearning(btn.getAttribute('data-forget-learning')));
      });
    }
  }

  global.Axx = global.Axx || {};
  global.Axx.evolutionCenter = new EvolutionCenterController();
  global.AxxEvolutionCenterController = EvolutionCenterController;

  // Accessible names for controls whose visual label is only implied by layout.
  // Keeps the visible UI unchanged; applies to static and dynamically rendered controls.
  (function installAccessibleControlLabels(root) {
    const names = {
      'reader-rate': 'Velocidad de lectura',
      'chat-voice-speed': 'Velocidad de voz',
      'voice-audio-level': 'Nivel de voz',
      'voice-audio-bass': 'Graves de voz',
      'voice-audio-presence': 'Presencia de voz',
      'voice-audio-air': 'Aire de voz',
      'voice-audio-sibilance': 'Sibilancia de voz',
      'voice-audio-pitch': 'Tono de voz',
      'roadmap-activation-hotkey': 'Atajo de activación de Axx',
      'profile-intensity': 'Intensidad del perfil',
      'sound-volume': 'Volumen de sonido',
      'axx-widget-opacity': 'Opacidad de widgets',
      'axx-widget-size': 'Tamaño de widgets',
      'axx-widget-motion': 'Movimiento de widgets'
    };
    let scheduled = 0;
    const decorate = node => {
      if (!node) return;
      if (node.nodeType === 9) {
        for (const el of node.querySelectorAll('input[id],select[id],textarea[id],[role="slider"][id]')) {
          const label = names[el.id];
          if (label && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby')) el.setAttribute('aria-label', label);
        }
        return;
      }
      if (node.nodeType !== 1) return;
      const candidates = [];
      if (node.id && names[node.id]) candidates.push(node);
      if (node.querySelectorAll) candidates.push(...node.querySelectorAll('input[id],select[id],textarea[id],[role="slider"][id]'));
      for (const el of candidates) {
        const label = names[el.id];
        if (!label || !el.matches('input,select,textarea,[role="slider"]')) continue;
        if (!el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby')) el.setAttribute('aria-label', label);
      }
    };
    const run = () => {
      decorate(root.document);
      if (!root.MutationObserver || !root.document?.documentElement) return;
      // Label only what was added: rescanning the whole document on every UI tick kept the idle main thread busy.
      const pending = new Set();
      const observer = new root.MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) if (node.nodeType === 1) pending.add(node);
        if (scheduled || !pending.size) return;
        scheduled = root.setTimeout(() => {
          scheduled = 0;
          const batch = [...pending]; pending.clear();
          for (const node of batch) if (node.isConnected) decorate(node);
        }, 25);
      });
      observer.observe(root.document.documentElement, { childList: true, subtree: true });
    };
    if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', run, { once: true });
    else run();
    global.Axx.accessibilityLabels = { installed: true, names, decorate };
  })(typeof window !== 'undefined' ? window : globalThis);
})(typeof window !== 'undefined' ? window : globalThis);
