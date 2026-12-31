"""Multi-provider Intelligence Router tiers for AXX OMNIS.

Separates deterministic REFLEX, economical OPERATOR (e.g., Ollama Cloud),
advanced ARCHITECT (e.g., Claude Console), and FUTURE_GPT (OpenAI / Codex Connect)
without hardcoding obsolete models or allowing silent paid fallbacks.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

TIERS = ('REFLEX', 'OPERATOR', 'ARCHITECT', 'FUTURE_GPT')
SUBSYSTEMS = (
    'sentinel',
    'overseer',
    'guardian',
    'continuity',
    'autopilot',
    'evolution',
    'magic_pen',
    'self_dev',
    'chat',
)

DEFAULT_SUBSYSTEM_TIERS: dict[str, str] = {
    'sentinel': 'REFLEX',
    'overseer': 'OPERATOR',
    'guardian': 'ARCHITECT',
    'continuity': 'ARCHITECT',
    'autopilot': 'OPERATOR',
    'evolution': 'ARCHITECT',
    'magic_pen': 'OPERATOR',
    'self_dev': 'ARCHITECT',
    'chat': 'OPERATOR',
}


class IntelligenceTierRouter:
    """Provider-neutral tier & subsystem routing policy persisted in SQLite.

    Changing a tier's provider or model never deletes memory, missions, skills,
    checkpoints, or learning records.
    """

    def __init__(self, state_path: str | Path):
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.state_path), timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.execute('PRAGMA journal_mode=WAL')
        self._init_schema()

    def _init_schema(self):
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_tier_bindings (
                    tier TEXT PRIMARY KEY,
                    provider_name TEXT,
                    model TEXT,
                    updated_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_subsystem_tiers (
                    subsystem TEXT PRIMARY KEY,
                    tier TEXT NOT NULL,
                    provider_override TEXT,
                    model_override TEXT,
                    updated_at REAL NOT NULL
                )
            ''')

    def close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def bind_tier(self, tier: str, provider_name: str | None, model: str | None = None) -> dict[str, Any]:
        if tier not in TIERS:
            raise ValueError(f'Unknown intelligence tier: {tier}')
        if tier == 'REFLEX' and provider_name is not None:
            raise ValueError('REFLEX tier is strictly local deterministic and cannot bind a remote provider')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO omnis_tier_bindings(tier, provider_name, model, updated_at)
                   VALUES(?, ?, ?, ?)
                   ON CONFLICT(tier) DO UPDATE SET
                   provider_name=excluded.provider_name,
                   model=excluded.model,
                   updated_at=excluded.updated_at''',
                (tier, provider_name, model, now),
            )
        return {'tier': tier, 'provider_name': provider_name, 'model': model, 'updated_at': now}

    def configure_subsystem(
        self,
        subsystem: str,
        tier: str,
        *,
        provider_override: str | None = None,
        model_override: str | None = None,
    ) -> dict[str, Any]:
        if subsystem not in SUBSYSTEMS:
            raise ValueError(f'Unknown OMNIS subsystem: {subsystem}')
        if tier not in TIERS:
            raise ValueError(f'Unknown intelligence tier: {tier}')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO omnis_subsystem_tiers(subsystem, tier, provider_override, model_override, updated_at)
                   VALUES(?, ?, ?, ?, ?)
                   ON CONFLICT(subsystem) DO UPDATE SET
                   tier=excluded.tier,
                   provider_override=excluded.provider_override,
                   model_override=excluded.model_override,
                   updated_at=excluded.updated_at''',
                (subsystem, tier, provider_override, model_override, now),
            )
        return {
            'subsystem': subsystem,
            'tier': tier,
            'provider_override': provider_override,
            'model_override': model_override,
            'updated_at': now,
        }

    def resolve(
        self,
        subsystem: str,
        config: dict[str, Any],
        *,
        required_capabilities: tuple[str, ...] = ('text',),
        mission_id: str | None = None,
        project_id: str | None = None,
        operation_id: str | None = None,
        tier_override: str | None = None,
    ) -> dict[str, Any]:
        """Resolve exact provider/model for a subsystem without silent paid fallbacks."""
        if subsystem not in SUBSYSTEMS:
            raise ValueError(f'Unknown OMNIS subsystem: {subsystem}')
        with self._lock:
            row = self._db.execute(
                'SELECT tier, provider_override, model_override FROM omnis_subsystem_tiers WHERE subsystem=?',
                (subsystem,),
            ).fetchone()
            tier = tier_override or (row[0] if row else DEFAULT_SUBSYSTEM_TIERS[subsystem])
            provider_name = row[1] if (row and not tier_override) else None
            model = row[2] if (row and not tier_override) else None

            if tier == 'REFLEX':
                return {
                    'tier': 'REFLEX',
                    'subsystem': subsystem,
                    'provider_name': None,
                    'model': 'axx-reflex/deterministic',
                    'remote_inference': False,
                    'mission_id': mission_id,
                    'project_id': project_id,
                    'operation_id': operation_id,
                }

            if not provider_name:
                trow = self._db.execute(
                    'SELECT provider_name, model FROM omnis_tier_bindings WHERE tier=?',
                    (tier,),
                ).fetchone()
                if trow:
                    provider_name, model = trow[0], trow[1]

        providers = [p for p in config.get('providers', []) if isinstance(p, dict) and p.get('enabled') is True]
        selected = None
        if provider_name:
            selected = next((p for p in providers if p.get('name') == provider_name), None)
        else:
            # Explicit kind preference per tier, only among already-enabled providers.
            preferred_kinds = {
                'OPERATOR': ('ollama_cloud', 'ollama'),
                'ARCHITECT': ('anthropic',),
                'FUTURE_GPT': ('openai',),
            }.get(tier, ())
            for kind in preferred_kinds:
                selected = next(
                    (
                        p for p in providers
                        if p.get('kind') == kind
                        and all(cap in p.get('capabilities', []) for cap in required_capabilities)
                    ),
                    None,
                )
                if selected:
                    break

        if not selected:
            raise ValueError(f'No authorized enabled provider available for tier={tier} subsystem={subsystem}')

        missing = [cap for cap in required_capabilities if cap not in selected.get('capabilities', [])]
        if missing:
            raise ValueError(f'Selected provider {selected["name"]} lacks required capabilities: {missing}')

        return {
            'tier': tier,
            'subsystem': subsystem,
            'provider_name': selected['name'],
            'kind': selected.get('kind'),
            'model': model or selected['model'],
            'remote_inference': True,
            'billing_allowed': bool(selected.get('billing_allowed', False)),
            'required_capabilities': list(required_capabilities),
            'mission_id': mission_id,
            'project_id': project_id,
            'operation_id': operation_id,
        }

    def snapshot(self, config: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            tiers = {
                row[0]: {'provider_name': row[1], 'model': row[2], 'updated_at': row[3]}
                for row in self._db.execute('SELECT tier, provider_name, model, updated_at FROM omnis_tier_bindings')
            }
            subsystems = {}
            for sub in SUBSYSTEMS:
                try:
                    subsystems[sub] = self.resolve(sub, config)
                except ValueError as exc:
                    subsystems[sub] = {'subsystem': sub, 'tier': DEFAULT_SUBSYSTEM_TIERS[sub], 'unavailable': str(exc)}
        return {'tiers': tiers, 'subsystems': subsystems}
