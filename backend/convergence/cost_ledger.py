"""Multi-Unit Cost Ledger & Quota Guard (PROJECT ULTRA CONVERGENCE — Section 24).

Tracks estimated and reconciled actual costs across tokens, audio_seconds,
images, video_seconds, models_3d, storage_mb, and compute_sec while preserving:
- auto_purchase_credits = False (never buys credits automatically)
- AX Connect reserve = 30%
- BYOK authorization scoping
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

COST_UNITS = frozenset({
    'tokens',
    'audio_seconds',
    'images',
    'video_seconds',
    'models_3d',
    'storage_mb',
    'compute_sec',
    'request',
})

AX_CONNECT_RESERVE_PCT = 30.0


class CostLedger:
    """SQLite-backed multi-unit cost estimator, recorder, and budget guard."""

    def __init__(self, db_path: str | Path, *, default_cap_usd: float = 0.0):
        self.db_path = str(db_path)
        self.default_cap_usd = max(0.0, float(default_cap_usd))
        self.auto_purchase_credits = False
        self.ax_connect_reserve_pct = AX_CONNECT_RESERVE_PCT
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_cost_ledger (
                    entry_id TEXT PRIMARY KEY,
                    provider_id TEXT NOT NULL,
                    capability_id TEXT NOT NULL DEFAULT '',
                    model_id TEXT NOT NULL DEFAULT '',
                    task_id TEXT NOT NULL DEFAULT '',
                    unit TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    estimated_usd REAL NOT NULL,
                    actual_usd REAL,
                    status TEXT NOT NULL DEFAULT 'estimated',
                    byok INTEGER NOT NULL DEFAULT 0,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    reconciled_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_uc_cost_provider ON uc_cost_ledger(provider_id);
                CREATE INDEX IF NOT EXISTS idx_uc_cost_task ON uc_cost_ledger(task_id);
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def check_budget(
        self,
        *,
        estimated_usd: float,
        allow_paid: bool = False,
        budget_cap_usd: float | None = None,
        is_ax_connect: bool = False,
        ax_connect_remaining_pct: float | None = None,
    ) -> dict[str, Any]:
        est = max(0.0, float(estimated_usd))
        if is_ax_connect and ax_connect_remaining_pct is not None:
            if float(ax_connect_remaining_pct) <= self.ax_connect_reserve_pct:
                return {
                    'allowed': False,
                    'reason': 'ax_connect_reserve_30pct',
                    'reserve_pct': self.ax_connect_reserve_pct,
                    'auto_purchase_credits': False,
                }
        if est > 0.0 and not allow_paid:
            return {
                'allowed': False,
                'reason': 'paid_billing_disabled',
                'estimated_usd': est,
                'auto_purchase_credits': False,
            }
        cap = self.default_cap_usd if budget_cap_usd is None else max(0.0, float(budget_cap_usd))
        if est > 0.0 and cap > 0.0:
            spent = self.summary()['total_actual_or_estimated_usd']
            if spent + est > cap:
                return {
                    'allowed': False,
                    'reason': 'budget_cap_exceeded',
                    'spent_usd': spent,
                    'estimated_usd': est,
                    'cap_usd': cap,
                    'auto_purchase_credits': False,
                }
        return {
            'allowed': True,
            'estimated_usd': est,
            'auto_purchase_credits': False,
            'reserve_pct': self.ax_connect_reserve_pct,
        }

    def estimate(
        self,
        *,
        provider_id: str,
        unit: str,
        quantity: float,
        estimated_usd: float,
        capability_id: str = '',
        model_id: str = '',
        task_id: str = '',
        byok: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if unit not in COST_UNITS:
            raise ValueError(f'Unsupported cost unit: {unit!r}')
        if quantity < 0 or estimated_usd < 0:
            raise ValueError('Quantity and estimated_usd must be non-negative')
        eid = f'cost-{uuid.uuid4().hex[:14]}'
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_cost_ledger (
                       entry_id, provider_id, capability_id, model_id, task_id,
                       unit, quantity, estimated_usd, status, byok, metadata_json, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'estimated', ?, ?, ?)''',
                (
                    eid, provider_id, capability_id, model_id, task_id,
                    unit, float(quantity), float(estimated_usd), 1 if byok else 0,
                    json.dumps(metadata or {}, ensure_ascii=False, default=str), now,
                ),
            )
        return {
            'entry_id': eid,
            'provider_id': provider_id,
            'unit': unit,
            'quantity': float(quantity),
            'estimated_usd': float(estimated_usd),
            'actual_usd': None,
            'status': 'estimated',
            'byok': bool(byok),
            'auto_purchase_credits': False,
        }

    def reconcile(self, entry_id: str, *, actual_usd: float, actual_quantity: float | None = None) -> dict[str, Any]:
        if actual_usd < 0:
            raise ValueError('actual_usd must be non-negative')
        now = time.time()
        with self._lock, self._db:
            row = self._db.execute('SELECT * FROM uc_cost_ledger WHERE entry_id=?', (entry_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown cost entry_id: {entry_id}')
            qty = float(row['quantity']) if actual_quantity is None else max(0.0, float(actual_quantity))
            self._db.execute(
                '''UPDATE uc_cost_ledger
                   SET actual_usd=?, quantity=?, status='reconciled', reconciled_at=?
                   WHERE entry_id=?''',
                (float(actual_usd), qty, now, entry_id),
            )
        return {
            'entry_id': entry_id,
            'provider_id': row['provider_id'],
            'unit': row['unit'],
            'quantity': qty,
            'estimated_usd': float(row['estimated_usd']),
            'actual_usd': float(actual_usd),
            'status': 'reconciled',
            'reconciled_at': now,
        }

    def summary(self) -> dict[str, Any]:
        with self._lock:
            rows = self._db.execute('SELECT unit, quantity, estimated_usd, actual_usd, provider_id, byok FROM uc_cost_ledger').fetchall()
        by_unit: dict[str, dict[str, float]] = {}
        by_provider: dict[str, float] = {}
        total_est = 0.0
        total_act = 0.0
        total_eff = 0.0
        for r in rows:
            u = r['unit']
            est = float(r['estimated_usd'])
            act = float(r['actual_usd']) if r['actual_usd'] is not None else None
            eff = act if act is not None else est
            total_est += est
            total_act += act or 0.0
            total_eff += eff
            bucket = by_unit.setdefault(u, {'quantity': 0.0, 'estimated_usd': 0.0, 'actual_usd': 0.0})
            bucket['quantity'] += float(r['quantity'])
            bucket['estimated_usd'] += est
            bucket['actual_usd'] += act or 0.0
            by_provider[r['provider_id']] = round(by_provider.get(r['provider_id'], 0.0) + eff, 6)
        return {
            'entries_count': len(rows),
            'total_estimated_usd': round(total_est, 6),
            'total_actual_usd': round(total_act, 6),
            'total_actual_or_estimated_usd': round(total_eff, 6),
            'by_unit': by_unit,
            'by_provider': by_provider,
            'auto_purchase_credits': False,
            'ax_connect_reserve_pct': self.ax_connect_reserve_pct,
        }
