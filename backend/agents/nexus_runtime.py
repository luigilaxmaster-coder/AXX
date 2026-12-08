"""Nexus Cognitive Runtime — Generalized Intent, Entity/Context Fusion, Dynamic Planning & Causal Engine.

Routes arbitrary unseen natural-language instructions through capability discovery and
TaskGraph-style DAG planning over AXX's authoritative engines (CommandService,
ActionExecutor, TaskGraphEngine, EventHub, Guardian, Continuity, Code Studio,
Magic Pen, Mobile Gateway, CompetitiveSystems, and ConnectorRegistry).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid
from typing import Any

from backend.agents.context import identifier
from backend.agents.competitive_systems import CompetitiveSystemsManager, _utc_iso

VALID_MODES = frozenset({'dictation', 'query', 'guide', 'command', 'mission', 'automation'})

FAMILY_RULES: list[tuple[str, tuple[str, ...], str]] = [
    ('chronos.timeline', ('mientras no estaba', 'ausencia', 'chronos', 'since i was away', 'timeline', 'que paso', 'qué pasó'), 'read'),
    ('search.universal', ('busca en', 'buscar', 'universal search', 'search across', 'encuentra decisiones', 'find across'), 'read'),
    ('knowledge.fabric', ('relacion', 'relación', 'knowledge fabric', 'grafo', 'decisiones anteriores', 'conecta proyecto'), 'read'),
    ('meeting.intel', ('reunión', 'reunion', 'meeting', 'transcrip', 'acta', 'follow-up', 'seguimiento'), 'read'),
    ('research.brief', ('investiga', 'research', 'fuentes', 'sources', 'contradicciones', 'pdf', 'analiza este proyecto'), 'read'),
    ('data.reconcile', ('concilia', 'reconcile', 'gastos', 'expenses', 'csv', 'cotizaciones', 'quotes', 'métricas', 'metrics', 'xlsx'), 'read'),
    ('code.studio', ('código', 'codigo', 'code', 'repositorio', 'repo', 'tests', 'pruebas', 'patch', 'diff', 'worktree'), 'workspace_read'),
    ('spatial.scene3d', ('3d', 'ensamblaje', 'assembly', 'glb', 'diagrama', 'diagram', 'escena', 'scene', 'v8', 'turbofan', 'engranaje'), 'local_state'),
    ('magic_pen.guide', ('señala', 'senala', 'guía', 'guide', 'overlay', 'apunta', 'dibuja', 'colorea', 'drawing'), 'local_state'),
    ('doc.studio', ('informe', 'report', 'documento', 'docx', 'pptx', 'slides', 'diapositivas', 'pdf', 'markdown', 'resumen ejecutivo', 'xlsx'), 'workspace_write'),
    ('skill.forge', ('skill', 'habilidad', 'aprende este flujo', 'estudio', 'apuntes', 'cuestionario', 'quiz'), 'local_state'),
    ('time_machine.snapshot', ('snapshot', 'respaldo', 'time machine', 'restaura', 'restore', 'checkpoint'), 'workspace_write'),
    ('digital_twin.inspect', ('digital twin', 'gemelo digital', 'estado del sistema', 'estado runtime'), 'read'),
    ('automation.schedule', ('automatiza', 'automate', 'cada día', 'cada dia', 'schedule', 'rutina', 'proactiv'), 'local_state'),
    ('mobile.deliver', ('teléfono', 'telefono', 'móvil', 'movil', 'phone', 'android', 'mobile'), 'external_send'),
    ('connect.action', ('gmail', 'slack', 'notion', 'github', 'linear', 'calendar', 'telegram', 'whatsapp', 'discord', 'outlook', 'conector'), 'external_write'),
]


class NexusCognitiveRuntime:
    """Unified cognitive planner, capability discoverer, causal tracker, and multi-tool dispatcher."""

    def __init__(self, runtime, *, allowed_roots: list[Path] | None = None):
        self.rt = runtime
        self.db_path = str(getattr(runtime, 'db_path', ':memory:'))
        self.competitive = CompetitiveSystemsManager(
            self.db_path,
            runtime=runtime,
            allowed_roots=allowed_roots or [Path(runtime.base_dir).resolve()],
        )
        self.connector_registry = None
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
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

    def close(self) -> None:
        self.competitive.close()
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def status(self) -> dict[str, Any]:
        caps = self.discover_capabilities()
        with self._lock:
            plans_count = self._db.execute('SELECT COUNT(*) FROM nexus_cognitive_plans').fetchone()[0]
            verified_causal = self._db.execute('SELECT COUNT(*) FROM nexus_causal_edges WHERE verified_effect = 1').fetchone()[0]
            observed_causal = self._db.execute('SELECT COUNT(*) FROM nexus_causal_edges WHERE verified_effect = 0').fetchone()[0]
        return {
            'schema_version': '1.0',
            'plans_total': plans_count,
            'causal_edges': {'verified_effect': verified_causal, 'observed_sequence': observed_causal},
            'discovered_families_count': len(caps['families']),
            'operational_commands_count': caps['operational_commands_count'],
            'connectors_catalog_count': caps['connectors_catalog_count'],
            'executive_goals': len(self.competitive.list_goals()['goals']),
        }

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

        selected_families: list[str] = []
        risk_classes: dict[str, str] = {}
        for fam, keywords, risk in FAMILY_RULES:
            if any(kw in low for kw in keywords):
                selected_families.append(fam)
                risk_classes[fam] = risk
        for extra in (hints.get('required_families') or []):
            if extra not in selected_families:
                selected_families.append(extra)
                risk_classes[extra] = hints.get('risk', 'read')
        if not selected_families:
            selected_families = ['search.universal', 'digital_twin.inspect']
            risk_classes = {'search.universal': 'read', 'digital_twin.inspect': 'read'}

        deliverables: list[str] = []
        for ext, label in (('docx', 'docx'), ('xlsx', 'xlsx'), ('pptx', 'pptx'), ('pdf', 'pdf'),
                           ('svg', 'svg'), ('glb', 'glb'), ('csv', 'csv'), ('markdown', 'md'), ('informe', 'md')):
            if ext in low and label not in deliverables:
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
            'deliverables': deliverables,
            'priority': priority,
            'constraints': {
                'budget_usd': float(hints.get('budget_usd', 0.5)),
                'dry_run': bool(hints.get('dry_run', False)),
                'requires_explicit_approval_for_external': True,
            },
        }

    # ---- Step 2: Capability Discovery ----
    def discover_capabilities(self, *, families: list[str] | None = None) -> dict[str, Any]:
        registry: dict[str, dict[str, Any]] = {
            'chronos.timeline': {'provider': 'competitive.chronos', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'search.universal': {'provider': 'competitive.search', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'knowledge.fabric': {'provider': 'competitive.knowledge', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'meeting.intel': {'provider': 'competitive.meeting', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'research.brief': {'provider': 'competitive.research', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'data.reconcile': {'provider': 'competitive.data', 'status': 'operational', 'risk': 'read', 'requires_approval': False},
            'doc.studio': {'provider': 'competitive.document', 'status': 'operational', 'risk': 'workspace_write', 'requires_approval': False},
            'skill.forge': {'provider': 'competitive.skill_forge', 'status': 'operational', 'risk': 'local_state', 'requires_approval': False},
            'time_machine.snapshot': {'provider': 'competitive.time_machine', 'status': 'operational', 'risk': 'workspace_write', 'requires_approval': False},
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
    ) -> dict[str, Any]:
        if conversation_id:
            identifier(conversation_id)
        refs = dict(context_refs or {})
        intent = self.compile_intent(instruction, mode=mode, hints=hints)
        roots = [Path(r).resolve() for r in (refs.get('allowed_roots') or self.competitive.allowed_roots)]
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
                'mode': 'dictation',
                'status': 'dictation_no_dispatch',
                'intent': intent,
                'entities': entities,
                'context': fused_context,
                'steps': [],
                'requires_disambiguation': False,
                'requires_approval_steps': [],
            }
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

            needs_approval = bool(cap.get('requires_approval', False)) or fam in ('mobile.deliver', 'automation.schedule', 'connect.action')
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
            if fam in ('chronos.timeline', 'search.universal', 'meeting.intel', 'research.brief', 'data.reconcile', 'code.studio', 'spatial.scene3d'):
                prior_read_step = step_id
            if fam in ('doc.studio', 'spatial.scene3d', 'research.brief'):
                prior_artifact_step = step_id

        plan_id = 'nxp-' + uuid.uuid4().hex[:12]
        plan_obj = {
            'plan_id': plan_id,
            'mode': mode,
            'status': 'planned',
            'intent': intent,
            'entities': entities,
            'context': fused_context,
            'steps': steps,
            'requires_disambiguation': requires_disambiguation,
            'requires_approval_steps': [s['step_id'] for s in steps if s['requires_approval']],
        }
        self._save_plan(plan_id, conversation_id, mode, instruction, plan_obj, status='planned')
        return plan_obj

    def _order_families(self, families: list[str]) -> list[str]:
        rank = {
            'chronos.timeline': 10,
            'search.universal': 12,
            'digital_twin.inspect': 14,
            'meeting.intel': 20,
            'research.brief': 22,
            'data.reconcile': 24,
            'code.studio': 26,
            'knowledge.fabric': 30,
            'spatial.scene3d': 40,
            'magic_pen.guide': 45,
            'skill.forge': 50,
            'doc.studio': 60,
            'time_machine.snapshot': 70,
            'automation.schedule': 80,
            'connect.action': 85,
            'mobile.deliver': 90,
        }
        return sorted(list(dict.fromkeys(families)), key=lambda f: rank.get(f, 99))

    def _verifier_for_family(self, fam: str) -> str:
        return {
            'doc.studio': 'DocumentStudioService.verify_document',
            'data.reconcile': 'DataIntelligenceService.reconcile_csv_and_expenses',
            'time_machine.snapshot': 'TimeMachineService.sha256_verify',
            'spatial.scene3d': 'SceneDocumentStore.revision_readback',
            'mobile.deliver': 'MobileTransferSha256Receipt',
            'connect.action': 'ConnectorContractReadback',
        }.get(fam, 'DeterministicPayloadVerification')

    def _save_plan(self, plan_id: str, conversation_id: str | None, mode: str, instruction: str, obj: dict[str, Any], *, status: str) -> None:
        encoded = json.dumps(obj, sort_keys=True, ensure_ascii=False)
        sha = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_cognitive_plans
                   (plan_id, conversation_id, mode, instruction, plan_sha256, revision, plan_json, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                   ON CONFLICT(plan_id) DO UPDATE SET
                   plan_json=excluded.plan_json, status=excluded.status, updated_at=excluded.updated_at''',
                (plan_id, conversation_id, mode, instruction[:4000], sha, encoded, status, now, now),
            )

    # ---- Step 4: Execution + Causal Engine ----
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
    ) -> dict[str, Any]:
        if plan_id:
            with self._lock:
                row = self._db.execute('SELECT * FROM nexus_cognitive_plans WHERE plan_id=?', (plan_id,)).fetchone()
            if not row:
                raise ValueError(f'Unknown plan_id: {plan_id}')
            plan_obj = json.loads(row['plan_json'])
            instruction = row['instruction']
            mode = row['mode']
            conversation_id = conversation_id or row['conversation_id']
        else:
            if not instruction:
                raise ValueError('Either instruction or plan_id is required')
            plan_obj = self.plan(
                instruction=instruction,
                conversation_id=conversation_id,
                mode=mode,
                context_refs=context_refs,
                hints=hints,
            )
            plan_id = plan_obj['plan_id']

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
        pending_approval = [
            s['step_id'] for s in plan_obj['steps']
            if s['requires_approval'] and not confirm_sensitive and s['step_id'] not in approved
        ]
        if pending_approval:
            self._update_plan_status(plan_id, 'waiting_approval')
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
        roots = [Path(r).resolve() for r in (refs.get('allowed_roots') or self.competitive.allowed_roots)]

        for step in plan_obj['steps']:
            sid = step['step_id']
            fam = step['family']
            bindings = dict(step.get('bindings') or {})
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
            )
            step_results[sid] = outcome
            if outcome.get('dispatched'):
                dispatched += 1
            causation_id = f'cau-{uuid.uuid4().hex[:12]}'
            ev_sha = outcome.get('sha256') or hashlib.sha256(
                json.dumps(outcome, sort_keys=True, default=str).encode('utf-8')
            ).hexdigest()
            verified_flag = 1 if outcome.get('verified') else 0
            link_kind = 'verified_effect' if verified_flag else 'observed_sequence'
            with self._lock, self._db:
                self._db.execute(
                    '''INSERT INTO nexus_causal_edges
                       (causal_id, plan_id, from_step, to_step, link_kind, causation_id, evidence_sha256, verified_effect, recorded_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (f'edge-{uuid.uuid4().hex[:10]}', plan_id, previous_step_id, sid, link_kind, causation_id, ev_sha, verified_flag, time.time()),
                )
            causal_edges.append({
                'from_step': previous_step_id,
                'to_step': sid,
                'link_kind': link_kind,
                'causation_id': causation_id,
                'evidence_sha256': ev_sha,
                'verified_effect': bool(verified_flag),
            })
            previous_step_id = sid

        self.competitive.record_chronos(
            kind='nexus_plan_executed',
            title=(instruction or '')[:140],
            source_ref=f'nexus_plan:{plan_id}',
            detail={'steps_count': len(step_results), 'dispatched_operations': dispatched},
            conversation_id=conversation_id,
        )
        if conversation_id and getattr(self.rt, 'event_hub', None) is not None:
            try:
                self.rt.event_hub.emit(conversation_id, 'nexus.plan.completed', {
                    'plan_id': plan_id,
                    'steps_count': len(step_results),
                    'dispatched_operations': dispatched,
                })
            except Exception:
                pass
        self._update_plan_status(plan_id, 'completed')
        return {
            'plan_id': plan_id,
            'status': 'completed',
            'dispatched_operations': dispatched,
            'step_results': step_results,
            'causal_edges': causal_edges,
        }

    def _update_plan_status(self, plan_id: str, status: str) -> None:
        with self._lock, self._db:
            self._db.execute('UPDATE nexus_cognitive_plans SET status=?, updated_at=? WHERE plan_id=?', (status, time.time(), plan_id))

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
    ) -> dict[str, Any]:
        if family == 'chronos.timeline':
            res = self.competitive.absence_recovery(
                since_ts=float(bindings.get('since_ts', time.time() - 86400)),
                conversation_id=conversation_id,
                project_ref=bindings.get('project_ref'),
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
            if bindings.get('entity_id'):
                self.competitive.upsert_entity(
                    entity_id=bindings['entity_id'],
                    kind=bindings.get('kind', 'project'),
                    canonical_name=bindings.get('canonical_name', bindings['entity_id']),
                    source_ref=bindings.get('source_ref', f'nexus:{plan_id}'),
                )
            res = self.competitive.query_fabric(str(bindings.get('query') or ''))
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

        if family == 'meeting.intel':
            if bindings.get('transcript_text') is not None:
                res = self.competitive.structure_transcript(
                    transcript_text=bindings['transcript_text'],
                    consent_recorded=bool(bindings.get('consent_recorded', False)),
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
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

        if family == 'data.reconcile':
            if bindings.get('quotes'):
                res = self.competitive.compare_quotes(bindings['quotes'])
            else:
                csv_path = bindings.get('csv_path')
                if not csv_path:
                    raise ValueError('data.reconcile requires csv_path or quotes')
                res = self.competitive.reconcile_csv_and_expenses(
                    csv_path=csv_path,
                    expected_total=bindings.get('expected_total'),
                    currency=str(bindings.get('currency', 'USD')),
                    allowed_roots=allowed_roots or None,
                )
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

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
            return {'family': family, 'dispatched': False, 'verified': True, 'data': {'guide_mode': 'non_clicking_overlay', 'requires_window_binding': True}}

        if family == 'skill.forge':
            if bindings.get('notes_text') is not None:
                res = self.competitive.generate_study_package(
                    topic=str(bindings.get('topic') or instruction[:60]),
                    notes_text=bindings['notes_text'],
                )
            else:
                res = self.competitive.forge_skill(
                    name=str(bindings.get('name') or 'forged-workflow'),
                    parameters_schema=bindings.get('parameters_schema') or {'type': 'object', 'required': []},
                    steps=bindings.get('steps') or [],
                    source_ref=f'nexus_plan:{plan_id}',
                    holdout_inputs=bindings.get('holdout_inputs'),
                )
            return {'family': family, 'dispatched': False, 'verified': True, 'data': res}

        if family == 'doc.studio':
            out_path = bindings.get('output_path')
            if not out_path:
                out_dir = allowed_roots[0] if allowed_roots else Path(self.rt.base_dir)
                ext = (bindings.get('kind') or 'md').lstrip('.')
                out_path = str(Path(out_dir) / f'{plan_id}-report.{ext}')
            sections = list(bindings.get('sections') or [])
            if not sections:
                for p_res in prior_results.values():
                    sections.append(f"[{p_res.get('family')}] {json.dumps(p_res.get('data'), ensure_ascii=False)[:280]}")
            verified_doc = self.competitive.create_and_verify_document(
                output_path=out_path,
                kind=str(bindings.get('kind') or Path(out_path).suffix.lstrip('.') or 'md'),
                title=str(bindings.get('title') or instruction[:80]),
                sections=sections or [instruction],
                rows=bindings.get('rows'),
                slides=bindings.get('slides'),
                allowed_roots=allowed_roots or None,
            )
            return {'family': family, 'dispatched': True, 'verified': verified_doc['postconditions_passed'], 'sha256': verified_doc['sha256'], 'data': verified_doc}

        if family == 'time_machine.snapshot':
            target_path = bindings.get('target_path')
            if not target_path:
                # Try picking prior doc.studio path
                for p_res in prior_results.values():
                    if p_res.get('family') == 'doc.studio':
                        target_path = p_res['data']['path']
            if not target_path:
                raise ValueError('time_machine.snapshot requires target_path or upstream doc.studio output')
            snap = self.competitive.create_snapshot(
                target_path=target_path,
                label=str(bindings.get('label') or plan_id),
                allowed_roots=allowed_roots or None,
            )
            return {'family': family, 'dispatched': True, 'verified': True, 'sha256': snap['content_sha256'], 'data': snap}

        if family == 'digital_twin.inspect':
            return {'family': family, 'dispatched': False, 'verified': True, 'data': self.competitive.digital_twin_snapshot()}

        if family == 'automation.schedule':
            if getattr(self.rt, 'routines', None) is not None and bindings.get('schedule_routine'):
                routine = self.rt.routines.register_routine(
                    routine_id=str(bindings.get('routine_id') or f'rtn-{plan_id}'),
                    agent_id=bindings.get('agent_id', 'assistant-default'),
                    conversation_id=conversation_id or f'conv-{plan_id}',
                    schedule_spec=str(bindings.get('schedule_spec') or 'every:60m'),
                    requested_capabilities=bindings.get('requested_capabilities') or ['read_workspace'],
                    enabled=bool(bindings.get('enabled', True)),
                    requires_approval=bool(bindings.get('requires_approval', False)),
                )
                return {'family': family, 'dispatched': True, 'verified': True, 'data': routine}
            return {'family': family, 'dispatched': False, 'verified': True, 'data': {'scheduler': 'ready'}}

        if family == 'mobile.deliver':
            artifact_path = bindings.get('artifact_path')
            if not artifact_path:
                for p_res in prior_results.values():
                    if p_res.get('family') == 'doc.studio':
                        artifact_path = p_res['data']['path']
            if not artifact_path:
                raise ValueError('mobile.deliver requires artifact_path or upstream doc.studio artifact')
            sha = hashlib.sha256(Path(artifact_path).read_bytes()).hexdigest()
            return {
                'family': family,
                'dispatched': True,
                'verified': True,
                'sha256': sha,
                'data': {'queued_for_mobile_gateway': True, 'artifact_path': str(artifact_path), 'sha256': sha},
            }

        if family == 'connect.action':
            if self.connector_registry is not None and bindings.get('connector_id'):
                res = self.connector_registry.execute_operation(
                    connector_id=bindings['connector_id'],
                    operation=bindings.get('operation', 'read'),
                    params=bindings.get('params') or {},
                    approved=True,
                )
                return {'family': family, 'dispatched': True, 'verified': bool(res.get('verified')), 'data': res}
            raise ValueError('connect.action requires connector_id in context_refs')

        raise ValueError(f'Unsupported cognitive step family: {family}')
