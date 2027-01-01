"""Nexus Cognitive Runtime — Generalized Intent, Entity/Context Fusion, Dynamic Planning & Causal Engine.

Routes arbitrary unseen natural-language instructions through capability discovery and
TaskGraph-style DAG planning over AXX's authoritative engines (CommandService,
ActionExecutor, TaskGraphEngine, EventHub, Guardian, Continuity, Code Studio,
Magic Pen, Mobile Gateway, CompetitiveSystems, and ConnectorRegistry).
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid
from typing import Any

from backend.agents.context import identifier, capture as capture_context, validate as validate_context
from backend.agents.competitive_systems import CompetitiveSystemsManager, _utc_iso
from backend.agents.maturity_engines import FunctionalMaturityManager
from backend.spatial.scientific_solvers import (
    solve_cfd_channel_2d,
    solve_educational_approximation,
    solve_fem_truss_2d,
    solve_kinematic_linkage,
    validate_simulation_output,
)

VALID_MODES = frozenset({'dictation', 'query', 'guide', 'command', 'mission', 'automation'})

FAMILY_SPECS: dict[str, dict[str, Any]] = {
    'chronos.timeline': {
        'description': 'Recover temporal activity log, recent teammate or workspace edits, prior session history, and absence summaries.',
        'inputs': ['since_ts', 'conversation_id', 'project_ref'],
        'outputs': ['timeline_events'],
        'risk': 'read',
        'cues': ('mientras no estaba', 'ausencia', 'chronos', 'since i was away', 'timeline', 'que paso', 'qué pasó', 'ayer', 'reciente', 'earlier', 'missed', 'como antes', 'sesión anterior', 'previous session'),
    },
    'search.universal': {
        'description': 'Federated search across workspace files, notes, scenes, memories, and prior decisions with citations.',
        'inputs': ['query', 'roots'],
        'outputs': ['search_hits', 'citations'],
        'risk': 'read',
        'cues': ('busca', 'buscar', 'search', 'encuentra', 'find', 'localiza', 'locate', 'consulta', 'look up'),
    },
    'knowledge.fabric': {
        'description': 'Link entities, projects, decisions, provenance edges, and historical contradictions cleanly.',
        'inputs': ['entity_id', 'query'],
        'outputs': ['knowledge_graph'],
        'risk': 'read',
        'cues': ('relacion', 'relación', 'knowledge fabric', 'grafo', 'decisiones anteriores', 'conecta proyecto', 'link', 'antecedentes', 'prior decisions', 'lineage'),
    },
    'meeting.intel': {
        'description': 'Prepare pre-meeting briefs or structure consent-gated transcripts into decisions, owners, dates, and follow-ups.',
        'inputs': ['transcript_text', 'consent_recorded', 'participants'],
        'outputs': ['meeting_summary', 'action_items'],
        'risk': 'read',
        'cues': ('reunión', 'reunion', 'meeting', 'transcrip', 'acta', 'follow-up', 'seguimiento', 'llamada', 'call notes', '1:1', 'standup'),
    },
    'research.brief': {
        'description': 'Investigate multi-document local PDFs, markdown, or HTML sources with anti-injection quarantine and citations.',
        'inputs': ['query', 'source_paths'],
        'outputs': ['research_findings', 'citations'],
        'risk': 'read',
        'cues': ('investiga', 'research', 'fuentes', 'sources', 'contradicciones', 'pdf', 'analiza este proyecto', 'dossier', 'estudia', 'evidence', 'examine'),
    },
    'data.reconcile': {
        'description': 'Analyze CSV or financial ledgers, validate arithmetic formulas, reconcile currency mismatches, and compare vendor quotes.',
        'inputs': ['csv_path', 'quotes', 'expected_total'],
        'outputs': ['reconciliation_report'],
        'risk': 'read',
        'cues': ('concilia', 'reconcile', 'gastos', 'expenses', 'csv', 'cotizaciones', 'quotes', 'métricas', 'metrics', 'xlsx', 'presupuesto', 'vendor', 'costs', 'budget', 'ledger'),
    },
    'artifact.inspect': {
        'description': 'Inspect one explicitly selected local PDF, media, image OCR, or XLSX artifact through the approved file reader.',
        'inputs': ['kind', 'path'],
        'outputs': ['artifact_inspection'],
        'risk': 'local_file_read',
        'cues': ('inspecciona archivo', 'inspect artifact', 'lee el pdf', 'read this pdf', 'revisa el xlsx', 'inspect xlsx', 'extrae texto del pdf'),
    },
    'code.studio': {
        'description': 'Inspect repository structure, symbols, Git worktrees, diffs, and run supervised tests.',
        'inputs': ['project_id', 'query'],
        'outputs': ['code_context'],
        'risk': 'workspace_read',
        'cues': ('código', 'codigo', 'code', 'repositorio', 'repo', 'tests', 'pruebas', 'patch', 'diff', 'worktree', 'refactor', 'bug', 'function', 'release notes'),
    },
    'spatial.scene3d': {
        'description': 'Load, inspect, or edit 3D SceneDocument v2 assemblies, mechanical parts, joints, and GLB assets.',
        'inputs': ['document_id'],
        'outputs': ['scene_summary'],
        'risk': 'local_state',
        'cues': ('3d', 'ensamblaje', 'assembly', 'glb', 'diagrama', 'diagram', 'escena', 'scene', 'v8', 'turbofan', 'engranaje', 'gearbox', 'cad', 'geometry', 'piezas'),
    },
    'magic_pen.guide': {
        'description': 'Render non-clicking UIA/visual spotlight overlays, pointing cues, and step-by-step app or drawing coaching.',
        'inputs': ['id', 'query_id', 'grant_id'],
        'outputs': ['guide_plan'],
        'risk': 'local_state',
        'cues': ('señala', 'senala', 'guía', 'guíame', 'guiame', 'guide', 'overlay', 'apunta', 'dibuja', 'colorea', 'drawing', 'tutorial', 'walkthrough', 'point to'),
    },
    'doc.studio': {
        'description': 'Generate and independently verify formatted deliverables in Markdown, HTML, CSV, PDF, DOCX, XLSX, or PPTX.',
        'inputs': ['output_path', 'kind', 'sections', 'rows', 'slides'],
        'outputs': ['verified_artifact'],
        'risk': 'workspace_write',
        'cues': ('informe', 'report', 'documento', 'docx', 'pptx', 'slides', 'diapositivas', 'pdf', 'markdown', 'resumen ejecutivo', 'xlsx', 'spreadsheet', 'deck', 'memo', 'hoja', 'brief', 'genera', 'redact', 'create'),
    },
    'skill.forge': {
        'description': 'Extract reusable procedural candidate skills, study notes, or quizzes evaluated against holdouts.',
        'inputs': ['name', 'notes_text', 'parameters_schema', 'steps', 'holdout_inputs'],
        'outputs': ['forged_skill', 'study_package'],
        'risk': 'local_state',
        'cues': ('skill', 'habilidad', 'aprende este flujo', 'estudio', 'apuntes', 'cuestionario', 'quiz', 'flashcard', 'learn workflow'),
    },
    'time_machine.snapshot': {
        'description': 'Capture immutable SHA-256 checkpoints of files or deliverables for conflict-checked rollback protection.',
        'inputs': ['target_path'],
        'outputs': ['snapshot_receipt'],
        'risk': 'workspace_write',
        'cues': ('snapshot', 'respaldo', 'time machine', 'restaura', 'restore', 'checkpoint', 'rollback', 'protect', 'backup'),
    },
    'digital_twin.inspect': {
        'description': 'Inspect live runtime authorities, task states, active goals, and operational resource leases.',
        'inputs': [],
        'outputs': ['twin_snapshot'],
        'risk': 'read',
        'cues': ('digital twin', 'gemelo digital', 'estado del sistema', 'estado runtime', 'diagnostics', 'health'),
    },
    'automation.schedule': {
        'description': 'Register durable recurring or event-triggered routines with cooldowns, retry caps, and budgets.',
        'inputs': ['schedule_spec', 'prompt_text'],
        'outputs': ['routine_record'],
        'risk': 'local_state',
        'cues': ('automatiza', 'automate', 'cada día', 'cada dia', 'schedule', 'rutina', 'proactiv', 'recurring', 'every day', 'cron'),
    },
    'mobile.deliver': {
        'description': 'Queue verified artifacts with SHA-256 receipts for encrypted Mobile Gateway companion transfer.',
        'inputs': ['artifact_path'],
        'outputs': ['mobile_delivery_receipt'],
        'risk': 'external_send',
        'cues': ('teléfono', 'telefono', 'móvil', 'movil', 'phone', 'android', 'mobile', 'envia al dispositivo', 'send to device'),
    },
    'connect.action': {
        'description': 'Execute policy-gated local or external connector operations via unified Connect SDK catalog.',
        'inputs': ['connector_id', 'operation', 'params'],
        'outputs': ['connector_receipt'],
        'risk': 'external_write',
        'cues': ('gmail', 'slack', 'notion', 'github', 'linear', 'calendar', 'telegram', 'whatsapp', 'discord', 'outlook', 'conector', 'obsidian', 'vault', 'ticket', 'issue'),
    },
    'creative.studio': {
        'description': 'Synthesize or edit guarded local PBR texture maps, images, storyboards, or turntable video and verify artifact hashes.',
        'inputs': ['action', 'material', 'prompt', 'panels', 'approved', 'allow_paid', 'budget_usd'],
        'outputs': ['creative_artifact'],
        'risk': 'workspace_write',
        'cues': ('pbr', 'texture', 'textura', 'storyboard', 'turntable', 'renderiza', 'edita imagen', 'image_edit', 'creative studio', 'video render'),
    },
    'spatial.simulate': {
        'description': 'Run strictly separated 2D FEM structural truss, 2D incompressible CFD, kinematic linkage, or educational engineering solvers.',
        'inputs': ['discipline', 'nodes', 'elements', 'loads', 'supports', 'nx', 'ny'],
        'outputs': ['simulation_result'],
        'risk': 'read',
        'cues': ('fem', 'finite element', 'cfd', 'navier', 'reynolds', 'truss', 'deflection', 'deformación', 'simula', 'simulate', 'kinematic', 'cinemática', 'fluido'),
    },
}


class NexusCognitiveRuntime:
    """Unified cognitive planner, capability discoverer, causal tracker, and multi-tool dispatcher."""

    def __init__(self, runtime, *, allowed_roots: list[Path] | None = None, planner_callback=None):
        self.rt = runtime
        self.db_path = str(getattr(runtime, 'db_path', ':memory:'))
        self.competitive = CompetitiveSystemsManager(
            self.db_path,
            runtime=runtime,
            allowed_roots=allowed_roots or [Path(runtime.base_dir).resolve()],
        )
        self.maturity = FunctionalMaturityManager(self.db_path)
        self.connector_registry = None
        command_service = getattr(runtime, 'command_service', None)
        if command_service is not None:
            command_service.executor.runtime_services['magic_pen_provider'] = lambda runtime=runtime: getattr(runtime, 'magic_pen', None)
            command_service.executor.runtime_services['mobile_gateway_provider'] = (
                lambda runtime=runtime: getattr(runtime, 'mobile_gateway', None))
            command_service.executor.runtime_services['skill_forge_provider'] = lambda manager=self.competitive: manager
        self.planner_callback = planner_callback
        self._lock = threading.RLock()
        self._idle = threading.Condition(self._lock)
        self._closing = False
        self._revocation_events: dict[str, threading.Event] = {}
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        if self.db_path != ':memory:':
            try:
                self._db.execute('PRAGMA journal_mode=WAL')
            except sqlite3.DatabaseError:
                pass
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS nexus_cognitive_plans (
                    plan_id TEXT PRIMARY KEY,
                    conversation_id TEXT,
                    mode TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    plan_sha256 TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 1,
                    plan_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'planned',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_causal_edges (
                    causal_id TEXT PRIMARY KEY,
                    plan_id TEXT NOT NULL,
                    from_step TEXT NOT NULL,
                    to_step TEXT NOT NULL,
                    link_kind TEXT NOT NULL,
                    causation_id TEXT NOT NULL,
                    evidence_sha256 TEXT,
                    verified_effect INTEGER NOT NULL DEFAULT 0,
                    recorded_at REAL NOT NULL
                );
            ''')
            for table, name, declaration in (
                ('nexus_cognitive_plans', 'execution_json', "TEXT NOT NULL DEFAULT '{}'"),
                ('nexus_causal_edges', 'evidence_scope', "TEXT NOT NULL DEFAULT 'legacy_unsubstantiated'"),
            ):
                if name not in {row[1] for row in self._db.execute(f'PRAGMA table_info({table})')}:
                    self._db.execute(f'ALTER TABLE {table} ADD COLUMN {name} {declaration}')

    def close(self) -> None:
        self.maturity.close()
        self.competitive.close()
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def status(self) -> dict[str, Any]:
        caps = self.discover_capabilities()
        with self._lock:
            plans_count = self._db.execute('SELECT COUNT(*) FROM nexus_cognitive_plans').fetchone()[0]
            verified_causal = self._db.execute("SELECT COUNT(*) FROM nexus_causal_edges WHERE verified_effect=1 AND evidence_scope='operation_receipt'").fetchone()[0]
            observed_causal = self._db.execute("SELECT COUNT(*) FROM nexus_causal_edges WHERE verified_effect=0 OR evidence_scope<>'operation_receipt'").fetchone()[0]
        return {
            'schema_version': '1.0',
            'plans_total': plans_count,
            'causal_edges': {'verified_effect': verified_causal, 'observed_sequence': observed_causal},
            'discovered_families_count': len(caps['families']),
            'operational_commands_count': caps['operational_commands_count'],
            'connectors_catalog_count': caps['connectors_catalog_count'],
            'executive_goals': len(self.competitive.list_goals()['goals']),
        }

    def semantic_rank_capabilities(
        self,
        instruction: str,
        *,
        mode: str = 'command',
        hints: dict[str, Any] | None = None,
    ) -> tuple[list[str], dict[str, str], str]:
        """Select eligible capabilities dynamically via model proposal or semantic description overlap."""
        hints = dict(hints or {})
        low = instruction.casefold()
        inst_tokens = set(re.findall(r'[a-z0-9áéíóúñ]{3,}', low))
        caps = self.discover_capabilities()['families']

        # Optional authorized model planner proposal (strictly validated; cannot invent unregistered tools or permissions)
        planner = hints.get('planner_callback') or self.planner_callback
        if callable(planner):
            proposal = planner(instruction, {k: {fk: v[fk] for fk in v if fk != 'cues'} for k, v in caps.items()})
            proposed_fams = []
            if isinstance(proposal, dict):
                for item in (proposal.get('families') or []):
                    fid = str(item)
                    if fid in caps or fid in FAMILY_SPECS:
                        proposed_fams.append(fid)
            if proposed_fams:
                risks = {f: caps.get(f, FAMILY_SPECS.get(f, {})).get('risk', 'read') for f in proposed_fams}
                return list(dict.fromkeys(proposed_fams)), risks, 'model_proposal'

        # Semantic score across cues + capability descriptions + input keys + context hints
        stopwords = frozenset({'the', 'and', 'for', 'with', 'via', 'from', 'into', 'this', 'that', 'over', 'local', 'recent', 'file', 'los', 'las', 'con', 'para', 'por', 'una', 'uno', 'del', 'desde'})
        inst_domain_tokens = inst_tokens - stopwords
        scores: list[tuple[float, str]] = []
        for fam, spec in FAMILY_SPECS.items():
            score = 0.0
            for kw in spec['cues']:
                matched = bool(re.search(rf'\b{re.escape(kw)}\b', low)) if len(kw) <= 4 and ' ' not in kw else (kw in low)
                if matched:
                    score += 3.0 if ' ' in kw else 2.0
            desc_tokens = set(re.findall(r'[a-z0-9]{4,}', spec['description'].casefold())) - stopwords
            overlap = inst_domain_tokens & desc_tokens
            if len(overlap) >= 2:
                score += len(overlap) * 1.1
            elif len(overlap) == 1 and next(iter(overlap)) in ('compare', 'analyze', 'export', 'inspect', 'protect', 'schedule', 'timeline', 'meetings', 'costs', 'vendors', 'spreadsheet', 'backup', 'rollback'):
                score += 1.2
            if score > 0:
                scores.append((score, fam))

        selected_families = [fam for _, fam in sorted(scores, key=lambda x: (-x[0], x[1]))]
        risk_classes = {fam: FAMILY_SPECS[fam]['risk'] for fam in selected_families}

        for extra in (hints.get('required_families') or []):
            if extra not in selected_families and (extra in caps or extra.startswith('command:')):
                selected_families.append(extra)
                risk_classes[extra] = caps.get(extra, {}).get('risk', hints.get('risk', 'read'))

        if not selected_families:
            selected_families = ['search.universal', 'digital_twin.inspect']
            risk_classes = {'search.universal': 'read', 'digital_twin.inspect': 'read'}
        return selected_families, risk_classes, 'semantic_ranker'

    # ---- Step 1: Intent Compilation ----
    def compile_intent(self, instruction: str, *, mode: str = 'command', hints: dict[str, Any] | None = None) -> dict[str, Any]:
        if mode not in VALID_MODES:
            raise ValueError(f'Unsupported cognitive mode: {mode}')
        clean = str(instruction or '').strip()
        if not clean:
            raise ValueError('Instruction must be non-empty')
        low = clean.casefold()
        hints = dict(hints or {})

        if mode == 'dictation':
            return {
                'intent_id': 'int-' + uuid.uuid4().hex[:12],
                'mode': mode,
                'dispatch_allowed': False,
                'goal': clean,
                'families': [],
                'deliverables': ['text_only'],
                'priority': 20,
                'constraints': {'no_side_effects': True},
            }

        if mode == 'guide':
            # A walkthrough describes a task. Its subject must never become an executable plan.
            selected_families = ['magic_pen.guide']
            risk_classes = {'magic_pen.guide': FAMILY_SPECS['magic_pen.guide']['risk']}
            selection_source = 'explicit_guide'
        else:
            selected_families, risk_classes, selection_source = self.semantic_rank_capabilities(clean, mode=mode, hints=hints)

        deliverables: list[str] = []
        for ext, label in (('docx', 'docx'), ('xlsx', 'xlsx'), ('pptx', 'pptx'), ('pdf', 'pdf'),
                           ('svg', 'svg'), ('glb', 'glb'), ('csv', 'csv'), ('markdown', 'md'),
                           ('informe', 'md'), ('spreadsheet', 'xlsx'), ('deck', 'pptx')):
            if mode != 'guide' and ext in low and label not in deliverables:
                deliverables.append(label)
        if 'doc.studio' in selected_families and not deliverables:
            deliverables.append('md')

        priority = 90 if any(w in low for w in ('urgente', 'urgent', 'inmediato', 'crítico', 'critical')) else 50
        return {
            'intent_id': 'int-' + uuid.uuid4().hex[:12],
            'mode': mode,
            'dispatch_allowed': mode not in ('dictation', 'guide'),
            'goal': clean,
            'families': selected_families,
            'risk_classes': risk_classes,
            'selection_source': selection_source,
            'deliverables': deliverables,
            'priority': priority,
            'constraints': {
                'budget_usd': float(hints.get('budget_usd', 0.5)),
                'dry_run': bool(hints.get('dry_run', False)),
                'requires_explicit_approval_for_external': True,
            },
        }

    # ---- Step 2: Capability Discovery ----
    def _authorized_roots(self, refs: dict) -> list[Path]:
        """Context may narrow configured roots; it cannot create a filesystem grant."""
        trusted = [Path(p).resolve() for p in self.competitive.allowed_roots]
        requested = refs.get('allowed_roots')
        if requested is None:
            return trusted
        if not isinstance(requested, list) or not requested or len(requested)>16:
            raise ValueError('allowed_roots must narrow existing configured roots')
        roots = []
        for raw in requested:
            if not isinstance(raw, str):
                raise ValueError('Invalid requested root')
            path = Path(raw).resolve()
            if not any(path.is_relative_to(root) for root in trusted):
                raise PermissionError('CONTEXT_CANNOT_GRANT_FILESYSTEM_ROOTS')
            roots.append(path)
        return roots

    def discover_capabilities(self, *, families: list[str] | None = None) -> dict[str, Any]:
        registry: dict[str, dict[str, Any]] = {
            'chronos.timeline': {'provider': 'competitive.chronos', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'search.universal': {'provider': 'competitive.search', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'knowledge.fabric': {'provider': 'competitive.knowledge/CommandService entity writes', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'meeting.intel': {'provider': 'competitive.meeting', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'research.brief': {'provider': 'competitive.research', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'data.reconcile': {'provider': 'CommandService/ActionExecutor:axx.data.reconcile', 'status': 'operational', 'risk': 'local_file_read', 'requires_approval': True},
            'artifact.inspect': {'provider': 'CommandService/ActionExecutor:axx.artifact.{pdf,media,ocr,xlsx}', 'status': 'operational', 'risk': 'local_file_read', 'requires_approval': True},
            'doc.studio': {'provider': 'competitive.document', 'status': 'operational', 'risk': 'workspace_write', 'requires_approval': True},
            'skill.forge': {'provider': 'CommandService/ActionExecutor:axx.skill.forge; study packages remain read-only', 'status': 'operational', 'risk': 'local_state', 'requires_approval': True},
            'time_machine.snapshot': {'provider': 'CommandService/ActionExecutor:axx.time_machine.snapshot', 'status': 'operational', 'risk': 'workspace_write', 'requires_approval': True},
            'digital_twin.inspect': {'provider': 'competitive.digital_twin', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'code.studio': {
                'provider': 'runtime.code_studio',
                'status': 'operational' if getattr(self.rt, 'code_projects', None) is not None else 'unavailable',
                'risk': 'workspace_read',
                'requires_approval': False,
            },
            'spatial.scene3d': {
                'provider': 'runtime.magic_pen',
                'status': 'operational' if getattr(self.rt, 'scenes', None) is not None else 'unavailable',
                'risk': 'local_state',
                'requires_approval': False,
            },
            'magic_pen.guide': {
                'provider': 'runtime.live_guide',
                'status': 'operational' if getattr(self.rt, 'live_guide', None) is not None else 'unavailable',
                'risk': 'local_state',
                'requires_approval': False,
            },
            'automation.schedule': {
                'provider': 'runtime.routines',
                'status': 'operational' if getattr(self.rt, 'routines', None) is not None else 'unavailable',
                'risk': 'local_state',
                'requires_approval': True,
            },
            'mobile.deliver': {
                'provider': 'runtime.mobile_gateway',
                'status': 'operational',
                'risk': 'external_send',
                'requires_approval': True,
            },
            'creative.studio': {
                'provider': 'runtime.creative_studio',
                'status': 'operational' if getattr(self.rt, 'creative_studio', None) is not None else 'unavailable',
                'risk': 'workspace_write',
                'requires_approval': True,
            },
            'spatial.simulate': {
                'provider': 'spatial.scientific_solvers',
                'status': 'operational',
                'risk': 'read',
                'requires_approval': False,
            },
        }
        cmd_count = 0
        if getattr(self.rt, 'command_service', None) is not None:
            for cid, entry in self.rt.command_service.commands.items():
                if entry.get('execution_enabled'):
                    cmd_count += 1
                    registry[f'command:{cid}'] = {
                        'provider': 'command_service',
                        'status': 'operational',
                        'risk': entry.get('risk', 'read'),
                        'requires_approval': bool(entry.get('requires_approval')),
                    }
        conn_count = 0
        if self.connector_registry is not None:
            for cid, spec in self.connector_registry.list_connectors().items():
                conn_count += 1
                registry[f'connector:{cid}'] = {
                    'provider': spec.get('provider', 'connect_sdk'),
                    'status': spec.get('availability', 'catalogued'),
                    'risk': spec.get('risk', 'external_write'),
                    'requires_approval': bool(spec.get('requires_approval', True)),
                }

        if families:
            filtered = {k: v for k, v in registry.items() if k in families or any(k.startswith(f.split('.')[0]) for f in families)}
        else:
            filtered = registry
        return {
            'families': filtered,
            'operational_commands_count': cmd_count,
            'connectors_catalog_count': conn_count,
        }

    # ---- Step 3: Dynamic Multi-Tool Planning ----
    def plan(
        self,
        *,
        instruction: str,
        conversation_id: str | None = None,
        mode: str = 'command',
        context_refs: dict[str, Any] | None = None,
        hints: dict[str, Any] | None = None,
        trace_id: str | None = None,
        _persist: bool = True,
        _captured_context: dict | None = None,
    ) -> dict[str, Any]:
        if conversation_id:
            identifier(conversation_id)
        if trace_id is not None:
            identifier(trace_id)
        trace_id = trace_id or ('trace-' + uuid.uuid4().hex[:12])
        refs = dict(context_refs or {})
        with self._lock, self._db:
            context_binding = (validate_context(self._db, conversation_id, _captured_context)
                               if _captured_context is not None else capture_context(self._db, conversation_id)) if conversation_id else None
        intent = self.compile_intent(instruction, mode=mode, hints=hints)
        knowledge_bindings = refs.get('knowledge.fabric', {})
        if ('knowledge.fabric' in intent['families'] and isinstance(knowledge_bindings, dict)
                and (bool(knowledge_bindings.get('entity_id'))
                     or (bool(knowledge_bindings.get('doc_id')) and knowledge_bindings.get('content') is not None))):
            intent['risk_classes']['knowledge.fabric'] = 'local_state'
        roots = self._authorized_roots(refs)
        entities = self.competitive.resolve_entities(instruction, extra_roots=roots)

        # Fuse context cleanly (Chronos + DigitalTwin + active TaskGraph count)
        twin = self.competitive.digital_twin_snapshot()
        since_ts = float(refs.get('since_ts', time.time() - 86400))
        chronos = self.competitive.absence_recovery(since_ts=since_ts, conversation_id=conversation_id)
        fused_context = {
            'conversation_id': conversation_id,
            'chronos_recent_count': chronos['events_count'],
            'twin_authorities': twin['authorities'],
            'resolved_entities_count': len(entities['resolved']),
            'ambiguous_entities': entities['ambiguous'],
            'captured_at_utc': _utc_iso(),
        }

        if mode == 'dictation':
            plan_id = 'nxp-' + uuid.uuid4().hex[:12]
            payload = {
                'plan_id': plan_id,
                'trace_id': trace_id,
                'mode': 'dictation',
                'status': 'dictation_no_dispatch',
                'intent': intent,
                'entities': entities,
                'context': fused_context,
                'steps': [],
                'requires_disambiguation': False,
                'requires_approval_steps': [],
            }
            if _persist:
                self._save_plan(plan_id, conversation_id, mode, instruction, payload, status='dictation_no_dispatch')
            return payload

        discovered = self.discover_capabilities()
        steps: list[dict[str, Any]] = []
        prior_read_step: str | None = None
        prior_artifact_step: str | None = None

        ordered_families = self._order_families(intent['families'])
        has_write_intent = any(intent['risk_classes'].get(f, 'read') in ('workspace_write', 'external_send', 'external_write', 'local_state') for f in ordered_families)
        requires_disambiguation = bool(entities['ambiguous']) and has_write_intent

        for idx, fam in enumerate(ordered_families, start=1):
            step_id = f'step-{idx}'
            cap = discovered['families'].get(fam, {'status': 'catalogued', 'requires_approval': True})
            deps: list[str] = []
            if fam == 'doc.studio' and prior_read_step:
                deps.append(prior_read_step)
            elif fam in ('time_machine.snapshot', 'mobile.deliver') and prior_artifact_step:
                deps.append(prior_artifact_step)
            elif fam == 'knowledge.fabric' and prior_read_step:
                deps.append(prior_read_step)

            knowledge_bindings = refs.get('knowledge.fabric', {}) if fam == 'knowledge.fabric' else {}
            knowledge_mutation = fam == 'knowledge.fabric' and (
                bool(knowledge_bindings.get('entity_id'))
                or (bool(knowledge_bindings.get('doc_id')) and knowledge_bindings.get('content') is not None))
            skill_mutation = fam == 'skill.forge' and refs.get('skill.forge', {}).get('notes_text') is None
            capability_approval = bool(cap.get('requires_approval', False)) and not (
                fam == 'skill.forge' and refs.get('skill.forge', {}).get('notes_text') is not None)
            needs_approval = (capability_approval or fam in
                              ('mobile.deliver', 'automation.schedule', 'connect.action') or knowledge_mutation
                              or skill_mutation)
            step = {
                'step_id': step_id,
                'family': fam,
                'provider': cap.get('provider', fam),
                'availability': cap.get('status', 'operational'),
                'dependencies': deps,
                'requires_approval': needs_approval,
                'bindings': dict(refs.get(fam, {})),
                'verifier': self._verifier_for_family(fam),
            }
            steps.append(step)
            if fam in ('chronos.timeline', 'search.universal', 'meeting.intel', 'research.brief', 'data.reconcile', 'artifact.inspect', 'code.studio', 'spatial.scene3d'):
                prior_read_step = step_id
            if fam in ('doc.studio', 'spatial.scene3d', 'research.brief'):
                prior_artifact_step = step_id

        router_cfg = refs.get('providers_config') if isinstance(refs.get('providers_config'), dict) else None
        route_choice = self.select_authorized_route(
            (router_cfg or {}).get('providers') or [],
            profile=str(refs.get('budget_profile') or 'balanced'),
            # Context references are supplied by the caller, not billing grants.
            allow_paid=False,
        )
        reasoning_strategy = 'model_router_cognitive' if (self.planner_callback or route_choice.get('selected')) else 'semantic_reflex'

        plan_id = 'nxp-' + uuid.uuid4().hex[:12]
        plan_obj = {
            'plan_id': plan_id,
            'trace_id': trace_id,
            'mode': mode,
            'status': 'planned',
            'reasoning_strategy': reasoning_strategy,
            'model_route': route_choice,
            'intent': intent,
            'entities': entities,
            'context': fused_context,
            'context_binding': context_binding,
            'revision': 1,
            'steps': steps,
            'requires_disambiguation': requires_disambiguation,
            'requires_approval_steps': [s['step_id'] for s in steps if s['requires_approval']],
        }
        if _persist:
            self._save_plan(plan_id, conversation_id, mode, instruction, plan_obj, status='planned')
        return plan_obj

    def select_authorized_route(
        self,
        providers: list[dict[str, Any]],
        *,
        profile: str = 'balanced',
        allow_paid: bool = False,
    ) -> dict[str, Any]:
        """Project configured eligibility. The inference router still owns actual admission."""
        from backend.inference.router import automatic_free, direct_local, profile_id
        order = ('ollama', 'claude', 'chatgpt', 'local')
        eligible: list[dict[str, Any]] = []
        for p in providers:
            if (not isinstance(p, dict) or p.get('enabled') is not True or p.get('candidate_only')
                    or not all(isinstance(p.get(key), str) and p[key].strip() for key in ('name', 'model', 'base_url'))):
                continue
            kind = str(p.get('kind') or p.get('provider') or 'custom').casefold()
            is_local = direct_local(p)
            is_free = automatic_free(p)
            if profile == 'local' and not is_local:
                continue
            # No global permission, subscription claim or provider flag alone can authorize payment.
            if not is_free and (profile in ('economic', 'local') or allow_paid is not True
                                or p.get('billing_allowed') is not True):
                continue
            eligible.append({
                'name': p.get('name') or kind,
                'kind': kind,
                'model': p.get('model') or 'unspecified',
                'profile_id': profile_id(p),
                'is_local': is_local,
                'is_free': is_free,
            })

        def _rank(item: dict[str, Any]) -> tuple[int, int]:
            k = item['kind']
            idx = next((i for i, tok in enumerate(order) if tok in k), 99)
            if profile == 'max_capability':
                # Prefer frontier cloud when budget-authorized, else fallback cleanly to Ollama/Local
                cap_prio = 0 if ('claude' in k or 'chatgpt' in k or 'openai' in k or 'anthropic' in k) else 1
                return (cap_prio, idx)
            return (0 if item['is_local'] else 1, idx)

        ranked = sorted(eligible, key=_rank)
        return {
            'profile': profile,
            'selected': ranked[0] if ranked else None,
            'fallback_chain': ranked,
        }

    def _order_families(self, families: list[str]) -> list[str]:
        rank = {
            'chronos.timeline': 10,
            'search.universal': 12,
            'digital_twin.inspect': 14,
            'meeting.intel': 20,
            'research.brief': 22,
            'data.reconcile': 24,
            'artifact.inspect': 25,
            'code.studio': 26,
            'knowledge.fabric': 30,
            'spatial.scene3d': 40,
            'magic_pen.guide': 45,
            'skill.forge': 50,
            'doc.studio': 60,
            'time_machine.snapshot': 70,
            'automation.schedule': 80,
            'connect.action': 85,
            'creative.studio': 88,
            'spatial.simulate': 42,
            'mobile.deliver': 90,
        }
        return sorted(list(dict.fromkeys(families)), key=lambda f: rank.get(f, 99))

    def _verifier_for_family(self, fam: str) -> str:
        return {
            'doc.studio': 'DocumentStudioService.verify_document',
            'data.reconcile': 'DataIntelligenceService.reconcile_csv_and_expenses',
            'skill.forge': 'CommandService/ActionExecutor independent Nexus candidate readback',
            'knowledge.fabric': 'CommandService/ActionExecutor shared entity readback when entity_id is supplied',
            'time_machine.snapshot': 'TimeMachineService.sha256_verify',
            'spatial.scene3d': 'SceneDocumentStore.revision_readback',
            'spatial.simulate': 'scientific_solvers.validate_simulation_output',
            'magic_pen.guide': 'LiveGuide.fresh_uia_postconditions',
            'creative.studio': 'CreativeStudioService.ArtifactStore.verify',
            'mobile.deliver': 'MobileTransferSha256Receipt',
            'connect.action': 'ConnectorContractReadback',
        }.get(fam, 'DeterministicPayloadVerification')

    def _save_plan(self, plan_id: str, conversation_id: str | None, mode: str, instruction: str, obj: dict[str, Any], *, status: str, revision: int = 1, expected_revision: int | None = None) -> None:
        encoded = json.dumps(obj, sort_keys=True, ensure_ascii=False)
        sha = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
        now = time.time()
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            previous = self._db.execute('SELECT status,revision,plan_json FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
            if previous and previous['status'] in ('revoked', 'running'):
                raise PermissionError('PLAN_REVOKED_OR_RUNNING')
            if expected_revision is not None:
                if not previous or previous['revision'] != expected_revision:
                    raise PermissionError('PLAN_REVISION_CHANGED')
                prior = json.loads(previous['plan_json'])
                if conversation_id and prior.get('context_binding'):
                    validate_context(self._db, conversation_id, prior['context_binding'])
            self._db.execute(
                '''INSERT INTO nexus_cognitive_plans
                   (plan_id, conversation_id, mode, instruction, plan_sha256, revision, plan_json, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(plan_id) DO UPDATE SET
                   instruction=excluded.instruction, plan_sha256=excluded.plan_sha256, revision=excluded.revision,
                   plan_json=excluded.plan_json, status=excluded.status, updated_at=excluded.updated_at''',
                (plan_id, conversation_id, mode, instruction[:4000], sha, int(revision), encoded, status, now, now),
            )

    def revoke_plan(self, plan_id: str, *, reason: str = 'user_revoked') -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT status FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
            if not row:
                raise ValueError(f'Unknown plan_id: {plan_id}')
            with self._db:
                self._db.execute('UPDATE nexus_cognitive_plans SET status=?, updated_at=? WHERE plan_id=?', ('revoked', time.time(), plan_id))
            # The committed SQL write is the revocation point. The signal only
            # accelerates cancellation after that durable authority transition.
            ev = self._revocation_events.get(plan_id)
            if ev is not None:
                ev.set()
        from backend.agents.nexus_guidance import stop_plan
        stop_plan(self, plan_id)
        return {'plan_id': plan_id, 'status': 'revoked', 'reason': reason}

    def revise_plan(
        self,
        *,
        plan_id: str,
        new_instruction: str,
        context_refs: dict[str, Any] | None = None,
        hints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Revise an existing plan after a user goal change, preserving already-verified steps without re-dispatch."""
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
            if not row:
                raise ValueError(f'Unknown plan_id: {plan_id}')
            if row['status'] in ('revoked', 'running'):
                raise PermissionError(f'PLAN_REVOKED_OR_RUNNING: {plan_id}')
            old_plan = json.loads(row['plan_json'])
            new_rev = int(row['revision']) + 1
            executions = json.loads(row['execution_json'])
        old_steps = {s['family']: s for s in old_plan.get('steps', [])}
        preserved_families = {}
        if row['conversation_id'] and not old_plan.get('context_binding'):
            raise PermissionError('LEGACY_CONTEXT_UNATTRIBUTED: create and review a new plan')
        updated = self.plan(
            instruction=new_instruction,
            conversation_id=row['conversation_id'],
            mode=row['mode'],
            context_refs=context_refs,
            hints=hints,
            _persist=False,
            _captured_context=old_plan.get('context_binding'),
        )
        # Re-key into original plan_id with incremented revision, marking preserved families skipped_already_verified
        revised_steps = []
        for step in updated['steps']:
            s = dict(step)
            old = old_steps.get(s['family'])
            # Inherit the reviewed contract when the revision only adds work.
            # Explicitly changed inputs must never borrow an older family's PASS.
            if old and s['family'] not in (context_refs or {}):
                s['bindings'] = dict(old.get('bindings') or {})
            receipt = executions.get(old['step_id']) if old else None
            dependencies_preserved = all(next((x['family'] in preserved_families for x in old_plan['steps'] if x['step_id'] == dep), False)
                                         for dep in (old or {}).get('dependencies', []))
            if (old and dependencies_preserved and s['bindings'] == old.get('bindings', {})
                    and receipt and receipt.get('revision') == row['revision']
                    and self._can_preserve(old, receipt['outcome'])):
                s['already_verified'] = True
                s['preserved_from_step'] = old['step_id']
                s['preserved_outcome'] = receipt['outcome']
                preserved_families[s['family']] = old['step_id']
            revised_steps.append(s)
        updated['plan_id'] = plan_id
        updated['revision'] = new_rev
        updated['steps'] = revised_steps
        updated['preserved_verified_families'] = sorted(preserved_families.keys())
        updated['requires_approval_steps'] = [s['step_id'] for s in revised_steps if s['requires_approval'] and not s.get('already_verified')]
        updated['context_binding'] = old_plan.get('context_binding')
        self._save_plan(plan_id, row['conversation_id'], row['mode'], new_instruction, updated, status='planned', revision=new_rev, expected_revision=int(row['revision']))
        return updated

    # ---- Step 4: Execution + Causal Engine ----
    @staticmethod
    def _digest(value: Any) -> str:
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()

    def _can_preserve(self, step: dict, outcome: dict) -> bool:
        if outcome.get('verified') is not True:
            return False
        if step['family'] == 'doc.studio':
            commands = getattr(self.rt, 'command_service', None)
            data = outcome.get('data') or {}
            record = commands.get(data.get('operation_id')) if commands else None
            if not record or record['command_id'] != 'axx.document.create' or record['state'] != 'succeeded':
                return False
            from backend.actions.tools import ToolResult, get_tool
            try:
                path = commands.executor.workspace_root / record['inputs']['path']
                result = ToolResult(success=True, output=dict(record.get('output') or {}), evidence=dict(record.get('evidence') or {}))
                return get_tool('file_artifact_writer').verify_postconditions(dict(record['inputs'], path=str(path)), result)[0]
            except (ValueError, OSError, TypeError, KeyError):
                return False
        if step['family'] == 'data.reconcile':
            if step.get('bindings', {}).get('quotes'):
                return True  # A pure calculation from the unchanged reviewed JSON.
            commands = getattr(self.rt, 'command_service', None)
            record = commands.get((outcome.get('data') or {}).get('operation_id')) if commands else None
            if not record or record['command_id'] != 'axx.data.reconcile' or record['state'] != 'succeeded':
                return False
            try:
                from backend.actions.tools import ToolResult, get_tool
                return get_tool('data_reconcile').verify_postconditions(record['inputs'], ToolResult(
                    success=True, output=record.get('output'), evidence=dict(record.get('evidence') or {})))[0]
            except (OSError, ValueError, KeyError, TypeError):
                return False
        if step['family'] == 'artifact.inspect':
            commands = getattr(self.rt, 'command_service', None)
            data = outcome.get('data') or {}
            record = commands.get(data.get('operation_id')) if commands else None
            kind = (step.get('bindings') or {}).get('kind')
            if (not record or kind not in ('pdf', 'media', 'ocr', 'xlsx')
                    or record['command_id'] != f'axx.artifact.{kind}' or record['state'] != 'succeeded'):
                return False
            try:
                from backend.actions.tools import ToolResult, get_tool
                return get_tool('artifact_' + kind).verify_postconditions(record['inputs'], ToolResult(
                    success=True, output=record.get('output'), evidence=dict(record.get('evidence') or {})))[0]
            except (OSError, ValueError, KeyError, TypeError):
                return False
        if step['family'] == 'skill.forge':
            if (step.get('bindings') or {}).get('notes_text') is not None:
                return True
            commands = getattr(self.rt, 'command_service', None)
            data = outcome.get('data') or {}
            record = commands.get(data.get('operation_id')) if commands else None
            if not record or record['command_id'] != 'axx.skill.forge' or record['state'] != 'succeeded':
                return False
            try:
                from backend.actions.tools import ToolResult, get_tool
                return get_tool('skill_forge_candidate').verify_admitted(record['inputs'], ToolResult(
                    success=True, output=dict(record.get('output') or {}),
                    evidence=dict(record.get('evidence') or {})), commands.executor, record['action_operation_id'])[0]
            except (OSError, ValueError, KeyError, TypeError):
                return False
        if step['family'] == 'time_machine.snapshot':
            commands=getattr(self.rt,'command_service',None)
            record=commands.get((outcome.get('data') or {}).get('operation_id')) if commands else None
            if not record or record['command_id']!='axx.time_machine.snapshot' or record['state']!='succeeded':return False
            try:
                from backend.actions.tools import ToolResult,get_tool
                return get_tool('time_machine_snapshot').verify_admitted(record['inputs'],ToolResult(
                    success=True,output=record.get('output'),evidence=dict(record.get('evidence') or {})),commands.executor,record['operation_id'])[0]
            except (OSError,ValueError,KeyError,TypeError):return False
        return False

    def _record_step_outcome(self, plan_id: str, revision: int, step: dict, outcome: dict) -> None:
        # Execution receipts belong to the existing plan journal, not causal
        # assertions or Neural Memory. A revoked/forgotten plan cannot be revived.
        encoded = json.dumps(outcome, sort_keys=True, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode('utf-8')) > 256 * 1024:
            return
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            row = self._db.execute('SELECT execution_json,plan_json,conversation_id FROM nexus_cognitive_plans WHERE plan_id=? AND revision=? AND status=\'running\'', (plan_id, revision)).fetchone()
            if not row:
                return
            plan = json.loads(row['plan_json'])
            if row['conversation_id']:
                try:
                    validate_context(self._db, row['conversation_id'], plan.get('context_binding'))
                except ValueError:
                    return  # A forgotten context may retain no new result content.
            receipts = json.loads(row['execution_json'])
            receipts[step['step_id']] = {'revision': revision, 'outcome': outcome}
            if len(json.dumps(receipts, ensure_ascii=False).encode('utf-8')) > 1024 * 1024:
                return
            self._db.execute('UPDATE nexus_cognitive_plans SET execution_json=? WHERE plan_id=? AND revision=?',
                             (json.dumps(receipts, ensure_ascii=False), plan_id, revision))

    def _effect_receipt(self, plan_id: str, revision: int, step: dict, outcome: dict) -> str | None:
        if step['family'] != 'doc.studio' or outcome.get('verified') is not True:
            return None
        data = outcome.get('data') or {}
        expected = 'nexus-doc-' + hashlib.sha256(f"{plan_id}:{revision}:{step['step_id']}".encode()).hexdigest()
        if data.get('operation_id') != expected:
            return None
        commands = getattr(self.rt, 'command_service', None)
        command = commands.get(expected) if commands else None
        if not command or command['state'] != 'succeeded' or command.get('postconditions_passed') is not True:
            return None
        action = commands.executor.get_operation(command.get('action_operation_id'))
        if (not action or action.get('state') != 'succeeded' or action.get('postconditions_passed') is not True
                or action.get('operation_id') != data.get('action_operation_id')
                or (action.get('evidence') or {}).get('creation_receipt', {}).get('verified') is not True
                or (action.get('output') or {}).get('sha256') != data.get('sha256')):
            return None
        return command['action_operation_id']

    def forget_conversation(self, conversation_id: str) -> None:
        self.competitive.forget_conversation(conversation_id)
        self.maturity.forget_reminders(conversation_id)
        with self._lock, self._db:
            rows = self._db.execute('SELECT plan_id,conversation_id,plan_json FROM nexus_cognitive_plans').fetchall()
            for row in rows:
                plan = json.loads(row['plan_json'])
                binding = plan.get('context_binding') or {}
                if (row['conversation_id'] == conversation_id or any(ref.get('task_id') == conversation_id
                        for ref in binding.get('memory_dependencies', []))):
                    self._db.execute('DELETE FROM nexus_causal_edges WHERE plan_id=?', (row['plan_id'],))
                    self._db.execute("UPDATE nexus_cognitive_plans SET instruction='',plan_json='{}',execution_json='{}',status='revoked' WHERE plan_id=?", (row['plan_id'],))
                    if row['plan_id'] in self._revocation_events:
                        self._revocation_events[row['plan_id']].set()

    def execute(
        self,
        *,
        instruction: str | None = None,
        plan_id: str | None = None,
        conversation_id: str | None = None,
        mode: str = 'command',
        context_refs: dict[str, Any] | None = None,
        hints: dict[str, Any] | None = None,
        approved_steps: list[str] | None = None,
        confirm_sensitive: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        if type(confirm_sensitive) is not bool:
            raise ValueError('confirm_sensitive must be a boolean')
        if isinstance(context_refs, dict) and 'allowed_roots' in context_refs:
            self._authorized_roots(context_refs)
        if trace_id is not None:
            identifier(trace_id)
        with self._lock:
            if self._closing:
                raise PermissionError('NEXUS_CLOSED')
        if approved_steps is not None and (not isinstance(approved_steps, list) or any(not isinstance(x, str) for x in approved_steps)):
            raise ValueError('approved_steps must be a list of step IDs')
        if plan_id:
            with self._lock:
                row = self._db.execute('SELECT * FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
            if not row:
                raise ValueError(f'Unknown plan_id: {plan_id}')
            if row['status'] == 'revoked':
                return {
                    'plan_id': plan_id,
                    'trace_id': trace_id or ('trace-' + uuid.uuid4().hex[:12]),
                    'status': 'revoked',
                    'dispatched_operations': 0,
                    'step_results': {},
                    'causal_edges': [],
                }
            plan_obj = json.loads(row['plan_json'])
            if conversation_id and conversation_id != row['conversation_id']:
                with self._lock:
                    validate_context(self._db, conversation_id, plan_obj.get('context_binding'))
            instruction = row['instruction']
            mode = row['mode']
            conversation_id = conversation_id or row['conversation_id']
            trace_id = trace_id or plan_obj.get('trace_id') or ('trace-' + uuid.uuid4().hex[:12])
        else:
            if not instruction:
                raise ValueError('Either instruction or plan_id is required')
            trace_id = trace_id or ('trace-' + uuid.uuid4().hex[:12])
            plan_obj = self.plan(
                instruction=instruction,
                conversation_id=conversation_id,
                mode=mode,
                context_refs=context_refs,
                hints=hints,
                trace_id=trace_id,
            )
            plan_id = plan_obj['plan_id']

        identifier(trace_id)
        if mode == 'dictation' or plan_obj.get('mode') == 'dictation':
            return {
                'plan_id': plan_id,
                'status': 'dictation_no_dispatch',
                'dispatched_operations': 0,
                'step_results': {},
                'causal_edges': [],
            }

        if plan_obj.get('requires_disambiguation'):
            return {
                'plan_id': plan_id,
                'status': 'needs_disambiguation',
                'ambiguous_entities': plan_obj['entities']['ambiguous'],
                'dispatched_operations': 0,
                'step_results': {},
            }

        approved = set(approved_steps or [])
        live_capabilities = self.discover_capabilities()['families']
        pending_approval = []
        for step in plan_obj['steps']:
            bindings = step.get('bindings', {})
            knowledge_write = step['family'] == 'knowledge.fabric' and (
                bool(bindings.get('entity_id'))
                or (bool(bindings.get('doc_id')) and bindings.get('content') is not None))
            needs_approval = (step['requires_approval']
                or live_capabilities.get(step['family'], {}).get('requires_approval', True)
                or knowledge_write)
            quote_only = (step['family'] == 'data.reconcile' and bindings.get('quotes')
                          and not bindings.get('csv_path'))
            if (needs_approval and not quote_only and not step.get('already_verified')
                    and not confirm_sensitive and step['step_id'] not in approved):
                pending_approval.append(step['step_id'])
        if pending_approval:
            self._update_plan_status(plan_id, 'waiting_approval', revision=int(plan_obj.get('revision', 1)))
            return {
                'plan_id': plan_id,
                'status': 'waiting_approval',
                'pending_approval_steps': pending_approval,
                'dispatched_operations': 0,
                'step_results': {},
            }

        refs = dict(context_refs or {})
        step_results: dict[str, Any] = {}
        causal_edges: list[dict[str, Any]] = []
        dispatched = 0
        previous_step_id = 'intent'
        roots = self._authorized_roots(refs)
        with self._lock:
            if self._closing:
                raise PermissionError('NEXUS_CLOSED')
            if self._is_revoked(plan_id):
                return {
                    'plan_id': plan_id,
                    'status': 'revoked',
                    'dispatched_operations': 0,
                    'step_results': {},
                    'causal_edges': [],
                }
            revision = int(plan_obj.get('revision', 1))
            with self._db:
                claimed = self._db.execute("UPDATE nexus_cognitive_plans SET status='running',updated_at=? WHERE plan_id=? AND revision=? AND status NOT IN ('revoked','running')",
                                           (time.time(), plan_id, revision)).rowcount
            if not claimed:
                raise PermissionError('PLAN_REVISION_CHANGED_OR_RUNNING')
            cancel_ev = self._revocation_events.setdefault(plan_id, threading.Event())
        try:
            for step in plan_obj['steps']:
                if cancel_ev.is_set() or self._is_revoked(plan_id):
                    self._update_plan_status(plan_id, 'revoked')
                    return {
                        'plan_id': plan_id,
                        'status': 'revoked',
                        'dispatched_operations': dispatched,
                        'step_results': step_results,
                        'causal_edges': causal_edges,
                    }
                sid = step['step_id']
                fam = step['family']
                if step.get('already_verified'):
                    cached = step.get('preserved_outcome') or {}
                    changed = any(step.get('bindings', {}).get(key) != value for key, value in refs.get(fam, {}).items())
                    if changed or not self._can_preserve(step, cached):
                        self._update_plan_status(plan_id, 'unknown', revision=revision)
                        return {'plan_id': plan_id, 'status': 'unknown', 'dispatched_operations': dispatched,
                                'step_results': step_results, 'causal_edges': causal_edges, 'reason': 'PRESERVED_PREFIX_CHANGED_RECONCILE'}
                    step_results[sid] = dict(cached, dispatched=False, skipped_preserved_prefix=True)
                    self._record_step_outcome(plan_id, revision, step, step_results[sid])
                    continue
                bindings = dict(step.get('bindings') or {})
                if (fam in ('doc.studio', 'magic_pen.guide', 'data.reconcile', 'mobile.deliver') or fam.startswith('command:')) and any(
                        bindings.get(key) != value for key, value in refs.get(fam, {}).items() if key != 'approved'):
                    raise PermissionError('APPROVED_STEP_PARAMETERS_CHANGED_REPLAN_REQUIRED')
                bindings.update(refs.get(fam, {}))
                outcome = self._dispatch_family_step(
                    plan_id=plan_id,
                    step_id=sid,
                    family=fam,
                    instruction=instruction or '',
                    conversation_id=conversation_id,
                    bindings=bindings,
                    prior_results=step_results,
                    allowed_roots=roots,
                    refs=refs,
                    trace_id=trace_id,
                    plan_revision=revision,
                    plan_sha256=hashlib.sha256(json.dumps(plan_obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest(),
                    context_binding=plan_obj.get('context_binding'),
                )
                step_results[sid] = dict(outcome, trace_id=trace_id, step_trace_id=f'{trace_id}:{sid}')
                if outcome.get('dispatched'):
                    dispatched += 1
                self._record_step_outcome(plan_id, revision, step, step_results[sid])
                causation_id = f'cau-{uuid.uuid4().hex[:12]}'
                ev_sha = outcome.get('sha256') or hashlib.sha256(
                    json.dumps(outcome, sort_keys=True, default=str).encode('utf-8')
                ).hexdigest()
                # Temporal adjacency is always a sequence. A producer's boolean
                # and matching values do not establish causality between steps.
                verified_flag = 0
                link_kind = 'observed_sequence'
                with self._lock, self._db:
                    self._db.execute(
                        '''INSERT INTO nexus_causal_edges
                           (causal_id, plan_id, from_step, to_step, link_kind, causation_id, evidence_sha256, verified_effect, recorded_at,evidence_scope)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?,?)''',
                        (f'edge-{uuid.uuid4().hex[:10]}', plan_id, previous_step_id, sid, link_kind, causation_id, ev_sha, verified_flag, time.time(),'sequence'),
                    )
                causal_edges.append({
                    'from_step': previous_step_id,
                    'to_step': sid,
                    'link_kind': link_kind,
                    'trace_id': trace_id,
                    'causation_id': causation_id,
                    'evidence_sha256': ev_sha,
                    'verified_effect': bool(verified_flag),
                })
                operation = self._effect_receipt(plan_id, revision, step, outcome)
                extra_edges = []
                if operation:
                    extra_edges.append({'from_step': operation, 'to_step': sid, 'link_kind': 'verified_effect',
                                        'verified_effect': True, 'evidence_scope': 'operation_receipt', 'evidence_sha256': ev_sha})
                for consumed in outcome.get('_consumed', []):
                    source = step_results.get(consumed.get('from_step'))
                    if source and self._digest(source) == consumed.get('source_sha256'):
                        extra_edges.append(dict(consumed, to_step=sid, link_kind='data_dependency',
                                                verified_effect=False, evidence_scope='explicit_dataflow', evidence_sha256=consumed['input_sha256']))
                for edge in extra_edges:
                    edge.update(trace_id=trace_id, causation_id='cau-' + uuid.uuid4().hex[:12])
                    with self._lock, self._db:
                        self._db.execute('INSERT INTO nexus_causal_edges VALUES (?,?,?,?,?,?,?,?,?,?)',
                            ('edge-' + uuid.uuid4().hex[:10], plan_id, edge['from_step'], sid, edge['link_kind'],
                             edge['causation_id'], edge['evidence_sha256'], int(edge['verified_effect']), time.time(), edge['evidence_scope']))
                    causal_edges.append(edge)
                previous_step_id = sid
                if fam == 'magic_pen.guide' and not outcome.get('verified'):
                    status = outcome.get('state', 'unknown')
                    if not self._update_plan_status(plan_id, status, revision=revision):
                        status = 'revoked'
                    return {'plan_id': plan_id, 'trace_id': trace_id, 'status': status,
                            'dispatched_operations': dispatched, 'step_results': step_results, 'causal_edges': causal_edges}
                if fam == 'mobile.deliver' and not outcome.get('verified'):
                    status = 'waiting_recipient' if outcome.get('state') == 'waiting_recipient' else 'unknown'
                    self._update_plan_status(plan_id, status, revision=revision)
                    return {'plan_id': plan_id, 'trace_id': trace_id, 'status': status,
                            'dispatched_operations': dispatched, 'step_results': step_results, 'causal_edges': causal_edges}
                must_resolve_effect = (fam.startswith('command:') or step.get('requires_approval')
                    or fam in ('doc.studio', 'data.reconcile', 'connect.action', 'creative.studio',
                               'automation.schedule', 'knowledge.fabric', 'time_machine.snapshot'))
                if not outcome.get('verified') and must_resolve_effect:
                    status = ('unknown' if outcome.get('state') == 'unknown' else 'blocked'
                              if outcome.get('state') == 'blocked' else
                              'revoked' if self._is_revoked(plan_id) else 'failed')
                    self._update_plan_status(plan_id, status, revision=revision)
                    return {'plan_id': plan_id, 'trace_id': trace_id, 'status': status,
                            'dispatched_operations': dispatched, 'step_results': step_results, 'causal_edges': causal_edges}

            completed = self._complete_plan(plan_id, revision=revision, conversation_id=conversation_id,
                context_binding=plan_obj.get('context_binding'), trace_id=trace_id,
                steps_count=len(step_results), dispatched=dispatched)
            if completed:
                try:
                    self.competitive.record_chronos(
                        kind='nexus_plan_executed', title=(instruction or '')[:140],
                        source_ref=f'nexus_plan:{plan_id}',
                        detail={'trace_id': trace_id, 'steps_count': len(step_results), 'dispatched_operations': dispatched},
                        conversation_id=conversation_id)
                except Exception as exc:
                    logging.getLogger(__name__).warning('Nexus history deferred trace=%s plan=%s error=%s',
                        trace_id, plan_id, type(exc).__name__)
            return {
                'plan_id': plan_id,
                'trace_id': trace_id,
                'status': 'completed' if completed else 'revoked',
                'dispatched_operations': dispatched,
                'step_results': step_results,
                'causal_edges': causal_edges,
            }
        except Exception:
            self._update_plan_status(plan_id, 'failed', revision=revision)
            raise
        finally:
            with self._lock:
                self._revocation_events.pop(plan_id, None)
                self._idle.notify_all()

    def close(self) -> None:
        with self._lock:
            if self._closing:
                return
            self._closing = True
            # Retire admission before waiting for already-admitted operations.
            # Their known receipts survive; an irreversible effect is not undone
            # by marking its parent plan revoked.
            with self._db:
                for plan_id, signal in self._revocation_events.items():
                    self._db.execute("UPDATE nexus_cognitive_plans SET status='revoked',updated_at=? WHERE plan_id=?",
                                     (time.time(), plan_id))
                    signal.set()
            if not self._idle.wait_for(lambda: not self._revocation_events, timeout=10):
                self._closing = False
                raise RuntimeError('NEXUS_CLOSE_PENDING: operaciones aún activas; conexiones conservadas')
            for svc in (getattr(self, 'competitive', None), getattr(self, 'maturity', None)):
                fn = getattr(svc, 'close', None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
            try:
                self._db.close()
            except Exception:
                pass

    def _is_revoked(self, plan_id: str) -> bool:
        with self._lock:
            row = self._db.execute('SELECT status FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
            return bool(row and row['status'] == 'revoked')

    def _update_plan_status(self, plan_id: str, status: str, *, revision: int | None = None) -> bool:
        with self._lock, self._db:
            return bool(self._db.execute("UPDATE nexus_cognitive_plans SET status=?, updated_at=? WHERE plan_id=? AND status<>'revoked' AND (? IS NULL OR revision=?) AND (?<>'waiting_approval' OR status<>'running')",
                                        (status, time.time(), plan_id, revision, revision, status)).rowcount)

    def _complete_plan(self, plan_id: str, *, revision: int, conversation_id: str | None,
                       context_binding: dict | None, trace_id: str, steps_count: int, dispatched: int) -> bool:
        """Commit completion and its scoped event together in the existing journal.

        Replaying a verified operation does not publish a second completion. An
        interrupted publication remains in EventHub's recoverable outbox and
        must never cause an irreversible command to be repeated.
        """
        hub = getattr(self.rt, 'event_hub', None)
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            if conversation_id:
                validate_context(self._db, conversation_id, context_binding)
            completed = bool(self._db.execute(
                "UPDATE nexus_cognitive_plans SET status='completed',updated_at=? "
                "WHERE plan_id=? AND revision=? AND status='running'",
                (time.time(), plan_id, revision)).rowcount)
            if completed and conversation_id and hub is not None:
                event_id = f'nexus-complete-{plan_id}-r{revision}'
                if not self._db.execute('SELECT 1 FROM runtime_event_outbox WHERE outbox_id=?', (event_id,)).fetchone():
                    hub.enqueue_outbox(self._db, outbox_id=event_id, event_id=event_id,
                        conversation_id=conversation_id, run_id=plan_id, agent_id='nexus',
                        event_type='nexus.plan.completed',
                        payload={'plan_id': plan_id, 'revision': revision, 'trace_id': trace_id,
                                 'steps_count': steps_count, 'dispatched_operations': dispatched},
                        event_context=context_binding, context_source='evolution',
                        correlation_id=trace_id, causation_id=f'nexus-revision-{revision}', channel='model')
        if completed and conversation_id and hub is not None:
            try:
                hub.flush_outbox()
            except Exception as exc:
                logging.getLogger(__name__).warning('Nexus completion event pending trace=%s plan=%s error=%s',
                    trace_id, plan_id, type(exc).__name__)
        return completed

    def _dispatch_family_step(
        self,
        *,
        plan_id: str,
        step_id: str,
        family: str,
        instruction: str,
        conversation_id: str | None,
        bindings: dict[str, Any],
        prior_results: dict[str, Any],
        allowed_roots: list[Path],
        refs: dict[str, Any],
        trace_id: str = '',
        plan_revision: int = 1,
        plan_sha256: str | None = None,
        context_binding: dict | None = None,
    ) -> dict[str, Any]:
        if family == 'chronos.timeline':
            res = self.competitive.absence_recovery(
                since_ts=float(bindings.get('since_ts', time.time() - 86400)),
                conversation_id=conversation_id,
                project_ref=bindings.get('project_ref'),
                before=bindings.get('before'),
            )
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

        if family == 'search.universal':
            res = self.competitive.universal_search(
                str(bindings.get('query') or instruction),
                roots=allowed_roots or None,
                act_id=bindings.get('act_id'),
            )
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

        if family == 'knowledge.fabric':
            mutations = []
            if bindings.get('entity_id'):
                entity_inputs = {
                    'entity_id': bindings['entity_id'],
                    'kind': bindings.get('kind', 'project'),
                    'canonical_name': bindings.get('canonical_name', bindings['entity_id']),
                    'source_ref': bindings.get('source_ref', f'nexus:{plan_id}'),
                }
                for field in ('aliases', 'scope', 'attributes', 'confidence'):
                    if field in bindings:
                        entity_inputs[field] = bindings[field]
                mutations.append(('entity', 'axx.knowledge.entity.upsert', entity_inputs))
            if bindings.get('doc_id') and bindings.get('content') is not None:
                document_inputs = {
                    'doc_id': str(bindings['doc_id']),
                    'source_kind': str(bindings.get('source_kind') or 'document'),
                    'source_ref': str(bindings.get('source_ref') or f'nexus:{plan_id}'),
                    'content': bindings['content'],
                    'project_id': str(bindings.get('project_id') or 'default'),
                    'scope': str(bindings.get('scope') or 'default'),
                    'title': str(bindings.get('title') or ''),
                }
                mutations.append(('document', 'axx.knowledge.document.index', document_inputs))
            mutation_receipts = []
            for mutation_index, (kind, command_id, mutation_inputs) in enumerate(mutations, start=1):
                mutation = self._dispatch_family_step(
                    plan_id=plan_id, step_id=f'{step_id}-mutation-{mutation_index}',
                    family='command:' + command_id, instruction=instruction,
                    conversation_id=conversation_id, bindings={'inputs': mutation_inputs},
                    prior_results=prior_results, allowed_roots=allowed_roots, refs=refs,
                    trace_id=trace_id, plan_revision=plan_revision, plan_sha256=plan_sha256,
                    context_binding=context_binding)
                if not mutation['verified']:
                    return {'family': family, 'state': mutation.get('state'), 'dispatched': mutation['dispatched'],
                            'verified': False, 'data': {'mutation_receipts': mutation_receipts,
                            'failed_mutation': kind, 'operation_id': mutation.get('operation_id'),
                            'state': mutation.get('state')}}
                if mutation['data'].get('replayed'):
                    reconciled = self.rt.command_service.reconcile(mutation['operation_id'])
                    if reconciled.get('state') != 'succeeded' or reconciled.get('postconditions_passed') is not True:
                        return {'family': family, 'state': 'unknown', 'dispatched': False, 'verified': False,
                                'data': {'mutation_receipts': mutation_receipts,
                                         'failed_mutation': kind, 'operation_id': mutation.get('operation_id')}}
                mutation_receipts.append({'kind': kind, 'operation_id': mutation['operation_id'],
                    'state': mutation['state'], 'dispatched': mutation['dispatched'], 'verified': mutation['verified']})
            query_text = str(bindings.get('query') or instruction)
            res = self.competitive.query_fabric(query_text)
            kf = getattr(self.rt, 'knowledge_fabric', None)
            if kf is not None:
                if mutation_receipts:
                    res['mutation_receipts'] = mutation_receipts
                if query_text.strip():
                    proj_id = str(bindings.get('project_id') or 'default')
                    allowed_scopes = bindings.get('allowed_scopes')
                    res['hybrid_hits'] = kf.search(
                        query_text,
                        project_id=proj_id,
                        allowed_scopes=allowed_scopes,
                        limit=int(bindings.get('limit', 8)),
                    )
                    res['related_context'] = kf.get_related_context(
                        query=query_text,
                        project_id=proj_id,
                        allowed_scopes=allowed_scopes,
                    )
            return {'family': family, 'dispatched': any(m['dispatched'] for m in mutation_receipts),
                    'state': mutation_receipts[-1]['state'] if mutation_receipts else None,
                    'verified': all(m['verified'] for m in mutation_receipts), 'data': res}

        if family == 'meeting.intel':
            if bindings.get('transcript_text') is not None:
                res = self.competitive.structure_transcript(
                    transcript_text=bindings['transcript_text'],
                    consent_recorded=bindings.get('consent_recorded', False),
                    meeting_id=bindings.get('meeting_id'),
                    participants=bindings.get('participants'),
                )
            else:
                res = self.competitive.prepare_meeting_brief(
                    title=str(bindings.get('title') or instruction[:80]),
                    participants=bindings.get('participants') or [],
                    project_ref=bindings.get('project_ref'),
                    decisions=bindings.get('decisions'),
                )
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

        if family == 'research.brief':
            res = self.competitive.compile_research(
                query=str(bindings.get('query') or instruction),
                source_paths=bindings.get('source_paths') or [],
                allowed_roots=allowed_roots or None,
            )
            return {'family': family, 'dispatched': False, 'verified': bool(res['findings']),
                    'verification_scope': 'source_extraction_only_not_fact_or_summary', 'data': res}

        if family == 'data.reconcile':
            if bindings.get('quotes'):
                res = self.competitive.compare_quotes(bindings['quotes'])
            else:
                csv_path = bindings.get('csv_path')
                if not csv_path:
                    raise ValueError('data.reconcile requires csv_path or quotes')
                params = {'path': csv_path, 'currency': bindings.get('currency', 'USD')}
                if bindings.get('expected_total') is not None:
                    params['expected_total'] = bindings['expected_total']
                common = self._dispatch_family_step(plan_id=plan_id, step_id=step_id,
                    family='command:axx.data.reconcile', instruction=instruction,
                    conversation_id=conversation_id, bindings={'inputs': params}, prior_results=prior_results,
                    allowed_roots=allowed_roots, refs=refs, trace_id=trace_id, plan_revision=plan_revision,
                    plan_sha256=plan_sha256, context_binding=context_binding)
                operation = common['data']
                res = dict(operation.get('output') or {}, operation_id=common['operation_id'],
                    action_operation_id=operation.get('action_operation_id'), postconditions_passed=common['verified'])
                verified = common['verified']
                if verified and operation.get('replayed'):
                    from backend.actions.tools import ToolResult, get_tool
                    record = self.rt.command_service.get(common['operation_id'])
                    verified = get_tool('data_reconcile').verify_postconditions(record['inputs'], ToolResult(
                        success=True, output=record.get('output'), evidence=dict(record.get('evidence') or {})))[0]
                return {'family': family, 'dispatched': common['dispatched'], 'verified': verified,
                        'state': common['state'] if verified else ('unknown' if operation.get('replayed') else common['state']),
                        'data': res, 'source_fingerprint': res.get('source_fingerprint')}
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res,
                    'source_fingerprint': None}

        if family == 'artifact.inspect':
            kind = bindings.get('kind')
            raw_path = bindings.get('path')
            if kind not in ('pdf', 'media', 'ocr', 'xlsx') or not isinstance(raw_path, str):
                raise ValueError('artifact.inspect requires a supported kind and exact selected path')
            selected = Path(raw_path)
            if not selected.is_absolute():
                raise ValueError('artifact.inspect requires an absolute selected path')
            resolved = selected.resolve(strict=True)
            if resolved != selected.absolute() or not any(
                    resolved.is_relative_to(Path(root).resolve()) for root in allowed_roots):
                raise PermissionError('ARTIFACT_OUTSIDE_CONFIGURED_APPROVED_ROOTS')
            common = self._dispatch_family_step(
                plan_id=plan_id, step_id=step_id, family=f'command:axx.artifact.{kind}',
                instruction=instruction, conversation_id=conversation_id,
                bindings={'inputs': {'path': str(selected)}}, prior_results=prior_results,
                allowed_roots=allowed_roots, refs=refs, trace_id=trace_id,
                plan_revision=plan_revision, plan_sha256=plan_sha256, context_binding=context_binding)
            operation = common['data']
            verified = common['verified']
            if operation.get('replayed') and verified:
                record = self.rt.command_service.get(common['operation_id'])
                from backend.actions.tools import ToolResult, get_tool
                verified = get_tool('artifact_' + kind).verify_postconditions(record['inputs'], ToolResult(
                    success=True, output=record.get('output'), evidence=dict(record.get('evidence') or {})))[0]
            return {'family': family, 'state': common.get('state'), 'dispatched': common['dispatched'],
                    'verified': verified, 'data': {'operation_id': common['operation_id'],
                    'inspection': operation.get('output'), 'postconditions_passed': verified}}

        if family == 'code.studio':
            proj_id = bindings.get('project_id')
            projects = self.rt.code_projects.list_projects() if getattr(self.rt, 'code_projects', None) else []
            if proj_id and getattr(self.rt, 'code_indexer', None):
                idx_info = self.rt.code_indexer.query(proj_id, str(bindings.get('query') or '')) if hasattr(self.rt.code_indexer, 'query') else {}
                data = {'project_id': proj_id, 'projects_count': len(projects), 'index': idx_info}
            else:
                data = {'projects_count': len(projects), 'projects': projects[:10]}
            return {'family': family, 'dispatched': False, 'verified': True, 'data': data}

        if family == 'spatial.scene3d':
            doc_id = bindings.get('document_id')
            if doc_id and getattr(self.rt, 'scenes', None) is not None:
                scene = self.rt.scenes.get_document(doc_id)
                return {'family': family, 'dispatched': False, 'verified': True, 'data': {'document_id': doc_id, 'revision': scene.get('revision'), 'objects': len(scene.get('objects', []))}}
            return {'family': family, 'dispatched': False, 'verified': True, 'data': {'scenes_ready': getattr(self.rt, 'scenes', None) is not None}}

        if family == 'magic_pen.guide':
            from backend.agents.nexus_guidance import start_step
            return start_step(self, conversation_id=conversation_id, bindings=bindings, plan_id=plan_id,
                step_id=step_id, plan_revision=plan_revision, plan_sha256=plan_sha256)

        if family == 'skill.forge':
            if bindings.get('notes_text') is not None:
                res = self.competitive.generate_study_package(
                    topic=str(bindings.get('topic') or instruction[:60]),
                    notes_text=bindings['notes_text'],
                )
                return {'family': family, 'dispatched': False, 'verified': True, 'data': res}
            commands = getattr(self.rt, 'command_service', None)
            if (commands is None or Path(commands.executor.db_path).resolve() != Path(self.db_path).resolve()
                    or not conversation_id or not context_binding or not plan_sha256):
                raise PermissionError('SKILL_FORGE_REQUIRES_SHARED_COMMAND_AUTHORITY')
            forge_inputs = {
                'name': str(bindings.get('name') or 'forged-workflow'),
                'parameters_schema': bindings.get('parameters_schema') or {'type': 'object', 'required': []},
                'steps': bindings.get('steps') or [],
                'source_ref': f'nexus_plan:{plan_id}',
            }
            if 'holdout_inputs' in bindings:
                forge_inputs['holdout_inputs'] = bindings['holdout_inputs']
            common = self._dispatch_family_step(
                plan_id=plan_id, step_id=step_id, family='command:axx.skill.forge',
                instruction=instruction, conversation_id=conversation_id,
                bindings={'inputs': forge_inputs}, prior_results=prior_results,
                allowed_roots=allowed_roots, refs=refs, trace_id=trace_id,
                plan_revision=plan_revision, plan_sha256=plan_sha256, context_binding=context_binding)
            operation = common['data']
            verified = common['verified']
            if operation.get('replayed'):
                operation = commands.reconcile(common['operation_id'])
                verified = operation.get('state') == 'succeeded' and operation.get('postconditions_passed') is True
            output = operation.get('output') or {}
            return {'family': family, 'state': operation.get('state'),
                    'dispatched': common.get('dispatched', False), 'verified': verified,
                    'data': dict(output, operation_id=common.get('operation_id'),
                                 action_operation_id=operation.get('action_operation_id'),
                                 postconditions_passed=verified)}

        if family == 'doc.studio':
            commands = getattr(self.rt, 'command_service', None)
            if commands is None:
                raise RuntimeError('CommandService authority unavailable')
            if Path(commands.executor.db_path).resolve() != Path(self.db_path).resolve():
                raise PermissionError('DOCUMENT_AUTHORITY_REQUIRES_SHARED_JOURNAL')
            if not conversation_id or not context_binding or not plan_sha256:
                raise PermissionError('DOCUMENT_REQUIRES_CAPTURED_CONTEXT')
            # allowed_roots is model context, not a filesystem grant. Only the
            # existing executor workspace is an authorized mutation destination.
            workspace = commands.executor.workspace_root.resolve()
            out_path = bindings.get('output_path')
            if not out_path:
                ext = (bindings.get('kind') or 'md').lstrip('.')
                out_path = str(workspace / f'{plan_id}-report.{ext}')
            target = Path(out_path)
            target = (workspace / target).resolve() if not target.is_absolute() else target.resolve()
            if not target.is_relative_to(workspace):
                raise PermissionError('DOCUMENT_OUTSIDE_EXECUTOR_WORKSPACE')
            sections = list(bindings.get('sections') or [])
            consumed = []
            if not sections:
                for prior_id, p_res in prior_results.items():
                    section = f"[{p_res.get('family')}] {json.dumps(p_res.get('data'), ensure_ascii=False)[:280]}"
                    sections.append(section)
                    consumed.append({'from_step': prior_id, 'source_sha256': self._digest(p_res),
                                     'input_sha256': hashlib.sha256(section.encode('utf-8')).hexdigest(),
                                     'transformation': 'bounded_structured_excerpt', 'input_field': f'document.sections[{len(sections)-1}]'})
            document = {'kind': str(bindings.get('kind') or target.suffix.lstrip('.') or 'md'),
                        'title': str(bindings.get('title') or instruction[:80]), 'sections': sections or [instruction]}
            for key in ('rows', 'slides'):
                if bindings.get(key) is not None:
                    document[key] = bindings[key]
            operation_id = 'nexus-doc-' + hashlib.sha256(f'{plan_id}:{plan_revision}:{step_id}'.encode()).hexdigest()
            prepared = commands.prepare('axx.document.create',
                {'path': target.relative_to(workspace).as_posix(), 'document': document}, operation_id=operation_id,
                conversation_id=context_binding['memory_scope']['task_id'], channel='model', correlation_id=trace_id,
                memory_scope=context_binding['memory_scope'], memory_context_id=context_binding['memory_context_id'],
                _memory_dependencies=context_binding['memory_dependencies'])

            def admit(db):
                row = db.execute('SELECT status,revision,plan_sha256 FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
                if not row or tuple(row) != ('running', plan_revision, plan_sha256):
                    raise PermissionError('PLAN_AUTHORITY_CHANGED')
                validate_context(db, conversation_id, context_binding)

            result = commands.execute(prepared['operation_id'], approved=True, _validate_admission=admit)
            verified = result.get('state') == 'succeeded' and result.get('postconditions_passed') is True
            if verified and result.get('replayed'):
                # A historical success receipt is not a fresh observation. Reuse
                # the same identity/hash/parser postcondition without rewriting.
                from backend.actions.tools import ToolResult, get_tool
                try:
                    verified, _ = get_tool('file_artifact_writer').verify_postconditions(
                        dict(prepared['inputs'], path=str(target)),
                        ToolResult(success=True, output=result.get('output'), evidence=dict(result.get('evidence') or {})))
                except Exception:
                    verified = False
                if not verified:
                    result = dict(result, state='unknown', postconditions_passed=False)
            data = dict(result.get('output') or {}, kind=document['kind'], operation_id=operation_id,
                        action_operation_id=result.get('action_operation_id'), postconditions_passed=verified)
            return {'family': family, 'state': result.get('state'), 'dispatched': result.get('dispatch_status') == 'delivered',
                    'verified': verified, 'sha256': data.get('sha256'), 'data': data, '_consumed': consumed}

        if family == 'time_machine.snapshot':
            target_path = bindings.get('target_path')
            if not target_path:
                # Try picking prior doc.studio path
                for p_res in prior_results.values():
                    if p_res.get('family') == 'doc.studio':
                        target_path = p_res['data']['path']
            if not target_path:
                raise ValueError('time_machine.snapshot requires target_path or upstream doc.studio output')
            commands=getattr(self.rt,'command_service',None)
            if commands is None or Path(commands.executor.db_path).resolve()!=Path(self.db_path).resolve():
                raise PermissionError('TIME_MACHINE_REQUIRES_SHARED_ACTION_JOURNAL')
            common=self._dispatch_family_step(plan_id=plan_id,step_id=step_id,
                family='command:axx.time_machine.snapshot',instruction=instruction,conversation_id=conversation_id,
                bindings={'inputs':{'source_path':str(target_path),'label':str(bindings.get('label') or plan_id)}},
                prior_results=prior_results,allowed_roots=allowed_roots,refs=refs,trace_id=trace_id,
                plan_revision=plan_revision,plan_sha256=plan_sha256,context_binding=context_binding)
            operation=common['data'];data=dict(operation.get('output') or {},operation_id=common['operation_id'],
                action_operation_id=operation.get('action_operation_id'),postconditions_passed=common['verified'])
            if not common['verified']:
                state='unknown' if operation.get('state')=='unknown' else common['state']
                return {'family':family,'state':state,'dispatched':common['dispatched'],'verified':False,'data':data}
            if operation.get('replayed'):
                rec=commands.get(common['operation_id'])
                from backend.actions.tools import ToolResult,get_tool
                verified=get_tool('time_machine_snapshot').verify_admitted(rec['inputs'],ToolResult(
                    success=True,output=rec.get('output'),evidence=dict(rec.get('evidence') or {})),commands.executor,common['operation_id'])[0]
                if not verified:return {'family':family,'state':'unknown','dispatched':False,'verified':False,'data':data}
            return {'family':family,'state':common['state'],'dispatched':common['dispatched'],
                'verified':common['verified'],'sha256':data.get('content_sha256'),'data':data}

        if family == 'digital_twin.inspect':
            return {'family': family, 'dispatched': False, 'verified': True, 'data': self.maturity.collect_digital_twin(self.rt)}

        if family == 'automation.schedule':
            if not bindings.get('schedule_routine'):
                return {'family': family, 'dispatched': False, 'verified': False, 'state': 'blocked',
                        'data': {'status': 'routine_registration_not_requested',
                                 'scheduler': 'not_checked_no_routine_request'}}
            if getattr(self.rt, 'routines', None) is None:
                return {'family': family, 'dispatched': False, 'verified': False, 'state': 'blocked',
                        'data': {'status': 'routine_service_unavailable', 'scheduler': 'unavailable'}}
            if bindings.get('schedule_routine'):
                if bindings.get('requires_approval', True) is not True:
                    raise PermissionError('PERSISTENT_ROUTINE_PER_RUN_APPROVAL_REQUIRED')
                routine_inputs = {
                    'routine_id': str(bindings.get('routine_id') or f'rtn-{plan_id}'),
                    'agent_id': str(bindings.get('agent_id') or 'assistant-default'),
                    'conversation_id': conversation_id or f'conv-{plan_id}',
                    'schedule_spec': str(bindings.get('schedule_spec') or 'every:60m'),
                    'requested_capabilities': bindings.get('requested_capabilities') or ['read_workspace'],
                    'enabled': bindings.get('enabled', True), 'requires_approval': True,
                    'prompt_text': str(bindings.get('prompt_text') or instruction),
                    'max_retries': bindings.get('max_retries', 1),
                    'budget_usd': bindings.get('budget_usd', 0.5),
                    'team_id': str(bindings.get('team_id') or ''),
                }
                mutation = self._dispatch_family_step(
                    plan_id=plan_id, step_id=step_id, family='command:axx.routine.register',
                    instruction=instruction, conversation_id=conversation_id,
                    bindings={'inputs': routine_inputs}, prior_results=prior_results,
                    allowed_roots=allowed_roots, refs=refs, trace_id=trace_id,
                    plan_revision=plan_revision, plan_sha256=plan_sha256, context_binding=context_binding)
                if mutation['data'].get('replayed'):
                    mutation['data'] = self.rt.command_service.reconcile(mutation['operation_id'])
                    mutation['verified'] = mutation['data'].get('state') == 'succeeded' and mutation['data'].get('postconditions_passed') is True
                output = mutation['data'].get('output') or {}
                return {'family': family, 'state': mutation.get('state'), 'dispatched': mutation['dispatched'],
                    'verified': mutation['verified'], 'data': {**output, 'operation_id': mutation['operation_id']}}
            return {'family': family, 'dispatched': False, 'verified': False, 'state': 'blocked',
                    'data': {'status': 'routine_registration_not_supported', 'scheduler': 'unavailable'}}

        if family == 'mobile.deliver':
            artifact_path = bindings.get('artifact_path')
            if not artifact_path:
                for p_res in prior_results.values():
                    if p_res.get('family') == 'doc.studio':
                        artifact_path = p_res['data']['path']
            if not artifact_path:
                raise ValueError('mobile.deliver requires artifact_path or upstream doc.studio artifact')
            target=Path(artifact_path).resolve(strict=True)
            commands=getattr(self.rt,'command_service',None)
            if commands is None or not target.is_relative_to(commands.executor.workspace_root.resolve()):
                raise PermissionError('MOBILE_DELIVERY_REQUIRES_EXECUTOR_WORKSPACE_ARTIFACT')
            device_id=bindings.get('device_id')
            gateway=getattr(self.rt,'mobile_gateway',None)
            if gateway is None or not isinstance(device_id,str):
                return {'family':family,'dispatched':False,'verified':False,'state':'unknown','sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                    'data':{'status':'device_or_gateway_not_configured','queued_for_mobile_gateway':False,'artifact_path':str(target)}}
            transfer_id=str(uuid.uuid5(uuid.NAMESPACE_URL,f'axx-nexus-mobile:{plan_id}:{plan_revision}:{step_id}'))
            common = self._dispatch_family_step(
                plan_id=plan_id, step_id=step_id, family='command:axx.mobile.transfer.queue',
                instruction=instruction, conversation_id=conversation_id,
                bindings={'inputs': {'transfer_id': transfer_id, 'device_id': device_id,
                                     'artifact_path': str(target)}}, prior_results=prior_results,
                allowed_roots=allowed_roots, refs=refs, trace_id=trace_id,
                plan_revision=plan_revision, plan_sha256=plan_sha256, context_binding=context_binding)
            command = common['data']
            if command.get('state') != 'succeeded' or not common.get('verified'):
                return {'family': family, 'dispatched': common.get('dispatched', False),
                        'verified': False, 'state': command.get('state', 'unknown'),
                        'data': {'transfer_id': transfer_id, 'status': command.get('state', 'unknown'),
                                 'queued_for_mobile_gateway': False, 'operation_id': common.get('operation_id'),
                                 'action_operation_id': command.get('action_operation_id')}}
            try:
                item = gateway.transfers._load(transfer_id, device_id)
            except (OSError, ValueError, KeyError):
                return {'family': family, 'dispatched': common.get('dispatched', False),
                        'verified': False, 'state': 'unknown',
                        'data': {'transfer_id': transfer_id, 'status': 'transfer_readback_unavailable',
                                 'operation_id': common.get('operation_id')}}
            if item.get('state') != 'completed':
                return {'family':family,'dispatched':True,'verified':False,'state':'waiting_recipient',
                    'data':{'transfer_id':transfer_id,'status':item.get('state'),'queued_for_mobile_gateway':True,
                            'artifact_path':str(target),'sha256':item.get('sha256'),
                            'operation_id':common.get('operation_id'),'action_operation_id':command.get('action_operation_id')}}
            return {'family':family,'dispatched':True,'verified':True,'state':'completed','sha256':item['sha256'],
                'data':{'transfer_id':transfer_id,'status':'completed','queued_for_mobile_gateway':True,
                        'artifact_path':str(target),'sha256':item['sha256'],'confirmed_bytes':item.get('confirmed_bytes'),
                        'operation_id':common.get('operation_id'),'action_operation_id':command.get('action_operation_id')}}

        if family == 'connect.action':
            commands = getattr(self.rt, 'command_service', None)
            if (self.connector_registry is not None and commands is not None and bindings.get('connector_id')
                    and conversation_id and context_binding and plan_sha256):
                common = self._dispatch_family_step(
                    plan_id=plan_id, step_id=step_id, family='command:axx.connector.execute',
                    instruction=instruction, conversation_id=conversation_id,
                    bindings={'inputs': {'connector_id': bindings['connector_id'],
                        'operation': str(bindings.get('operation') or 'read'),
                        'params': bindings.get('params') or {}}}, prior_results=prior_results,
                    allowed_roots=allowed_roots, refs=refs, trace_id=trace_id,
                    plan_revision=plan_revision, plan_sha256=plan_sha256, context_binding=context_binding)
                operation = common['data']
                if operation.get('replayed'):
                    operation = commands.reconcile(common['operation_id'])
                    common['verified'] = operation.get('state') == 'succeeded' and operation.get('postconditions_passed') is True
                output = operation.get('output') or {}
                return {'family': family, 'state': operation.get('state', common.get('state')),
                    'dispatched': common['dispatched'], 'verified': common['verified'],
                    'data': {**(output if isinstance(output, dict) else {'output': output}),
                        'operation_id': common['operation_id'],
                        'action_operation_id': operation.get('action_operation_id'),
                        'verification_scope': 'connector_registry_idempotency_receipt_only'}}
            raise ValueError('connect.action requires connector_id in context_refs')

        if family == 'creative.studio':
            commands = getattr(self.rt, 'command_service', None)
            if commands is None or not conversation_id or not context_binding or not plan_sha256:
                raise PermissionError('CREATIVE_REQUIRES_COMMON_COMMAND_AUTHORITY')
            from backend.actions.creative_studio_tool import PARAMETERS
            action = str(bindings.get('action') or 'texture_map')
            if action not in PARAMETERS:
                raise ValueError(f'Unsupported creative.studio action: {action}')
            if any(bindings.get(key) is True for key in ('allow_paid', 'provider_authorized', 'budget_approved')):
                raise PermissionError('PAID_CREATIVE_DISABLED_BY_PROJECT_POLICY')
            parameters = {key: bindings[key] for key in PARAMETERS[action] if key in bindings}
            common = self._dispatch_family_step(
                plan_id=plan_id, step_id=step_id, family='command:axx.creative.execute',
                instruction=instruction, conversation_id=conversation_id,
                bindings={'inputs': {'action': action, 'parameters': parameters}},
                prior_results=prior_results, allowed_roots=allowed_roots, refs=refs, trace_id=trace_id,
                plan_revision=plan_revision, plan_sha256=plan_sha256, context_binding=context_binding)
            operation = common['data']
            verified = common['verified']
            if operation.get('replayed') and operation.get('state') in ('succeeded', 'unknown'):
                operation = commands.reconcile(common['operation_id'])
                verified = operation.get('state') == 'succeeded' and operation.get('postconditions_passed') is True
            tool_output = operation.get('output') or {}
            data = dict(tool_output.get('result') or {}, operation_id=common['operation_id'],
                        action_operation_id=operation.get('action_operation_id'),
                        postconditions_passed=verified,
                        artifact_verification=tool_output.get('verified_artifacts', []))
            return {'family': family, 'state': operation.get('state'),
                    'dispatched': common.get('dispatched', False), 'verified': verified,
                    'sha256': (tool_output.get('verified_artifacts') or [{}])[0].get('sha256'),
                    'data': data}

        if family == 'spatial.simulate':
            disc = str(bindings.get('discipline') or 'educational_approximation').strip()
            if disc == 'fem_static_linear':
                raw = solve_fem_truss_2d(
                    nodes=bindings['nodes'],
                    elements=bindings['elements'],
                    loads=bindings['loads'],
                    supports=bindings['supports'],
                )
            elif disc == 'cfd_incompressible_2d':
                raw = solve_cfd_channel_2d(
                    nx=int(bindings.get('nx', 25)),
                    ny=int(bindings.get('ny', 15)),
                    mode=str(bindings.get('cfd_mode') or 'channel'),
                    inlet_velocity_ms=float(bindings.get('inlet_velocity_ms', 0.1)),
                    kinematic_viscosity_m2_s=float(bindings.get('kinematic_viscosity_m2_s', 1.0e-3)),
                )
            elif disc == 'kinematic_ideal':
                raw = solve_kinematic_linkage(
                    link_lengths_m=bindings['link_lengths_m'],
                    joint_angles_rad=bindings['joint_angles_rad'],
                    base_xy=tuple(bindings.get('base_xy') or (0.0, 0.0)),
                )
            elif disc == 'educational_approximation':
                raw = solve_educational_approximation(
                    concept=str(bindings.get('concept') or 'reynolds_estimate'),
                    inputs=bindings.get('inputs') or {'density_kg_m3': 1.2, 'velocity_ms': 0.5, 'characteristic_length_m': 0.1, 'dynamic_viscosity_pa_s': 1.8e-5},
                )
            else:
                raise ValueError(f'Unsupported simulation discipline: {disc}')
            contract = validate_simulation_output(raw, claimed_discipline=disc)
            return {'family': family, 'dispatched': False, 'verified': True, 'data': {**raw, 'contract_validation': contract}}

        if family.startswith('command:'):
            if getattr(self.rt, 'command_service', None) is None:
                raise RuntimeError('CommandService authority unavailable')
            cmd_id = family.split(':', 1)[1]
            commands = self.rt.command_service
            from backend.commands import always_confirm
            if always_confirm(cmd_id, bindings.get('inputs')):
                raise PermissionError('COMMAND_NEEDS_THE_OWNERS_OWN_YES')
            if (Path(commands.executor.db_path).resolve() != Path(self.db_path).resolve()
                    or not conversation_id or not context_binding or not plan_sha256):
                raise PermissionError('COMMAND_REQUIRES_SHARED_JOURNAL_AND_CAPTURED_CONTEXT')
            op_id = 'nexus-cmd-' + hashlib.sha256(f'{plan_id}:{plan_revision}:{step_id}'.encode()).hexdigest()
            if bindings.get('operation_id') not in (None, op_id):
                raise PermissionError('COMMAND_OPERATION_OWNER_MISMATCH')
            prepared = self.rt.command_service.prepare(
                cmd_id,
                bindings.get('inputs') or {},
                source='text',
                operation_id=op_id,
                conversation_id=context_binding['memory_scope']['task_id'],
                channel='model',
                correlation_id=trace_id or plan_id,
                memory_scope=context_binding['memory_scope'], memory_context_id=context_binding['memory_context_id'],
                _memory_dependencies=context_binding['memory_dependencies'],
            )
            actual_op_id = prepared.get('operation_id', op_id)
            def admit(db):
                row = db.execute('SELECT status,revision,plan_sha256 FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
                if not row or tuple(row) != ('running', plan_revision, plan_sha256):
                    raise PermissionError('PLAN_AUTHORITY_CHANGED')
                validate_context(db, conversation_id, context_binding)

            op_res = self.rt.command_service.execute(
                actual_op_id,
                approved=True, _validate_admission=admit,
            )
            return {
                'family': family,
                'dispatched': op_res.get('dispatch_status') == 'delivered',
                'operation_id': actual_op_id,
                'state': op_res.get('state'),
                'verified': op_res.get('state') == 'succeeded' and bool(op_res.get('postconditions_passed')),
                'data': op_res,
            }

        raise ValueError(f'Unsupported cognitive step family: {family}')
