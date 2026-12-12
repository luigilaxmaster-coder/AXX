"""Approved, source-attributed CSV analysis in the existing local action authority."""
import csv
import math
from pathlib import Path
import threading

from .file_inspection import read_workspace_snapshot
from ..agents.competitive_systems import reconcile_csv_text


def validate(inputs):
    if not isinstance(inputs, dict) or set(inputs) - {'path', 'expected_total', 'currency'}:
        raise ValueError('Invalid CSV reconciliation inputs')
    path = inputs.get('path')
    if not isinstance(path, str) or len(path)>240 or not Path(path).is_absolute() or Path(path).suffix.casefold()!='.csv':
        raise ValueError('Select an absolute workspace CSV path')
    total = inputs.get('expected_total')
    if total is not None and (type(total) not in (int, float) or not math.isfinite(total) or abs(total)>1e12):
        raise ValueError('Expected total must be a bounded finite number')
    currency = inputs.get('currency', 'USD')
    if not isinstance(currency, str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha():
        raise ValueError('Select an explicit three-letter currency')


class DataReconcileTool:
    name = 'data_reconcile'
    version = '1.0.0'
    description = 'Reconcile an approved stable workspace CSV snapshot; never alters the source.'

    def verify_preconditions(self, inputs):
        try:
            validate(inputs)
            return True, 'Bounded local CSV selection'
        except (ValueError, TypeError):
            return False, 'Invalid local CSV selection'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='CSV analysis requires the executor workspace')

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        from .tools import ToolResult
        try:
            validate(inputs)
            from .tools import artifact_path_error
            if artifact_path_error(str(workspace_root)) or artifact_path_error(inputs['path']):
                raise ValueError('CSV path traverses a reparse point or reserved namespace')
            data, snapshot = read_workspace_snapshot(inputs['path'], workspace_root, cancelled)
            result = reconcile_csv_text(data.decode('utf-8-sig'), source_path=snapshot['path'],
                expected_total=inputs.get('expected_total'), currency=inputs.get('currency', 'USD'))
            if cancelled.is_set():
                raise ValueError('CSV analysis cancelled')
            result['source_fingerprint'] = snapshot
            return ToolResult(True, output=result, evidence={
                'workspace': str(workspace_root), 'source_fingerprint': snapshot,
                'verification': 'opened_handle_identity_stable_csv_sha256_and_decimal_reconciliation',
                'source_mutated': False})
        except (ValueError, OSError, TypeError, UnicodeError, csv.Error) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': selected CSV analysis unavailable')

    def verify_postconditions(self, inputs, result):
        if not result.success:
            return False, 'CSV analysis failed'
        try:
            expected = result.evidence['source_fingerprint']
            _, current = read_workspace_snapshot(inputs['path'], result.evidence['workspace'], threading.Event())
            return current==expected, 'Independent approved CSV snapshot readback'
        except (ValueError, OSError, KeyError, TypeError):
            return False, 'CSV readback unavailable'
