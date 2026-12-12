"""Approved Nexus connector execution through the existing connector registry."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path


CONNECTOR_ID = re.compile(r'^[a-z][a-z0-9_.-]{2,95}$')
SECRET_KEY = re.compile(r'(token|secret|password|authorization|api[_-]?key|bearer|credential)', re.I)


def validate(inputs):
    if not isinstance(inputs, dict) or set(inputs) - {'connector_id', 'operation', 'params'}:
        raise ValueError('Invalid connector command inputs')
    connector_id, operation = inputs.get('connector_id'), inputs.get('operation')
    params = inputs.get('params', {})
    if not isinstance(connector_id, str) or not CONNECTOR_ID.fullmatch(connector_id):
        raise ValueError('Invalid connector id')
    if not isinstance(operation, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,95}', operation):
        raise ValueError('Invalid connector operation')
    if not isinstance(params, dict) or len(params) > 64:
        raise ValueError('Invalid connector parameters')
    nodes = 0
    def check(value, depth=0):
        nonlocal nodes
        nodes += 1
        if depth > 16 or nodes > 4096:
            raise ValueError('Connector parameter nesting exceeds limit')
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise ValueError('Connector parameter keys must be strings')
            if any(SECRET_KEY.search(key) for key in value):
                raise ValueError('Connector secrets must remain in the configured credential vault')
            for item in value.values(): check(item, depth + 1)
        elif isinstance(value, list):
            if len(value) > 256: raise ValueError('Connector parameter list exceeds limit')
            for item in value: check(item, depth + 1)
    check(params)
    encoded = json.dumps(params, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded) > 65536:
        raise ValueError('Connector parameters exceed 64 KiB')


def _params_hash(params):
    return hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def _receipt(registry, operation_id):
    if not registry or not Path(registry.db_path).is_file():
        return None
    with closing(sqlite3.connect(registry.db_path, timeout=10.0)) as db:
        return db.execute('''SELECT connector_id,operation,params_sha256,response_json
            FROM nexus_connector_idempotency WHERE idempotency_key=?''', (operation_id,)).fetchone()


def _same_response(stored_json, expected):
    try:
        stored = json.loads(stored_json)
        candidate = dict(expected)
        stored.pop('idempotency_replayed', None)
        candidate.pop('idempotency_replayed', None)
        return stored == candidate
    except (TypeError, ValueError, json.JSONDecodeError):
        return False


class ConnectorExecutionTool:
    name = 'connector_execute'
    version = '1.0.0'
    description = 'Execute one catalogued connector operation after Nexus approval, with durable idempotency and registry-receipt readback.'

    def verify_preconditions(self, inputs):
        try:
            validate(inputs)
            return True, 'Bounded catalogued connector operation'
        except (ValueError, TypeError):
            return False, 'Invalid connector operation'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Connector execution requires the shared ActionExecutor journal')

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        return self.execute(inputs)

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from .tools import ToolResult
        try:
            validate(inputs)
            if cancelled.is_set():
                raise ValueError('Connector operation cancelled before dispatch')
            registry = getattr(executor, 'connector_registry', None)
            if registry is None:
                raise RuntimeError('Configured connector registry unavailable')
            result = registry.execute_operation(connector_id=inputs['connector_id'],
                operation=inputs['operation'], params=inputs.get('params') or {},
                approved=True, idempotency_key=operation_id)
            if cancelled.is_set():
                return ToolResult(False, error='Connector response arrived after cancellation', evidence={
                    'effect_uncertain': True, 'connector_id': inputs['connector_id'],
                    'operation': inputs['operation'], 'operation_id': operation_id})
            if result.get('verified') is not True:
                return ToolResult(False, error='Connector did not report a verified outcome', evidence={
                    'effect_uncertain': True, 'connector_id': inputs['connector_id'],
                    'operation': inputs['operation'], 'operation_id': operation_id,
                    'registry_response': result})
            row = _receipt(registry, operation_id)
            if (not row or row[0] != inputs['connector_id'] or row[1] != inputs['operation']
                    or row[2] != _params_hash(inputs.get('params') or {}) or not _same_response(row[3], result)):
                return ToolResult(False, error='Connector registry receipt readback mismatch', evidence={
                    'effect_uncertain': True, 'connector_id': inputs['connector_id'],
                    'operation': inputs['operation'], 'operation_id': operation_id})
            return ToolResult(True, output=result, evidence={
                'operation_id': operation_id, 'connector_id': inputs['connector_id'],
                'connector_operation': inputs['operation'],
                'verification': 'connector_registry_idempotency_receipt_readback',
                'external_acceptance_claimed': bool(result.get('verified'))})
        except PermissionError as exc:
            if 'MID_OPERATION' in str(exc):
                return ToolResult(False, error='Connector revoked mid-operation; outcome uncertain', evidence={
                    'effect_uncertain': True, 'connector_id': inputs.get('connector_id'),
                    'operation': inputs.get('operation'), 'operation_id': operation_id})
            return ToolResult(False, error=type(exc).__name__ + ': connector authorization or availability blocked dispatch')
        except (TimeoutError, ConnectionError, OSError) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': connector outcome uncertain', evidence={
                'effect_uncertain': True, 'connector_id': inputs.get('connector_id'),
                'operation': inputs.get('operation'), 'operation_id': operation_id})
        except (ValueError, TypeError, RuntimeError, sqlite3.Error) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': approved connector operation unavailable')

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, 'Connector action did not complete'
        try:
            validate(inputs)
            registry = getattr(executor, 'connector_registry', None)
            row = _receipt(registry, operation_id)
            expected = result.output or {}
            matches = bool(row and row[0] == inputs['connector_id'] and row[1] == inputs['operation']
                and row[2] == _params_hash(inputs.get('params') or {}) and _same_response(row[3], expected)
                and expected.get('verified') is True)
            return matches, 'Independent connector registry idempotency receipt readback'
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
            return False, 'Connector registry receipt unavailable'

    def verify_postconditions(self, inputs, result):
        return False, 'Connector outcome must be verified against its registry idempotency receipt'
