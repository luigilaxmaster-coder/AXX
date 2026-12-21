"""Unified 54-Connector Catalog (C-001..C-054) & Extension SDK for AXX Nexus Connect.

Provides truthful capability metadata, local/HTTP/CLI/OpenXML adapters, SSRF-guarded
transport validation, dynamic Extension SDK registration without planner code edits,
and strict revocation enforcement. Never fabricates live external OAuth credentials.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable
import zipfile

from pypdf import PdfReader

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text
from backend.agents.platform_governance import CircuitOpenError, SecretRedactionFilter

CONNECTOR_IDS_RE = re.compile(r'^[A-Za-z0-9_.:-]{2,80}$')
LOCAL_AUTOMATION_GROUP_ID = 'local_automation_n8n_ha'
LOCAL_SERVICE_CONNECTOR_IDS = frozenset({'connect.n8n', 'connect.home_assistant'})


def _verify_home_assistant_service_effect(operation: str, params: dict[str, Any], output: dict[str, Any]) -> tuple[bool, str]:
    """Verify only simple binary entity transitions from an independent HA state readback."""
    if operation != 'call_service':
        return False, 'operation_not_mutating'
    service_data = params.get('service_data')
    entity_id = service_data.get('entity_id') if isinstance(service_data, dict) else None
    domain = str(params.get('domain') or '').strip()
    service = str(params.get('service') or '').strip()
    expected_state = {'turn_on': 'on', 'turn_off': 'off'}.get(service)
    if (domain not in {'light', 'switch', 'input_boolean', 'fan'}
            or expected_state is None or not isinstance(entity_id, str) or not entity_id):
        return False, 'unsupported_effect_for_state_verification'
    readback = output.get('readback')
    if not isinstance(readback, dict) or readback.get('entity_id') != entity_id:
        return False, 'remote_readback_missing_or_mismatched'
    if readback.get('state') != expected_state:
        return False, 'remote_state_does_not_match_expected'
    return True, 'remote_entity_state_matches_expected'
FORBIDDEN_HOSTS = frozenset({'169.254.169.254', 'metadata.google.internal', 'metadata.azure.internal'})
FORBIDDEN_SDK_SCOPES = frozenset({'security_authority', 'bypass_guardian', 'shell_unrestricted', 'system_admin', 'grant_self'})
MECHANISM_CATEGORIES = frozenset({
    'api_cloud',
    'oauth',
    'api_local',
    'cli',
    'ipc',
    'native_messaging',
    'extension',
    'plugin',
    'native_automation',
    'sdk',
    'local_files',
    'inference_provider',
    'unsupported',
})
MATURITY_STATES = frozenset({
    'CATALOG_ONLY', 'CONTRACT_READY', 'ADAPTER_IMPLEMENTED', 'CONTRACT_TESTED',
    'LIVE_READ_VERIFIED', 'LIVE_WRITE_VERIFIED', 'NATIVE_ACCEPTED', 'BLOCKED_AUTH', 'UNSUPPORTED',
})
READ_ONLY_OPERATIONS = frozenset({
    'read', 'search', 'read_pdf', 'extract_pages', 'read_docx', 'verify_docx', 'verify_xlsx', 'verify_pptx',
    'office_com_probe', 'extension_status', 'code_studio_bridge', 'dxf_export_prepare', 'ifc_scene_contract',
    'list_issues', 'list_prs', 'read_pr', 'list_events', 'freebusy', 'search_vault', 'read_note',
    'list_models', 'health_check', 'probe_daemon', 'workspace_status', 'list_sessions', 'extract_authorized_dom',
    'sha256', 'compare', 'download_meta', 'list_designs', 'list_tasks', 'list_cards', 'read_messages',
    'list_courses', 'list_coursework', 'search_notes', 'list_records', 'web_metadata', 'data_api_search',
    'search_posts', 'read_thread', 'read_timeline', 'list_containers', 'list_deployments', 'get_logs',
    'list_projects', 'read_schema', 'list_zones', 'worker_status', 'list_workflows', 'get_states',
    'list_chats', 'list_folder', 'list_meetings', 'read_transcript', 'list_children', 'subscription_status',
    'lsp_probe', 'poll_updates', 'read_doc', 'read_range', 'read_file', 'list_comments', 'read_channel',
    'read_page', 'query_db', 'cad_contract_check', 'glb_exchange_check', 'bim_metadata_check', 'probe_blender_exe',
    'parse_pr_payload',
})

_REPO_ROOT = Path(__file__).resolve().parents[2]
_WIN_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0


class _NoHttpRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _LocalServiceResponseError(ValueError):
    """The local service returned data that does not match its operation contract."""


def _subprocess_kwargs() -> dict[str, Any]:
    return {'creationflags': _WIN_NO_WINDOW} if _WIN_NO_WINDOW else {}


def _find_executable(names: list[str], extra_candidates: list[Path] | None = None) -> str | None:
    for name in names:
        hit = shutil.which(name)
        if hit:
            return hit
    for cand in (extra_candidates or []):
        try:
            if cand.exists() and cand.is_file():
                return str(cand)
        except OSError:
            continue
    return None


def _find_blender_exe() -> str | None:
    candidates: list[Path] = []
    bf_root = Path('C:/Program Files/Blender Foundation')
    try:
        if bf_root.exists():
            found = sorted(bf_root.glob('Blender */blender.exe'), reverse=True)
            candidates.extend(found)
    except OSError:
        pass
    return _find_executable(['blender', 'blender.exe'], candidates)


def _find_vscode_cli() -> str | None:
    local_app = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
    return _find_executable(
        ['code.cmd', 'code.CMD', 'code'],
        [
            local_app / 'Programs' / 'Microsoft VS Code' / 'bin' / 'code.CMD',
            Path('C:/Program Files/Microsoft VS Code/bin/code.cmd'),
        ],
    )


def _find_ollama_exe() -> str | None:
    local_app = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
    return _find_executable(
        ['ollama', 'ollama.exe'],
        [local_app / 'Programs' / 'Ollama' / 'ollama.exe'],
    )


def _find_docker_exe() -> str | None:
    return _find_executable(
        ['docker', 'docker.exe'],
        [Path('C:/Program Files/Docker/Docker/resources/bin/docker.exe')],
    )


def _query_winreg_progid(progid: str) -> str | None:
    if os.name != 'nt':
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f'{progid}\\CLSID') as key:
            val, _ = winreg.QueryValueEx(key, '')
            return str(val)
    except OSError:
        return None


def _module_available(name: str) -> bool:
    # find_spec('a.b') imports 'a' and raises when it is absent (pywin32 missing).
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _probe_office_status(progid: str) -> dict[str, Any]:
    office_dirs = [Path('C:/Program Files/Microsoft Office'), Path('C:/Program Files (x86)/Microsoft Office')]
    dir_present = any(d.exists() for d in office_dirs)
    clsid = _query_winreg_progid(progid)
    win32com_ok = _module_available('win32com.client')
    installed = bool(clsid or dir_present)
    return {
        'installed': installed,
        'status': 'installed' if installed else 'openxml_only',
        'progid': progid,
        'com_registered': bool(clsid),
        'clsid': clsid,
        'win32com_available': win32com_ok,
        'office_install_dir_present': dir_present,
        'openxml_ready': True,
    }


def _probe_installed_binary_status(spec: dict[str, Any]) -> dict[str, Any]:
    cid = str(spec.get('id') or '')
    cat = classify_connector_mechanism(spec)
    if cat == 'unsupported':
        return {'installed': False, 'status': 'unsupported_os', 'executable': None}
    if cid == 'connect.blender':
        exe = _find_blender_exe()
        return {'installed': bool(exe), 'status': 'installed' if exe else 'binary_not_installed', 'executable': exe}
    if cid == 'connect.vscode':
        exe = _find_vscode_cli()
        ext_manifest = _REPO_ROOT / 'extensions' / 'axx-vscode' / 'package.json'
        return {
            'installed': bool(exe),
            'status': 'installed' if exe else 'cli_missing',
            'executable': exe,
            'extension_manifest_present': ext_manifest.exists(),
        }
    if cid == 'connect.ollama':
        exe = _find_ollama_exe()
        return {'installed': bool(exe), 'status': 'installed' if exe else 'cli_missing', 'executable': exe}
    if cid == 'connect.docker':
        exe = _find_docker_exe()
        return {'installed': bool(exe), 'status': 'cli_present' if exe else 'cli_missing', 'executable': exe}
    if cid == 'connect.word':
        return _probe_office_status('Word.Application')
    if cid == 'connect.excel':
        return _probe_office_status('Excel.Application')
    if cid == 'connect.powerpoint':
        return _probe_office_status('PowerPoint.Application')
    if cid == 'connect.obsidian':
        local_app = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
        obs_dir = local_app / 'Obsidian'
        obs_prog = local_app / 'Programs' / 'Obsidian'
        exe = _find_executable(['obsidian', 'Obsidian.exe'], [obs_prog / 'Obsidian.exe', obs_dir / 'Obsidian.exe'])
        installed = bool(exe or obs_dir.exists() or obs_prog.exists())
        return {'installed': installed, 'status': 'installed' if installed else 'markdown_vault_only', 'executable': exe}
    if cid == 'connect.autocad':
        exe = _find_executable(['acad', 'acad.exe'], sorted(Path('C:/Program Files/Autodesk').glob('AutoCAD*/acad.exe')) if Path('C:/Program Files/Autodesk').exists() else [])
        clsid = _query_winreg_progid('AutoCAD.Application')
        installed = bool(exe or clsid)
        return {'installed': installed, 'status': 'installed' if installed else 'binary_not_installed', 'executable': exe, 'com_registered': bool(clsid), 'contract_checks_ready': True}
    if cid == 'connect.sketchup':
        exe = _find_executable(['sketchup', 'SketchUp.exe'], sorted(Path('C:/Program Files/SketchUp').glob('SketchUp*/SketchUp.exe')) if Path('C:/Program Files/SketchUp').exists() else [])
        clsid = _query_winreg_progid('SketchUp.Application')
        installed = bool(exe or clsid)
        return {'installed': installed, 'status': 'installed' if installed else 'binary_not_installed', 'executable': exe, 'com_registered': bool(clsid), 'contract_checks_ready': True}
    if cid == 'connect.revit':
        exe = _find_executable(['revit', 'Revit.exe'], sorted(Path('C:/Program Files/Autodesk').glob('Revit*/Revit.exe')) if Path('C:/Program Files/Autodesk').exists() else [])
        clsid = _query_winreg_progid('Revit.Application')
        installed = bool(exe or clsid)
        return {'installed': installed, 'status': 'installed' if installed else 'binary_not_installed', 'executable': exe, 'com_registered': bool(clsid), 'contract_checks_ready': True}
    if cid == 'connect.browser_context':
        companion_manifest = _REPO_ROOT / 'extensions' / 'axx-browser-companion' / 'manifest.json'
        pw_ok = importlib.util.find_spec('playwright') is not None
        return {
            'installed': bool(companion_manifest.exists() or pw_ok),
            'status': 'extension_and_playwright_ready' if (companion_manifest.exists() and pw_ok) else ('playwright_ready' if pw_ok else ('extension_manifest_only' if companion_manifest.exists() else 'runtime_missing')),
            'companion_manifest_present': companion_manifest.exists(),
            'companion_manifest_path': str(companion_manifest),
            'playwright_available': pw_ok,
        }
    if cid == 'connect.github':
        gh_exe = _find_executable(['gh', 'gh.exe'])
        return {'installed': bool(gh_exe), 'status': 'gh_cli_installed' if gh_exe else 'remote_oauth_service', 'executable': gh_exe}
    if cat in ('oauth', 'api_cloud'):
        return {'installed': False, 'status': 'remote_service', 'executable': None}
    if cat == 'api_local':
        return {'installed': False, 'status': 'local_service_unconfigured', 'executable': None}
    if cat == 'local_files':
        return {'installed': True, 'status': 'builtin_local_adapter', 'executable': None}
    if cat == 'native_automation':
        return {'installed': os.name == 'nt', 'status': 'windows_smtc_available' if os.name == 'nt' else 'unsupported_os', 'executable': None}
    if cat == 'inference_provider':
        return {'installed': True, 'status': 'provider_bridge_configured', 'executable': None}
    return {'installed': False, 'status': cat, 'executable': None}


def classify_connector_mechanism(spec: dict[str, Any]) -> str:
    """Normalize any connector spec into one of the 12 authorized mechanism categories (or 'unsupported')."""
    if not isinstance(spec, dict):
        raise ValueError('Connector spec must be a dict')
    if spec.get('availability') == 'unsupported' or spec.get('mechanism') == 'unsupported_os':
        return 'unsupported'
    explicit = spec.get('mechanism_category')
    if explicit in MECHANISM_CATEGORIES:
        return str(explicit)
    mech = str(spec.get('mechanism') or '').casefold()
    mapping = {
        'official_rest_oauth': 'oauth',
        'oauth': 'oauth',
        'cloud_api_token': 'api_cloud',
        'bot_token_cloud': 'api_cloud',
        'api_cloud': 'api_cloud',
        'local_http_api': 'api_local',
        'loopback_http': 'api_local',
        'api_local': 'api_local',
        'local_cli': 'cli',
        'local_vault_cli': 'cli',
        'cli': 'cli',
        'ipc': 'ipc',
        'named_pipe': 'ipc',
        'unix_socket': 'ipc',
        'native_messaging': 'native_messaging',
        'browser_extension': 'extension',
        'ide_extension': 'extension',
        'extension': 'extension',
        'plugin': 'plugin',
        'app_plugin': 'plugin',
        'native_automation': 'native_automation',
        'windows_uia_media': 'native_automation',
        'com_automation': 'native_automation',
        'sdk': 'sdk',
        'sdk_extension': 'sdk',
        'native_sdk': 'sdk',
        'local_files': 'local_files',
        'local_adapter': 'local_files',
        'openxml': 'local_files',
        'inference_provider': 'inference_provider',
        'local_inference_http': 'inference_provider',
        'inference_bridge': 'inference_provider',
    }
    if mech in mapping:
        return mapping[mech]
    if str(spec.get('provenance') or '').startswith('sdk'):
        return 'sdk'
    if spec.get('allowed_hosts'):
        hosts = [str(h).casefold() for h in spec['allowed_hosts']]
        if all(h in ('127.0.0.1', 'localhost') for h in hosts):
            return 'api_local'
        return 'api_cloud'
    return 'local_files'


class ConnectorConflictError(ValueError):
    """Raised when an idempotency key is replayed with different operation parameters."""


class ConnectorRateLimitError(RuntimeError):
    """Raised when a connector exceeds its configured token-bucket rate limit."""


OPERATION_CONTRACTS: dict[tuple[str, str], dict[str, Any]] = {
    ('connect.obsidian', 'write_note'): {'required_params': ['vault_path', 'relative_path', 'content'], 'mutating': True},
    ('connect.obsidian', 'read_note'): {'required_params': ['vault_path', 'relative_path'], 'mutating': False},
    ('connect.obsidian', 'search_vault'): {'required_params': ['vault_path'], 'mutating': False},
    ('connect.pdf_reader', 'read_pdf'): {'required_params': ['path'], 'mutating': False},
    ('connect.pdf_reader', 'extract_pages'): {'required_params': ['path'], 'mutating': False},
    ('connect.local_files', 'read'): {'required_params': ['path'], 'mutating': False},
    ('connect.local_files', 'sha256'): {'required_params': ['path'], 'mutating': False},
    ('connect.local_files', 'compare'): {'required_params': ['left_path', 'right_path'], 'mutating': False},
    ('connect.local_files', 'search'): {'required_params': ['root'], 'mutating': False},
    ('connect.local_files', 'search_content'): {'required_params': ['root', 'query'], 'mutating': False},
    ('connect.github', 'parse_pr_payload'): {'required_params': ['payload'], 'mutating': False},
    ('connect.github', 'create_comment'): {'required_params': ['body'], 'mutating': True},
    ('connect.gmail', 'send'): {'required_params': ['to', 'subject', 'body'], 'mutating': True},
    ('connect.slack', 'post_message'): {'required_params': ['channel', 'text'], 'mutating': True},
    ('connect.notion', 'append_block'): {'required_params': ['page_id', 'content'], 'mutating': True},
    ('connect.google_calendar', 'create_event'): {'required_params': ['title', 'start_iso', 'end_iso'], 'mutating': True},
}


def build_operation_contract(spec: dict[str, Any], operation: str) -> dict[str, Any]:
    """Return the authoritative typed contract for any connector operation across C-001..C-054."""
    cid = spec['id']
    override = OPERATION_CONTRACTS.get((cid, operation), {})
    mutating = override.get('mutating', operation not in READ_ONLY_OPERATIONS)
    req_params = list(override.get('required_params', []))
    cat = classify_connector_mechanism(spec)
    req_oauth = bool(spec.get('requires_oauth', cat == 'oauth'))
    local_alt = bool(spec.get('local_alternative_available', cat not in ('oauth', 'api_cloud', 'unsupported')))
    return {
        'connector_id': cid,
        'requirement_id': spec.get('requirement_id', 'SDK-CUSTOM'),
        'operation': operation,
        'mutating': bool(mutating),
        'requires_approval': bool(spec.get('requires_approval', True) or mutating),
        'required_params': req_params,
        'required_scopes': list(spec.get('scopes') or []),
        'allowed_hosts': list(spec.get('allowed_hosts') or []),
        'mechanism': spec.get('mechanism'),
        'mechanism_category': cat,
        'requires_oauth': req_oauth,
        'local_alternative_available': local_alt,
        'external_oauth_required': req_oauth,
        'idempotent_supported': True,
        'rate_limit_rpm': int(spec.get('rate_limit_rpm', 60)),
    }


def _maturity_stage_for(spec: dict[str, Any]) -> str:
    av = spec.get('availability', '')
    cat = classify_connector_mechanism(spec)
    if av == 'unsupported' or cat == 'unsupported':
        return 'UNSUPPORTED'
    if av == 'operational' and not spec.get('requires_oauth', cat == 'oauth') and cat not in ('oauth', 'api_cloud'):
        return 'CONTRACT_TESTED'
    if av == 'connected':
        return 'CONTRACT_READY'
    if av == 'authorization_required':
        return 'BLOCKED_AUTH'
    return 'ADAPTER_IMPLEMENTED'


def _spec(
    req_id: str,
    cid: str,
    title: str,
    family: str,
    mechanism: str,
    availability: str,
    ops: list[str],
    *,
    scopes: list[str] | None = None,
    allowed_hosts: list[str] | None = None,
    requires_approval: bool = True,
    unsupported_reason: str | None = None,
    notes: str = '',
    mechanism_category: str | None = None,
    requires_oauth: bool | None = None,
    local_alternative_available: bool | None = None,
    bridge_mechanisms: list[str] | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        'requirement_id': req_id,
        'id': cid,
        'title': title,
        'family': family,
        'mechanism': mechanism,
        'availability': availability,
        'operations': ops,
        'scopes': scopes or [],
        'allowed_hosts': allowed_hosts or [],
        'requires_approval': requires_approval,
        'unsupported_reason': unsupported_reason,
        'notes': notes,
        'version': '1.0.0',
        'provenance': 'builtin_catalog',
    }
    if mechanism_category is not None:
        entry['mechanism_category'] = mechanism_category
    cat = classify_connector_mechanism(entry)
    entry['mechanism_category'] = cat
    entry['requires_oauth'] = bool(cat == 'oauth') if requires_oauth is None else bool(requires_oauth)
    entry['local_alternative_available'] = (
        bool(cat in {'api_local', 'cli', 'ipc', 'native_messaging', 'extension', 'plugin', 'native_automation', 'sdk', 'local_files', 'inference_provider'})
        if local_alternative_available is None
        else bool(local_alternative_available)
    )
    if bridge_mechanisms is not None:
        entry['bridge_mechanisms'] = list(bridge_mechanisms)
    binary_status = _probe_installed_binary_status(entry)
    entry['installed_binary_status'] = binary_status
    if cid == 'connect.blender':
        entry['availability'] = 'operational' if binary_status.get('installed') else 'degraded'
    return entry


BUILTIN_CONNECTOR_SPECS: list[dict[str, Any]] = [
    _spec('C-001', 'connect.gmail', 'Gmail', 'comms.email', 'official_rest_oauth', 'authorization_required',
          ['search', 'read', 'draft', 'send'], scopes=['gmail.readonly', 'gmail.compose', 'gmail.send'],
          allowed_hosts=['gmail.googleapis.com'], mechanism_category='oauth', requires_oauth=True, local_alternative_available=False,
          notes='OAuth token stored in DPAPI Vault; draft allowed read/write, send requires explicit grant.'),
    _spec('C-002', 'connect.slack', 'Slack', 'comms.chat', 'official_rest_oauth', 'authorization_required',
          ['search', 'read_channel', 'draft', 'post_message'], scopes=['channels:read', 'chat:write'],
          allowed_hosts=['slack.com', 'api.slack.com'], mechanism_category='oauth', requires_oauth=True, local_alternative_available=False,
          notes='Requires workspace OAuth token; no user impersonation.'),
    _spec('C-003', 'connect.notion', 'Notion', 'workspace.notes', 'official_rest_oauth', 'authorization_required',
          ['search', 'read_page', 'append_block', 'query_db'], scopes=['read_content', 'insert_content'],
          allowed_hosts=['api.notion.com'], mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-004', 'connect.google_calendar', 'Google Calendar', 'calendar', 'official_rest_oauth', 'authorization_required',
          ['list_events', 'freebusy', 'create_event'], scopes=['calendar.readonly', 'calendar.events'],
          allowed_hosts=['www.googleapis.com'], mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-005', 'connect.outlook', 'Outlook', 'comms.email', 'official_rest_oauth', 'authorization_required',
          ['search', 'read', 'draft', 'send', 'list_events'], scopes=['Mail.Read', 'Mail.Send', 'Calendars.ReadWrite'],
          allowed_hosts=['graph.microsoft.com'], mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-006', 'connect.google_docs', 'Google Docs', 'office.docs', 'official_rest_oauth', 'authorization_required',
          ['read_doc', 'create_doc', 'append_text'], scopes=['documents'], allowed_hosts=['docs.googleapis.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-007', 'connect.google_sheets', 'Google Sheets', 'office.docs', 'official_rest_oauth', 'authorization_required',
          ['read_range', 'append_rows'], scopes=['spreadsheets'], allowed_hosts=['sheets.googleapis.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-008', 'connect.linear', 'Linear', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_issues', 'create_issue', 'update_status'], scopes=['read', 'write'], allowed_hosts=['api.linear.app'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-009', 'connect.github', 'GitHub', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_issues', 'list_prs', 'read_pr', 'create_comment', 'parse_pr_payload'], scopes=['repo:status', 'read:user'],
          allowed_hosts=['api.github.com'], mechanism_category='oauth', requires_oauth=True, local_alternative_available=True,
          notes='Offline PR/diff/issue payload contract parser + gh CLI status local; REST write/fetch requires GitHub OAuth.'),
    _spec('C-010', 'connect.figma', 'Figma', 'design', 'official_rest_oauth', 'authorization_required',
          ['read_file', 'list_comments', 'post_comment'], scopes=['file_read'], allowed_hosts=['api.figma.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-011', 'connect.pdf_reader', 'PDF Reader', 'office.docs', 'local_adapter', 'operational',
          ['read_pdf', 'extract_pages'], scopes=['workspace_read'], requires_approval=False,
          mechanism_category='local_files', requires_oauth=False, local_alternative_available=True,
          notes='Reader-only local adapter via pypdf; PDF creation is provided separately by approved DocumentStudio.'),
    _spec('C-012', 'connect.browser_context', 'Browser Context', 'workspace.browser', 'browser_extension', 'operational',
          ['list_sessions', 'extract_authorized_dom', 'extension_status'], scopes=['browser_isolated'], requires_approval=False,
          mechanism_category='extension', requires_oauth=False, local_alternative_available=True,
          bridge_mechanisms=['extension', 'native_messaging', 'api_local'],
          notes='Browser extension + native messaging / loopback bridge + isolated Playwright profiles; checks extensions/axx-browser-companion/manifest.json.'),
    _spec('C-013', 'connect.local_files', 'Local Files', 'storage', 'local_adapter', 'operational',
          ['read', 'sha256', 'compare', 'search', 'search_content'], scopes=['workspace_read'], requires_approval=False,
          mechanism_category='local_files', requires_oauth=False, local_alternative_available=True,
          notes='Local read/hash/compare plus bounded filename and UTF-8 text-content search under allowed_roots; Nexus dispatch uses CommandService/ActionExecutor.'),
    _spec('C-014', 'connect.google_drive', 'Google Drive', 'storage', 'official_rest_oauth', 'authorization_required',
          ['search', 'download_meta', 'upload'], scopes=['drive.readonly', 'drive.file'], allowed_hosts=['www.googleapis.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-015', 'connect.word', 'Microsoft Word', 'office.docs', 'local_adapter', 'operational',
          ['create_docx', 'verify_docx', 'read_docx', 'office_com_probe'], scopes=['workspace_write'], requires_approval=False,
          mechanism_category='local_files', requires_oauth=False, local_alternative_available=True,
          notes='Operational via OpenXML DOCX writer/reader + headless Word.Application COM registration probe.'),
    _spec('C-016', 'connect.excel', 'Microsoft Excel', 'office.docs', 'local_adapter', 'operational',
          ['create_xlsx', 'verify_xlsx', 'reconcile_csv', 'office_com_probe'], scopes=['workspace_write'], requires_approval=False,
          mechanism_category='local_files', requires_oauth=False, local_alternative_available=True,
          notes='Operational via OpenXML XLSX writer/reader + headless Excel.Application COM registration probe.'),
    _spec('C-017', 'connect.powerpoint', 'PowerPoint', 'office.docs', 'local_adapter', 'operational',
          ['create_pptx', 'verify_pptx', 'office_com_probe'], scopes=['workspace_write'], requires_approval=False,
          mechanism_category='local_files', requires_oauth=False, local_alternative_available=True,
          notes='Operational via OpenXML PPTX deck builder & structural verifier + headless PowerPoint.Application COM registration probe.'),
    _spec('C-018', 'connect.apple_notes', 'Apple Notes', 'workspace.notes', 'unsupported_os', 'unsupported',
          [], mechanism_category='unsupported', requires_oauth=False, local_alternative_available=False,
          unsupported_reason='macOS/AppleScript/Notes database unavailable on Windows host.'),
    _spec('C-019', 'connect.apple_calendar', 'Apple Calendar', 'calendar', 'unsupported_os', 'unsupported',
          [], mechanism_category='unsupported', requires_oauth=False, local_alternative_available=False,
          unsupported_reason='macOS EventKit unavailable on Windows host.'),
    _spec('C-020', 'connect.apple_reminders', 'Apple Reminders', 'calendar', 'unsupported_os', 'unsupported',
          [], mechanism_category='unsupported', requires_oauth=False, local_alternative_available=False,
          unsupported_reason='macOS EventKit unavailable on Windows host.'),
    _spec('C-021', 'connect.canva', 'Canva', 'design', 'official_rest_oauth', 'authorization_required',
          ['list_designs', 'export_asset'], scopes=['design:meta:read'], allowed_hosts=['api.canva.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-022', 'connect.asana', 'Asana', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_tasks', 'create_task'], scopes=['default'], allowed_hosts=['app.asana.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-023', 'connect.trello', 'Trello', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_cards', 'create_card'], scopes=['read', 'write'], allowed_hosts=['api.trello.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-024', 'connect.clickup', 'ClickUp', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_tasks', 'update_task'], scopes=['task:read', 'task:write'], allowed_hosts=['api.clickup.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-025', 'connect.todoist', 'Todoist', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_tasks', 'create_task'], scopes=['data:read_write'], allowed_hosts=['api.todoist.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-026', 'connect.discord', 'Discord', 'comms.chat', 'cloud_api_token', 'authorization_required',
          ['read_messages', 'send_bot_message'], scopes=['bot'], allowed_hosts=['discord.com'],
          mechanism_category='api_cloud', requires_oauth=False, local_alternative_available=False,
          notes='Authorized bot token only; self-botting prohibited.'),
    _spec('C-027', 'connect.google_classroom', 'Google Classroom', 'workspace.education', 'official_rest_oauth', 'authorization_required',
          ['list_courses', 'list_coursework'], scopes=['classroom.courses.readonly'], allowed_hosts=['classroom.googleapis.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-028', 'connect.obsidian', 'Obsidian', 'workspace.notes', 'local_adapter', 'operational',
          ['search_vault', 'read_note', 'write_note'], scopes=['workspace_read', 'workspace_write'], requires_approval=False,
          mechanism_category='local_files', requires_oauth=False, local_alternative_available=True,
          notes='Direct Markdown + wikilink local vault adapter under allowed workspace roots.'),
    _spec('C-029', 'connect.evernote', 'Evernote', 'workspace.notes', 'official_rest_oauth', 'authorization_required',
          ['search_notes', 'read_note'], scopes=['read_note'], allowed_hosts=['api.evernote.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-030', 'connect.airtable', 'Airtable', 'workspace.db', 'official_rest_oauth', 'authorization_required',
          ['list_records', 'create_record'], scopes=['data.records:read', 'data.records:write'], allowed_hosts=['api.airtable.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-031', 'connect.spotify', 'Spotify', 'media', 'windows_uia_media', 'degraded',
          ['play', 'pause', 'next', 'previous', 'web_metadata'], scopes=['local_media_session'],
          allowed_hosts=['api.spotify.com'], mechanism_category='native_automation', requires_oauth=False, local_alternative_available=True,
          notes='Local Windows SMTC controls play/pause/skip without OAuth; optional Web API search uses Spotify OAuth.'),
    _spec('C-032', 'connect.youtube', 'YouTube', 'media', 'windows_uia_media', 'degraded',
          ['play_observed', 'data_api_search'], scopes=['youtube.readonly'], allowed_hosts=['www.googleapis.com'],
          mechanism_category='native_automation', requires_oauth=False, local_alternative_available=True,
          notes='Local browser media controls active without OAuth; optional Data API requires API key/OAuth.'),
    _spec('C-033', 'connect.reddit', 'Reddit', 'comms.social', 'official_rest_oauth', 'authorization_required',
          ['search_posts', 'read_thread'], scopes=['read'], allowed_hosts=['oauth.reddit.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-034', 'connect.x', 'X', 'comms.social', 'official_rest_oauth', 'authorization_required',
          ['read_timeline', 'draft_post', 'publish_post'], scopes=['tweet.read', 'tweet.write'], allowed_hosts=['api.x.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-035', 'connect.telegram', 'Telegram', 'comms.chat', 'cloud_api_token', 'operational',
          ['poll_updates', 'decide_operation', 'send_reply'], scopes=['telegram_bot_vault'], requires_approval=True,
          mechanism_category='api_cloud', requires_oauth=False, local_alternative_available=True,
          notes='Bot token vault wired through backend/telegram/service.py + EventHub.'),
    _spec('C-036', 'connect.whatsapp', 'WhatsApp', 'comms.chat', 'cloud_api_token', 'authorization_required',
          ['send_template', 'receive_webhook'], scopes=['whatsapp_business_messaging'], allowed_hosts=['graph.facebook.com'],
          mechanism_category='api_cloud', requires_oauth=False, local_alternative_available=False,
          notes='Cloud API official webhook/token only; unauthorized unofficial scraping avoided.'),
    _spec('C-037', 'connect.autocad', 'AutoCAD', 'cad.3d', 'com_automation', 'degraded',
          ['dxf_export_prepare', 'cad_contract_check'], scopes=['workspace_write'], requires_approval=False,
          mechanism_category='native_automation', requires_oauth=False, local_alternative_available=True,
          notes='COM automation requires local AutoCAD installation; offline DXF ASCII export & CAD contract validation operational.'),
    _spec('C-038', 'connect.sketchup', 'SketchUp', 'cad.3d', 'native_sdk', 'degraded',
          ['glb_exchange_check', 'scene_bridge'], scopes=['workspace_write'], requires_approval=False,
          mechanism_category='sdk', requires_oauth=False, local_alternative_available=True,
          notes='Offline GLB magic/header validation & geometry bridge operational; native SKP requires SketchUp SDK/app.'),
    _spec('C-039', 'connect.blender', 'Blender', 'cad.3d', 'local_cli', 'degraded',
          ['export_glb_roundtrip', 'probe_blender_exe'], scopes=['workspace_write'], requires_approval=False,
          mechanism_category='cli', requires_oauth=False, local_alternative_available=True,
          notes='Headless Blender CLI (`--version` and `--background --python-expr` GLB roundtrip) operational when blender.exe is installed.'),
    _spec('C-040', 'connect.revit', 'Revit', 'cad.3d', 'com_automation', 'degraded',
          ['ifc_scene_contract', 'bim_metadata_check'], scopes=['workspace_read'], requires_approval=False,
          mechanism_category='native_automation', requires_oauth=False, local_alternative_available=True,
          notes='Native Revit COM requires Autodesk Revit binary; offline IFC STEP header & BIM metadata contract checks active.'),
    _spec('C-041', 'connect.vscode', 'VS Code', 'dev.tools', 'ide_extension', 'operational',
          ['code_studio_bridge', 'lsp_probe', 'workspace_status'], scopes=['workspace_read'], requires_approval=False,
          mechanism_category='extension', requires_oauth=False, local_alternative_available=True,
          bridge_mechanisms=['extension', 'cli', 'api_local'],
          notes='Local workspace files + extensions/axx-vscode + Code Studio endpoints + CLI `code` probe operational.'),
    _spec('C-042', 'connect.docker', 'Docker', 'dev.tools', 'local_cli', 'degraded',
          ['probe_daemon', 'list_containers'], scopes=['docker_read'], requires_approval=False,
          mechanism_category='cli', requires_oauth=False, local_alternative_available=False,
          notes='Local Docker CLI probe; honestly reports cli_missing or daemon_stopped when unavailable.'),
    _spec('C-043', 'connect.vercel', 'Vercel', 'infra', 'cloud_api_token', 'authorization_required',
          ['list_deployments', 'get_logs'], scopes=['read'], allowed_hosts=['api.vercel.com'],
          mechanism_category='api_cloud', requires_oauth=False, local_alternative_available=False),
    _spec('C-044', 'connect.supabase', 'Supabase', 'infra', 'cloud_api_token', 'authorization_required',
          ['list_projects', 'read_schema'], scopes=['projects:read'], allowed_hosts=['api.supabase.com'],
          mechanism_category='api_cloud', requires_oauth=False, local_alternative_available=False),
    _spec('C-045', 'connect.cloudflare', 'Cloudflare', 'infra', 'cloud_api_token', 'authorization_required',
          ['list_zones', 'worker_status'], scopes=['zone:read'], allowed_hosts=['api.cloudflare.com'],
          mechanism_category='api_cloud', requires_oauth=False, local_alternative_available=False),
    _spec('C-046', 'connect.n8n', 'n8n', 'automation', 'local_http_api', 'degraded',
          ['health_check', 'list_workflows', 'trigger_webhook'], scopes=['workflow:read', 'workflow:execute'], allowed_hosts=['localhost', '127.0.0.1'],
          mechanism_category='api_local', requires_oauth=False, local_alternative_available=True,
          notes='Local loopback n8n HTTP/webhook API; never classified as cloud OAuth.'),
    _spec('C-047', 'connect.home_assistant', 'Home Assistant', 'iot', 'local_http_api', 'degraded',
          ['health_check', 'get_states', 'call_service'], scopes=['state:read', 'service:call'], allowed_hosts=['localhost', '127.0.0.1'],
          mechanism_category='api_local', requires_oauth=False, local_alternative_available=True,
          notes='Local loopback Home Assistant REST API; never classified as cloud OAuth.'),
    _spec('C-048', 'connect.teams', 'Teams', 'comms.chat', 'official_rest_oauth', 'authorization_required',
          ['list_chats', 'post_message'], scopes=['Chat.ReadWrite'], allowed_hosts=['graph.microsoft.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-049', 'connect.dropbox', 'Dropbox', 'storage', 'official_rest_oauth', 'authorization_required',
          ['list_folder', 'download_meta'], scopes=['files.metadata.read'], allowed_hosts=['api.dropboxapi.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-050', 'connect.zoom', 'Zoom', 'comms.meetings', 'official_rest_oauth', 'authorization_required',
          ['list_meetings', 'read_transcript'], scopes=['meeting:read', 'recording:read'], allowed_hosts=['api.zoom.us'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-051', 'connect.onedrive', 'OneDrive', 'storage', 'official_rest_oauth', 'authorization_required',
          ['list_children', 'download_meta'], scopes=['Files.Read'], allowed_hosts=['graph.microsoft.com'],
          mechanism_category='oauth', requires_oauth=True, local_alternative_available=False),
    _spec('C-052', 'connect.ollama', 'Ollama', 'llm', 'local_inference_http', 'operational',
          ['list_models', 'health_check'], scopes=['loopback_ollama'], requires_approval=False,
          allowed_hosts=['127.0.0.1', 'localhost'], mechanism_category='inference_provider', requires_oauth=False, local_alternative_available=True,
          notes='Loopback Ollama HTTP probe (/api/tags, /api/ps) bypassing proxy; gracefully reports daemon_stopped when serve is off.'),
    _spec('C-053', 'connect.claude', 'Claude', 'llm', 'inference_bridge', 'operational',
          ['subscription_status', 'infer'], scopes=['claude_connect'], allowed_hosts=['api.anthropic.com'],
          mechanism_category='inference_provider', requires_oauth=False, local_alternative_available=True,
          notes='Subscription/API bridge present in backend/connect/claude_project.py & provider.py.'),
    _spec('C-054', 'connect.chatgpt', 'ChatGPT', 'llm', 'inference_bridge', 'operational',
          ['subscription_status', 'infer'], scopes=['codex_connect'], allowed_hosts=['api.openai.com', 'chatgpt.com'],
          mechanism_category='inference_provider', requires_oauth=False, local_alternative_available=True,
          notes='Subscription/API bridge present in backend/connect/codex_project.py & provider.py.'),
]


class ConnectorCatalogAndSDK:
    """Authoritative catalog + Extension SDK for all 54 built-in + dynamic custom connectors."""

    def __init__(self, db_path: str | Path, *, allowed_roots: list[Path] | None = None, governance: Any = None):
        self.db_path = str(db_path)
        self.allowed_roots = [Path(r).resolve() for r in (allowed_roots or [])]
        self._governance = governance
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._specs: dict[str, dict[str, Any]] = {s['id']: copy.deepcopy(s) for s in BUILTIN_CONNECTOR_SPECS}
        self._sdk_handlers: dict[str, Callable[[str, dict[str, Any]], dict[str, Any]]] = {}
        self._http_transport: Callable[[str, str, dict[str, Any], dict[str, str]], dict[str, Any]] | None = None
        self._init_schema()
        self._restore_sdk()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS nexus_connectors_state (
                    connector_id TEXT PRIMARY KEY,
                    manifest_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_connector_audit (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connector_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    occurred_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_connector_idempotency (
                    idempotency_key TEXT PRIMARY KEY,
                    connector_id TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    params_sha256 TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_connector_ratelimits (
                    connector_id TEXT PRIMARY KEY,
                    capacity REAL NOT NULL,
                    refill_per_sec REAL NOT NULL,
                    tokens REAL NOT NULL,
                    last_refill_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_connector_sync_state (
                    connector_id TEXT NOT NULL,
                    stream_id TEXT NOT NULL DEFAULT 'default',
                    cursor TEXT NOT NULL,
                    last_synced_at REAL NOT NULL,
                    items_synced INTEGER NOT NULL DEFAULT 0,
                    meta_json TEXT NOT NULL,
                    PRIMARY KEY (connector_id, stream_id)
                );
                CREATE TABLE IF NOT EXISTS nexus_local_service_configs (
                    connector_id TEXT PRIMARY KEY,
                    base_url TEXT NOT NULL,
                    token_sha256 TEXT,
                    auth_mode TEXT NOT NULL DEFAULT 'api_key',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_probe_status TEXT,
                    last_probe_json TEXT,
                    updated_at REAL NOT NULL
                );
            ''')
            self._local_api_tokens: dict[str, tuple[str, str, str, str]] = {}
            for cid, spec in self._specs.items():
                existing = self._db.execute('SELECT status, revoked FROM nexus_connectors_state WHERE connector_id=?', (cid,)).fetchone()
                if not existing:
                    self._db.execute(
                        'INSERT INTO nexus_connectors_state (connector_id, manifest_json, status, revoked, updated_at) VALUES (?, ?, ?, 0, ?)',
                        (cid, json.dumps(spec, ensure_ascii=False), spec['availability'], time.time()),
                    )
                else:
                    # Preserve user-revoked/connected availability while merging updated catalog taxonomy cleanly
                    if existing['revoked']:
                        cur_status = 'revoked'
                    elif existing['status'] == 'connected':
                        cur_status = 'connected'
                    else:
                        cur_status = spec['availability']
                    self._db.execute(
                        'UPDATE nexus_connectors_state SET manifest_json=?, status=?, updated_at=? WHERE connector_id=?',
                        (json.dumps({**spec, 'availability': cur_status}, ensure_ascii=False), cur_status, time.time(), cid),
                    )

    def _restore_sdk(self) -> None:
        with self._lock:
            rows = self._db.execute('SELECT connector_id, manifest_json, status, revoked FROM nexus_connectors_state').fetchall()
        for row in rows:
            cid = row['connector_id']
            manifest = json.loads(row['manifest_json'])
            if row['revoked']:
                manifest['availability'] = 'revoked'
            else:
                manifest['availability'] = row['status']
            self._specs[cid] = manifest

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def list_connectors(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            out = {}
            for cid, spec in self._specs.items():
                row = copy.deepcopy(spec)
                row.setdefault('mechanism_category', classify_connector_mechanism(row))
                row.setdefault('requires_oauth', row['mechanism_category'] == 'oauth')
                row.setdefault('local_alternative_available', row['mechanism_category'] not in ('oauth', 'api_cloud', 'unsupported'))
                row.setdefault('installed_binary_status', _probe_installed_binary_status(row))
                row.setdefault('maturity_stage', _maturity_stage_for(row))
                row.setdefault('rate_limit_rpm', 60)
                out[cid] = row
            return out

    def configure_credentials_ref(self, connector_id: str, *, account_label: str, scopes: list[str] | None = None) -> dict[str, Any]:
        with self._lock, self._db:
            if connector_id not in self._specs:
                raise ValueError(f'Unknown connector_id: {connector_id}')
            spec = self._specs[connector_id]
            if spec['availability'] == 'unsupported':
                raise PermissionError(spec.get('unsupported_reason') or 'UNSUPPORTED_CONNECTOR')
            spec['availability'] = 'connected'
            spec['account_label'] = account_label
            if scopes is not None:
                spec['scopes'] = list(scopes)
            self._db.execute(
                'UPDATE nexus_connectors_state SET manifest_json=?, status=?, revoked=0, updated_at=? WHERE connector_id=?',
                (json.dumps(spec, ensure_ascii=False), 'connected', time.time(), connector_id),
            )
        return copy.deepcopy(self._specs[connector_id])

    def revoke_connector(self, connector_id: str, *, reason: str = 'user_revoked') -> dict[str, Any]:
        with self._lock, self._db:
            if connector_id not in self._specs:
                raise ValueError(f'Unknown connector_id: {connector_id}')
            if hasattr(self, '_local_api_tokens'):
                self._local_api_tokens.pop(connector_id, None)
            self._db.execute('DELETE FROM nexus_local_service_configs WHERE connector_id=?', (connector_id,))
            spec = self._specs[connector_id]
            spec['availability'] = 'revoked'
            spec['revoked_reason'] = reason
            self._db.execute(
                'UPDATE nexus_connectors_state SET manifest_json=?, status=?, revoked=1, updated_at=? WHERE connector_id=?',
                (json.dumps(spec, ensure_ascii=False), 'revoked', time.time(), connector_id),
            )
            self._db.execute(
                'INSERT INTO nexus_connector_audit (connector_id, operation, status, detail_json, occurred_at) VALUES (?, ?, ?, ?, ?)',
                (connector_id, 'revoke', 'revoked', json.dumps({'reason': reason}), time.time()),
            )
        return copy.deepcopy(spec)

    def configure_local_service(
        self,
        connector_id: str,
        *,
        base_url: str,
        api_key: str = '',
        auth_mode: str = 'api_key',
        enabled: bool = True,
    ) -> dict[str, Any]:
        """Configure a loopback api_local service (n8n, Home Assistant) without storing raw tokens in SQLite receipts."""
        if connector_id not in LOCAL_SERVICE_CONNECTOR_IDS:
            raise ValueError(f'{connector_id} is not an api_local configurable service')
        clean_url = str(base_url or '').strip().rstrip('/')
        parsed = self._validate_url_ssrf(clean_url, ['localhost', '127.0.0.1'])
        if parsed.query or parsed.fragment:
            raise ValueError('Local service base URL cannot contain a query or fragment')
        token_clean = str(api_key or '').strip()
        now = time.time()
        with self._lock, self._db:
            previous = self._db.execute(
                'SELECT base_url, token_sha256, auth_mode FROM nexus_local_service_configs WHERE connector_id=?',
                (connector_id,),
            ).fetchone()
            auth_mode = str(auth_mode or 'api_key')
            same_service = previous and (previous['base_url'], previous['auth_mode']) == (clean_url, auth_mode)
            stored_token = token_clean or (self._configured_local_token(connector_id, previous) if same_service else None)
            token_sha = previous['token_sha256'] if same_service else None
            if stored_token:
                token_sha = hashlib.sha256(stored_token.encode('utf-8')).hexdigest()
            spec = self._specs[connector_id]
            spec['availability'] = 'configured' if enabled else 'degraded'
            spec['base_url'] = clean_url
            spec['has_token'] = bool(stored_token)
            self._db.execute(
                '''INSERT INTO nexus_local_service_configs
                   (connector_id, base_url, token_sha256, auth_mode, enabled, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(connector_id) DO UPDATE SET
                     base_url=excluded.base_url,
                     token_sha256=excluded.token_sha256,
                     auth_mode=excluded.auth_mode,
                     enabled=excluded.enabled,
                     last_probe_status=NULL,
                     last_probe_json=NULL,
                     updated_at=excluded.updated_at''',
                (connector_id, clean_url, token_sha, auth_mode, 1 if enabled else 0, now),
            )
            self._db.execute(
                'UPDATE nexus_connectors_state SET manifest_json=?, status=?, revoked=0, updated_at=? WHERE connector_id=?',
                (json.dumps(spec, ensure_ascii=False), spec['availability'], now, connector_id),
            )
            if token_sha and stored_token:
                self._local_api_tokens[connector_id] = (clean_url, auth_mode, token_sha, stored_token)
            else:
                self._local_api_tokens.pop(connector_id, None)
        return self.get_local_service_config(connector_id)

    def _local_automation_group_enabled(self) -> bool:
        # The activation center persists the group's preference in the shared Nexus database.
        if not self._db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='nexus_activation_connections'"
        ).fetchone():
            return True
        row = self._db.execute(
            'SELECT enabled FROM nexus_activation_connections WHERE connection_id=?',
            (LOCAL_AUTOMATION_GROUP_ID,),
        ).fetchone()
        return row is None or bool(row['enabled'])

    def _configured_local_token(self, connector_id: str, row: sqlite3.Row | None) -> str | None:
        binding = self._local_api_tokens.get(connector_id)
        if binding and row and binding[:3] == (row['base_url'], row['auth_mode'], row['token_sha256']):
            return binding[3]
        return None

    def get_local_service_config(self, connector_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute(
                'SELECT connector_id, base_url, token_sha256, auth_mode, enabled, last_probe_status, last_probe_json, updated_at '
                'FROM nexus_local_service_configs WHERE connector_id=?',
                (connector_id,),
            ).fetchone()
            spec = self._specs.get(connector_id, {})
            group_enabled = self._local_automation_group_enabled()
            has_token = self._configured_local_token(connector_id, row) is not None
        if not row:
            return {
                'connector_id': connector_id,
                'configured': False,
                'enabled': False,
                'group_enabled': group_enabled,
                'base_url': 'http://127.0.0.1:5678' if connector_id == 'connect.n8n' else 'http://127.0.0.1:8123',
                'has_token': False,
                'availability': spec.get('availability', 'degraded'),
                'last_probe_status': 'unconfigured',
                'last_probe': None,
            }
        probe_status = row['last_probe_status'] or 'pending_probe'
        if row['token_sha256'] and not has_token:
            probe_status = 'auth_required'
        try:
            last_probe = json.loads(row['last_probe_json']) if row['last_probe_json'] else None
        except json.JSONDecodeError:
            last_probe = None
        return {
            'connector_id': row['connector_id'],
            'configured': True,
            'enabled': bool(row['enabled']),
            'group_enabled': group_enabled,
            'base_url': row['base_url'],
            'has_token': has_token,
            'token_sha256_prefix': (row['token_sha256'] or '')[:12],
            'auth_mode': row['auth_mode'],
            'availability': spec.get('availability', 'configured'),
            'last_probe_status': probe_status,
            'last_probe': last_probe,
            'updated_at': row['updated_at'],
        }

    def probe_local_service(self, connector_id: str) -> dict[str, Any]:
        cfg = self.get_local_service_config(connector_id)
        if not cfg['configured']:
            return {**cfg, 'reachable': False, 'state': 'CONFIG_REQUIRED'}
        if not (cfg['enabled'] and cfg['group_enabled']):
            return {**cfg, 'reachable': False, 'state': 'CONFIG_REQUIRED'}
        op = 'list_workflows' if (connector_id == 'connect.n8n' and cfg['has_token']) else (
            'get_states' if (connector_id == 'connect.home_assistant' and cfg['has_token']) else 'health_check'
        )
        res = self._exec_api_local(connector_id, op, {}, _expected_config=cfg)
        status = res['status']
        probe_status = ('operational' if status == 'running' and op != 'health_check'
                        else 'auth_required' if status == 'running' else status)
        now = time.time()
        with self._lock, self._db:
            current = self.get_local_service_config(connector_id)
            if current != cfg:
                return {**current, 'reachable': False, 'state': 'CONFIG_REQUIRED', 'last_probe_status': 'stale_probe'}
            diagnostic = {key: res[key] for key in ('status', 'daemon_running', 'auth_error', 'http_status') if key in res}
            self._db.execute(
                'UPDATE nexus_local_service_configs SET last_probe_status=?, last_probe_json=?, updated_at=? WHERE connector_id=?',
                (probe_status, json.dumps(diagnostic), now, connector_id),
            )
            availability = 'connected' if probe_status == 'operational' else 'degraded'
            self._specs[connector_id]['availability'] = availability
            self._db.execute(
                'UPDATE nexus_connectors_state SET status=?, manifest_json=?, updated_at=? WHERE connector_id=?',
                (availability, json.dumps(self._specs[connector_id], ensure_ascii=False), now, connector_id),
            )
        return {**self.get_local_service_config(connector_id), 'probe_result': res,
                'reachable': bool(res.get('daemon_running')), 'state': 'AVAILABLE' if probe_status == 'operational' else 'CONFIG_REQUIRED'}

    # ---- Extension SDK ----
    def register_sdk_connector(
        self,
        manifest: dict[str, Any],
        *,
        handler: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(manifest, dict):
            raise ValueError('SDK manifest must be a dict')
        cid = manifest.get('id', '')
        if not isinstance(cid, str) or not CONNECTOR_IDS_RE.fullmatch(cid):
            raise ValueError(f'Invalid SDK connector id: {cid!r}')
        for req in ('title', 'version', 'family', 'operations', 'provenance'):
            if not manifest.get(req):
                raise ValueError(f'SDK manifest missing required field: {req}')
        if '*' in (manifest.get('allowed_hosts') or []):
            raise PermissionError('Wildcard egress hosts are forbidden in SDK connectors')
        if manifest.get('security_authority'):
            raise PermissionError('SDK connectors cannot register as a security authority')
        bad_scopes = set(manifest.get('scopes') or []) & FORBIDDEN_SDK_SCOPES
        if bad_scopes:
            raise PermissionError(f'Forbidden privileged SDK scopes: {sorted(bad_scopes)}')
        entry = {
            'requirement_id': manifest.get('requirement_id', 'SDK-CUSTOM'),
            'id': cid,
            'title': str(manifest['title']),
            'family': str(manifest['family']),
            'mechanism': str(manifest.get('mechanism') or 'sdk_extension'),
            'mechanism_category': manifest.get('mechanism_category') if manifest.get('mechanism_category') in MECHANISM_CATEGORIES else 'sdk',
            'requires_oauth': bool(manifest.get('requires_oauth', False)),
            'local_alternative_available': bool(manifest.get('local_alternative_available', True)),
            'installed_binary_status': {'installed': True, 'status': 'sdk_registered', 'executable': None},
            'availability': 'operational',
            'operations': list(manifest['operations']),
            'scopes': list(manifest.get('scopes') or []),
            'allowed_hosts': list(manifest.get('allowed_hosts') or []),
            'requires_approval': bool(manifest.get('requires_approval', True)),
            'version': str(manifest['version']),
            'provenance': str(manifest['provenance']),
            'timeout_seconds': min(60, int(manifest.get('timeout_seconds', 15))),
            'provider': f"sdk:{manifest['provenance']}",
        }
        with self._lock, self._db:
            self._specs[cid] = entry
            if handler is not None:
                self._sdk_handlers[cid] = handler
            self._db.execute(
                '''INSERT INTO nexus_connectors_state (connector_id, manifest_json, status, revoked, updated_at)
                   VALUES (?, ?, 'operational', 0, ?)
                   ON CONFLICT(connector_id) DO UPDATE SET manifest_json=excluded.manifest_json, status='operational', revoked=0, updated_at=excluded.updated_at''',
                (cid, json.dumps(entry, ensure_ascii=False), time.time()),
            )
        return copy.deepcopy(entry)

    def _check_ip_allowed(self, ip: ipaddress.IPv4Address | ipaddress.IPv6Address, host: str, allowed_lower: list[str]) -> None:
        candidates = [ip]
        mapped = getattr(ip, 'ipv4_mapped', None)
        if mapped is not None:
            candidates.append(mapped)
        for cand in candidates:
            is_bad = (cand.is_private or cand.is_loopback or cand.is_link_local or cand.is_reserved or cand.is_multicast or cand.is_unspecified)
            explicit_ip_allowed = str(cand).casefold() in allowed_lower
            explicit_localhost_loopback = (host == 'localhost' and 'localhost' in allowed_lower and cand.is_loopback)
            if is_bad and not (explicit_ip_allowed or explicit_localhost_loopback):
                raise PermissionError(f'SSRF blocked private/reserved/mapped IP address: {host} ({cand})')

    def _validate_url_ssrf(
        self,
        url: str,
        allowed_hosts: list[str],
        *,
        resolve_dns: bool = False,
        resolver: Callable[[str, int | None], list[Any]] | None = None,
    ) -> urllib.parse.SplitResult:
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or '').casefold()
        if parsed.scheme not in ('https', 'http') or not host:
            raise PermissionError(f'Blocked invalid URL scheme/host: {url}')
        if parsed.username or parsed.password:
            raise PermissionError('Blocked URL userinfo credentials in request target')
        if host in FORBIDDEN_HOSTS:
            raise PermissionError(f'SSRF blocked metadata host: {host}')
        allowed_lower = [h.casefold() for h in allowed_hosts]
        is_literal_ip = False
        try:
            ip = ipaddress.ip_address(host)
            is_literal_ip = True
            self._check_ip_allowed(ip, host, allowed_lower)
        except ValueError:
            pass
        if parsed.scheme == 'http' and host not in ('127.0.0.1', 'localhost'):
            raise PermissionError(f'Non-TLS remote HTTP blocked: {host}')
        if allowed_hosts and host not in allowed_lower:
            raise PermissionError(f'Host {host} not in connector allowlist {allowed_hosts}')
        if resolve_dns and not is_literal_ip:
            port = parsed.port or (443 if parsed.scheme == 'https' else 80)
            fn = resolver or socket.getaddrinfo
            try:
                infos = fn(host, port)
            except OSError as exc:
                raise PermissionError(f'SSRF DNS resolution failed for {host}: {exc}') from exc
            for item in infos:
                sockaddr = item[4]
                if not sockaddr:
                    continue
                addr_str = str(sockaddr[0]).split('%', 1)[0]
                resolved_ip = ipaddress.ip_address(addr_str)
                self._check_ip_allowed(resolved_ip, host, allowed_lower)
        return parsed

    def safe_http_fetch(
        self,
        *,
        url: str,
        allowed_hosts: list[str],
        max_redirects: int = 3,
        timeout: float = 10.0,
        resolve_dns: bool = True,
        resolver: Callable[[str, int | None], list[Any]] | None = None,
        transport: Callable[[str, float], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Execute SSRF-hardened HTTP GET checking every hop/redirect against DNS, IPv6-mapped IPv4, and allowlists."""
        current = url
        hops: list[str] = []
        for _ in range(max_redirects + 1):
            parsed = self._validate_url_ssrf(current, allowed_hosts, resolve_dns=resolve_dns, resolver=resolver)
            hops.append(current)
            if transport is not None:
                resp = transport(current, timeout)
            else:
                opener = urllib.request.build_opener(_NoHttpRedirect())
                req = urllib.request.Request(current, headers={'User-Agent': 'AXX-Nexus-Connector/1.0'})
                with opener.open(req, timeout=timeout) as r:
                    resp = {
                        'status': getattr(r, 'status', 200),
                        'headers': dict(r.headers.items()),
                        'body': r.read(1_048_576).decode('utf-8', errors='replace'),
                    }
            status = int(resp.get('status', 200))
            headers_lower = {str(k).casefold(): str(v) for k, v in (resp.get('headers') or {}).items()}
            if status in (301, 302, 303, 307, 308) and headers_lower.get('location'):
                current = urllib.parse.urljoin(current, headers_lower['location'])
                continue
            return {
                'ok': 200 <= status < 400,
                'status': status,
                'final_url': parsed.geturl(),
                'hops': hops,
                'body': resp.get('body', ''),
            }
        raise PermissionError(f'SSRF redirect limit exceeded ({max_redirects})')

    def list_operation_contracts(self, connector_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            specs = [self._specs[connector_id]] if connector_id else list(self._specs.values())
        return [build_operation_contract(s, op) for s in specs for op in s.get('operations', [])]

    def _consume_rate_limit(self, connector_id: str, rate_rpm: int) -> float:
        cap = float(max(1, min(rate_rpm, 600)))
        refill_per_sec = cap / 60.0
        now = time.monotonic()
        with self._lock, self._db:
            row = self._db.execute('SELECT capacity, refill_per_sec, tokens, last_refill_at FROM nexus_connector_ratelimits WHERE connector_id=?', (connector_id,)).fetchone()
            if row is None:
                tokens = cap - 1.0
                self._db.execute(
                    'INSERT INTO nexus_connector_ratelimits (connector_id, capacity, refill_per_sec, tokens, last_refill_at) VALUES (?, ?, ?, ?, ?)',
                    (connector_id, cap, refill_per_sec, tokens, now),
                )
                return round(tokens, 2)
            elapsed = max(0.0, now - float(row['last_refill_at']))
            tokens = min(cap, float(row['tokens']) + elapsed * refill_per_sec)
            if tokens < 1.0:
                raise ConnectorRateLimitError(f'RATE_LIMITED: {connector_id} exceeded {rate_rpm} rpm budget')
            tokens -= 1.0
            self._db.execute(
                'UPDATE nexus_connector_ratelimits SET capacity=?, refill_per_sec=?, tokens=?, last_refill_at=? WHERE connector_id=?',
                (cap, refill_per_sec, tokens, now, connector_id),
            )
            return round(tokens, 2)

    def _peek_rate_limit(self, connector_id: str, rate_rpm: int) -> float:
        with self._lock:
            row = self._db.execute('SELECT capacity, refill_per_sec, tokens, last_refill_at FROM nexus_connector_ratelimits WHERE connector_id=?', (connector_id,)).fetchone()
        if row is None:
            return float(max(1, min(rate_rpm, 600)))
        elapsed = max(0.0, time.monotonic() - float(row['last_refill_at']))
        return round(min(float(row['capacity']), float(row['tokens']) + elapsed * float(row['refill_per_sec'])), 2)

    def get_sync_state(self, connector_id: str, stream_id: str = 'default') -> dict[str, Any]:
        with self._lock:
            row = self._db.execute(
                'SELECT connector_id, stream_id, cursor, last_synced_at, items_synced, meta_json FROM nexus_connector_sync_state WHERE connector_id=? AND stream_id=?',
                (connector_id, stream_id),
            ).fetchone()
        if not row:
            return {'connector_id': connector_id, 'stream_id': stream_id, 'cursor': '', 'last_synced_at': 0.0, 'items_synced': 0, 'meta': {}}
        return {
            'connector_id': row['connector_id'],
            'stream_id': row['stream_id'],
            'cursor': row['cursor'],
            'last_synced_at': float(row['last_synced_at']),
            'items_synced': int(row['items_synced']),
            'meta': json.loads(row['meta_json']),
        }

    def sync_connector(
        self,
        *,
        connector_id: str,
        stream_id: str = 'default',
        page_fetcher: Callable[[str], dict[str, Any]] | None = None,
        max_pages: int = 5,
    ) -> dict[str, Any]:
        """Incremental cursor-based sync engine (I-004) backed by SQLite state + circuit breaker."""
        with self._lock:
            if connector_id not in self._specs:
                raise ValueError(f'Unknown connector_id: {connector_id}')
            spec = copy.deepcopy(self._specs[connector_id])
        if spec['availability'] in ('unsupported', 'revoked'):
            raise PermissionError(f"CONNECTOR_{spec['availability'].upper()}: {connector_id}")
        cur_state = self.get_sync_state(connector_id, stream_id)
        cursor = cur_state['cursor']
        if page_fetcher is None and spec['availability'] == 'authorization_required' and self._http_transport is None:
            raise PermissionError(f'CREDENTIAL_REQUIRED: {connector_id} incremental sync requires live OAuth credentials (cursor={cursor!r})')
        total_items = 0
        pages_fetched = 0
        collected: list[Any] = []
        for _ in range(max(1, min(int(max_pages), 20))):
            def _fetch_one(c=cursor):
                if page_fetcher is not None:
                    return page_fetcher(c)
                if self._http_transport is not None:
                    return self._http_transport(connector_id, 'sync', {'cursor': c, 'stream_id': stream_id}, {'account': spec.get('account_label', '')})
                raise PermissionError(f'TRANSPORT_NOT_CONNECTED: {connector_id}.sync')
            if self._governance is not None:
                page = self._governance.execute_with_breaker(connector_id, _fetch_one)['result']
            else:
                page = _fetch_one()
            pages_fetched += 1
            items = list(page.get('items') or [])
            collected.extend(items)
            total_items += len(items)
            next_cursor = str(page.get('next_cursor') or '')
            has_more = bool(page.get('has_more')) and next_cursor and next_cursor != cursor
            cursor = next_cursor or cursor
            if not has_more:
                break
        now = time.time()
        new_total = cur_state['items_synced'] + total_items
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_connector_sync_state (connector_id, stream_id, cursor, last_synced_at, items_synced, meta_json)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(connector_id, stream_id) DO UPDATE SET
                   cursor=excluded.cursor, last_synced_at=excluded.last_synced_at, items_synced=excluded.items_synced, meta_json=excluded.meta_json''',
                (connector_id, stream_id, cursor, now, new_total, json.dumps({'last_batch_items': total_items, 'pages': pages_fetched})),
            )
        return {
            'connector_id': connector_id,
            'stream_id': stream_id,
            'cursor': cursor,
            'pages_fetched': pages_fetched,
            'items_fetched': total_items,
            'total_items_synced': new_total,
            'items': self._redact_secrets(collected),
        }

    def _run_with_breaker(self, connector_id: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        if self._governance is None:
            return fn()
        wrapped = self._governance.execute_with_breaker(connector_id, fn)
        return wrapped['result']

    def _redact_secrets(self, detail: Any) -> Any:
        if isinstance(detail, dict):
            return {
                k: ('[REDACTED]' if any(tok in k.casefold() for tok in ('token', 'secret', 'password', 'authorization', 'api_key', 'bearer'))
                    else self._redact_secrets(v))
                for k, v in detail.items()
            }
        if isinstance(detail, list):
            return [self._redact_secrets(x) for x in detail]
        if isinstance(detail, str):
            return SecretRedactionFilter.redact_text(inspect_and_sanitize_untrusted_text(detail)['sanitized_text'])
        return detail

    def execute_operation(
        self,
        *,
        connector_id: str,
        operation: str,
        params: dict[str, Any] | None = None,
        approved: bool = False,
        dry_run: bool = False,
        idempotency_key: str | None = None,
        rate_limit_rpm: int | None = None,
    ) -> dict[str, Any]:
        if type(approved) is not bool or type(dry_run) is not bool:
            raise ValueError('approved and dry_run must be booleans')
        params = dict(params or {})
        with self._lock:
            if connector_id not in self._specs:
                raise ValueError(f'Unknown connector_id: {connector_id}')
            spec = copy.deepcopy(self._specs[connector_id])
            local_cfg = self.get_local_service_config(connector_id) if connector_id in LOCAL_SERVICE_CONNECTOR_IDS else None
        if spec['availability'] in ('unsupported', 'revoked'):
            raise PermissionError(f"CONNECTOR_{spec['availability'].upper()}: {spec.get('unsupported_reason') or spec.get('revoked_reason') or connector_id}")
        local_disabled = local_cfg is not None and (
            not local_cfg['group_enabled'] or (local_cfg['configured'] and not local_cfg['enabled'])
        )
        if operation not in spec['operations']:
            raise ValueError(f'Operation {operation!r} not declared by {connector_id}')
        contract = build_operation_contract(spec, operation)
        missing_params = [k for k in contract['required_params'] if k not in params]
        if missing_params and not dry_run:
            pass
        url = params.get('url')
        if url:
            self._validate_url_ssrf(url, spec.get('allowed_hosts') or [])

        # Circuit breaker state inspection for preflight
        circuit_state = 'CLOSED'
        if self._governance is not None:
            for b in self._governance.list_circuit_breakers():
                if b['connector_id'] == connector_id:
                    circuit_state = b['state']
                    break

        if dry_run:
            blocker = None
            if local_disabled:
                blocker = {'reason': 'CONNECTOR_DISABLED', 'operation': operation}
            elif spec['availability'] == 'authorization_required' and self._http_transport is None and operation != 'parse_pr_payload':
                blocker = {
                    'reason': 'CREDENTIAL_REQUIRED',
                    'pending_oauth_scopes': spec.get('scopes') or [],
                    'allowed_hosts': spec.get('allowed_hosts') or [],
                    'mechanism': spec.get('mechanism'),
                    'mechanism_category': contract['mechanism_category'],
                    'requires_oauth': contract['requires_oauth'],
                }
            elif contract['requires_approval'] and not approved:
                blocker = {'reason': 'APPROVAL_REQUIRED', 'operation': operation}
            elif missing_params:
                blocker = {'reason': 'MISSING_PARAMS', 'missing_params': missing_params}
            return {
                'connector_id': connector_id,
                'requirement_id': spec.get('requirement_id', 'SDK-CUSTOM'),
                'operation': operation,
                'dry_run': True,
                'ready_to_execute': blocker is None and circuit_state != 'OPEN',
                'external_blocker': blocker,
                'contract': contract,
                'circuit_state': circuit_state,
                'rate_limit_remaining': self._peek_rate_limit(connector_id, int(rate_limit_rpm or contract['rate_limit_rpm'])),
            }

        if local_disabled:
            raise PermissionError(f'CONNECTOR_DISABLED: {connector_id}')
        if contract['requires_approval'] and not approved:
            raise PermissionError(f'APPROVAL_REQUIRED for {connector_id}.{operation}')

        # Built-in REST OAuth credential check must precede required-parameter checks unless local/test transport is active
        local_builtin_ops = {
            ('connect.github', 'parse_pr_payload'),
        }
        local_builtin_connectors = {
            'connect.obsidian', 'connect.pdf_reader', 'connect.local_files',
            'connect.vscode', 'connect.docker', 'connect.blender', 'connect.ollama',
            'connect.word', 'connect.excel', 'connect.powerpoint',
            'connect.autocad', 'connect.sketchup', 'connect.revit',
            'connect.browser_context', 'connect.n8n', 'connect.home_assistant',
        }
        is_local_builtin = (
            connector_id in local_builtin_connectors
            or connector_id in self._sdk_handlers
            or (connector_id, operation) in local_builtin_ops
        )
        if spec['availability'] == 'authorization_required' and self._http_transport is None and not is_local_builtin:
            raise PermissionError(f'CREDENTIAL_REQUIRED: {connector_id} requires live OAuth/API configuration')

        if missing_params:
            raise ValueError(f'Missing required parameters for {connector_id}.{operation}: {missing_params}')

        idem_key = str(idempotency_key).strip() if idempotency_key else ''
        params_sha = hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()
        if idem_key:
            with self._lock:
                prev = self._db.execute(
                    'SELECT connector_id, operation, params_sha256, response_json FROM nexus_connector_idempotency WHERE idempotency_key=?',
                    (idem_key,),
                ).fetchone()
            if prev is not None:
                if (prev['connector_id'], prev['operation'], prev['params_sha256']) != (connector_id, operation, params_sha):
                    raise ConnectorConflictError(f'Idempotency key {idem_key!r} reused with different connector/operation/params')
                cached = json.loads(prev['response_json'])
                cached['idempotency_replayed'] = True
                return cached

        self._consume_rate_limit(connector_id, int(rate_limit_rpm or contract['rate_limit_rpm']))

        def _finish(result_obj: dict[str, Any], *, health_ok: bool = True) -> dict[str, Any]:
            if idem_key:
                with self._lock, self._db:
                    self._db.execute(
                        'INSERT OR IGNORE INTO nexus_connector_idempotency (idempotency_key, connector_id, operation, params_sha256, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                        (idem_key, connector_id, operation, params_sha, json.dumps(result_obj, ensure_ascii=False, default=str), time.time()),
                    )
            if self._governance is not None:
                self._governance.record_health_probe(capability_id=connector_id, ok=health_ok, latency_ms=1.0,
                                                     detail=f'{operation} {"ok" if health_ok else "unverified"}')
            return result_obj

        # Dynamic SDK handler (checks revocation before AND after invocation so mid-flight revoke fails cleanly)
        if connector_id in self._sdk_handlers:
            res = self._run_with_breaker(connector_id, lambda: self._sdk_handlers[connector_id](operation, params))
            with self._lock:
                cur_spec = self._specs.get(connector_id, {})
                if cur_spec.get('availability') == 'revoked':
                    raise PermissionError(f'CONNECTOR_REVOKED_MID_OPERATION: {connector_id}')
            sanitized = self._redact_secrets(res)
            self._audit(connector_id, operation, 'succeeded', sanitized)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': sanitized})

        # Local F-030 GitHub PR/Diff/Issue payload contract parser
        if connector_id == 'connect.github' and operation == 'parse_pr_payload':
            payload = params['payload']
            if not isinstance(payload, dict):
                raise ValueError('payload must be a GitHub PR/issue object')
            diff_text = str(payload.get('diff') or payload.get('patch') or '')
            files = []
            for raw_line in diff_text.splitlines():
                if raw_line.startswith('+++ b/'):
                    files.append(raw_line[6:].strip())
                elif raw_line.startswith('diff --git ') and ' b/' in raw_line and '+++ b/' not in diff_text:
                    files.append(raw_line.rsplit(' b/', 1)[-1].strip())
            clean_title = self._redact_secrets(str(payload.get('title') or ''))
            clean_body = self._redact_secrets(str(payload.get('body') or ''))
            out = {
                'number': int(payload.get('number') or 0),
                'title': clean_title,
                'body': clean_body[:2000],
                'author': str((payload.get('user') or {}).get('login') or payload.get('author') or ''),
                'changed_files': sorted(set(files)) or list(payload.get('changed_files') or []),
                'additions': sum(1 for ln in diff_text.splitlines() if ln.startswith('+') and not ln.startswith('+++')),
                'deletions': sum(1 for ln in diff_text.splitlines() if ln.startswith('-') and not ln.startswith('---')),
                'offline_contract_verified': True,
            }
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        # Local Files adapter (C-013)
        if connector_id == 'connect.local_files' and operation in ('read', 'sha256', 'compare', 'search', 'search_content'):
            def _guard_path(p_str: str, must_exist: bool = True) -> Path:
                target = Path(p_str).resolve(strict=must_exist)
                if self.allowed_roots and not any(target == r or r in target.parents for r in self.allowed_roots):
                    raise PermissionError(f'Path outside allowed roots: {target}')
                return target
            if operation == 'read':
                t = _guard_path(params['path'])
                out = {'path': str(t), 'size_bytes': t.stat().st_size, 'content': t.read_text(encoding='utf-8', errors='replace')[:64000]}
            elif operation == 'sha256':
                t = _guard_path(params['path'])
                out = {'path': str(t), 'sha256': hashlib.sha256(t.read_bytes()).hexdigest(), 'size_bytes': t.stat().st_size}
            elif operation == 'compare':
                left, right = _guard_path(params['left_path']), _guard_path(params['right_path'])
                lh, rh = hashlib.sha256(left.read_bytes()).hexdigest(), hashlib.sha256(right.read_bytes()).hexdigest()
                out = {'left': str(left), 'right': str(right), 'identical': lh == rh, 'left_sha256': lh, 'right_sha256': rh}
            else:
                root_dir = _guard_path(params['root'])
                if not root_dir.is_dir():
                    raise ValueError('Local Files search root must be a directory')
                q = str(params.get('query', '')).casefold()
                if operation == 'search':
                    hits = [str(p.relative_to(root_dir)) for p in root_dir.rglob('*') if p.is_file() and (not q or q in p.name.casefold())][:50]
                    out = {'root': str(root_dir), 'hits': hits, 'search_scope': 'filename_only'}
                else:
                    raw_query = params.get('query')
                    if not isinstance(raw_query, str) or not raw_query.strip() or len(raw_query) > 256:
                        raise ValueError('search_content requires a literal UTF-8 query of 1..256 characters')
                    if os.name != 'nt':
                        raise PermissionError('search_content requires Windows handle-based path verification')
                    max_results = params.get('max_results', 50)
                    if type(max_results) is not int or not 1 <= max_results <= 100:
                        raise ValueError('search_content max_results must be an integer from 1 to 100')
                    text_extensions = {'.txt','.md','.csv','.json','.yaml','.yml','.log','.py','.js','.ts',
                        '.tsx','.jsx','.html','.css','.xml','.toml','.ini','.cfg','.ps1','.sh'}
                    hits, scanned_files, scanned_bytes, truncated, walk_errors = [], 0, 0, False, []
                    for current, directories, filenames in os.walk(root_dir, followlinks=False,
                            onerror=lambda _error: walk_errors.append(True)):
                        directories[:] = sorted(d for d in directories if not (Path(current) / d).is_symlink())
                        for name in sorted(filenames):
                            candidate = Path(current) / name
                            if candidate.is_symlink() or candidate.suffix.casefold() not in text_extensions:
                                continue
                            scanned_files += 1
                            if scanned_files > 2000:
                                truncated = True; break
                            target = _guard_path(str(candidate))
                            size = target.stat().st_size
                            if size > 1024 * 1024 or scanned_bytes + size > 32 * 1024 * 1024:
                                truncated = True; continue
                            scanned_bytes += size
                            try:
                                from backend.actions.file_inspection import read_workspace_snapshot
                                raw, _receipt = read_workspace_snapshot(str(target), root_dir, threading.Event(),
                                    max_bytes=1024 * 1024)
                                text = raw.decode('utf-8', errors='strict')
                            except (UnicodeDecodeError, OSError, ValueError):
                                truncated = True
                                continue
                            for line_number, line in enumerate(text.splitlines(), 1):
                                if raw_query.casefold() in line.casefold():
                                    hits.append({'path': str(target.relative_to(root_dir)), 'line': line_number,
                                        'snippet': SecretRedactionFilter.redact_text(line[:240])})
                                    if len(hits) >= max_results:
                                        truncated = True; break
                            if len(hits) >= max_results: break
                        if truncated or len(hits) >= max_results: break
                    if walk_errors:
                        truncated = True
                    out = {'root': str(root_dir), 'hits': hits, 'query': raw_query,
                        'search_scope': 'literal_utf8_text_content', 'scanned_files': min(scanned_files, 2000),
                        'scanned_bytes': min(scanned_bytes, 32 * 1024 * 1024), 'truncated': truncated}
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        # Built-in Obsidian / PDF / CLI adapters
        if connector_id == 'connect.obsidian' and operation in ('search_vault', 'read_note', 'write_note'):
            vault_root = Path(params['vault_path']).resolve(strict=True)
            if self.allowed_roots and not any(vault_root == r or r in vault_root.parents for r in self.allowed_roots):
                raise PermissionError(f'Obsidian vault outside allowed roots: {vault_root}')
            if operation == 'write_note':
                note_path = (vault_root / str(params['relative_path'])).resolve(strict=False)
                note_path.relative_to(vault_root)
                note_path.parent.mkdir(parents=True, exist_ok=True)
                note_path.write_text(str(params['content']), encoding='utf-8')
                out = {'path': str(note_path), 'sha256': hashlib.sha256(note_path.read_bytes()).hexdigest()}
            elif operation == 'read_note':
                note_path = (vault_root / str(params['relative_path'])).resolve(strict=True)
                note_path.relative_to(vault_root)
                out = {'path': str(note_path), 'content': note_path.read_text(encoding='utf-8')}
            else:
                q = str(params.get('query', '')).casefold()
                hits = []
                for p in vault_root.rglob('*.md'):
                    txt = p.read_text(encoding='utf-8', errors='replace')
                    if not q or q in txt.casefold() or q in p.name.casefold():
                        hits.append(str(p.relative_to(vault_root)))
                out = {'hits': hits}
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id == 'connect.pdf_reader' and operation in ('read_pdf', 'extract_pages'):
            p = Path(params['path']).resolve(strict=True)
            if self.allowed_roots and not any(p == r or r in p.parents for r in self.allowed_roots):
                raise PermissionError(f'PDF outside allowed roots: {p}')
            reader = PdfReader(str(p))
            pages = [(pg.extract_text() or '') for pg in reader.pages]
            out = {'path': str(p), 'pages': len(reader.pages), 'text': '\n'.join(pages)} if operation == 'read_pdf' else {'path': str(p), 'pages': len(reader.pages), 'page_texts': pages}
            self._audit(connector_id, operation, 'succeeded', {'pages': len(reader.pages)})
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id == 'connect.vscode' and operation in ('workspace_status', 'lsp_probe', 'code_studio_bridge'):
            out = self._exec_vscode(operation, params)
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id == 'connect.docker' and operation in ('probe_daemon', 'list_containers'):
            out = self._exec_docker(operation)
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id == 'connect.blender' and operation in ('probe_blender_exe', 'export_glb_roundtrip'):
            out = self._exec_blender(operation, params)
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id == 'connect.ollama' and operation in ('health_check', 'list_models'):
            out = self._exec_ollama(operation, params)
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id in ('connect.word', 'connect.excel', 'connect.powerpoint') and operation in ('office_com_probe', 'verify_docx', 'verify_xlsx', 'verify_pptx'):
            out = self._exec_office(connector_id, operation, params)
            verified = out.get('valid_openxml') is True if operation.startswith('verify_') else out.get('installed') is True
            self._audit(connector_id, operation, 'succeeded' if verified else 'unverified', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': verified, 'output': out},
                           health_ok=verified)

        if connector_id in ('connect.autocad', 'connect.sketchup', 'connect.revit'):
            out = self._exec_cad_bim(connector_id, operation, params)
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id == 'connect.browser_context' and operation in ('list_sessions', 'extract_authorized_dom', 'extension_status'):
            out = self._exec_browser_context(operation, params)
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

        if connector_id in LOCAL_SERVICE_CONNECTOR_IDS and self._http_transport is None:
            out = self._exec_api_local(connector_id, operation, params)
            verified = out['status'] in ('running', 'triggered', 'called')
            verification_scope = 'service_acknowledgement_only'
            if connector_id == 'connect.n8n' and operation == 'trigger_webhook':
                verification_scope = 'http_dispatch_acknowledgement'
                out['verification_scope'] = verification_scope
            if operation == 'call_service':
                verified, verification_scope = _verify_home_assistant_service_effect(operation, params, out)
                verified = out['status'] == 'called' and verified
                out['verification_scope'] = verification_scope
            self._audit(connector_id, operation, 'succeeded' if verified else 'unverified', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': verified, 'output': out}, health_ok=verified)

        # Official REST / cloud / webhook connectors require connected credential OR test HTTP transport
        if spec['availability'] == 'authorization_required' and self._http_transport is None:
            raise PermissionError(f'CREDENTIAL_REQUIRED: {connector_id} requires live OAuth/API configuration')

        if self._http_transport is not None:
            out = self._run_with_breaker(
                connector_id,
                lambda: self._http_transport(connector_id, operation, params, {'account': spec.get('account_label', '')}),
            )
            sanitized = self._redact_secrets(out)
            self._audit(connector_id, operation, 'succeeded', sanitized)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': sanitized})

        raise PermissionError(f'TRANSPORT_NOT_CONNECTED: {connector_id}.{operation}')

    def _guard_path(self, p_str: str, must_exist: bool = True) -> Path:
        target = Path(p_str).resolve(strict=must_exist)
        if self.allowed_roots and not any(target == r or r in target.parents for r in self.allowed_roots):
            raise PermissionError(f'Path outside allowed roots: {target}')
        return target

    def _exec_blender(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        exe = _find_blender_exe()
        if not exe:
            return {'executable': None, 'available': False, 'status': 'binary_not_installed', 'requires_oauth': False}
        if operation == 'probe_blender_exe':
            try:
                proc = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=10, check=False, **_subprocess_kwargs())
                ver_text = (proc.stdout or proc.stderr).strip()
                return {
                    'executable': exe,
                    'available': proc.returncode == 0,
                    'status': 'operational' if proc.returncode == 0 else 'probe_failed',
                    'version_output': ver_text[:300],
                    'requires_oauth': False,
                }
            except (OSError, subprocess.TimeoutExpired) as exc:
                return {'executable': exe, 'available': False, 'status': 'probe_failed', 'error': type(exc).__name__, 'requires_oauth': False}

        # export_glb_roundtrip: headless Blender export + re-import + GLB header check
        custom_out = params.get('output_path')
        tmp_dir: tempfile.TemporaryDirectory[str] | None = None
        try:
            if custom_out:
                target_glb = self._guard_path(str(custom_out), must_exist=False)
            else:
                tmp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
                target_glb = Path(tmp_dir.name) / 'axx_roundtrip.glb'
            py_expr = (
                "import bpy, os, pathlib; "
                "p = pathlib.Path(os.environ['AXX_GLB_TARGET']); "
                "p.parent.mkdir(parents=True, exist_ok=True); "
                "bpy.ops.wm.read_factory_settings(use_empty=False); "
                "bpy.ops.export_scene.gltf(filepath=str(p), export_format='GLB'); "
                "bpy.ops.wm.read_factory_settings(use_empty=True); "
                "bpy.ops.import_scene.gltf(filepath=str(p)); "
                "meshes = [o.name for o in bpy.data.objects if o.type == 'MESH']; "
                "print('AXX_GLB_ROUNDTRIP', len(meshes), p.stat().st_size)"
            )
            env = {**os.environ, 'AXX_GLB_TARGET': str(target_glb)}
            proc = subprocess.run(
                [exe, '--background', '--factory-startup', '--python-expr', py_expr],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                **_subprocess_kwargs(),
            )
            raw = target_glb.read_bytes() if target_glb.exists() else b''
            valid_glb = len(raw) >= 12 and raw[:4] == b'glTF'
            glb_version, glb_len = struct.unpack('<II', raw[4:12]) if len(raw) >= 12 else (0, 0)
            marker_ok = 'AXX_GLB_ROUNDTRIP' in (proc.stdout or '')
            return {
                'executable': exe,
                'available': proc.returncode == 0 and valid_glb and marker_ok,
                'status': 'operational' if (proc.returncode == 0 and valid_glb and marker_ok) else 'roundtrip_failed',
                'roundtrip_verified': bool(proc.returncode == 0 and valid_glb and marker_ok and glb_len == len(raw)),
                'magic': raw[:4].decode('ascii', errors='replace') if len(raw) >= 4 else '',
                'glb_version': glb_version,
                'byte_length': len(raw),
                'output_path': str(target_glb) if custom_out else None,
                'requires_oauth': False,
            }
        finally:
            if tmp_dir is not None:
                tmp_dir.cleanup()

    def _exec_vscode(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        exe = _find_vscode_cli()
        ext_pkg_path = _REPO_ROOT / 'extensions' / 'axx-vscode' / 'package.json'
        ext_data: dict[str, Any] = {}
        if ext_pkg_path.exists():
            try:
                ext_data = json.loads(ext_pkg_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                ext_data = {}
        commands = [c.get('command') for c in (ext_data.get('contributes', {}).get('commands') or []) if isinstance(c, dict)]
        cli_ok = False
        ver_out = ''
        if exe:
            try:
                proc = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=5, check=False, **_subprocess_kwargs())
                cli_ok = proc.returncode == 0
                ver_out = (proc.stdout or proc.stderr).strip()[:200]
            except (OSError, subprocess.TimeoutExpired):
                cli_ok = False

        ws_info: dict[str, Any] = {}
        if params.get('workspace_path'):
            ws_dir = self._guard_path(str(params['workspace_path']), must_exist=True)
            entries = sorted(p.name for p in ws_dir.iterdir())[:50] if ws_dir.is_dir() else []
            ws_info = {'workspace_path': str(ws_dir), 'entries': entries, 'entry_count': len(entries)}

        if operation == 'code_studio_bridge':
            return {
                'executable': exe,
                'cli_available': cli_ok,
                'extension_manifest_present': ext_pkg_path.exists(),
                'extension_manifest_path': str(ext_pkg_path),
                'extension_name': ext_data.get('name'),
                'extension_version': ext_data.get('version'),
                'engines_vscode': (ext_data.get('engines') or {}).get('vscode'),
                'commands': commands,
                'endpoints': [
                    '/axx-api/code/v1/fim-suggest',
                    '/axx-api/code/v1/hunk-preview',
                    '/axx-api/code/v1/context/build',
                ],
                'workspace': ws_info,
                'requires_oauth': False,
            }
        if operation == 'lsp_probe':
            lsp_tools = {name: _find_executable([name]) for name in ('python', 'node', 'pyright-langserver', 'typescript-language-server', 'rust-analyzer')}
            return {
                'executable': exe,
                'cli_available': cli_ok,
                'extension_manifest_present': ext_pkg_path.exists(),
                'detected_language_tools': {k: v for k, v in lsp_tools.items() if v},
                'workspace': ws_info,
                'requires_oauth': False,
            }
        return {
            'executable': exe,
            'available': cli_ok,
            'status': 'installed' if cli_ok else ('cli_missing' if not exe else 'probe_failed'),
            'version_output': ver_out,
            'extension_manifest_present': ext_pkg_path.exists(),
            'extension_name': ext_data.get('name'),
            'extension_commands': commands,
            'workspace': ws_info,
            'requires_oauth': False,
        }

    def _exec_docker(self, operation: str) -> dict[str, Any]:
        exe = _find_docker_exe()
        if not exe:
            out: dict[str, Any] = {'executable': 'docker', 'available': False, 'status': 'cli_missing', 'requires_oauth': False}
            if operation == 'list_containers':
                out['containers'] = []
            return out
        cmd = [exe, 'info', '--format', '{{.ServerVersion}}'] if operation == 'probe_daemon' else [exe, 'ps', '--format', '{{json .}}']
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=4, check=False, **_subprocess_kwargs())
            if proc.returncode != 0:
                out = {'executable': exe, 'available': False, 'status': 'daemon_stopped', 'detail': (proc.stderr or proc.stdout).strip()[:200], 'requires_oauth': False}
                if operation == 'list_containers':
                    out['containers'] = []
                return out
            raw = proc.stdout.strip()
            if operation == 'list_containers':
                containers = [json.loads(line) for line in raw.splitlines() if line.strip()]
                return {'executable': exe, 'available': True, 'status': 'running', 'containers': containers, 'requires_oauth': False}
            return {'executable': exe, 'available': True, 'status': 'running', 'server_version': raw[:100], 'requires_oauth': False}
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            out = {'executable': exe, 'available': False, 'status': 'daemon_stopped', 'error': type(exc).__name__, 'requires_oauth': False}
            if operation == 'list_containers':
                out['containers'] = []
            return out

    def _exec_ollama(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        base_url = str(params.get('base_url') or 'http://127.0.0.1:11434').rstrip('/')
        self._validate_url_ssrf(base_url, ['127.0.0.1', 'localhost'])
        timeout = max(0.2, min(float(params.get('timeout', 1.5)), 5.0))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        exe = _find_ollama_exe()

        def _fetch_json(path_suffix: str) -> dict[str, Any]:
            req = urllib.request.Request(f'{base_url}{path_suffix}', headers={'User-Agent': 'AXX-Nexus-Ollama/1.0'})
            with opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read(1_048_576).decode('utf-8', errors='replace'))

        try:
            tags = _fetch_json('/api/tags')
            models = [str(m.get('name') or '') for m in (tags.get('models') or []) if isinstance(m, dict)]
            if operation == 'list_models':
                return {'status': 'running', 'daemon_running': True, 'binary_installed': bool(exe), 'executable': exe, 'base_url': base_url, 'models': models, 'requires_oauth': False}
            ps_data = _fetch_json('/api/ps')
            return {
                'status': 'running',
                'daemon_running': True,
                'binary_installed': bool(exe),
                'executable': exe,
                'base_url': base_url,
                'models_count': len(models),
                'running_models': ps_data.get('models') or [],
                'requires_oauth': False,
            }
        except (OSError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            out: dict[str, Any] = {
                'status': 'daemon_stopped',
                'daemon_running': False,
                'binary_installed': bool(exe),
                'executable': exe,
                'base_url': base_url,
                'requires_oauth': False,
                'error': str(getattr(exc, 'reason', exc))[:200],
            }
            if operation == 'list_models':
                out['models'] = []
            return out

    def _exec_office(self, connector_id: str, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        progids = {
            'connect.word': ('Word.Application', 'word/'),
            'connect.excel': ('Excel.Application', 'xl/'),
            'connect.powerpoint': ('PowerPoint.Application', 'ppt/'),
        }
        progid, zip_prefix = progids[connector_id]
        com_status = _probe_office_status(progid)
        if operation == 'office_com_probe':
            return {**com_status, 'openxml_operational': True, 'requires_oauth': False}
        expected_operation = {'connect.word': 'verify_docx', 'connect.excel': 'verify_xlsx',
                              'connect.powerpoint': 'verify_pptx'}[connector_id]
        if operation != expected_operation or not params.get('path'):
            raise ValueError('Office verification requires the matching document operation and a path')
        if params.get('path'):
            target = self._guard_path(str(params['path']), must_exist=True)
            with zipfile.ZipFile(target, 'r') as zf:
                names = zf.namelist()
                valid_openxml = '[Content_Types].xml' in names and any(n.startswith(zip_prefix) for n in names)
            return {'path': str(target), 'valid_openxml': valid_openxml, 'entries': len(names), 'com_status': com_status, 'requires_oauth': False}
        return {'openxml_operational': True, 'com_status': com_status, 'requires_oauth': False}

    def _exec_cad_bim(self, connector_id: str, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        bin_status = _probe_installed_binary_status({'id': connector_id, 'mechanism_category': 'sdk' if connector_id == 'connect.sketchup' else 'native_automation'})
        if connector_id == 'connect.autocad':
            dxf_text = str(params.get('dxf_text') or '')
            if not dxf_text and params.get('path'):
                dxf_text = self._guard_path(str(params['path']), must_exist=True).read_text(encoding='utf-8', errors='replace')
            lines = [ln.strip() for ln in dxf_text.splitlines()] if dxf_text else []
            sections = [lines[i + 1] for i in range(len(lines) - 1) if lines[i] == '2' and i >= 1 and lines[i - 1] == 'SECTION']
            valid_dxf = bool(dxf_text) and 'SECTION' in lines and 'ENTITIES' in lines and 'EOF' in lines
            entity_count = sum(1 for i in range(len(lines) - 1) if lines[i] == '0' and lines[i + 1] in {'LINE', 'CIRCLE', 'ARC', 'LWPOLYLINE', 'POLYLINE', 'INSERT', 'TEXT', 'MTEXT'})
            return {
                'binary_status': bin_status['status'],
                'installed': bin_status['installed'],
                'requires_oauth': False,
                'operation': operation,
                'valid_dxf': valid_dxf,
                'sections': sections,
                'entity_count': entity_count,
            }
        if connector_id == 'connect.sketchup':
            raw = b''
            if params.get('path'):
                raw = self._guard_path(str(params['path']), must_exist=True).read_bytes()
            elif params.get('glb_base64'):
                raw = base64.b64decode(str(params['glb_base64']))
            valid_glb = False
            magic = ''
            version = 0
            declared_len = 0
            if len(raw) >= 12:
                m_bytes, version, declared_len = struct.unpack('<4sII', raw[:12])
                magic = m_bytes.decode('ascii', errors='replace')
                valid_glb = m_bytes == b'glTF' and version == 2 and declared_len == len(raw)
            return {
                'binary_status': bin_status['status'],
                'installed': bin_status['installed'],
                'requires_oauth': False,
                'operation': operation,
                'valid_glb': valid_glb,
                'magic': magic,
                'version': version,
                'byte_length': len(raw),
                'declared_length': declared_len,
            }
        # connect.revit
        ifc_text = str(params.get('ifc_text') or '')
        if not ifc_text and params.get('path'):
            ifc_text = self._guard_path(str(params['path']), must_exist=True).read_text(encoding='utf-8', errors='replace')
        schema_m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", ifc_text, re.IGNORECASE)
        name_m = re.search(r"FILE_NAME\s*\(\s*'([^']*)'", ifc_text, re.IGNORECASE)
        valid_ifc = ('ISO-10303-21;' in ifc_text) and ('END-ISO-10303-21;' in ifc_text) and bool(schema_m)
        entity_count = len(re.findall(r'^\s*#\d+\s*=\s*IFC[A-Z0-9_]+\s*\(', ifc_text, re.MULTILINE | re.IGNORECASE))
        return {
            'binary_status': bin_status['status'],
            'installed': bin_status['installed'],
            'requires_oauth': False,
            'operation': operation,
            'valid_ifc': valid_ifc,
            'schema': schema_m.group(1) if schema_m else '',
            'file_name': name_m.group(1) if name_m else '',
            'entity_count': entity_count,
        }

    def _exec_browser_context(self, operation: str, params: dict[str, Any]) -> dict[str, Any]:
        companion_manifest = _REPO_ROOT / 'extensions' / 'axx-browser-companion' / 'manifest.json'
        manifest_data: dict[str, Any] = {}
        if companion_manifest.exists():
            try:
                manifest_data = json.loads(companion_manifest.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                manifest_data = {}
        pw_ok = importlib.util.find_spec('playwright') is not None
        out: dict[str, Any] = {
            'mechanism_category': 'extension',
            'bridge_mechanisms': ['extension', 'native_messaging', 'api_local'],
            'companion_manifest_present': companion_manifest.exists(),
            'companion_manifest_path': str(companion_manifest),
            'companion_name': manifest_data.get('name'),
            'manifest_version': manifest_data.get('manifest_version'),
            'playwright_available': pw_ok,
            'requires_oauth': False,
        }
        if operation == 'list_sessions':
            out['sessions'] = []
        elif operation == 'extract_authorized_dom' and params.get('html') is not None:
            sanitized = inspect_and_sanitize_untrusted_text(str(params['html']))
            out['sanitized_dom'] = sanitized['sanitized_text'][:16000]
            out['injection_flagged'] = bool(sanitized.get('flagged'))
        return out

    def _exec_api_local(self, connector_id: str, operation: str, params: dict[str, Any], *,
                        _expected_config: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            cfg = self.get_local_service_config(connector_id)
            if _expected_config is not None and _expected_config != cfg:
                return {'status': 'stale_probe', 'daemon_running': False}
            if not cfg['group_enabled'] or (cfg['configured'] and not cfg['enabled']):
                raise PermissionError(f'CONNECTOR_DISABLED: {connector_id}')
            if cfg['availability'] == 'revoked':
                raise PermissionError(f'CONNECTOR_REVOKED: {connector_id}')
            raw_url = str(params.get('url') or cfg['base_url']).strip().rstrip('/')
            stored_token = self._local_api_tokens[connector_id][3] if cfg['has_token'] and raw_url == cfg['base_url'] else None
            token = str(params.get('api_key') or params.get('token') or stored_token or '').strip()
        parsed_url = self._validate_url_ssrf(raw_url, ['localhost', '127.0.0.1'])
        if parsed_url.query or parsed_url.fragment:
            raise ValueError('Local service base URL cannot contain a query or fragment')
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoHttpRedirect())

        def _call(method: str, path_or_full: str, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> tuple[int, Any]:
            full_url = path_or_full if path_or_full.startswith(('http://', 'https://')) else f"{raw_url}{path_or_full}"
            self._validate_url_ssrf(full_url, ['localhost', '127.0.0.1'])
            hdrs = {'User-Agent': 'AXX-Nexus-LocalAPI/1.0', 'Accept': 'application/json', **(headers or {})}
            data_bytes = None
            if payload is not None:
                data_bytes = json.dumps(payload).encode('utf-8')
                hdrs['Content-Type'] = 'application/json'
            req = urllib.request.Request(full_url, data=data_bytes, headers=hdrs, method=method)
            with opener.open(req, timeout=2.0) as resp:
                raw_body = resp.read(1024 * 1024 + 1)
                if len(raw_body) > 1024 * 1024:
                    raise _LocalServiceResponseError('Local service response exceeded 1 MiB')
                try:
                    parsed = json.loads(raw_body) if raw_body.strip() else {}
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise _LocalServiceResponseError('Local service response was not valid JSON')
                return int(getattr(resp, 'status', 200)), parsed

        try:
            if connector_id == 'connect.n8n':
                hdrs = {'X-N8N-API-KEY': token} if token else {}
                if operation == 'health_check':
                    st, body = _call('GET', '/healthz', headers=hdrs)
                    return {'status': 'running', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'health': body, 'mechanism_category': 'api_local', 'requires_oauth': False}
                if operation == 'list_workflows':
                    st, body = _call('GET', '/api/v1/workflows', headers=hdrs)
                    wfs = body.get('data', body) if isinstance(body, dict) else body
                    if not isinstance(wfs, list):
                        raise _LocalServiceResponseError('n8n workflow list must be a JSON array')
                    wf_list = wfs
                    return {'status': 'running', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'workflows_count': len(wf_list), 'workflows': [{'id': w.get('id'), 'name': w.get('name'), 'active': w.get('active')} for w in wf_list[:50] if isinstance(w, dict)], 'mechanism_category': 'api_local', 'requires_oauth': False}
                if operation == 'trigger_webhook':
                    wh = str(params.get('webhook_path') or params.get('path') or '').lstrip('/')
                    if not wh:
                        raise ValueError('connect.n8n.trigger_webhook requires webhook_path parameter')
                    payload = dict(params.get('payload') or {})
                    st, body = _call('POST', f'/webhook/{wh}', payload=payload, headers=hdrs)
                    return {'status': 'triggered', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'webhook_path': wh, 'readback': self._redact_secrets(body), 'mechanism_category': 'api_local', 'requires_oauth': False}
            elif connector_id == 'connect.home_assistant':
                hdrs = {'Authorization': f'Bearer {token}'} if token else {}
                if operation == 'health_check':
                    st, body = _call('GET', '/api/', headers=hdrs)
                    return {'status': 'running', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'api': body, 'mechanism_category': 'api_local', 'requires_oauth': False}
                if operation == 'get_states':
                    st, body = _call('GET', '/api/states', headers=hdrs)
                    if not isinstance(body, list):
                        raise _LocalServiceResponseError('Home Assistant states must be a JSON array')
                    states = body
                    return {'status': 'running', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'entities_count': len(states), 'states': [{'entity_id': s.get('entity_id'), 'state': s.get('state')} for s in states[:50] if isinstance(s, dict)], 'mechanism_category': 'api_local', 'requires_oauth': False}
                if operation == 'call_service':
                    domain = str(params.get('domain') or '').strip()
                    service = str(params.get('service') or '').strip()
                    service_data = dict(params.get('service_data') or {})
                    if not domain or not service:
                        raise ValueError('connect.home_assistant.call_service requires domain and service')
                    st, body = _call('POST', f'/api/services/{domain}/{service}', payload=service_data, headers=hdrs)
                    readback = None
                    entity_id = service_data.get('entity_id')
                    if isinstance(entity_id, str) and entity_id:
                        try:
                            _, rb = _call('GET', f'/api/states/{entity_id}', headers=hdrs)
                            readback = rb
                        except Exception:
                            readback = None
                    return {'status': 'called', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'domain': domain, 'service': service, 'response': self._redact_secrets(body), 'readback': self._redact_secrets(readback), 'mechanism_category': 'api_local', 'requires_oauth': False}

            st, body = _call('GET', '/healthz' if connector_id == 'connect.n8n' else '/api/')
            return {'status': 'running', 'daemon_running': True, 'http_status': st, 'base_url': raw_url, 'mechanism_category': 'api_local', 'requires_oauth': False}
        except urllib.error.HTTPError as exc:
            exc.close()
            return {
                'status': 'auth_error' if exc.code in (401, 403) else 'http_error',
                'daemon_running': True,
                'auth_error': exc.code in (401, 403),
                'http_status': exc.code,
                'base_url': raw_url,
                'mechanism_category': 'api_local',
                'requires_oauth': False,
                'error': f'Local service returned HTTP {exc.code}',
            }
        except _LocalServiceResponseError as exc:
            return {'status': 'invalid_response', 'daemon_running': True, 'base_url': raw_url,
                    'mechanism_category': 'api_local', 'requires_oauth': False, 'error': str(exc)}
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            return {
                'status': 'daemon_stopped',
                'daemon_running': False,
                'base_url': raw_url,
                'mechanism_category': 'api_local',
                'requires_oauth': False,
                'error': str(getattr(exc, 'reason', exc))[:200],
            }

    def _audit(self, connector_id: str, operation: str, status: str, detail: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO nexus_connector_audit (connector_id, operation, status, detail_json, occurred_at) VALUES (?, ?, ?, ?, ?)',
                (connector_id, operation, status, json.dumps(detail, default=str)[:4000], time.time()),
            )
