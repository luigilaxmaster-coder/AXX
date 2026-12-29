"""Official Antigravity CLI/ACP Adapter for AXX (zero credential extraction, zero quota evasion).

Allows AXX — strictly within owner authorization and file-conflict coordination — to:
- Detect installed `agy.exe` CLI capabilities and running Antigravity processes
- List conversations, models, agents, and MCP servers via read-only official subcommands
- Identify active project branch/worktree/dirty files
- Refuse conflicting edits when another agent (Claude, Codex, Antigravity) owns target files
- Prepare structured delegation plans and execute authorized `agy -p --output-format json` tasks
- Retrieve non-secret markdown/report artifacts safely from the Antigravity brain directory
- Provide a UIA fallback observation spec when CLI is unavailable
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any

_SAFE_CONV_ID_RE = re.compile(r'^[A-Za-z0-9._-]{1,128}$')
_SAFE_MODES = frozenset({'plan', 'accept-edits', 'auto'})
_SECRET_ENV_RE = re.compile(r'(^AXX_API_|API_?KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|COOKIE)', re.I)


def _find_agy_binary() -> str | None:
    found = shutil.which('agy') or shutil.which('agy.exe')
    if found:
        return found
    local = os.environ.get('LOCALAPPDATA') or ''
    if local:
        candidate = Path(local) / 'agy' / 'bin' / 'agy.exe'
        if candidate.is_file():
            return str(candidate)
    return None


def _clean_env() -> dict[str, str]:
    """Strip AXX API keys/tokens before launching external agent subprocesses."""
    return {k: v for k, v in os.environ.items() if not _SECRET_ENV_RE.search(k)}


def _running_agent_processes() -> dict[str, list[int]]:
    agents: dict[str, list[int]] = {'claude': [], 'codex': [], 'antigravity': []}
    try:
        import psutil  # type: ignore
        for proc in psutil.process_iter(['pid', 'name']):
            name = str((proc.info or {}).get('name') or '').lower()
            pid = int((proc.info or {}).get('pid') or 0)
            if pid <= 0:
                continue
            if 'claude' in name:
                agents['claude'].append(pid)
            elif 'codex' in name:
                agents['codex'].append(pid)
            elif name in ('agy.exe', 'antigravity.exe') or name.startswith('antigravity'):
                agents['antigravity'].append(pid)
    except Exception:
        pass
    return agents


class AntigravityAdapter:
    """Bounded, policy-guarded bridge to the official Antigravity (`agy`) CLI."""

    def __init__(self, binary_path: str | None = None, *, brain_root: Path | None = None):
        self._explicit_binary = binary_path
        self.brain_root = brain_root or (Path.home() / '.gemini' / 'antigravity' / 'brain')

    def binary(self) -> str | None:
        if self._explicit_binary:
            return self._explicit_binary if Path(self._explicit_binary).is_file() else None
        return _find_agy_binary()

    def _run_cli(self, args: list[str], *, timeout: float = 12.0, cwd: str | None = None) -> dict[str, Any]:
        exe = self.binary()
        if not exe:
            return {'ok': False, 'error': 'AGY_CLI_NOT_FOUND', 'stdout': '', 'stderr': '', 'returncode': -1}
        t0 = time.perf_counter()
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        try:
            completed = subprocess.run(
                [exe, *args],
                cwd=cwd,
                env=_clean_env(),
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout,
                creationflags=flags,
            )
            return {
                'ok': completed.returncode == 0,
                'returncode': completed.returncode,
                'stdout': completed.stdout[:200_000],
                'stderr': completed.stderr[:16_000],
                'latency_ms': round((time.perf_counter() - t0) * 1000.0, 1),
            }
        except subprocess.TimeoutExpired:
            return {
                'ok': False,
                'error': 'TIMEOUT',
                'returncode': -2,
                'stdout': '',
                'stderr': f'agy timed out after {timeout}s',
                'latency_ms': round((time.perf_counter() - t0) * 1000.0, 1),
            }
        except OSError as exc:
            return {
                'ok': False,
                'error': type(exc).__name__,
                'returncode': -3,
                'stdout': '',
                'stderr': str(exc)[:500],
                'latency_ms': round((time.perf_counter() - t0) * 1000.0, 1),
            }

    def detect(self, *, probe_version: bool = False) -> dict[str, Any]:
        exe = self.binary()
        procs = _running_agent_processes()
        version = None
        if exe and probe_version:
            res = self._run_cli(['--version'], timeout=5.0)
            if res['ok']:
                version = (res['stdout'] or res['stderr']).strip().splitlines()[0][:120] if (res['stdout'] or res['stderr']).strip() else None
        return {
            'installed': bool(exe),
            'binary_path': exe,
            'version': version,
            'status': 'INSTALLED_LOCAL' if exe else 'NOT_INSTALLED',
            'interfaces': {
                'cli_print_json': bool(exe),
                'cli_stream_json': bool(exe),
                'acp_stdio_server': bool(exe),
                'conversations': bool(exe),
                'models': bool(exe),
                'agents': bool(exe),
                'mcp': bool(exe),
                'plugins': bool(exe),
                'uia_fallback': os.name == 'nt',
            },
            'active_processes': procs,
            'credential_extraction': False,
            'quota_evasion': False,
        }

    def list_conversations(self, *, timeout: float = 10.0) -> dict[str, Any]:
        res = self._run_cli(['conversations', 'list'], timeout=timeout)
        return {'ok': res['ok'], 'output': res['stdout'].strip(), 'error': res.get('error') or (res['stderr'].strip() if not res['ok'] else None), 'latency_ms': res.get('latency_ms')}

    def list_models(self, *, timeout: float = 10.0) -> dict[str, Any]:
        res = self._run_cli(['models'], timeout=timeout)
        lines = [ln.strip() for ln in (res['stdout'] or '').splitlines() if ln.strip()]
        return {'ok': res['ok'], 'models': lines[:100], 'error': res.get('error') or (res['stderr'].strip() if not res['ok'] else None), 'latency_ms': res.get('latency_ms')}

    def list_agents(self, *, timeout: float = 10.0) -> dict[str, Any]:
        res = self._run_cli(['agents'], timeout=timeout)
        lines = [ln.strip() for ln in (res['stdout'] or '').splitlines() if ln.strip()]
        return {'ok': res['ok'], 'agents': lines[:100], 'error': res.get('error') or (res['stderr'].strip() if not res['ok'] else None), 'latency_ms': res.get('latency_ms')}

    def list_mcp_servers(self, *, timeout: float = 10.0) -> dict[str, Any]:
        res = self._run_cli(['mcp', 'list'], timeout=timeout)
        return {'ok': res['ok'], 'output': res['stdout'].strip(), 'error': res.get('error') or (res['stderr'].strip() if not res['ok'] else None), 'latency_ms': res.get('latency_ms')}

    def identify_active_project(self, workspace_path: str | Path) -> dict[str, Any]:
        root = Path(workspace_path).resolve()
        if not root.is_dir():
            return {'exists': False, 'path': str(root), 'is_git': False}
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0

        def _git(*args: str) -> str:
            try:
                out = subprocess.run(
                    ['git', '-C', str(root), *args],
                    capture_output=True, text=True, encoding='utf-8', errors='replace',
                    timeout=5.0, creationflags=flags,
                )
                return out.stdout.strip() if out.returncode == 0 else ''
            except Exception:
                return ''

        branch = _git('rev-parse', '--abbrev-ref', 'HEAD')
        head = _git('rev-parse', '--short', 'HEAD')
        dirty_raw = _git('status', '--porcelain')
        dirty_files = [ln[3:].strip() for ln in dirty_raw.splitlines() if len(ln) >= 4]
        worktrees_raw = _git('worktree', 'list', '--porcelain')
        worktrees = [ln.split(' ', 1)[1].strip() for ln in worktrees_raw.splitlines() if ln.startswith('worktree ')]
        return {
            'exists': True,
            'path': str(root),
            'is_git': bool(branch or head),
            'branch': branch or None,
            'head': head or None,
            'dirty_files': dirty_files[:200],
            'dirty_count': len(dirty_files),
            'worktrees': worktrees[:60],
        }

    def check_workspace_conflict(
        self,
        target_path: str | Path,
        target_files: list[str] | None = None,
        *,
        other_worktrees: list[str] | None = None,
    ) -> dict[str, Any]:
        """Mandatory coordination guard before delegating file edits to Antigravity."""
        proj = self.identify_active_project(target_path)
        procs = _running_agent_processes()
        wanted = {str(f).replace('\\', '/').lstrip('./').lower() for f in (target_files or []) if str(f).strip()}
        dirty_norm = {f.replace('\\', '/').lstrip('./').lower() for f in proj.get('dirty_files', [])}
        overlapping_dirty = sorted(wanted & dirty_norm) if wanted else []

        other_agent_running = bool(procs.get('claude') or procs.get('codex'))
        conflict = bool(overlapping_dirty)
        warnings: list[str] = []
        if proj.get('dirty_count', 0) > 0 and not wanted:
            warnings.append(f'El directorio objetivo tiene {proj["dirty_count"]} archivos con cambios locales sin confirmar.')
        if overlapping_dirty:
            warnings.append('Conflicto directo: archivos solicitados ya tienen cambios locales activos.')
        if other_agent_running:
            warnings.append(
                'Hay procesos de otros agentes activos (Claude/Codex); usar un worktree aislado y asignación exclusiva de archivos.'
            )
        if other_worktrees:
            norm_target = str(Path(target_path).resolve()).lower()
            for wt in other_worktrees:
                if str(Path(wt).resolve()).lower() == norm_target:
                    conflict = True
                    warnings.append(f'El worktree {wt} está asignado a otro agente.')

        return {
            'safe_to_delegate': not conflict,
            'conflict': conflict,
            'overlapping_dirty_files': overlapping_dirty,
            'dirty_count': proj.get('dirty_count', 0),
            'branch': proj.get('branch'),
            'active_agents': procs,
            'warnings': warnings,
            'recommendation': 'USE_ISOLATED_WORKTREE_AND_EXPLICIT_FILE_OWNERSHIP' if (conflict or other_agent_running) else 'OK',
        }

    def prepare_instruction(
        self,
        prompt: str,
        project_dir: str | Path,
        *,
        mode: str = 'plan',
        files: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_prompt = str(prompt or '').strip()
        if not clean_prompt or len(clean_prompt) > 16_000:
            raise ValueError('Prompt inválido (vacío o > 16 KB).')
        if mode not in _SAFE_MODES:
            raise ValueError(f'Modo no permitido: {mode!r}. Usa {sorted(_SAFE_MODES)}.')
        conflict = self.check_workspace_conflict(project_dir, files)
        return {
            'ready': bool(self.binary()) and conflict['safe_to_delegate'],
            'requires_authorization': True,
            'authorized': False,
            'project_dir': str(Path(project_dir).resolve()),
            'mode': mode,
            'target_files': list(files or []),
            'prompt_preview': clean_prompt[:300],
            'cli_args_preview': ['-p', '<prompt>', '--output-format', 'json', '--mode', mode, '--add-dir', str(Path(project_dir).resolve())],
            'conflict_check': conflict,
            'env_policy': 'stripped_secrets_no_axx_api_keys',
        }

    def delegate_task(
        self,
        prompt: str,
        project_dir: str | Path,
        *,
        mode: str = 'plan',
        files: list[str] | None = None,
        timeout: float = 60.0,
        authorized: bool = False,
        conflict_check: bool = True,
    ) -> dict[str, Any]:
        """Run an authorized non-interactive Antigravity task with clean env & conflict check."""
        if authorized is not True:
            raise PermissionError('Delegar tareas a Antigravity requiere autorización explícita del propietario.')
        plan = self.prepare_instruction(prompt, project_dir, mode=mode, files=files)
        if conflict_check and plan['conflict_check']['conflict']:
            return {
                'ok': False,
                'status': 'BLOCKED_FILE_CONFLICT',
                'conflict_check': plan['conflict_check'],
                'executed': False,
            }
        exe = self.binary()
        if not exe:
            return {'ok': False, 'status': 'AGY_CLI_NOT_FOUND', 'executed': False}
        args = [
            '-p', str(prompt).strip(),
            '--output-format', 'json',
            '--mode', mode,
            '--add-dir', str(Path(project_dir).resolve()),
        ]
        res = self._run_cli(args, timeout=max(5.0, min(300.0, float(timeout))), cwd=str(Path(project_dir).resolve()))
        parsed = None
        if res['stdout'].strip():
            try:
                parsed = json.loads(res['stdout'])
            except ValueError:
                parsed = None
        return {
            'ok': res['ok'],
            'status': 'COMPLETED' if res['ok'] else (res.get('error') or 'FAILED'),
            'executed': True,
            'returncode': res['returncode'],
            'latency_ms': res.get('latency_ms'),
            'result': parsed,
            'raw_preview': res['stdout'][:2000] if parsed is None else None,
            'stderr_preview': res['stderr'][:1000] if res['stderr'] else None,
        }

    def retrieve_artifacts(self, conversation_id: str) -> dict[str, Any]:
        """Read-only listing of non-secret artifacts inside a specific brain directory."""
        cid = str(conversation_id or '').strip()
        if not _SAFE_CONV_ID_RE.match(cid):
            raise ValueError('conversation_id inválido.')
        root = self.brain_root.resolve()
        target = (root / cid).resolve()
        if root not in target.parents:
            raise PermissionError('Ruta de artefactos fuera del directorio permitido.')
        if not target.is_dir():
            return {'conversation_id': cid, 'exists': False, 'artifacts': []}
        artifacts: list[dict[str, Any]] = []
        for entry in sorted(target.iterdir()):
            if entry.name.startswith('.'):
                continue
            if entry.is_file() and entry.suffix.lower() in ('.md', '.json', '.txt', '.png', '.jpg', '.webp'):
                stat = entry.stat()
                artifacts.append({
                    'name': entry.name,
                    'path': str(entry),
                    'size_bytes': stat.st_size,
                    'modified_at': stat.st_mtime,
                })
            if len(artifacts) >= 100:
                break
        return {'conversation_id': cid, 'exists': True, 'artifacts': artifacts}

    @staticmethod
    def uia_fallback_spec() -> dict[str, Any]:
        """Structured fallback contract when observing Antigravity GUI via UIA/CUA."""
        return {
            'mode': 'uia_observation_fallback',
            'window_titles': ['Antigravity', 'agy'],
            'process_names': ['Antigravity.exe', 'agy.exe'],
            'require_non_occluded_capture': True,
            'never_click_on_unverified_capture': True,
            'preferred_interface': 'agy_cli_or_acp',
            'credential_extraction_allowed': False,
        }
