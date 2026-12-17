"""Isolated Background Browser Profile & Session Manager (PR-15 / PC-01 / E2E-03).

Enforces Invariants:
- E2E-03 / PC-01: Each background browser workspace uses an isolated, dedicated profile directory
  ('browser_profiles/<profile_id>') and NEVER attaches to the user's personal default Chrome/Edge/Brave
  profile or steals physical OS focus.
- PC-02: Every mutating browser action verifies its 'browser_profile' ResourceLease fencing_token.
"""

import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

from backend.workspaces.leases import ResourceLeaseManager

PROFILE_ID_RE = re.compile(r'^[A-Za-z0-9_.-]{1,120}$')
FORBIDDEN_PERSONAL_PATH_MARKERS = (
    'google/chrome/user data',
    'microsoft/edge/user data',
    'bravesoftware/brave-browser/user data',
    'mozilla/firefox/profiles',
)


class PersonalBrowserProfileBlockedError(PermissionError):
    """Raised when an agent or workspace attempts to attach to the user's personal browser profile (E2E-03)."""


def _is_link(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    if getattr(info, 'st_file_attributes', 0) & 0x400:
        return True
    try:
        return bool(path.is_junction())
    except (OSError, AttributeError):
        return False


class BrowserSessionManager:
    """Manages isolated background browser profiles and lease-fenced DOM operations (PC-01 / E2E-03)."""

    def __init__(self, lease_manager: ResourceLeaseManager, *, profiles_root: str | Path):
        self.lease_manager = lease_manager
        self.profiles_root = Path(profiles_root).resolve()
        self._validate_not_personal_root(self.profiles_root)
        self.profiles_root.mkdir(parents=True, exist_ok=True)
        self.sessions: dict[str, dict[str, Any]] = {}
        self._actors = {}
        self._actor_lock = threading.RLock()

    @staticmethod
    def _validate_not_personal_root(candidate_path: Path) -> None:
        normalized = str(candidate_path).replace('\\', '/').lower()
        for marker in FORBIDDEN_PERSONAL_PATH_MARKERS:
            if marker in normalized:
                raise PersonalBrowserProfileBlockedError(
                    f'Attaching to personal browser profile path is strictly prohibited: {candidate_path}'
                )
        if candidate_path.name.lower() in ('default', 'profile 1', 'profile 2'):
            raise PersonalBrowserProfileBlockedError(
                f'Personal browser profile name {candidate_path.name!r} is prohibited'
            )

    def create_isolated_session(
        self,
        *,
        session_id: str,
        profile_id: str,
        agent_id: str,
        custom_profile_dir: str | Path | None = None,
    ) -> dict[str, Any]:
        if session_id in self.sessions:
            raise ValueError('Browser session identity already exists')
        if not isinstance(profile_id, str) or not PROFILE_ID_RE.fullmatch(profile_id) or profile_id in ('.', '..'):
            raise ValueError(f'Invalid profile_id: {profile_id!r}')
        if profile_id.lower() in ('default', 'personal', 'system-default'):
            raise PersonalBrowserProfileBlockedError(f'Reserved personal profile_id rejected: {profile_id!r}')

        if custom_profile_dir is not None:
            raw_path = Path(custom_profile_dir)
            if _is_link(raw_path) or os.path.normcase(str(raw_path.absolute())) != os.path.normcase(str(raw_path.resolve())):
                raise PersonalBrowserProfileBlockedError('Linked browser profile directories are prohibited')
            cand = raw_path.resolve()
            self._validate_not_personal_root(cand)
            if not cand.is_relative_to(self.profiles_root):
                raise PersonalBrowserProfileBlockedError(
                    f'Browser profile directory {cand} must reside inside isolated root {self.profiles_root}'
                )
            profile_dir = cand
        else:
            raw_path = self.profiles_root / profile_id
            if _is_link(raw_path):
                raise PersonalBrowserProfileBlockedError('Profile directory cannot be a link')
            profile_dir = raw_path.resolve()
            self._validate_not_personal_root(profile_dir)
            if not profile_dir.is_relative_to(self.profiles_root):
                raise PersonalBrowserProfileBlockedError('Profile escapes the isolated browser root')

        if _is_link(profile_dir):
            raise PersonalBrowserProfileBlockedError('Profile directory cannot be a link')
        profile_dir.mkdir(parents=True, exist_ok=True)
        session = {
            'session_id': session_id,
            'profile_id': profile_id,
            'agent_id': agent_id,
            'user_data_dir': str(profile_dir),
            'headless_or_offscreen': True,
            'steals_host_focus': False,
            'current_url': 'about:blank',
            'history': [],
        }
        self.sessions[session_id] = session
        return dict(session)

    def _run_admitted(self, inputs, cancelled):
        """Internal dispatch for BrowserSpaceTool after executor admission."""
        sid = inputs['session_id']
        with self._actor_lock:
            session = self.sessions.get(sid)
            if not session:
                raise ValueError('Browser session not found')
            raw_profile = Path(session['user_data_dir'])
            if _is_link(raw_profile):
                raise PersonalBrowserProfileBlockedError('Browser profile directory cannot be a link')
            profile = raw_profile.resolve()
            if profile.parent != self.profiles_root or profile.name != session['profile_id']:
                raise PersonalBrowserProfileBlockedError('Browser profile escaped isolated root')
            def validate():
                if cancelled.is_set():
                    raise ValueError('Browser operation cancelled')
                self.lease_manager.verify_fencing_token(resource_type='browser_profile',
                    resource_key=session['profile_id'], owner_run_id=inputs['owner_run_id'],
                    fencing_token=inputs['fencing_token'])
            validate()
            actor = self._actors.get(sid)
            op = inputs['operation']
            if actor is None:
                if op not in ('start', 'resume') or len(self._actors) >= 4:
                    raise ValueError('Browser worker unavailable or resource limit reached')
                if any(self.sessions[k]['profile_id'] == session['profile_id'] for k in self._actors):
                    raise ValueError('Browser profile already has an active worker')
                actor = _BrowserActor(profile)
                self._actors[sid] = actor
            result = actor.call(inputs, validate, cancelled)
            if op == 'stop':
                self._actors.pop(sid, None)
            if 'url' in result:
                session['current_url'] = result['url']
            return result

    def execute_dom_action(
        self,
        *,
        session_id: str,
        owner_run_id: str,
        fencing_token: int,
        action: str,
        target: str = '',
        value: str = '',
    ) -> dict[str, Any]:
        """Execute an isolated DOM action after verifying the browser_profile ResourceLease fencing_token."""
        if session_id not in self.sessions:
            raise LookupError(f'Browser session not found: {session_id}')
        session = self.sessions[session_id]

        self.lease_manager.verify_fencing_token(
            resource_type='browser_profile',
            resource_key=session['profile_id'],
            owner_run_id=owner_run_id,
            fencing_token=int(fencing_token),
        )

        record = {
            'action': action,
            'target': target,
            'value': value,
            'fencing_token': int(fencing_token),
            'used_host_sendinput': False,
            'stole_foreground_focus': False,
            'executed': False,
        }
        session['history'].append(record)
        return {
            'status': 'unsupported_mode',
            'executed': False,
            'reason': 'No isolated browser driver is connected to the approved command executor',
            'session_id': session_id,
            'profile_id': session['profile_id'],
            'current_url': session['current_url'],
            'action_receipt': record,
        }

    def preview(self, session_id, owner_run_id, fencing_token):
        """Read only the dedicated browser page under its current lease."""
        result = self._run_admitted(dict(session_id=session_id, owner_run_id=owner_run_id,
            fencing_token=fencing_token, operation='preview'), threading.Event())
        return result['jpeg_base64']

    def retire(self, session_id):
        """Close only the worker owned by this manager, including after lease expiry."""
        with self._actor_lock:
            actor = self._actors.get(session_id)
            if actor:
                actor.call({'operation': '_retire'}, lambda: None, threading.Event())
                self._actors.pop(session_id, None)
            self.sessions.pop(session_id, None)

    def is_running(self, session_id):
        with self._actor_lock:
            return session_id in self._actors

import concurrent.futures
import base64
import ipaddress
import queue
import socket
import threading
from urllib.parse import urlsplit

from backend.actions.tools import BaseTool, ToolResult


def public_origin(url):
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError('Invalid browser URL')
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.port not in (None, 443):
        raise ValueError('Only public HTTPS origins are supported')
    try:
        addresses = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise ValueError('Private browser destinations are prohibited')
    except OSError as exc:
        raise ValueError('Browser destination cannot be resolved') from exc
    return ('https', u.hostname.lower(), 443)


def css_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[A-Za-z][A-Za-z0-9_-]{0,120}', value):
        raise ValueError('Only a simple element ID is supported')
    return 'css=' + value


def configure_playwright_browsers() -> str | None:
    """Resolve an installed Playwright Chromium when the packaged bundle omits .local-browsers."""
    configured = os.environ.get('PLAYWRIGHT_BROWSERS_PATH')
    if configured:
        return configured
    candidates = []
    local = os.environ.get('LOCALAPPDATA')
    if local:
        candidates.append(Path(local) / 'ms-playwright')
    candidates.extend((Path.home() / 'AppData' / 'Local' / 'ms-playwright',
                       Path.home() / '.cache' / 'ms-playwright'))
    seen = set()
    for root in candidates:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_dir() or not any(resolved.iterdir()):
            continue
        seen.add(resolved)
        for shell in sorted(resolved.iterdir(), reverse=True):
            if not shell.is_dir() or not shell.name.startswith('chromium_headless_shell-'):
                continue
            if any(shell.joinpath(*rel).is_file() for rel in (
                    ('chrome-headless-shell-win64', 'chrome-headless-shell.exe'),
                    ('chrome-headless-shell-win64', 'headless_shell.exe'),
                    ('chrome-headless-shell.exe',))):
                os.environ['PLAYWRIGHT_BROWSERS_PATH'] = str(resolved)
                return str(resolved)
    return None


def launch_isolated_context(pw, profile):
    """Launch isolated Chromium; fall back to installed Edge/Chrome on clean Windows machines."""
    options = dict(headless=True, accept_downloads=False, service_workers='block',
                   timeout=15000, viewport={'width': 960, 'height': 600})
    try:
        return pw.chromium.launch_persistent_context(str(profile), **options)
    except Exception as primary:
        last_error = primary
        for channel in ('msedge', 'chrome'):
            try:
                return pw.chromium.launch_persistent_context(str(profile), channel=channel, **options)
            except Exception as exc:
                last_error = exc
        raise last_error


class _BrowserActor:
    """Own Playwright objects on one thread. A timed-out dispatch is never retried."""
    def __init__(self, profile):
        self.profile = profile
        self.jobs = queue.Queue(maxsize=8)
        self.poisoned = False
        self.thread = threading.Thread(target=self._loop, daemon=True, name='axx-browser-space')
        self.thread.start()

    def call(self, inputs, validate, cancelled):
        if self.poisoned or not self.thread.is_alive():
            raise ValueError('Browser worker unavailable')
        future = concurrent.futures.Future()
        self.jobs.put_nowait((inputs, validate, cancelled, future))
        try:
            return future.result(timeout=35)
        except concurrent.futures.TimeoutError:
            self.poisoned = True
            raise TimeoutError('Browser effect uncertain; worker must be reconciled')

    def _loop(self):
        pw = context = page = origin = None
        while True:
            inputs, validate, cancelled, future = self.jobs.get()
            try:
                if cancelled.is_set() or self.poisoned:
                    raise ValueError('Browser dispatch cancelled')
                validate()
                op = inputs['operation']
                if op in ('start', 'resume'):
                    if context is None:
                        configure_playwright_browsers()
                        from playwright.sync_api import sync_playwright
                        pw = sync_playwright().start()
                        try:
                            context = launch_isolated_context(pw, self.profile)
                            def route_request(route):
                                u = urlsplit(route.request.url)
                                if origin and (u.scheme, (u.hostname or '').lower(), u.port or 443) == origin:
                                    route.continue_()
                                else:
                                    route.abort()
                            context.route('**/*', route_request)
                            context.on('page', lambda new_page: new_page.close() if page is not None and new_page != page else None)
                            page = context.pages[0] if context.pages else context.new_page()
                            for extra in context.pages[1:]:
                                extra.close()
                        except Exception:
                            if context:
                                context.close()
                            pw.stop()
                            pw = context = page = None
                            raise
                    result = {'state': 'ready', 'url': page.url}
                elif op in ('suspend', 'stop', '_retire'):
                    if context:
                        context.close()
                    if pw:
                        pw.stop()
                    pw = context = page = origin = None
                    result = {'state': 'suspended' if op == 'suspend' else 'stopped'}
                else:
                    if page is None:
                        raise ValueError('Browser is not running')
                    if op == 'navigate':
                        origin = public_origin(inputs['url'])
                        validate()
                        page.goto(inputs['url'], wait_until='domcontentloaded', timeout=15000)
                        if page.url != inputs['url']:
                            return_value = {'state': 'uncertain', 'url': page.url}
                        else:
                            return_value = {'state': 'confirmed', 'url': page.url}
                        result = return_value
                    elif op == 'observe':
                        result = {'state': 'observed', 'url': page.url, 'title': page.title()[:512],
                                  'text': page.locator('body').inner_text(timeout=3000)[:12000]}
                    elif op == 'preview':
                        image = page.screenshot(type='jpeg', quality=55, timeout=3000, animations='disabled')
                        result = {'state': 'observed', 'jpeg_base64': base64.b64encode(image).decode('ascii')}
                    elif op in ('click', 'fill'):
                        loc = page.locator(css_id(inputs['selector']))
                        if loc.count() != 1:
                            raise ValueError('Browser target is not unique')
                        expected = inputs['expect']
                        check = page.locator(css_id(expected['selector']))
                        if check.count() == 1:
                            actual = (check.input_value(timeout=3000) if expected['field'] == 'value'
                                      else check.inner_text(timeout=3000))
                            if actual == expected['equals']:
                                future.set_result({'state': 'confirmed', 'already_satisfied': True})
                                continue
                        validate()
                        if op == 'click':
                            loc.click(timeout=8000)
                        else:
                            loc.fill(inputs['value'], timeout=8000)
                        expected = inputs['expect']
                        check = page.locator(css_id(expected['selector']))
                        if check.count() != 1:
                            result = {'state': 'uncertain'}
                        else:
                            actual = (check.input_value(timeout=3000) if expected['field'] == 'value'
                                      else check.inner_text(timeout=3000))
                            result = {'state': 'confirmed' if actual == expected['equals'] else 'uncertain'}
                    else:
                        raise ValueError('Unsupported browser operation')
                validate()
                future.set_result(result)
            except Exception as exc:
                future.set_exception(exc)
            finally:
                if self.poisoned:
                    try:
                        if context:
                            context.close()
                        if pw:
                            pw.stop()
                    finally:
                        return
                if inputs.get('operation') in ('stop', '_retire') and context is None:
                    return


class BrowserSpaceTool(BaseTool):
    """Register with CommandService and ActionExecutor before enabling dispatch."""
    name = 'browser_space_control'
    version = '1.0.0'
    description = 'Control a dedicated headless browser profile using a leased session'
    parameter_names = {'session_id', 'owner_run_id', 'fencing_token', 'operation',
                       'url', 'selector', 'value', 'expect'}

    def __init__(self, manager):
        self.manager = manager

    def verify_preconditions(self, inputs):
        try:
            required = {'session_id', 'owner_run_id', 'fencing_token', 'operation'}
            if not required <= inputs.keys() or set(inputs) - self.parameter_names:
                raise ValueError('Invalid browser fields')
            op = inputs['operation']
            if op not in ('start', 'resume', 'suspend', 'stop', 'observe', 'navigate', 'click', 'fill'):
                raise ValueError('Unsupported browser operation')
            if not all(isinstance(inputs[k], str) and 1 <= len(inputs[k]) <= 160 for k in ('session_id', 'owner_run_id')):
                raise ValueError('Invalid browser identity')
            if type(inputs['fencing_token']) is not int or inputs['fencing_token'] < 1:
                raise ValueError('Invalid fencing token')
            if op == 'navigate':
                public_origin(inputs.get('url'))
            if op in ('click', 'fill'):
                css_id(inputs.get('selector'))
                e = inputs.get('expect')
                if (not isinstance(e, dict) or set(e) != {'selector', 'field', 'equals'}
                        or e['field'] not in ('text', 'value') or not isinstance(e['equals'], str)
                        or len(e['equals']) > 2048):
                    raise ValueError('Observable postcondition required')
                css_id(e['selector'])
            if op == 'fill' and (not isinstance(inputs.get('value'), str) or len(inputs['value']) > 8192):
                raise ValueError('Invalid browser text')
            return True, ''
        except (ValueError, TypeError) as exc:
            return False, str(exc)

    def execute(self, inputs):
        raise ValueError('Browser actions require ActionExecutor admission')

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        receipt = executor.get_operation(operation_id)
        if (not receipt or receipt['state'] != 'running' or receipt['tool_name'] != self.name
                or receipt.get('inputs') != inputs or receipt.get('delivery_mode') != 'background'):
            raise PermissionError('Browser operation was not admitted by ActionExecutor')
        ok, reason = self.verify_preconditions(inputs)
        if not ok:
            raise ValueError(reason)
        try:
            result = self.manager._run_admitted(inputs, cancelled)
        except Exception as exc:
            return ToolResult(False, error=str(exc), evidence={'effect_uncertain': True})
        confirmed = result['state'] in ('ready', 'suspended', 'stopped', 'observed', 'confirmed')
        return ToolResult(confirmed, output=result, evidence={'effect_uncertain': not confirmed,
                          'verification': 'browser_readback' if confirmed else 'unknown'})

    def verify_postconditions(self, inputs, result):
        return result.success, '' if result.success else 'Browser effect requires reconciliation'
