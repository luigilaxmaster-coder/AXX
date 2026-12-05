"""Official CLI transport adapters for Codex, Antigravity (agy headless), and Ollama Local.

Never automates private UIs, never bypasses provider limits, and never assumes
unverified account capabilities. Discovers real installed binaries and versions.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
from typing import Any


def _hidden_window_kwargs() -> dict[str, Any]:
    if os.name != 'nt':
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {'startupinfo': startupinfo, 'creationflags': subprocess.CREATE_NO_WINDOW}


def _probe_process(cmd: list[str]) -> subprocess.CompletedProcess:
    """Run a short, non-interactive health probe without a Windows console."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10, **_hidden_window_kwargs())


def _classify_cli_error(stderr: str, returncode: int) -> str:
    low = (stderr or '').lower()
    if any(k in low for k in ('quota', 'usage limit', 'limit reached', 'credit', 'insufficient_quota')):
        return 'QUOTA_EXHAUSTED'
    if any(k in low for k in ('429', 'rate limit', 'too many requests', 'retry after')):
        return 'RATE_LIMITED'
    if any(k in low for k in ('login', 'auth', 'unauthorized', '401', 'sign in', 'credentials')):
        return 'AUTH_REQUIRED'
    return 'INTERRUPTED' if returncode != 0 else 'AVAILABLE'


class CodexTransportAdapter:
    """Official Codex CLI (`codex exec`) discovery & execution adapter."""

    def __init__(self, binary_override: str | None = None):
        self.binary = binary_override or self._discover_binary()

    @staticmethod
    def _discover_binary() -> str | None:
        found = shutil.which('codex')
        if found:
            return found
        bundled = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'resources' / 'codex.exe'
        if bundled.is_file():
            return str(bundled)
        return None

    def probe(self) -> dict[str, Any]:
        if not self.binary:
            return {'agent_id': 'codex', 'state': 'OFFLINE', 'binary': None, 'version': None, 'capabilities': []}
        try:
            cmd = ['powershell', '-NoProfile', '-Command', f'& "{self.binary}" --version'] if self.binary.lower().endswith('.ps1') else [self.binary, '--version']
            proc = _probe_process(cmd)
            ver = (proc.stdout or proc.stderr).strip().splitlines()[0] if (proc.stdout or proc.stderr).strip() else None
            auth_cmd = ['powershell', '-NoProfile', '-Command', f'& "{self.binary}" login status'] if self.binary.lower().endswith('.ps1') else [self.binary, 'login', 'status']
            auth_proc = _probe_process(auth_cmd)
            auth_text = (auth_proc.stdout or auth_proc.stderr).strip()
            auth_ok = auth_proc.returncode == 0 and 'logged in' in auth_text.lower()
            state = 'AVAILABLE' if (proc.returncode == 0 and auth_ok) else ('AUTH_REQUIRED' if proc.returncode == 0 else _classify_cli_error(proc.stderr, proc.returncode))
            return {
                'agent_id': 'codex',
                'state': state,
                'binary': self.binary,
                'version': ver,
                'cli_installed': proc.returncode == 0,
                'auth_verified': auth_ok,
                'auth_detail': auth_text[:120],
                'capabilities': ['codex_exec', 'git_worktree', 'structured_output'],
            }
        except Exception as exc:
            return {'agent_id': 'codex', 'state': 'OFFLINE', 'binary': self.binary, 'error': str(exc)[:200], 'capabilities': []}

    def run_task(self, prompt: str, *, cwd: str | Path, timeout_s: float = 300.0) -> dict[str, Any]:
        if not self.binary:
            return {'ok': False, 'agent_state': 'OFFLINE', 'error': 'Codex CLI not installed'}
        cmd = (
            ['powershell', '-NoProfile', '-Command', f'& "{self.binary}" exec --json "{prompt}"']
            if self.binary.lower().endswith('.ps1')
            else [self.binary, 'exec', '--json', prompt]
        )
        try:
            proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_s, **_hidden_window_kwargs())
            if proc.returncode != 0:
                return {
                    'ok': False,
                    'agent_state': _classify_cli_error(proc.stderr, proc.returncode),
                    'returncode': proc.returncode,
                    'stderr': proc.stderr[-500:],
                }
            return {'ok': True, 'agent_state': 'AVAILABLE', 'stdout': proc.stdout[-4000:]}
        except subprocess.TimeoutExpired:
            return {'ok': False, 'agent_state': 'INTERRUPTED', 'error': 'Codex task timed out'}


