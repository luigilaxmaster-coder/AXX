"""Queue a workspace artifact for the paired Mobile Gateway via the common executor."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import threading
from typing import Any

from .tools import BaseTool, ToolResult, artifact_path_error


class MobileDeliveryTool(BaseTool):
    name = 'mobile_transfer_queue'
    version = '1.0.0'
    description = 'Queue one workspace artifact for an authorized paired device and verify its durable transfer receipt.'

    @staticmethod
    def _gateway(executor):
        provider = getattr(executor, 'runtime_services', {}).get('mobile_gateway_provider')
        return provider() if callable(provider) else None

    def verify_preconditions(self, inputs: dict) -> tuple[bool, str]:
        if (not isinstance(inputs.get('device_id'), str) or not inputs['device_id']
                or len(inputs['device_id']) > 160):
            return False, 'Authorized device identifier required'
        if not isinstance(inputs.get('transfer_id'), str) or not re.fullmatch(
                r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', inputs['transfer_id']):
            return False, 'Valid deterministic transfer identifier required'
        path = inputs.get('artifact_path')
        error = artifact_path_error(path)
        if error:
            return False, error
        try:
            target = Path(path).resolve(strict=True)
            if not target.is_file():
                return False, 'Artifact must be a regular file'
        except (OSError, ValueError):
            return False, 'Artifact is not available'
        return True, 'Transfer request is structurally valid'

    def execute(self, inputs: dict) -> ToolResult:
        return ToolResult(False, error='Mobile delivery requires an ActionExecutor runtime context')

    def execute_with_runtime(self, inputs: dict, workspace_root: Path, cancelled: threading.Event, executor) -> ToolResult:
        allowed, reason = self.verify_preconditions(inputs)
        if not allowed:
            return ToolResult(False, error=reason)
        target = Path(inputs['artifact_path']).resolve(strict=True)
        workspace = Path(workspace_root).resolve(strict=True)
        if not target.is_relative_to(workspace):
            return ToolResult(False, error='MOBILE_DELIVERY_REQUIRES_EXECUTOR_WORKSPACE_ARTIFACT')
        gateway = self._gateway(executor)
        if gateway is None:
            return ToolResult(False, error='MOBILE_GATEWAY_UNAVAILABLE')
        if cancelled.is_set():
            return ToolResult(False, error='MOBILE_DELIVERY_CANCELLED_BEFORE_QUEUE')
        device_id, transfer_id = inputs['device_id'], inputs['transfer_id']
        matches = []
        for candidate in gateway.transfers.search(device_id, {'query': target.name, 'kind': 'all'})['files']:
            try:
                source = gateway.transfers._reference(device_id, candidate['file_ref'])
                if Path(source['source']).resolve(strict=True) == target:
                    matches.append(candidate['file_ref'])
            except (OSError, ValueError, KeyError):
                continue
        if len(matches) != 1:
            return ToolResult(False, error='MOBILE_ARTIFACT_NOT_UNIQUE_IN_DEVICE_AUTHORIZED_ROOTS',
                              evidence={'matches': len(matches)})
        # Mobile Gateway enforces files.read, root membership, source fingerprint,
        # bounded staging and transfer idempotency before it creates the durable row.
        item = gateway.transfers.create(device_id, {
            'transfer_id': transfer_id, 'direction': 'to_phone', 'file_ref': matches[0]})
        output = {'transfer_id': transfer_id, 'device_id': device_id, 'state': item.get('state'),
                  'size': item.get('size'), 'sha256': item.get('sha256'), 'artifact_path': str(target),
                  'queue_persisted': True}
        return ToolResult(True, output=output, evidence={'verification_scope': 'durable_mobile_gateway_queue'})

    def verify_postconditions(self, inputs: dict, result: ToolResult) -> tuple[bool, str]:
        return False, 'Mobile delivery requires independent transfer-store readback'

    def verify_admitted(self, inputs: dict, result: ToolResult, executor, operation_id: str) -> tuple[bool, str]:
        gateway = self._gateway(executor)
        if gateway is None:
            return False, 'Mobile Gateway unavailable for transfer readback'
        try:
            item = gateway.transfers._load(inputs['transfer_id'], inputs['device_id'])
            expected = Path(inputs['artifact_path']).resolve(strict=True)
            source = Path(item.get('source', '')).resolve(strict=True)
            valid = (result.success and item.get('direction') == 'to_phone' and source == expected
                     and item.get('state') in {'preparing', 'ready', 'completed'}
                     and type(item.get('size')) is int and item['size'] == expected.stat().st_size)
            if item.get('state') in {'ready', 'completed'}:
                valid = valid and isinstance(item.get('sha256'), str) and re.fullmatch(r'[0-9a-f]{64}', item['sha256']) is not None
            evidence = {'transfer_id': inputs['transfer_id'], 'device_id': inputs['device_id'],
                        'state': item.get('state'), 'size': item.get('size'), 'sha256': item.get('sha256')}
            if operation_id:
                evidence['action_operation_id'] = operation_id
            return bool(valid), 'Durable queue receipt independently read back' if valid else 'Transfer readback did not match the approved artifact'
        except (OSError, ValueError, KeyError, TypeError):
            return False, 'Transfer readback unavailable; do not redispatch an uncertain effect'


TOOL = MobileDeliveryTool()
