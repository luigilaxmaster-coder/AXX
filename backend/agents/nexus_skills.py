"""Canonical Nexus Skill Registry, autonomous procedure extraction, sandbox holdout validation, promotion, rollback, and post-restart REFLEX recovery."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .code_sandbox import run_sandboxed_python
from .profiles import ID_RE


class NexusSkillStore:
    """Persists promoted procedural skills in state.db so AXX learns, validates on holdouts, and executes via REFLEX after restarts."""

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
                cols = {r[1] for r in conn.execute('PRAGMA table_info(nexus_promoted_skills)').fetchall()}
                for col, ddl in (
                    ('validator_kind', "TEXT NOT NULL DEFAULT 'materials_budget'"),
                    ('input_glob', "TEXT NOT NULL DEFAULT 'materials_input*.json'"),
                    ('previous_version_json', "TEXT NOT NULL DEFAULT '{}'"),
                ):
                    if col not in cols:
                        conn.execute(f'ALTER TABLE nexus_promoted_skills ADD COLUMN {col} {ddl}')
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
        if self.event_hub is not None and hasattr(self.event_hub, 'publish'):
            try:
                self.event_hub.publish(topic, payload)
            except Exception:
                pass

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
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
            'validator_kind': row['validator_kind'] if 'validator_kind' in keys else 'materials_budget',
            'input_glob': row['input_glob'] if 'input_glob' in keys else 'materials_input*.json',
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
        validator_kind: str = 'materials_budget',
        input_glob: str = 'materials_input*.json',
    ) -> dict[str, Any]:
        if not ID_RE.fullmatch(str(skill_id or '')):
            raise ValueError('skill_id inválido.')
        # Never allow a learned skill to escalate permissions beyond scoped workspace I/O.
        allowed_perms = {'workspace:read', 'workspace:write'}
        clean_perms = [str(p).strip() for p in required_permissions if str(p).strip()]
        if any(p not in allowed_perms for p in clean_perms):
            raise PermissionError(f'Una habilidad no puede ampliar permisos fuera del workspace: {clean_perms}')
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

        prev_snapshot = '{}'
        with self.lock:
            conn = self._connect()
            try:
                existing = conn.execute('SELECT * FROM nexus_promoted_skills WHERE skill_id=?', (skill_id,)).fetchone()
                if existing is not None:
                    prev_snapshot = json.dumps(self._row_to_dict(existing), ensure_ascii=False)
                    if version <= int(existing['version']):
                        version = int(existing['version']) + 1
                conn.execute(
                    'INSERT INTO nexus_promoted_skills '
                    '(skill_id, name, version, status, description, keywords_json, input_schema_json, '
                    'output_schema_json, script_path, script_sha256, workspace_root, required_permissions_json, '
                    'provenance_json, validation_receipt_json, use_count, validator_kind, input_glob, previous_version_json, created_at, updated_at) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?) '
                    'ON CONFLICT(skill_id) DO UPDATE SET '
                    'name=excluded.name, version=excluded.version, status=excluded.status, '
                    'description=excluded.description, keywords_json=excluded.keywords_json, '
                    'input_schema_json=excluded.input_schema_json, output_schema_json=excluded.output_schema_json, '
                    'script_path=excluded.script_path, script_sha256=excluded.script_sha256, '
                    'workspace_root=excluded.workspace_root, required_permissions_json=excluded.required_permissions_json, '
                    'provenance_json=excluded.provenance_json, validator_kind=excluded.validator_kind, '
                    'input_glob=excluded.input_glob, previous_version_json=excluded.previous_version_json, updated_at=excluded.updated_at',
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
                        json.dumps(clean_perms),
                        json.dumps(dict(provenance or {})),
                        json.dumps({'verified': False}),
                        str(validator_kind or 'materials_budget'),
                        str(input_glob or 'materials_input*.json'),
                        prev_snapshot,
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

    def rollback_skill(self, skill_id: str) -> dict[str, Any]:
        """Roll back an active skill to its prior persisted version or demote to rolled_back."""
        with self.lock:
            conn = self._connect()
            try:
                row = conn.execute('SELECT * FROM nexus_promoted_skills WHERE skill_id=?', (skill_id,)).fetchone()
                if row is None:
                    raise KeyError(f'Habilidad no encontrada: {skill_id}')
                prev = json.loads(row['previous_version_json'] or '{}')
                now = float(self.clock())
                if prev and prev.get('script_path') and Path(prev['script_path']).is_file():
                    conn.execute(
                        "UPDATE nexus_promoted_skills SET version=?, status='active', script_path=?, script_sha256=?, updated_at=? WHERE skill_id=?",
                        (int(prev['version']), str(prev['script_path']), str(prev['script_sha256']), now, skill_id),
                    )
                else:
                    conn.execute(
                        "UPDATE nexus_promoted_skills SET status='rolled_back', updated_at=? WHERE skill_id=?",
                        (now, skill_id),
                    )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        return self.get_skill(skill_id)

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

        vkind = skill.get('validator_kind', 'materials_budget')
        holdout_receipt: dict[str, Any] = {}

        if vkind == 'csv_analyzer':
            # Two independent unseen CSV holdout trials (duplicates + invalid rows + clean rows)
            cases = [
                ('id,name,amount,email\n1,Ana,120.5,ana@ex.com\n1,Ana,120.5,ana@ex.com\n2,Luis,-5,bad\n3,Eva,80,eva@ex.com\n', 4, 1, 1),
                ('id,name,amount,email\n10,Sol,50,s@ex.com\n11,Mar,75.25,m@ex.com\n10,Sol,50,s@ex.com\n12,,0,noemail\n13,Luz,200,l@ex.com\n', 5, 1, 1),
            ]
            last_sb = None
            for idx, (csv_txt, exp_rows, min_dups, min_inv) in enumerate(cases):
                t_in = ws / f'_skill_val_{skill_id}_{idx}.csv'
                t_out = ws / f'_skill_val_{skill_id}_{idx}_out.json'
                try:
                    t_in.write_text(csv_txt, encoding='utf-8')
                    sb = run_sandboxed_python(sp, [str(t_in), str(t_out)], workspace_root=ws, timeout_sec=15.0)
                    last_sb = sb
                    if not sb['ok'] or not t_out.is_file():
                        raise ValueError(f'Validación CSV en sandbox falló (caso {idx}): {sb.get("stderr")}')
                    out_data = json.loads(t_out.read_text(encoding='utf-8'))
                    if int(out_data.get('total_rows', -1)) != exp_rows:
                        raise ValueError(f'CSV holdout {idx}: total_rows esperado {exp_rows}, obtenido {out_data.get("total_rows")}')
                    if int(out_data.get('duplicate_count', -1)) < min_dups:
                        raise ValueError(f'CSV holdout {idx}: duplicate_count insuficiente ({out_data.get("duplicate_count")})')
                    if int(out_data.get('invalid_count', -1)) < min_inv:
                        raise ValueError(f'CSV holdout {idx}: invalid_count insuficiente ({out_data.get("invalid_count")})')
                finally:
                    t_in.unlink(missing_ok=True)
                    t_out.unlink(missing_ok=True)
            holdout_receipt = {
                'verified': True,
                'verified_at': float(self.clock()),
                'script_sha256': actual_sha,
                'validator_kind': 'csv_analyzer',
                'holdout_cases_passed': len(cases),
                'sandbox_controls': (last_sb or {}).get('sandbox_controls', []),
                'elapsed_ms': (last_sb or {}).get('elapsed_ms', 0.0),
            }
        else:
            # Mandatory sandbox holdout trial on synthetic materials/budget input before promotion.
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
            holdout_receipt = {
                'verified': True,
                'verified_at': float(self.clock()),
                'script_sha256': actual_sha,
                'validator_kind': 'materials_budget',
                'holdout_cases_passed': 1,
                'sandbox_controls': sb['sandbox_controls'],
                'elapsed_ms': sb['elapsed_ms'],
                'trial_total_verified': expected_tot,
            }

        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE nexus_promoted_skills SET status='active', validation_receipt_json=?, updated_at=? WHERE skill_id=?",
                    (json.dumps(holdout_receipt), float(self.clock()), skill_id),
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        updated = self.get_skill(skill_id)
        self._emit('skill.verified', {'skill_id': skill_id, 'version': updated['version'], 'receipt': holdout_receipt})
        self._emit('skill.promoted', {'skill_id': skill_id, 'version': updated['version'], 'status': 'active'})
        return updated

    def propose_and_promote_from_mission(
        self,
        *,
        mission_id: str,
        domain: str,
        script_path: str | Path,
        workspace_root: str | Path,
        model_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Autonomously detect, register, holdout-validate, and promote a reusable skill from a verified mission."""
        sp = Path(script_path).resolve()
        ws = Path(workspace_root).resolve()
        if not sp.is_file():
            return None
        if domain == 'csv_analyzer':
            spec = {
                'skill_id': f'auto-csv-analyzer-{hashlib.sha256(str(ws).encode()).hexdigest()[:8]}',
                'name': 'CSV Duplicate & Validation Analyzer (Auto-Learned)',
                'description': 'Analiza archivos CSV, detecta duplicados, valida filas y genera informe JSON.',
                'keywords': ['csv', 'duplicados', 'valida', 'analiza', 'informe', 'registros'],
                'input_schema': {'type': 'file', 'format': 'csv'},
                'output_schema': {'type': 'object', 'required': ['total_rows', 'duplicate_count', 'invalid_count', 'valid_count']},
                'validator_kind': 'csv_analyzer',
                'input_glob': '*.csv',
            }
        elif domain == 'materials_budget':
            spec = {
                'skill_id': f'auto-budget-calc-{hashlib.sha256(str(ws).encode()).hexdigest()[:8]}',
                'name': 'Materials Budget Calculator (Auto-Learned)',
                'description': 'Calcula subtotal, contingencia y total de presupuestos de materiales en sandbox.',
                'keywords': ['presupuesto', 'materiales', 'recalcula', 'caribe', 'contingencia'],
                'input_schema': {'type': 'object', 'required': ['materials', 'contingency_rate']},
                'output_schema': {'type': 'object', 'required': ['subtotal', 'contingency', 'total']},
                'validator_kind': 'materials_budget',
                'input_glob': 'materials_input*.json',
            }
        else:
            return None

        self.register_skill(
            skill_id=spec['skill_id'],
            name=spec['name'],
            description=spec['description'],
            keywords=spec['keywords'],
            input_schema=spec['input_schema'],
            output_schema=spec['output_schema'],
            script_path=sp,
            workspace_root=ws,
            required_permissions=('workspace:read', 'workspace:write'),
            provenance={'auto_learned': True, 'source_mission_id': mission_id, 'source_model': model_id, 'domain': domain},
            validator_kind=spec['validator_kind'],
            input_glob=spec['input_glob'],
        )
        return self.validate_and_promote(spec['skill_id'])

    def match_active_skill(self, instruction: str, workspace_root: str | Path) -> dict[str, Any] | None:
        text = str(instruction or '').casefold()
        ws = Path(workspace_root).resolve()
        best: tuple[int, dict[str, Any]] | None = None
        for s in self.list_skills():
            if s['status'] != 'active':
                continue
            same_ws = Path(s['workspace_root']).resolve() == ws
            auto_learned = bool((s.get('provenance') or {}).get('auto_learned'))
            in_glob = str(s.get('input_glob') or 'materials_input*.json')
            if not same_ws and not (auto_learned and any(ws.glob(in_glob))):
                continue
            sp = Path(s['script_path'])
            if not sp.is_file() or hashlib.sha256(sp.read_bytes()).hexdigest() != s['script_sha256']:
                continue
            hits = sum(1 for kw in s['keywords'] if kw in text)
            score = hits + (10 if same_ws else 0)
            if hits >= 2 and (best is None or score > best[0]):
                best = (score, s)
        return best[1] if best is not None else None

    def execute_skill_via_reflex(
        self,
        skill: dict[str, Any],
        *,
        input_path: str | Path,
        output_path: str | Path,
        mission_id: str,
        trace_id: str,
        target_workspace: str | Path | None = None,
    ) -> dict[str, Any]:
        orig_ws = Path(skill['workspace_root']).resolve()
        run_ws = Path(target_workspace).resolve() if target_workspace else orig_ws
        sp = Path(skill['script_path']).resolve()
        if not sp.is_file() or hashlib.sha256(sp.read_bytes()).hexdigest() != skill['script_sha256']:
            raise RuntimeError(f'El script de habilidad {skill["skill_id"]} no coincide con su SHA-256 verificado')
        in_p = Path(input_path).resolve()
        out_p = Path(output_path).resolve()
        if not in_p.is_file():
            raise FileNotFoundError(f'Entrada de habilidad no encontrada: {in_p}')
        exec_script = sp
        if run_ws != orig_ws:
            cache_dir = run_ws / '.reflex_cache'
            cache_dir.mkdir(parents=True, exist_ok=True)
            exec_script = cache_dir / f'{skill["skill_id"]}.py'
            shutil.copy2(sp, exec_script)
        self._emit('skill.recovered', {'mission_id': mission_id, 'trace_id': trace_id, 'skill_id': skill['skill_id'], 'version': skill['version']})
        sb = run_sandboxed_python(exec_script, [str(in_p), str(out_p)], workspace_root=run_ws, timeout_sec=15.0)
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
            'validator_kind': updated.get('validator_kind', 'materials_budget'),
            'auto_learned': bool((updated.get('provenance') or {}).get('auto_learned')),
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
