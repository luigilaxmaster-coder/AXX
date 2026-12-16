"""Canonical Nexus Skill Registry, sandbox validation, promotion, and post-restart REFLEX recovery."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .code_sandbox import run_sandboxed_python
from .profiles import ID_RE


class NexusSkillStore:
    """Persists promoted procedural skills in state.db so AXX recovers and executes them via REFLEX after restarts."""

    def __init__(self, db_path: str | Path = ':memory:', *, event_hub=None, workshop=None, clock=None):
        self.db_path = Path(db_path) if str(db_path) != ':memory:' else db_path
        self.event_hub = event_hub
        self.workshop = workshop
        self.clock = clock or time.time
        self.lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        if str(self.db_path) == ':memory:':
            if self._conn is None:
                self._conn = sqlite3.connect(':memory:', check_same_thread=False)
                self._conn.row_factory = sqlite3.Row
            return self._conn
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=5000')
        return conn

    def _init_db(self) -> None:
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'CREATE TABLE IF NOT EXISTS nexus_promoted_skills ('
                    'skill_id TEXT PRIMARY KEY, '
                    'name TEXT NOT NULL, '
                    'version INTEGER NOT NULL, '
                    'status TEXT NOT NULL, '
                    'description TEXT NOT NULL, '
                    'keywords_json TEXT NOT NULL, '
                    'input_schema_json TEXT NOT NULL, '
                    'output_schema_json TEXT NOT NULL, '
                    'script_path TEXT NOT NULL, '
                    'script_sha256 TEXT NOT NULL, '
                    'workspace_root TEXT NOT NULL, '
                    'required_permissions_json TEXT NOT NULL, '
                    'provenance_json TEXT NOT NULL, '
                    'validation_receipt_json TEXT NOT NULL, '
                    'use_count INTEGER NOT NULL DEFAULT 0, '
                    'created_at REAL NOT NULL, '
                    'updated_at REAL NOT NULL)'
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

    def _emit(self, topic: str, payload: dict[str, Any]) -> None:
        if self.event_hub is not None:
            try:
                self.event_hub.publish(topic, payload)
            except Exception:
                pass

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'skill_id': row['skill_id'],
            'name': row['name'],
            'version': int(row['version']),
            'status': row['status'],
            'description': row['description'],
            'keywords': json.loads(row['keywords_json']),
            'input_schema': json.loads(row['input_schema_json']),
            'output_schema': json.loads(row['output_schema_json']),
            'script_path': row['script_path'],
            'script_sha256': row['script_sha256'],
            'workspace_root': row['workspace_root'],
            'required_permissions': json.loads(row['required_permissions_json']),
            'provenance': json.loads(row['provenance_json']),
            'validation_receipt': json.loads(row['validation_receipt_json']),
            'use_count': int(row['use_count']),
            'created_at': float(row['created_at']),
            'updated_at': float(row['updated_at']),
        }

    def register_skill(
        self,
        *,
        skill_id: str,
        name: str,
        description: str,
        keywords: list[str],
        input_schema: dict[str, Any],
        output_schema: dict[str, Any],
        script_path: str | Path,
        workspace_root: str | Path,
        required_permissions: list[str] | tuple[str, ...] = ('workspace:read', 'workspace:write'),
        provenance: dict[str, Any] | None = None,
        version: int = 1,
    ) -> dict[str, Any]:
        if not ID_RE.fullmatch(str(skill_id or '')):
            raise ValueError('skill_id inválido.')
        ws = Path(workspace_root).resolve()
        sp = Path(script_path).resolve()
        try:
            sp.relative_to(ws)
        except ValueError as exc:
            raise PermissionError('La habilidad debe residir dentro del workspace autorizado.') from exc
        if not sp.is_file():
            raise FileNotFoundError(f'Script de habilidad no encontrado: {sp}')
        script_sha = hashlib.sha256(sp.read_bytes()).hexdigest()
        now = float(self.clock())
        clean_kw = [str(k).strip().casefold() for k in (keywords or []) if str(k).strip()][:20]
        if not clean_kw:
            raise ValueError('Se requieren keywords para indexar la habilidad.')

        # Mirror metadata in canonical CapabilityWorkshop when available (no secret/credential state).
        if self.workshop is not None:
            try:
                self.workshop.create(
                    {
                        'name': str(name)[:120],
                        'description': str(description)[:300],
                        'kind': 'nexus_skill',
                        'skill_id': skill_id,
                    },
                    project_id=ws.name,
                )
            except Exception:
                pass

        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'INSERT INTO nexus_promoted_skills '
                    '(skill_id, name, version, status, description, keywords_json, input_schema_json, '
                    'output_schema_json, script_path, script_sha256, workspace_root, required_permissions_json, '
                    'provenance_json, validation_receipt_json, use_count, created_at, updated_at) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?) '
                    'ON CONFLICT(skill_id) DO UPDATE SET '
                    'name=excluded.name, version=excluded.version, status=excluded.status, '
                    'description=excluded.description, keywords_json=excluded.keywords_json, '
                    'input_schema_json=excluded.input_schema_json, output_schema_json=excluded.output_schema_json, '
                    'script_path=excluded.script_path, script_sha256=excluded.script_sha256, '
                    'workspace_root=excluded.workspace_root, required_permissions_json=excluded.required_permissions_json, '
                    'provenance_json=excluded.provenance_json, updated_at=excluded.updated_at',
                    (
                        skill_id,
                        str(name)[:120],
                        int(version),
                        'draft',
                        str(description)[:500],
                        json.dumps(clean_kw),
                        json.dumps(dict(input_schema)),
                        json.dumps(dict(output_schema)),
                        str(sp),
                        script_sha,
                        str(ws),
                        json.dumps(list(required_permissions)),
                        json.dumps(dict(provenance or {})),
                        json.dumps({'verified': False}),
                        now,
                        now,
                    ),
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        rec = self.get_skill(skill_id)
        self._emit('skill.registered', {'skill_id': skill_id, 'version': version, 'script_sha256': script_sha})
        return rec

    def get_skill(self, skill_id: str) -> dict[str, Any]:
        with self.lock:
            conn = self._connect()
            try:
                row = conn.execute('SELECT * FROM nexus_promoted_skills WHERE skill_id=?', (skill_id,)).fetchone()
                if row is None:
                    raise KeyError(f'Habilidad no encontrada: {skill_id}')
                return self._row_to_dict(row)
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()

    def list_skills(self) -> list[dict[str, Any]]:
        with self.lock:
            conn = self._connect()
            try:
                rows = conn.execute('SELECT * FROM nexus_promoted_skills ORDER BY updated_at DESC').fetchall()
                return [self._row_to_dict(r) for r in rows]
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()

    def validate_and_promote(
        self,
        skill_id: str,
        *,
        test_input: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        skill = self.get_skill(skill_id)
        ws = Path(skill['workspace_root']).resolve()
        sp = Path(skill['script_path']).resolve()
        actual_sha = hashlib.sha256(sp.read_bytes()).hexdigest()
        if actual_sha != skill['script_sha256']:
            raise ValueError('La integridad SHA-256 de la habilidad cambió antes de promoverla.')

        # Mandatory sandbox trial on synthetic input before promotion.
        sample = test_input or {
            'currency': 'RD$',
            'taxes_excluded': True,
            'contingency_rate': 0.15,
            'materials': [
                {'name': 'Trial-A', 'quantity': 4, 'unit_cost': 500},
                {'name': 'Trial-B', 'quantity': 3, 'unit_cost': 200},
            ],
        }
        expected_sub = round(sum(float(m['quantity']) * float(m['unit_cost']) for m in sample['materials']), 2)
        expected_tot = round(expected_sub * (1.0 + float(sample['contingency_rate'])), 2)

        t_in = ws / f'_skill_val_{skill_id}_in.json'
        t_out = ws / f'_skill_val_{skill_id}_out.json'
        try:
            t_in.write_text(json.dumps(sample, ensure_ascii=False), encoding='utf-8')
            sb = run_sandboxed_python(sp, [str(t_in), str(t_out)], workspace_root=ws, timeout_sec=15.0)
            if not sb['ok'] or not t_out.is_file():
                raise ValueError(f'Validación en sandbox falló: {sb.get("stderr")}')
            out_data = json.loads(t_out.read_text(encoding='utf-8'))
            req_keys = set(skill['output_schema'].get('required', ['subtotal', 'contingency', 'total']))
            if not req_keys <= set(out_data.keys()):
                raise ValueError(f'Salida incompleta respecto a output_schema: faltan {sorted(req_keys - set(out_data.keys()))}')
            if abs(float(out_data['total']) - expected_tot) >= 0.01:
                raise ValueError(f'Cálculo incorrecto durante promoción: esperado {expected_tot}, obtenido {out_data["total"]}')
        finally:
            t_in.unlink(missing_ok=True)
            t_out.unlink(missing_ok=True)

        receipt = {
            'verified': True,
            'verified_at': float(self.clock()),
            'script_sha256': actual_sha,
            'sandbox_controls': sb['sandbox_controls'],
            'elapsed_ms': sb['elapsed_ms'],
            'trial_total_verified': expected_tot,
        }
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE nexus_promoted_skills SET status='active', validation_receipt_json=?, updated_at=? WHERE skill_id=?",
                    (json.dumps(receipt), float(self.clock()), skill_id),
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        updated = self.get_skill(skill_id)
        self._emit('skill.verified', {'skill_id': skill_id, 'version': updated['version'], 'receipt': receipt})
        self._emit('skill.promoted', {'skill_id': skill_id, 'version': updated['version'], 'status': 'active'})
        return updated

    def match_active_skill(self, instruction: str, workspace_root: str | Path) -> dict[str, Any] | None:
        text = str(instruction or '').casefold()
        ws = str(Path(workspace_root).resolve())
        for s in self.list_skills():
            if s['status'] != 'active':
                continue
            if Path(s['workspace_root']).resolve() != Path(ws):
                continue
            sp = Path(s['script_path'])
            if not sp.is_file() or hashlib.sha256(sp.read_bytes()).hexdigest() != s['script_sha256']:
                continue
            hits = sum(1 for kw in s['keywords'] if kw in text)
            if hits >= 2:
                return s
        return None

    def execute_skill_via_reflex(
        self,
        skill: dict[str, Any],
        *,
        input_path: str | Path,
        output_path: str | Path,
        mission_id: str,
        trace_id: str,
    ) -> dict[str, Any]:
        ws = Path(skill['workspace_root']).resolve()
        in_p = Path(input_path).resolve()
        out_p = Path(output_path).resolve()
        if not in_p.is_file():
            raise FileNotFoundError(f'Entrada de habilidad no encontrada: {in_p}')
        self._emit('skill.recovered', {'mission_id': mission_id, 'trace_id': trace_id, 'skill_id': skill['skill_id'], 'version': skill['version']})
        sb = run_sandboxed_python(skill['script_path'], [str(in_p), str(out_p)], workspace_root=ws, timeout_sec=15.0)
        if not sb['ok'] or not out_p.is_file():
            raise RuntimeError(f'Ejecución REFLEX falló: {sb.get("stderr")}')
        with self.lock:
            conn = self._connect()
            try:
                conn.execute('UPDATE nexus_promoted_skills SET use_count = use_count + 1, updated_at=? WHERE skill_id=?', (float(self.clock()), skill['skill_id']))
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        updated = self.get_skill(skill['skill_id'])
        receipt = {
            'skill_id': updated['skill_id'],
            'version': updated['version'],
            'script_sha256': updated['script_sha256'],
            'input_path': str(in_p),
            'output_path': str(out_p),
            'use_count': updated['use_count'],
            'model_calls': 0,
            'provenance': 'reused_skill',
            'execution_path': 'nexus->reflex->sandbox',
            'sandbox_controls': sb['sandbox_controls'],
            'elapsed_ms': sb['elapsed_ms'],
        }
        self._emit('reflex.executed', {'mission_id': mission_id, 'trace_id': trace_id, **receipt})
        return receipt
