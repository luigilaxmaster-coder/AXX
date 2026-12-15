"""Optional pinned CUA observation through AXX's existing MCP transport.

This adapter advertises one window-scoped read tool under a process-level CUA
deny-by-default policy. It cannot activate generic MCP input tools or own input.
The native AXX capture path still hashes/discards the authorized window image.
"""
from __future__ import annotations
import hashlib
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile
import uuid
from backend.mcp_host.client_manager import Transport, checked_config
from backend.mcp_host.catalog import digest

VERSION = '0.70.2'
SOURCE_COMMIT = 'fda4b45cea904416843d65266e83f82dcabd43ce'
SCHEMA_SHA256 = '84076fbe0d30945eec9eef8854d017a8d78dac5e598b53524c3f05dc388c1011'
BINARIES = {
    'cua-driver.exe': '4187f16ab7e6cd3309261a29915fd0be2ab3ac550b863212b7b175bb6e33ba78',
    'cua-driver-uia.exe': 'a4d4bfaa667069bc2820be6d6f1ab24ace06ca0da6ea1fb38942915459df53c4',
    'cua_driver_sdk.dll': '2f76f82fe8ad645c89cf05b00ebd42ad72a9b91996deae1d3a074a1f60f6c6ec',
}


class CuaReader:
    def __init__(self, binary, storage_dir):
        self.binary = Path(binary).resolve() if binary else None
        self.root = Path(storage_dir) / 'cua-read'

    def verify(self):
        if os.name != 'nt' or self.binary is None or self.binary.name != 'cua-driver.exe':
            raise ValueError('CUA_READER_UNAVAILABLE: select the pinned Windows Driver explicitly')
        for name, expected in BINARIES.items():
            path = self.binary.parent / name
            if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError('CUA_BINARY_REVISION_CHANGED: pinned Driver/helper hashes do not match')

    def status(self):
        try: self.verify(); available = True
        except (ValueError, OSError): available = False
        return {'available': available, 'version': VERSION, 'source_commit': SOURCE_COMMIT,
                'mode': 'scoped_accessibility_read_only', 'input_allowed': False, 'process_lifecycle': 'per_observation'}

    @staticmethod
    def visible_bounds(window_id, fallback):
        # CUA uses DWM extended frames; AXX captures GetWindowRect including the
        # invisible resize border. Both are physical desktop pixels, not offsets.
        rect = wintypes.RECT()
        dwm = ctypes.WinDLL('dwmapi')
        get = dwm.DwmGetWindowAttribute
        get.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        get.restype = ctypes.c_long
        if get(wintypes.HWND(window_id), 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
            return fallback
        return {'x': rect.left, 'y': rect.top, 'width': rect.right - rect.left, 'height': rect.bottom - rect.top}

    @staticmethod
    def policy(window_id, pid):
        if any(type(v) is not int or v <= 0 for v in (window_id, pid)): raise ValueError('Exact native identity required')
        return ('allow:\n  rules:\n    - tool: get_window_state\n      constraints:\n'
            f'        pid: {{ allowed: [{pid}] }}\n        window_id: {{ allowed: [{window_id}] }}\n'
            '        include_screenshot: { allowed: [false] }\n'
            '        include_accessibility_tree: { allowed: [true] }\n'
            '        tree_format: { allowed: [elements] }\n'
            '        max_elements: { min: 1, max: 128 }\n        max_depth: { min: 1, max: 16 }\n'
            '        timeout_ms: { min: 1, max: 3000 }\n'
            '        screenshot_out_file: { optional: true, allowed: [] }\n'
            '        session: { optional: true, allowed: [] }\n')

    def read(self, grant):
        self.verify()
        self.root.mkdir(parents=True, exist_ok=True)
        cancelled = grant['cancel']
        with tempfile.TemporaryDirectory(prefix='session-', dir=self.root) as temporary:
            directory = Path(temporary); policy = directory / 'scope.yaml'
            policy.write_text(self.policy(grant['window_id'], grant['pid']), encoding='utf-8')
            config = checked_config({'name': 'AXX Sentinel CUA', 'context': 'one authorized window',
                'transport': 'stdio', 'command': str(self.binary), 'args': ['mcp', '--direct', '--no-overlay', '--text-only'],
                'env': {'DO_NOT_TRACK': '1', 'CUA_TELEMETRY': '0', 'CUA_DRIVER_POLICY_FILE': str(policy),
                        'LOCALAPPDATA': str(directory), 'APPDATA': str(directory)}})
            transport = Transport(config, cancelled, call_timeout=15)
            try:
                ready = transport.ready
                if ready.get('server', {}).get('version') != VERSION or ready.get('protocol') != '2025-06-18':
                    raise ValueError('CUA_PROTOCOL_REVISION_CHANGED')
                catalog = transport.request('tools/list', cancelled)
                tools = catalog.get('tools', [])
                if len(tools) != 1 or tools[0].get('name') != 'get_window_state' or digest(tools[0]['inputSchema']) != SCHEMA_SHA256:
                    raise ValueError('CUA_TOOL_SCHEMA_CHANGED: do not widen the MCP catalog')
                # Fixed local arguments: the remote session regex is never executed
                # by AXX's generic schema validator or imported into CommandService.
                arguments = {'window_id': grant['window_id'], 'pid': grant['pid'], 'include_screenshot': False,
                    'include_accessibility_tree': True, 'tree_format': 'elements', 'max_elements': 128, 'max_depth': 16, 'timeout_ms': 3000}
                result = transport.request('tools/call', cancelled, name='get_window_state', arguments=arguments)
                if result.get('isError') or any(block.get('type') == 'image' for block in result.get('content', [])):
                    raise ValueError('CUA_READ_UNAVAILABLE: no fallback or image egress')
                data = result.get('structuredContent')
                if (not isinstance(data, dict) or data.get('window_id') != grant['window_id'] or data.get('pid') != grant['pid']
                        or not isinstance(data.get('elements'), list) or len(data['elements']) > 128):
                    raise ValueError('CUA_SOURCE_IDENTITY_CHANGED')
                if cancelled.is_set(): raise ValueError('CUA_READ_REVOKED')
                return data
            finally: transport.close()

    def observe(self, grant):
        from backend.actions import windows_automation as uia
        from backend import computer_vision
        event = grant['cancel']
        if uia.process_started(grant['pid']) != grant['birth']: raise ValueError('CUA process identity changed')
        before = uia.observe_geometry(grant['window_id'])
        visible_before = self.visible_bounds(grant['window_id'], before['window_bounds'])
        data = self.read(grant)
        after = uia.observe_geometry(grant['window_id'])
        visible_after = self.visible_bounds(grant['window_id'], after['window_bounds'])
        if (before['window_bounds'] != after['window_bounds'] or visible_before != visible_after
                or before.get('monitors') != after.get('monitors') or after.get('minimized')
                or data.get('window_bounds') != visible_after):
            raise ValueError('CUA_SOURCE_GEOMETRY_CHANGED: reobserve, never extrapolate')
        shot = computer_vision.capture(grant, after, event)
        if event.is_set() or uia.process_started(grant['pid']) != grant['birth']: raise ValueError('CUA_READ_REVOKED')
        controls, occurrences = [], {}
        rows = [*data['elements'], *data.get('observations', [])[:128]]
        for row in rows[:256]:
            if row.get('is_password'): continue
            role, label = str(row.get('role') or '')[:80], str(row.get('label') or '')[:256]
            signature = digest([role, label, row.get('automation_id'), row.get('parent_index')])
            occurrence = occurrences.get(signature, 0); occurrences[signature] = occurrence + 1
            frame = row.get('frame') or {}
            controls.append({'control_id': digest([signature, occurrence]), 'control_type': 'ControlType.' + role,
                'automation_id': str(row.get('automation_id') or '')[:160], 'name': label,
                'value': str(row.get('value') or '')[:512], 'text': '', 'enabled': row.get('enabled') is True,
                'bounds': {k: frame.get(v) for k, v in (('x', 'x'), ('y', 'y'), ('width', 'w'), ('height', 'h'))} if frame else None,
                'patterns': row.get('actions') or [], 'state': {'SelectionItem': row['selected']} if type(row.get('selected')) is bool else {},
                'read_only': 'set_value' not in row.get('actions', [])})
        return {'observation_id': uuid.uuid4().hex, 'window_id': grant['window_id'], 'pid': grant['pid'],
            'process_started': grant['birth'], 'title': str(data.get('window_title') or '')[:512],
            'process_name': str(data.get('app_name') or '')[:128], 'window_bounds': after['window_bounds'],
            'foreground_window_id': after['foreground_window_id'], 'controls': controls, 'image_sha256': shot['hash'],
            'monitors': after.get('monitors'),
            'truncated': data.get('elements_complete') is not True or bool(data.get('truncated')) or len(rows) > 256,
            'semantic_source': 'cua_driver_uia', 'identity_scope': 'semantic_signature_not_runtime_handle'}
