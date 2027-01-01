"""Optional, narrowly scoped Cua MCP transport for background semantic invocation."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading

from backend.mcp_host.client_manager import Transport, checked_config


class CuaDriver:
    def __init__(self, binary=None, sha256=None, version=None, config_path=None):
        config = {}
        if config_path is not None and not any((binary, sha256, version, os.environ.get('AXX_CUA_DRIVER_PATH'))):
            path = Path(config_path)
            if path.is_file() and not path.is_symlink() and path.stat().st_size <= 8192:
                try:
                    config = json.loads(path.read_text(encoding='utf-8'))
                    if not isinstance(config, dict):
                        config = {}
                except (OSError, ValueError):
                    config = {}
        binary = binary or config.get('path')
        sha256 = sha256 or config.get('sha256')
        version = version or config.get('version')
        self.binary = Path(binary or os.environ.get('AXX_CUA_DRIVER_PATH', ''))
        self.sha256 = sha256 or os.environ.get('AXX_CUA_DRIVER_SHA256', '')
        self.version = version or os.environ.get('AXX_CUA_DRIVER_VERSION', '')
        self.lock = threading.Lock()
        self.dispatched = set()

    def available(self):
        try:
            self.verify()
            return True
        except (ValueError, OSError):
            return False

    def verify(self):
        if (os.name != 'nt' or not self.binary.is_absolute() or self.binary.name.casefold() != 'cua-driver.exe'
                or self.binary.is_symlink() or not self.binary.is_file()
                or not re.fullmatch('[a-fA-F0-9]{64}', self.sha256)
                or not re.fullmatch(r'\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?', self.version)):
            raise ValueError('CUA_NOT_CONFIGURED: trusted executable, SHA-256 and version required')
        h = hashlib.sha256()
        with self.binary.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(chunk)
        if h.hexdigest() != self.sha256.lower():
            raise ValueError('CUA_BINARY_CHANGED')

    @staticmethod
    def _policy(hwnd, pid):
        if any(type(n) is not int or n <= 0 for n in (hwnd, pid)):
            raise ValueError('Exact window identity required')
        return ('allow:\n  rules:\n'
                f'    - tool: get_window_state\n      constraints:\n        pid: {{ allowed: [{pid}] }}\n'
                f'        window_id: {{ allowed: [{hwnd}] }}\n'
                '        include_screenshot: { allowed: [false] }\n'
                '    - tool: click\n      constraints:\n'
                f'        pid: {{ allowed: [{pid}] }}\n        window_id: {{ allowed: [{hwnd}] }}\n'
                '        delivery_mode: { allowed: [background] }\n')

    @staticmethod
    def _center(row):
        frame = row.get('frame') if isinstance(row, dict) else None
        if not isinstance(frame, dict):
            return None
        for xk, yk, wk, hk in (('x', 'y', 'width', 'height'), ('left', 'top', 'width', 'height'), ('x', 'y', 'w', 'h')):
            vals = [frame.get(k) for k in (xk, yk, wk, hk)]
            if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
                return {'x': round(float(vals[0]) + float(vals[2]) / 2.0, 2),
                        'y': round(float(vals[1]) + float(vals[3]) / 2.0, 2)}
        return None

    def invoke(self, *, hwnd, pid, control_id, postcondition, operation_key, validate, cancelled):
        """Resolve a unique automation ID, invoke once, and independently read the expected result."""
        self.verify()
        if not isinstance(control_id, str) or not 1 <= len(control_id) <= 160:
            raise ValueError('Invalid control automation ID')
        if (not isinstance(postcondition, dict) or set(postcondition) != {'automation_id', 'field', 'equals'}
                or postcondition['field'] not in ('value', 'label')
                or not isinstance(postcondition['automation_id'], str) or not 1 <= len(postcondition['automation_id']) <= 160
                or not isinstance(postcondition['equals'], str) or len(postcondition['equals']) > 512):
            raise ValueError('A bounded observable postcondition is required')
        policy = self._policy(hwnd, pid)
        with tempfile.TemporaryDirectory(prefix='axx-cua-') as tmp:
            path = Path(tmp) / 'policy.yaml'
            path.write_text(policy, encoding='utf-8')
            config = checked_config({'name': 'AXX Cua background', 'context': 'leased window',
                'transport': 'stdio', 'command': str(self.binary),
                'args': ['mcp', '--direct', '--text-only'],
                'env': {'CUA_DRIVER_POLICY_FILE': str(path), 'CUA_TELEMETRY': '0', 'DO_NOT_TRACK': '1',
                        'LOCALAPPDATA': tmp, 'APPDATA': tmp}})
            transport = Transport(config, cancelled, call_timeout=15)
            sent = False
            try:
                if transport.ready.get('protocol') != '2025-06-18' or transport.ready.get('server', {}).get('version') != self.version:
                    raise ValueError('CUA_PROTOCOL_CHANGED')
                catalog = transport.request('tools/list', cancelled).get('tools', [])
                schemas = {tool['name']: tool.get('inputSchema', {}).get('properties', {}) for tool in catalog}
                required = {'get_window_state': {'pid', 'window_id', 'include_screenshot', 'include_accessibility_tree', 'tree_format'},
                            'click': {'pid', 'window_id', 'element_token', 'delivery_mode'}}
                if any(not keys <= schemas.get(name, {}).keys() for name, keys in required.items()):
                    raise ValueError('CUA_SCHEMA_CHANGED')
                def snapshot():
                    validate()
                    result = transport.request('tools/call', cancelled, name='get_window_state', arguments={
                        'pid': pid, 'window_id': hwnd, 'include_screenshot': False,
                        'include_accessibility_tree': True, 'tree_format': 'elements', 'max_elements': 250,
                        'max_depth': 16, 'timeout_ms': 3000})
                    data = result.get('structuredContent') or {}
                    if result.get('isError') or data.get('pid') != pid or data.get('window_id') != hwnd:
                        raise ValueError('CUA_WINDOW_CHANGED')
                    elements = data.get('elements')
                    if not isinstance(elements, list):
                        raise ValueError('CUA_TREE_UNAVAILABLE')
                    return elements
                def element(rows, aid):
                    matches = [r for r in rows if isinstance(r, dict) and r.get('automation_id') == aid
                               and not r.get('is_password')]
                    if len(matches) != 1:
                        raise ValueError('CUA_CONTROL_AMBIGUOUS')
                    return matches[0]
                rows = snapshot()
                target = element(rows, control_id)
                token = target.get('element_token')
                if (target.get('enabled') is False or not {'invoke', 'press'}.intersection(target.get('actions') or [])
                        or not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}:\d{1,8}', token)):
                    raise ValueError('CUA_INVOKE_UNSUPPORTED')
                before = element(rows, postcondition['automation_id']).get(postcondition['field'])
                position = self._center(target)
                if before == postcondition['equals']:
                    return {'status': 'already_satisfied', 'executed': False, 'verified': True,
                            **({'position': position} if position else {})}
                validate()
                with self.lock:
                    if len(self.dispatched) >= 4096:
                        raise ValueError('CUA_OPERATION_HISTORY_FULL')
                    if operation_key in self.dispatched:
                        return {'status': 'uncertain', 'executed': False, 'verified': False, 'reason': 'operation_already_dispatched'}
                    self.dispatched.add(operation_key)
                sent = True
                response = transport.request('tools/call', cancelled, name='click', arguments={
                    'pid': pid, 'window_id': hwnd, 'element_token': token, 'delivery_mode': 'background'})
                if response.get('isError'):
                    return {'status': 'uncertain', 'executed': True, 'verified': False,
                            **({'position': position} if position else {})}
                after = element(snapshot(), postcondition['automation_id']).get(postcondition['field'])
                return {'status': 'confirmed' if after == postcondition['equals'] else 'uncertain',
                        'executed': True, 'verified': after == postcondition['equals'],
                        **({'position': position} if position else {})}
            except Exception:
                if sent:
                    return {'status': 'uncertain', 'executed': True, 'verified': False}
                raise
            finally:
                transport.close()