class AntigravityTransportAdapter:
    """Official Antigravity CLI (`agy -p ... --output-format json`) headless adapter."""

    def __init__(self, binary_override: str | None = None):
        self.binary = binary_override or self._discover_binary()

    @staticmethod
    def _discover_binary() -> str | None:
        for name in ('agy', 'antigravity'):
            found = shutil.which(name)
            if found:
                return found
        default_exe = Path(os.environ.get('LOCALAPPDATA', '')) / 'agy' / 'bin' / 'agy.exe'
        if default_exe.is_file():
            return str(default_exe)
        return None

    def probe(self) -> dict[str, Any]:
        if not self.binary:
            return {'agent_id': 'antigravity', 'state': 'OFFLINE', 'binary': None, 'version': None, 'capabilities': []}
        try:
            proc = _probe_process([self.binary, '--version'])
            ver = (proc.stdout or proc.stderr).strip().splitlines()[0] if (proc.stdout or proc.stderr).strip() else None
            return {
                'agent_id': 'antigravity',
                'state': 'AVAILABLE' if proc.returncode == 0 else _classify_cli_error(proc.stderr, proc.returncode),
                'binary': self.binary,
                'version': ver,
                'capabilities': ['headless_print', 'output_json', 'stream_json', 'print_timeout'],
            }
        except Exception as exc:
            return {'agent_id': 'antigravity', 'state': 'OFFLINE', 'binary': self.binary, 'error': str(exc)[:200], 'capabilities': []}

    def run_task(self, prompt: str, *, cwd: str | Path, timeout_s: float = 300.0, mode: str = 'default') -> dict[str, Any]:
        if not self.binary:
            return {'ok': False, 'agent_state': 'OFFLINE', 'error': 'Antigravity CLI (agy) not installed'}
        cmd = [
            self.binary,
            '-p', prompt,
            '--output-format', 'json',
            '--print-timeout', f'{int(timeout_s)}s',
            '--mode', mode,
        ]
        try:
            proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_s + 15, **_hidden_window_kwargs())
            if proc.returncode != 0:
                return {
                    'ok': False,
                    'agent_state': _classify_cli_error(proc.stderr, proc.returncode),
                    'returncode': proc.returncode,
                    'stderr': proc.stderr[-500:],
                }
            parsed = None
            try:
                parsed = json.loads(proc.stdout)
            except Exception:
                pass
            return {'ok': True, 'agent_state': 'AVAILABLE', 'json': parsed, 'stdout': proc.stdout[-4000:]}
        except subprocess.TimeoutExpired:
            return {'ok': False, 'agent_state': 'INTERRUPTED', 'error': 'Antigravity headless task timed out'}


class OllamaLocalProbe:
    """Optional zero-token-cost local Ollama discovery (does not replace full coding agents)."""

    @staticmethod
    def probe(base_url: str = 'http://127.0.0.1:11434') -> dict[str, Any]:
        binary = shutil.which('ollama')
        models: list[str] = []
        daemon_running = False
        try:
            with urllib.request.urlopen(base_url.rstrip('/') + '/api/tags', timeout=2) as resp:
                data = json.loads(resp.read(256 * 1024).decode('utf-8'))
                models = [m.get('name') for m in data.get('models', []) if isinstance(m, dict) and m.get('name')]
                daemon_running = True
        except Exception:
            daemon_running = False
        return {
            'installed': bool(binary),
            'binary': binary,
            'daemon_running': daemon_running,
            'models': models,
            'note': 'Optional zero-token-cost local reasoning; small quantized models do not replace Codex/Claude/Antigravity.',
        }
