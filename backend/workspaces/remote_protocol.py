"""Authenticated Mobile/Remote Continuity Protocol with Scope Intersection Guard (PR-19 / E2E-08 / MOBILE-01 / SEC-01).

Enforces Invariants:
- I-09 / MOBILE-01: Preserves all existing /v1 mobile companion routes, pairing state, and tokens.
- E2E-08: A paired mobile companion or remote worker node can monitor PC runs and resolve approval cards
  ONLY within the intersection of (device_granted_scopes & agent_allowed_scopes); any attempt to escalate
  scopes or invoke host_admin/ungranted tools from a mobile companion is rejected.
- SEC-01: Device tokens are verified in constant time via hmac.compare_digest.
"""
from __future__ import annotations

import hmac
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class RemoteAuthenticationError(PermissionError):
    """Raised when a remote worker or mobile companion presents an invalid or unpaired token (SEC-01)."""


class RemoteScopeEscalationError(PermissionError):
    """Raised when a mobile companion or remote worker requests an action outside its granted scopes (E2E-08)."""


class RemoteWorkerContinuityService:
    """Manages Mobile <-> PC & peer mesh continuity, persistent pairing, heartbeats, and split-brain fencing."""

    def __init__(self, state_path: str | Path | None = None):
        self.paired_devices: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._db: sqlite3.Connection | None = None
        if state_path is not None:
            self._db = sqlite3.connect(str(state_path), timeout=10.0, check_same_thread=False, cached_statements=0)
            self._db.row_factory = sqlite3.Row
            with self._db:
                self._db.execute('''
                    CREATE TABLE IF NOT EXISTS nexus_mesh_devices (
                        device_id TEXT PRIMARY KEY,
                        device_token TEXT NOT NULL,
                        granted_scopes_json TEXT NOT NULL,
                        device_kind TEXT NOT NULL,
                        epoch INTEGER NOT NULL DEFAULT 1,
                        fenced INTEGER NOT NULL DEFAULT 0,
                        last_heartbeat REAL,
                        meta_json TEXT NOT NULL DEFAULT '{}'
                    )
                ''')
                for r in self._db.execute('SELECT * FROM nexus_mesh_devices').fetchall():
                    self.paired_devices[r['device_id']] = {
                        'device_id': r['device_id'],
                        'device_token': r['device_token'],
                        'granted_scopes': set(json.loads(r['granted_scopes_json'])),
                        'device_kind': r['device_kind'],
                        'epoch': int(r['epoch']),
                        'fenced': bool(r['fenced']),
                        'last_heartbeat': r['last_heartbeat'],
                    }

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def register_paired_device(
        self,
        *,
        device_id: str,
        device_token: str,
        granted_scopes: list[str] | set[str],
        device_kind: str = 'android_companion',
    ) -> dict[str, Any]:
        if not device_id or not device_token or len(device_token) < 12:
            raise ValueError('device_id and a strong device_token (>=12 chars) are required')
        with self._lock:
            prev_epoch = int(self.paired_devices.get(device_id, {}).get('epoch', 0)) + 1
            entry = {
                'device_id': device_id,
                'device_token': device_token,
                'granted_scopes': set(granted_scopes),
                'device_kind': device_kind,
                'epoch': prev_epoch,
                'fenced': False,
                'last_heartbeat': time.time(),
            }
            self.paired_devices[device_id] = entry
            if self._db is not None:
                with self._db:
                    self._db.execute(
                        '''INSERT INTO nexus_mesh_devices (device_id, device_token, granted_scopes_json, device_kind, epoch, fenced, last_heartbeat)
                           VALUES (?, ?, ?, ?, ?, 0, ?)
                           ON CONFLICT(device_id) DO UPDATE SET
                           device_token=excluded.device_token, granted_scopes_json=excluded.granted_scopes_json,
                           device_kind=excluded.device_kind, epoch=excluded.epoch, fenced=0, last_heartbeat=excluded.last_heartbeat''',
                        (device_id, device_token, json.dumps(sorted(entry['granted_scopes'])), device_kind, prev_epoch, entry['last_heartbeat']),
                    )
        return {
            'device_id': device_id,
            'granted_scopes': sorted(entry['granted_scopes']),
            'device_kind': device_kind,
            'epoch': prev_epoch,
        }

    def heartbeat(self, *, device_id: str, presented_token: str | None, epoch: int | None = None, telemetry: dict[str, Any] | None = None) -> dict[str, Any]:
        dev = self.authenticate_device(device_id, presented_token)
        if dev.get('fenced'):
            raise RemoteScopeEscalationError(f'Device {device_id!r} is fenced due to split-brain epoch conflict')
        if epoch is not None and int(epoch) != int(dev.get('epoch', 1)):
            raise RemoteScopeEscalationError(f'Stale mesh epoch for {device_id!r}: {epoch} != {dev.get("epoch", 1)}')
        now = time.time()
        dev['last_heartbeat'] = now
        if self._db is not None:
            with self._db:
                self._db.execute(
                    'UPDATE nexus_mesh_devices SET last_heartbeat=?, meta_json=? WHERE device_id=?',
                    (now, json.dumps(telemetry or {}), device_id),
                )
        return {'device_id': device_id, 'epoch': dev.get('epoch', 1), 'fenced': False, 'last_heartbeat': now}

    def fence_device(self, device_id: str, *, reason: str = 'split_brain_partition') -> dict[str, Any]:
        with self._lock:
            if device_id not in self.paired_devices:
                raise KeyError(f'Unknown mesh device: {device_id!r}')
            self.paired_devices[device_id]['fenced'] = True
            self.paired_devices[device_id]['epoch'] = int(self.paired_devices[device_id].get('epoch', 1)) + 1
            if self._db is not None:
                with self._db:
                    self._db.execute('UPDATE nexus_mesh_devices SET fenced=1, epoch=? WHERE device_id=?', (self.paired_devices[device_id]['epoch'], device_id))
        return {'device_id': device_id, 'fenced': True, 'epoch': self.paired_devices[device_id]['epoch'], 'reason': reason}

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    'device_id': d['device_id'],
                    'device_kind': d['device_kind'],
                    'granted_scopes': sorted(d['granted_scopes']),
                    'epoch': d.get('epoch', 1),
                    'fenced': bool(d.get('fenced', False)),
                    'last_heartbeat': d.get('last_heartbeat'),
                }
                for d in self.paired_devices.values()
            ]

    def authorize_paired_space_host(self, device_id: str, epoch: int) -> dict[str, Any]:
        """Authorize an outbound host selected locally. Transport must authenticate its pinned key."""
        with self._lock:
            device = self.paired_devices.get(device_id)
            if (not device or device['device_kind'] != 'remote_worker' or device['fenced']
                    or type(epoch) is not int or epoch != device['epoch']
                    or 'spaces.desktop' not in device['granted_scopes']):
                raise RemoteScopeEscalationError('Remote Space host is unpaired, fenced, or lacks its scope')
            return {'device_id':device_id, 'epoch':epoch, 'scope':'spaces.desktop'}

    def authenticate_device(self, device_id: str, presented_token: str | None) -> dict[str, Any]:
        if not presented_token or device_id not in self.paired_devices:
            raise RemoteAuthenticationError(f'Unauthenticated or unknown remote device: {device_id!r}')
        device = self.paired_devices[device_id]
        if not hmac.compare_digest(device['device_token'].encode('utf-8'), str(presented_token).encode('utf-8')):
            raise RemoteAuthenticationError(f'Invalid device token for {device_id!r}')
        return device

    def authorize_remote_command(
        self,
        *,
        device_id: str,
        presented_token: str | None,
        required_scope: str,
        agent_allowed_scopes: set[str] | list[str],
    ) -> dict[str, Any]:
        """Verify device token and enforce strict intersection (device_scopes & agent_scopes) (E2E-08)."""
        device = self.authenticate_device(device_id, presented_token)
        if device.get('fenced'):
            raise RemoteScopeEscalationError(f'Device {device_id!r} is fenced due to split-brain epoch conflict')
        agent_set = set(agent_allowed_scopes)
        effective_scopes = device['granted_scopes'] & agent_set

        if required_scope not in device['granted_scopes']:
            raise RemoteScopeEscalationError(
                f'Mobile/remote device {device_id!r} lacks scope {required_scope!r} '
                f"(device_scopes={sorted(device['granted_scopes'])})"
            )
        if required_scope not in agent_set:
            raise RemoteScopeEscalationError(
                f'Target PC agent lacks scope {required_scope!r}; remote device cannot escalate agent privileges (E2E-08)'
            )

        return {
            'authorized': True,
            'device_id': device_id,
            'required_scope': required_scope,
            'effective_scopes': sorted(effective_scopes),
        }

    def resolve_approval_from_mobile(
        self,
        *,
        device_id: str,
        presented_token: str | None,
        orchestrator,
        operation_id: str,
        approved: bool,
    ) -> dict[str, Any]:
        """Allow a paired mobile device with 'companion.approvals' scope to resolve a pending PC approval card (E2E-08)."""
        device = self.authenticate_device(device_id, presented_token)
        if device.get('fenced'):
            raise RemoteScopeEscalationError(f'Device {device_id!r} is fenced due to split-brain epoch conflict')
        if 'companion.approvals' not in device['granted_scopes']:
            raise RemoteScopeEscalationError(
                f'Device {device_id!r} does not have companion.approvals scope to resolve PC approval cards'
            )
        return orchestrator.resolve_human_approval(
            operation_id=operation_id,
            approved=approved,
            actor=f'mobile:{device_id}',
        )
