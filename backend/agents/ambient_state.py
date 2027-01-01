"""Canonical Ambient Experience state, visual modes (5 presets), and runtime projection contract."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

AMBIENT_STATES: tuple[str, ...] = (
    'idle',
    'listening',
    'observing',
    'understanding',
    'planning',
    'delegating',
    'executing',
    'waiting',
    'verifying',
    'learning',
    'escalating',
    'awaiting_approval',
    'paused',
    'recovering',
    'completed',
    'failed',
    'disconnected',
)
AMBIENT_STATE_SET = frozenset(AMBIENT_STATES)

VISUAL_MODES: tuple[str, ...] = ('minimal', 'ambient', 'immersive', 'focus', 'diagnostic')
VISUAL_MODE_SET = frozenset(VISUAL_MODES)

STATE_LABELS_ES: dict[str, str] = {
    'idle': 'En reposo',
    'listening': 'Escuchando',
    'observing': 'Observando',
    'understanding': 'Comprendiendo',
    'planning': 'Planificando',
    'delegating': 'Delegando',
    'executing': 'Ejecutando',
    'waiting': 'Esperando',
    'verifying': 'Verificando',
    'learning': 'Aprendiendo',
    'escalating': 'Escalando modelo',
    'awaiting_approval': 'Esperando autorización',
    'paused': 'Pausado',
    'recovering': 'Recuperando',
    'completed': 'Completado',
    'failed': 'Fallido',
    'disconnected': 'Desconectado',
}

DEFAULT_AMBIENT_PREFS: dict[str, Any] = {
    'visual_mode': 'ambient',
    'perimeter_thickness_px': 2,
    'perimeter_opacity': 0.30,
    'transition_ms': 200,
    'fullscreen_respect': True,
    'per_monitor': {},
    'quiet_apps': [],
    'reduced_motion': False,
    'performance_profile': 'adaptive',
    'same_act_material': None,
    'group_overrides': {},
    'act_overrides': {},
}


class AmbientStateManager:
    """Single backend authority projecting 16 runtime states, 5 visual modes, and spatial anchors."""

    def __init__(self, db_path: str | Path = ':memory:', *, clock=None):
        self.db_path = Path(db_path) if str(db_path) != ':memory:' else db_path
        self.clock = clock or time.time
        self.lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._revision = 0
        self._prefs = json.loads(json.dumps(DEFAULT_AMBIENT_PREFS))
        self._undo_stack: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self._projection: dict[str, Any] = self._build_projection(
            mission_id=None,
            act_id='AXX',
            state='idle',
            state_revision=0,
            current_action='En reposo',
            target_reference=None,
            provider=None,
            model_id=None,
            verification_status='NOT_VERIFIED',
            urgency='low',
            visibility_policy='hidden_at_rest',
            active_acts=[],
            spatial_anchor=None,
            details={},
        )
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        if str(self.db_path) == ':memory:':
            if self._conn is None:
                self._conn = sqlite3.connect(':memory:', check_same_thread=False, cached_statements=0)
                self._conn.row_factory = sqlite3.Row
            return self._conn
        conn = sqlite3.connect(self.db_path, check_same_thread=False, cached_statements=0)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=5000')
        return conn

    def _init_db(self) -> None:
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'CREATE TABLE IF NOT EXISTS ambient_preferences ('
                    'pref_key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at REAL NOT NULL)'
                )
                row = conn.execute(
                    "SELECT value_json FROM ambient_preferences WHERE pref_key='global'"
                ).fetchone()
                if row is not None:
                    saved = json.loads(row['value_json'])
                    if isinstance(saved, dict):
                        self._prefs.update({k: v for k, v in saved.items() if k in DEFAULT_AMBIENT_PREFS})
                else:
                    conn.execute(
                        "INSERT INTO ambient_preferences(pref_key, value_json, updated_at) VALUES('global', ?, ?)",
                        (json.dumps(self._prefs), float(self.clock())),
                    )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()

    def close(self) -> None:
        with self.lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _build_projection(self, **fields: Any) -> dict[str, Any]:
        st = fields['state']
        mode = self._prefs.get('visual_mode', 'ambient')
        return {
            'mission_id': fields.get('mission_id'),
            'act_id': fields.get('act_id') or 'AXX',
            'state': st,
            'state_label_es': STATE_LABELS_ES.get(st, st),
            'state_revision': int(fields['state_revision']),
            'timestamp': float(self.clock()),
            'current_action': str(fields.get('current_action') or STATE_LABELS_ES.get(st, st)),
            'target_reference': fields.get('target_reference'),
            'provider': fields.get('provider'),
            'model_id': fields.get('model_id'),
            'verification_status': fields.get('verification_status') or 'NOT_VERIFIED',
            'urgency': fields.get('urgency') or 'low',
            'visibility_policy': fields.get('visibility_policy') or self._visibility_for(st, mode),
            'visual_mode': mode,
            'preferences': dict(self._prefs),
            'active_acts': list(fields.get('active_acts') or []),
            'spatial_anchor': fields.get('spatial_anchor'),
            'details': dict(fields.get('details') or {}),
        }

    @staticmethod
    def _visibility_for(state: str, mode: str) -> str:
        if state == 'idle':
            return 'hidden_at_rest'
        if mode == 'minimal':
            return 'notch_only' if state not in ('awaiting_approval', 'failed') else 'minimal_alert'
        if mode == 'focus':
            return 'critical_only' if state in ('awaiting_approval', 'failed', 'paused', 'executing') else 'subtle_notch'
        if mode == 'diagnostic':
            return 'full_telemetry'
        return 'perimeter_and_avatar'

    def update(
        self,
        *,
        mission_id: str | None = None,
        act_id: str = 'AXX',
        state: str,
        current_action: str = '',
        target_reference: str | None = None,
        provider: str | None = None,
        model_id: str | None = None,
        verification_status: str = 'NOT_VERIFIED',
        urgency: str = 'normal',
        visibility_policy: str | None = None,
        active_acts: list[dict[str, Any]] | None = None,
        spatial_anchor: dict[str, Any] | None = None,
        details: dict[str, Any] | None = None,
        expected_min_revision: int | None = None,
    ) -> dict[str, Any]:
        clean_state = str(state or 'idle').strip().lower()
        if clean_state not in AMBIENT_STATE_SET:
            raise ValueError(f'Estado ambiental desconocido: {state!r}')
        with self.lock:
            if expected_min_revision is not None and int(expected_min_revision) < self._revision:
                # Discard stale state updates automatically.
                return json.loads(json.dumps(self._projection))
            self._revision += 1
            if urgency not in ('low', 'normal', 'high', 'critical'):
                urgency = 'normal'
            self._projection = self._build_projection(
                mission_id=mission_id,
                act_id=act_id,
                state=clean_state,
                state_revision=self._revision,
                current_action=current_action or STATE_LABELS_ES.get(clean_state, clean_state),
                target_reference=target_reference,
                provider=provider,
                model_id=model_id,
                verification_status=verification_status,
                urgency=urgency,
                visibility_policy=visibility_policy,
                active_acts=active_acts if active_acts is not None else self._projection.get('active_acts', []),
                spatial_anchor=spatial_anchor,
                details=details or {},
            )
            return json.loads(json.dumps(self._projection))

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self._projection))

    def get_preferences(self) -> dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self._prefs))

    def set_preferences(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError('Las preferencias ambientales deben ser un objeto JSON.')
        with self.lock:
            updated = json.loads(json.dumps(self._prefs))
            if 'visual_mode' in patch:
                mode = str(patch['visual_mode']).strip().lower()
                if mode not in VISUAL_MODE_SET:
                    raise ValueError(f'Modo visual inválido: {patch["visual_mode"]!r}')
                updated['visual_mode'] = mode
            if 'perimeter_thickness_px' in patch:
                th = int(patch['perimeter_thickness_px'])
                updated['perimeter_thickness_px'] = max(1, min(6, th))
            if 'perimeter_opacity' in patch:
                op = float(patch['perimeter_opacity'])
                updated['perimeter_opacity'] = round(max(0.05, min(0.85, op)), 3)
            if 'transition_ms' in patch:
                tr = int(patch['transition_ms'])
                updated['transition_ms'] = max(0, min(600, tr))
            if 'fullscreen_respect' in patch:
                updated['fullscreen_respect'] = bool(patch['fullscreen_respect'])
            if 'reduced_motion' in patch:
                updated['reduced_motion'] = bool(patch['reduced_motion'])
            if 'performance_profile' in patch:
                prof = str(patch['performance_profile']).strip().lower()
                if prof not in ('eco', 'balanced', 'performance', 'adaptive'):
                    raise ValueError(f'Perfil de rendimiento inválido: {prof!r}')
                updated['performance_profile'] = prof
            if 'quiet_apps' in patch and isinstance(patch['quiet_apps'], list):
                apps = [str(a).strip() for a in patch['quiet_apps'] if str(a).strip()][:40]
                updated['quiet_apps'] = apps
            if 'add_quiet_app' in patch and str(patch['add_quiet_app']).strip():
                app_name = str(patch['add_quiet_app']).strip()
                if app_name.lower() not in [q.lower() for q in updated['quiet_apps']]:
                    updated['quiet_apps'].append(app_name)
            if 'same_act_material' in patch:
                updated['same_act_material'] = str(patch['same_act_material']).strip() if patch['same_act_material'] else None
            if 'per_monitor' in patch and isinstance(patch['per_monitor'], dict):
                updated['per_monitor'] = dict(patch['per_monitor'])
            if 'group_overrides' in patch and isinstance(patch['group_overrides'], dict):
                updated['group_overrides'] = dict(patch['group_overrides'])
            if 'act_overrides' in patch and isinstance(patch['act_overrides'], dict):
                updated['act_overrides'] = dict(patch['act_overrides'])
            if 'preserve_act_individual' in patch and str(patch['preserve_act_individual']).strip():
                aid = str(patch['preserve_act_individual']).strip().upper()
                ov = dict(updated.get('act_overrides') or {})
                cur_act = dict(ov.get(aid) or {})
                cur_act['individual_locked'] = True
                cur_act.setdefault('material', cur_act.get('material') or f'{aid.lower()}_signature')
                ov[aid] = cur_act
                updated['act_overrides'] = ov

            self._undo_stack.append(json.loads(json.dumps(self._prefs)))
            if len(self._undo_stack) > 32:
                self._undo_stack.pop(0)
            self._redo_stack.clear()
            return self._commit_prefs(updated)

    def _commit_prefs(self, updated: dict[str, Any]) -> dict[str, Any]:
        self._prefs = updated
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO ambient_preferences(pref_key, value_json, updated_at) VALUES('global', ?, ?) "
                "ON CONFLICT(pref_key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
                (json.dumps(self._prefs), float(self.clock())),
            )
            conn.commit()
        finally:
            if str(self.db_path) != ':memory:':
                conn.close()

        self._revision += 1
        self._projection['state_revision'] = self._revision
        self._projection['visual_mode'] = self._prefs['visual_mode']
        self._projection['preferences'] = dict(self._prefs)
        self._projection['visibility_policy'] = self._visibility_for(
            self._projection['state'], self._prefs['visual_mode']
        )
        return json.loads(json.dumps(self._projection))

    def undo(self) -> dict[str, Any]:
        with self.lock:
            if not self._undo_stack:
                return {'undone': False, 'ambient': self.snapshot()}
            self._redo_stack.append(json.loads(json.dumps(self._prefs)))
            prev = self._undo_stack.pop()
            snap = self._commit_prefs(prev)
            return {'undone': True, 'ambient': snap}

    def redo(self) -> dict[str, Any]:
        with self.lock:
            if not self._redo_stack:
                return {'redone': False, 'ambient': self.snapshot()}
            self._undo_stack.append(json.loads(json.dumps(self._prefs)))
            nxt = self._redo_stack.pop()
            snap = self._commit_prefs(nxt)
            return {'redone': True, 'ambient': snap}

    def batch_update_acts(
        self,
        *,
        material: str | None = None,
        group: str | None = None,
        preserve_individual: list[str] | None = None,
        act_overrides: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Apply global/group material across Acts while preserving explicit individual overrides."""
        with self.lock:
            patch: dict[str, Any] = {}
            if material is not None:
                if group:
                    go = dict(self._prefs.get('group_overrides') or {})
                    go[str(group).strip().lower()] = {'material': str(material).strip()}
                    patch['group_overrides'] = go
                else:
                    patch['same_act_material'] = str(material).strip() if material else None
            ov = dict(self._prefs.get('act_overrides') or {})
            for aid in (preserve_individual or []):
                key = str(aid).strip().upper()
                if key:
                    entry = dict(ov.get(key) or {})
                    entry['individual_locked'] = True
                    entry.setdefault('material', f'{key.lower()}_signature')
                    ov[key] = entry
            if isinstance(act_overrides, dict):
                for aid, cfg in act_overrides.items():
                    if isinstance(cfg, dict):
                        ov[str(aid).strip().upper()] = dict(cfg)
            patch['act_overrides'] = ov
            return self.set_preferences(patch)

    def resolve_for_act(self, act_id: str, group: str | None = None) -> dict[str, Any]:
        """Precedence: individual act override > group override > global same_act_material > default."""
        with self.lock:
            key = str(act_id or '').strip().upper()
            ov = (self._prefs.get('act_overrides') or {}).get(key)
            if isinstance(ov, dict) and (ov.get('individual_locked') or ov.get('material')):
                return {'act_id': key, 'scope': 'individual', 'material': ov.get('material') or f'{key.lower()}_signature', 'locked': bool(ov.get('individual_locked'))}
            if group:
                gv = (self._prefs.get('group_overrides') or {}).get(str(group).strip().lower())
                if isinstance(gv, dict) and gv.get('material'):
                    return {'act_id': key, 'scope': 'group', 'material': gv['material'], 'locked': False}
            if self._prefs.get('same_act_material'):
                return {'act_id': key, 'scope': 'global', 'material': self._prefs['same_act_material'], 'locked': False}
            return {'act_id': key, 'scope': 'default', 'material': f'{key.lower()}_signature', 'locked': False}
