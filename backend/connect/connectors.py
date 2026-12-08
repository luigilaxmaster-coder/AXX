"""Unified 54-Connector Catalog (C-001..C-054) & Extension SDK for AXX Nexus Connect.

Provides truthful capability metadata, local/HTTP/CLI/OpenXML adapters, SSRF-guarded
transport validation, dynamic Extension SDK registration without planner code edits,
and strict revocation enforcement. Never fabricates live external OAuth credentials.
"""
from __future__ import annotations

import copy
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Callable

from pypdf import PdfReader

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text
from backend.agents.platform_governance import CircuitOpenError, SecretRedactionFilter

CONNECTOR_IDS_RE = re.compile(r'^[A-Za-z0-9_.:-]{2,80}$')
FORBIDDEN_HOSTS = frozenset({'169.254.169.254', 'metadata.google.internal', 'metadata.azure.internal'})
FORBIDDEN_SDK_SCOPES = frozenset({'security_authority', 'bypass_guardian', 'shell_unrestricted', 'system_admin', 'grant_self'})
MATURITY_STATES = frozenset({
    'CATALOG_ONLY', 'CONTRACT_READY', 'ADAPTER_IMPLEMENTED', 'CONTRACT_TESTED',
    'LIVE_READ_VERIFIED', 'LIVE_WRITE_VERIFIED', 'NATIVE_ACCEPTED', 'BLOCKED_AUTH', 'UNSUPPORTED',
})
READ_ONLY_OPERATIONS = frozenset({
    'read', 'search', 'read_pdf', 'extract_pages', 'read_docx', 'verify_docx', 'verify_xlsx', 'verify_pptx',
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
    av = spec.get('availability', '')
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
        'external_oauth_required': av == 'authorization_required' or (av == 'degraded' and bool(spec.get('allowed_hosts'))),
        'idempotent_supported': True,
        'rate_limit_rpm': int(spec.get('rate_limit_rpm', 60)),
    }


def _maturity_stage_for(spec: dict[str, Any]) -> str:
    av = spec.get('availability', '')
    if av == 'unsupported':
        return 'UNSUPPORTED'
    if av == 'operational' and spec.get('mechanism') == 'local_adapter':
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
) -> dict[str, Any]:
    return {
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


BUILTIN_CONNECTOR_SPECS: list[dict[str, Any]] = [
    _spec('C-001', 'connect.gmail', 'Gmail', 'comms.email', 'official_rest_oauth', 'authorization_required',
          ['search', 'read', 'draft', 'send'], scopes=['gmail.readonly', 'gmail.compose', 'gmail.send'],
          allowed_hosts=['gmail.googleapis.com'], notes='OAuth token stored in DPAPI Vault; draft allowed read/write, send requires explicit grant.'),
    _spec('C-002', 'connect.slack', 'Slack', 'comms.chat', 'official_rest_oauth', 'authorization_required',
          ['search', 'read_channel', 'draft', 'post_message'], scopes=['channels:read', 'chat:write'],
          allowed_hosts=['slack.com', 'api.slack.com'], notes='Requires workspace OAuth token; no user impersonation.'),
    _spec('C-003', 'connect.notion', 'Notion', 'workspace.notes', 'official_rest_oauth', 'authorization_required',
          ['search', 'read_page', 'append_block', 'query_db'], scopes=['read_content', 'insert_content'],
          allowed_hosts=['api.notion.com']),
    _spec('C-004', 'connect.google_calendar', 'Google Calendar', 'calendar', 'official_rest_oauth', 'authorization_required',
          ['list_events', 'freebusy', 'create_event'], scopes=['calendar.readonly', 'calendar.events'],
          allowed_hosts=['www.googleapis.com']),
    _spec('C-005', 'connect.outlook', 'Outlook', 'comms.email', 'official_rest_oauth', 'authorization_required',
          ['search', 'read', 'draft', 'send', 'list_events'], scopes=['Mail.Read', 'Mail.Send', 'Calendars.ReadWrite'],
          allowed_hosts=['graph.microsoft.com']),
    _spec('C-006', 'connect.google_docs', 'Google Docs', 'office.docs', 'official_rest_oauth', 'authorization_required',
          ['read_doc', 'create_doc', 'append_text'], scopes=['documents'], allowed_hosts=['docs.googleapis.com']),
    _spec('C-007', 'connect.google_sheets', 'Google Sheets', 'office.docs', 'official_rest_oauth', 'authorization_required',
          ['read_range', 'append_rows'], scopes=['spreadsheets'], allowed_hosts=['sheets.googleapis.com']),
    _spec('C-008', 'connect.linear', 'Linear', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_issues', 'create_issue', 'update_status'], scopes=['read', 'write'], allowed_hosts=['api.linear.app']),
    _spec('C-009', 'connect.github', 'GitHub', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_issues', 'list_prs', 'read_pr', 'create_comment', 'parse_pr_payload'], scopes=['repo:status', 'read:user'],
          allowed_hosts=['api.github.com'],
          notes='Offline PR/diff/issue payload contract parser + gh CLI status local; REST write/fetch requires GitHub OAuth.'),
    _spec('C-010', 'connect.figma', 'Figma', 'design', 'official_rest_oauth', 'authorization_required',
          ['read_file', 'list_comments', 'post_comment'], scopes=['file_read'], allowed_hosts=['api.figma.com']),
    _spec('C-011', 'connect.pdf_reader', 'PDF Reader', 'office.docs', 'local_adapter', 'operational',
          ['read_pdf', 'extract_pages', 'create_pdf'], scopes=['workspace_read', 'workspace_write'], requires_approval=False,
          notes='Operational locally via pypdf and DocumentStudio.'),
    _spec('C-012', 'connect.browser_context', 'Browser Context', 'workspace.browser', 'local_adapter', 'operational',
          ['list_sessions', 'extract_authorized_dom'], scopes=['browser_isolated'], requires_approval=False,
          notes='Operational in isolated Playwright profiles; never scrapes unauthorized sessions.'),
    _spec('C-013', 'connect.local_files', 'Local Files', 'storage', 'local_adapter', 'operational',
          ['read', 'sha256', 'compare', 'search'], scopes=['workspace_read'], requires_approval=False,
          notes='Operational via ActionExecutor + UniversalSearch with root boundary enforcement.'),
    _spec('C-014', 'connect.google_drive', 'Google Drive', 'storage', 'official_rest_oauth', 'authorization_required',
          ['search', 'download_meta', 'upload'], scopes=['drive.readonly', 'drive.file'], allowed_hosts=['www.googleapis.com']),
    _spec('C-015', 'connect.word', 'Microsoft Word', 'office.docs', 'local_adapter', 'operational',
          ['create_docx', 'verify_docx', 'read_docx'], scopes=['workspace_write'], requires_approval=False,
          notes='Operational via OpenXML DOCX writer/reader without requiring desktop MS Word.'),
    _spec('C-016', 'connect.excel', 'Microsoft Excel', 'office.docs', 'local_adapter', 'operational',
          ['create_xlsx', 'verify_xlsx', 'reconcile_csv'], scopes=['workspace_write'], requires_approval=False,
          notes='Operational via OpenXML XLSX writer/reader and DataIntelligence.'),
    _spec('C-017', 'connect.powerpoint', 'PowerPoint', 'office.docs', 'local_adapter', 'operational',
          ['create_pptx', 'verify_pptx'], scopes=['workspace_write'], requires_approval=False,
          notes='Operational via OpenXML PPTX deck builder & structural verifier.'),
    _spec('C-018', 'connect.apple_notes', 'Apple Notes', 'workspace.notes', 'unsupported_os', 'unsupported',
          [], unsupported_reason='macOS/AppleScript/Notes database unavailable on Windows host.'),
    _spec('C-019', 'connect.apple_calendar', 'Apple Calendar', 'calendar', 'unsupported_os', 'unsupported',
          [], unsupported_reason='macOS EventKit unavailable on Windows host.'),
    _spec('C-020', 'connect.apple_reminders', 'Apple Reminders', 'calendar', 'unsupported_os', 'unsupported',
          [], unsupported_reason='macOS EventKit unavailable on Windows host.'),
    _spec('C-021', 'connect.canva', 'Canva', 'design', 'official_rest_oauth', 'authorization_required',
          ['list_designs', 'export_asset'], scopes=['design:meta:read'], allowed_hosts=['api.canva.com']),
    _spec('C-022', 'connect.asana', 'Asana', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_tasks', 'create_task'], scopes=['default'], allowed_hosts=['app.asana.com']),
    _spec('C-023', 'connect.trello', 'Trello', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_cards', 'create_card'], scopes=['read', 'write'], allowed_hosts=['api.trello.com']),
    _spec('C-024', 'connect.clickup', 'ClickUp', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_tasks', 'update_task'], scopes=['task:read', 'task:write'], allowed_hosts=['api.clickup.com']),
    _spec('C-025', 'connect.todoist', 'Todoist', 'project.issues', 'official_rest_oauth', 'authorization_required',
          ['list_tasks', 'create_task'], scopes=['data:read_write'], allowed_hosts=['api.todoist.com']),
    _spec('C-026', 'connect.discord', 'Discord', 'comms.chat', 'official_rest_oauth', 'authorization_required',
          ['read_messages', 'send_bot_message'], scopes=['bot'], allowed_hosts=['discord.com'],
          notes='Authorized bot token only; self-botting prohibited.'),
    _spec('C-027', 'connect.google_classroom', 'Google Classroom', 'workspace.education', 'official_rest_oauth', 'authorization_required',
          ['list_courses', 'list_coursework'], scopes=['classroom.courses.readonly'], allowed_hosts=['classroom.googleapis.com']),
    _spec('C-028', 'connect.obsidian', 'Obsidian', 'workspace.notes', 'local_adapter', 'operational',
          ['search_vault', 'read_note', 'write_note'], scopes=['workspace_read', 'workspace_write'], requires_approval=False,
          notes='Direct Markdown + wikilink local vault adapter under allowed workspace roots.'),
    _spec('C-029', 'connect.evernote', 'Evernote', 'workspace.notes', 'official_rest_oauth', 'authorization_required',
          ['search_notes', 'read_note'], scopes=['read_note'], allowed_hosts=['api.evernote.com']),
    _spec('C-030', 'connect.airtable', 'Airtable', 'workspace.db', 'official_rest_oauth', 'authorization_required',
          ['list_records', 'create_record'], scopes=['data.records:read', 'data.records:write'], allowed_hosts=['api.airtable.com']),
    _spec('C-031', 'connect.spotify', 'Spotify', 'media', 'windows_uia_media', 'degraded',
          ['play', 'pause', 'next', 'previous', 'web_metadata'], scopes=['local_media_session'],
          allowed_hosts=['api.spotify.com'], notes='Local Windows SMTC controls play/pause/skip; Web API search requires Spotify OAuth.'),
    _spec('C-032', 'connect.youtube', 'YouTube', 'media', 'windows_uia_media', 'degraded',
          ['play_observed', 'data_api_search'], scopes=['youtube.readonly'], allowed_hosts=['www.googleapis.com'],
          notes='Browser media controls active; Data API requires OAuth/API key.'),
    _spec('C-033', 'connect.reddit', 'Reddit', 'comms.social', 'official_rest_oauth', 'authorization_required',
          ['search_posts', 'read_thread'], scopes=['read'], allowed_hosts=['oauth.reddit.com']),
    _spec('C-034', 'connect.x', 'X', 'comms.social', 'official_rest_oauth', 'authorization_required',
          ['read_timeline', 'draft_post', 'publish_post'], scopes=['tweet.read', 'tweet.write'], allowed_hosts=['api.x.com']),
    _spec('C-035', 'connect.telegram', 'Telegram', 'comms.chat', 'local_vault_cli', 'operational',
          ['poll_updates', 'decide_operation', 'send_reply'], scopes=['telegram_bot_vault'], requires_approval=True,
          notes='Wired through backend/telegram/service.py + EventHub.'),
    _spec('C-036', 'connect.whatsapp', 'WhatsApp', 'comms.chat', 'official_rest_oauth', 'authorization_required',
          ['send_template', 'receive_webhook'], scopes=['whatsapp_business_messaging'], allowed_hosts=['graph.facebook.com'],
          notes='Cloud API official webhook/token only; unauthorized unofficial scraping avoided.'),
    _spec('C-037', 'connect.autocad', 'AutoCAD', 'cad.3d', 'local_adapter', 'degraded',
          ['dxf_export_prepare', 'cad_contract_check'], scopes=['workspace_write'],
          notes='COM automation requires local AutoCAD installation; contract metadata + CAD geometry checks operational.'),
    _spec('C-038', 'connect.sketchup', 'SketchUp', 'cad.3d', 'local_adapter', 'degraded',
          ['glb_exchange_check', 'scene_bridge'], scopes=['workspace_write'],
          notes='Offline GLB/geometry bridge operational; native SKP binary requires SketchUp SDK.'),
    _spec('C-039', 'connect.blender', 'Blender', 'cad.3d', 'local_adapter', 'degraded',
          ['export_glb_roundtrip', 'probe_blender_exe'], scopes=['workspace_write'],
          notes='Offline GLB validated; physical Blender binary renders depend on installed blender.exe.'),
    _spec('C-040', 'connect.revit', 'Revit', 'cad.3d', 'local_adapter', 'degraded',
          ['ifc_scene_contract', 'bim_metadata_check'], scopes=['workspace_read'],
          notes='Native Revit COM requires Autodesk Revit binary; spatial metadata validation active.'),
    _spec('C-041', 'connect.vscode', 'VS Code', 'dev.tools', 'local_vault_cli', 'operational',
          ['code_studio_bridge', 'lsp_probe', 'workspace_status'], scopes=['workspace_read'], requires_approval=False,
          notes='Local workspace files + Code Studio indexer + CLI `code` probe operational.'),
    _spec('C-042', 'connect.docker', 'Docker', 'dev.tools', 'local_vault_cli', 'operational',
          ['probe_daemon', 'list_containers'], scopes=['docker_read'], requires_approval=False,
          notes='Local Docker CLI probe; daemon availability depends on Docker Desktop running.'),
    _spec('C-043', 'connect.vercel', 'Vercel', 'infra', 'official_rest_oauth', 'authorization_required',
          ['list_deployments', 'get_logs'], scopes=['read'], allowed_hosts=['api.vercel.com']),
    _spec('C-044', 'connect.supabase', 'Supabase', 'infra', 'official_rest_oauth', 'authorization_required',
          ['list_projects', 'read_schema'], scopes=['projects:read'], allowed_hosts=['api.supabase.com']),
    _spec('C-045', 'connect.cloudflare', 'Cloudflare', 'infra', 'official_rest_oauth', 'authorization_required',
          ['list_zones', 'worker_status'], scopes=['zone:read'], allowed_hosts=['api.cloudflare.com']),
    _spec('C-046', 'connect.n8n', 'n8n', 'automation', 'official_rest_oauth', 'authorization_required',
          ['list_workflows', 'trigger_webhook'], scopes=['workflow:read', 'workflow:execute'], allowed_hosts=['localhost', '127.0.0.1']),
    _spec('C-047', 'connect.home_assistant', 'Home Assistant', 'iot', 'official_rest_oauth', 'authorization_required',
          ['get_states', 'call_service'], scopes=['state:read', 'service:call'], allowed_hosts=['localhost', '127.0.0.1']),
    _spec('C-048', 'connect.teams', 'Teams', 'comms.chat', 'official_rest_oauth', 'authorization_required',
          ['list_chats', 'post_message'], scopes=['Chat.ReadWrite'], allowed_hosts=['graph.microsoft.com']),
    _spec('C-049', 'connect.dropbox', 'Dropbox', 'storage', 'official_rest_oauth', 'authorization_required',
          ['list_folder', 'download_meta'], scopes=['files.metadata.read'], allowed_hosts=['api.dropboxapi.com']),
    _spec('C-050', 'connect.zoom', 'Zoom', 'comms.meetings', 'official_rest_oauth', 'authorization_required',
          ['list_meetings', 'read_transcript'], scopes=['meeting:read', 'recording:read'], allowed_hosts=['api.zoom.us']),
    _spec('C-051', 'connect.onedrive', 'OneDrive', 'storage', 'official_rest_oauth', 'authorization_required',
          ['list_children', 'download_meta'], scopes=['Files.Read'], allowed_hosts=['graph.microsoft.com']),
    _spec('C-052', 'connect.ollama', 'Ollama', 'llm', 'local_vault_cli', 'operational',
          ['list_models', 'health_check'], scopes=['loopback_ollama'], requires_approval=False,
          allowed_hosts=['127.0.0.1', 'localhost'], notes='Wired through backend/ollama_models.py and InferenceRouter.'),
    _spec('C-053', 'connect.claude', 'Claude', 'llm', 'official_rest_oauth', 'operational',
          ['subscription_status', 'infer'], scopes=['claude_connect'], allowed_hosts=['api.anthropic.com'],
          notes='Subscription/API bridge present in backend/connect/claude_project.py & provider.py.'),
    _spec('C-054', 'connect.chatgpt', 'ChatGPT', 'llm', 'official_rest_oauth', 'operational',
          ['subscription_status', 'infer'], scopes=['codex_connect'], allowed_hosts=['api.openai.com', 'chatgpt.com'],
          notes='Subscription/API bridge present in backend/connect/codex_project.py & provider.py.'),
]


class ConnectorCatalogAndSDK:
    """Authoritative catalog + Extension SDK for all 54 built-in + dynamic custom connectors."""

    def __init__(self, db_path: str | Path, *, allowed_roots: list[Path] | None = None, governance: Any = None):
        self.db_path = str(db_path)
        self.allowed_roots = [Path(r).resolve() for r in (allowed_roots or [])]
        self._governance = governance
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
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
            ''')
            for cid, spec in self._specs.items():
                existing = self._db.execute('SELECT status, revoked FROM nexus_connectors_state WHERE connector_id=?', (cid,)).fetchone()
                if not existing:
                    self._db.execute(
                        'INSERT INTO nexus_connectors_state (connector_id, manifest_json, status, revoked, updated_at) VALUES (?, ?, ?, 0, ?)',
                        (cid, json.dumps(spec, ensure_ascii=False), spec['availability'], time.time()),
                    )
                else:
                    # Preserve user-revoked/connected availability while merging new catalog operations cleanly
                    cur_status = existing['status'] if not existing['revoked'] else 'revoked'
                    self._db.execute(
                        'UPDATE nexus_connectors_state SET manifest_json=?, updated_at=? WHERE connector_id=?',
                        (json.dumps({**spec, 'availability': cur_status}, ensure_ascii=False), time.time(), cid),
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
            'mechanism': 'sdk_extension',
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
                class _NoRedirect(urllib.request.HTTPRedirectHandler):
                    def redirect_request(self, req, fp, code, msg, headers, newurl):
                        return None
                opener = urllib.request.build_opener(_NoRedirect())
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
        params = dict(params or {})
        with self._lock:
            if connector_id not in self._specs:
                raise ValueError(f'Unknown connector_id: {connector_id}')
            spec = copy.deepcopy(self._specs[connector_id])
        if spec['availability'] in ('unsupported', 'revoked'):
            raise PermissionError(f"CONNECTOR_{spec['availability'].upper()}: {spec.get('unsupported_reason') or spec.get('revoked_reason') or connector_id}")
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
            if spec['availability'] == 'authorization_required' and self._http_transport is None and operation != 'parse_pr_payload':
                blocker = {
                    'reason': 'CREDENTIAL_REQUIRED',
                    'pending_oauth_scopes': spec.get('scopes') or [],
                    'allowed_hosts': spec.get('allowed_hosts') or [],
                    'mechanism': spec.get('mechanism'),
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

        if contract['requires_approval'] and not approved:
            raise PermissionError(f'APPROVAL_REQUIRED for {connector_id}.{operation}')

        # Built-in REST OAuth credential check must precede required-parameter checks unless local/test transport is active
        local_builtin_ops = {
            ('connect.github', 'parse_pr_payload'),
        }
        is_local_builtin = (
            connector_id in ('connect.obsidian', 'connect.pdf_reader', 'connect.local_files', 'connect.vscode', 'connect.docker')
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

        def _finish(result_obj: dict[str, Any]) -> dict[str, Any]:
            if idem_key:
                with self._lock, self._db:
                    self._db.execute(
                        'INSERT OR IGNORE INTO nexus_connector_idempotency (idempotency_key, connector_id, operation, params_sha256, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                        (idem_key, connector_id, operation, params_sha, json.dumps(result_obj, ensure_ascii=False, default=str), time.time()),
                    )
            if self._governance is not None:
                self._governance.record_health_probe(capability_id=connector_id, ok=True, latency_ms=1.0, detail=f'{operation} ok')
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
        if connector_id == 'connect.local_files' and operation in ('read', 'sha256', 'compare', 'search'):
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
                q = str(params.get('query', '')).casefold()
                hits = [str(p.relative_to(root_dir)) for p in root_dir.rglob('*') if p.is_file() and (not q or q in p.name.casefold())][:50]
                out = {'root': str(root_dir), 'hits': hits}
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

        if connector_id in ('connect.vscode', 'connect.docker') and operation in ('workspace_status', 'probe_daemon'):
            exe = 'code' if connector_id == 'connect.vscode' else 'docker'
            args = ['--version']
            try:
                proc = subprocess.run([exe, *args], capture_output=True, text=True, timeout=3, check=False)
                out = {'executable': exe, 'available': proc.returncode == 0, 'output': (proc.stdout or proc.stderr).strip()[:200]}
            except (OSError, subprocess.TimeoutExpired) as exc:
                out = {'executable': exe, 'available': False, 'error': type(exc).__name__}
            self._audit(connector_id, operation, 'succeeded', out)
            return _finish({'connector_id': connector_id, 'operation': operation, 'verified': True, 'output': out})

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

    def _audit(self, connector_id: str, operation: str, status: str, detail: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO nexus_connector_audit (connector_id, operation, status, detail_json, occurred_at) VALUES (?, ?, ?, ?, ?)',
                (connector_id, operation, status, json.dumps(detail, default=str)[:4000], time.time()),
            )
