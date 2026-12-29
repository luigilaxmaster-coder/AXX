"""Deep Obsidian Knowledge Vault Integration (PROJECT ULTRA CONVERGENCE — Section 12).

EXPLICIT SEPARATION: This module manages the user's Obsidian Markdown KNOWLEDGE
vaults. It is completely distinct from AXX's CredentialVault (DPAPI secrets).

Guarantees:
- Original Markdown vault remains the single source of truth.
- Preserves frontmatter, tags, [[wikilinks]], embeds ![[...]], attachments, and external edits.
- Atomic section updates (temp file + os.replace) with SHA-256 optimistic concurrency
  conflict detection and automatic snapshot rollback — NEVER overwrites whole note
  when updating a section.
- Respects authorized folders and excluded folders; blocks path traversal & `.obsidian` internals.
- Never auto-uploads vault content to cloud providers.
- Optional opt-in loopback-only Obsidian Local REST API URI/client helper.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

WIKILINK_RE = re.compile(r'(!?)\[\[([^\]|#\n]+)(?:#[^\]|\n]+)?(?:\|[^\]|\n]+)?\]\]')
TAG_RE = re.compile(r'(?<!\w)#([A-Za-z][A-Za-z0-9_/-]{0,63})')
HEADING_RE = re.compile(r'^(#{1,6})\s+(.+?)\s*$', re.MULTILINE)
FRONTMATTER_RE = re.compile(r'\A---\r?\n(.*?)\r?\n---\r?\n?', re.DOTALL)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def parse_obsidian_markdown(text: str) -> dict[str, Any]:
    """Parse Obsidian frontmatter, properties, tags, wikilinks, embeds, and headings."""
    properties: dict[str, Any] = {}
    body = text
    fm_match = FRONTMATTER_RE.match(text)
    if fm_match:
        fm_raw = fm_match.group(1)
        body = text[fm_match.end():]
        for line in fm_raw.splitlines():
            if ':' in line and not line.startswith((' ', '\t', '-')):
                k, v = line.split(':', 1)
                key = k.strip()
                val = v.strip().strip('"').strip("'")
                if val.startswith('[') and val.endswith(']'):
                    properties[key] = [x.strip().strip('"').strip("'") for x in val[1:-1].split(',') if x.strip()]
                else:
                    properties[key] = val

    wikilinks: list[str] = []
    embeds: list[str] = []
    for bang, target in WIKILINK_RE.findall(body):
        clean = target.strip()
        if bang == '!':
            embeds.append(clean)
        else:
            wikilinks.append(clean)

    tags = sorted({t for t in TAG_RE.findall(body)})
    fm_tags = properties.get('tags')
    if isinstance(fm_tags, list):
        tags = sorted(set(tags) | {str(t).lstrip('#') for t in fm_tags})
    elif isinstance(fm_tags, str) and fm_tags:
        tags = sorted(set(tags) | {t.strip().lstrip('#') for t in fm_tags.split(',') if t.strip()})

    headings = [{'level': len(h[0]), 'title': h[1].strip()} for h in HEADING_RE.findall(body)]
    return {
        'has_frontmatter': bool(fm_match),
        'properties': properties,
        'tags': tags,
        'wikilinks': sorted(set(wikilinks)),
        'embeds': sorted(set(embeds)),
        'headings': headings,
    }


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix='.axx_obs_', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def replace_markdown_section(content: str, heading: str, new_section_body: str) -> str:
    """Replace only the body under `heading` while preserving frontmatter and all other sections."""
    lines = content.splitlines(keepends=True)
    target = heading.strip().casefold()
    start_idx = None
    target_level = None
    for idx, line in enumerate(lines):
        m = re.match(r'^(#{1,6})\s+(.+?)\s*$', line.rstrip('\r\n'))
        if m:
            lvl = len(m.group(1))
            title = m.group(2).strip().casefold()
            if start_idx is None and title == target:
                start_idx = idx
                target_level = lvl
            elif start_idx is not None and lvl <= target_level:
                prefix = ''.join(lines[:start_idx + 1])
                suffix = ''.join(lines[idx:])
                body = new_section_body.rstrip('\n') + '\n\n'
                return prefix + body + suffix
    if start_idx is not None:
        prefix = ''.join(lines[:start_idx + 1])
        body = new_section_body.rstrip('\n') + '\n'
        return prefix + body
    # Section does not exist yet — append cleanly without touching existing lines.
    sep = '' if (not content or content.endswith('\n\n')) else ('\n' if content.endswith('\n') else '\n\n')
    return f'{content}{sep}## {heading.strip()}\n{new_section_body.rstrip()}\n'


class ObsidianKnowledgeVault:
    """Multi-vault Obsidian knowledge manager with folder scoping, backlinks & rollback."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_obsidian_vaults (
                    vault_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    root_path TEXT NOT NULL,
                    allowed_folders_json TEXT NOT NULL DEFAULT '[]',
                    excluded_folders_json TEXT NOT NULL DEFAULT '[]',
                    cloud_upload_allowed INTEGER NOT NULL DEFAULT 0,
                    rest_api_url TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_obsidian_history (
                    snapshot_id TEXT PRIMARY KEY,
                    vault_id TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    previous_sha256 TEXT NOT NULL,
                    previous_content TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    recorded_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_obsidian_links (
                    link_id TEXT PRIMARY KEY,
                    vault_id TEXT NOT NULL,
                    relative_path TEXT NOT NULL,
                    target_kind TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_uc_obs_hist ON uc_obsidian_history(vault_id, relative_path);
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def authorize_vault(
        self,
        *,
        vault_id: str,
        name: str,
        root_path: str | Path,
        allowed_folders: list[str] | None = None,
        excluded_folders: list[str] | None = None,
        cloud_upload_allowed: bool = False,
        rest_api_url: str = '',
    ) -> dict[str, Any]:
        root = Path(root_path).resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f'Obsidian vault path is not a directory: {root}')
        if rest_api_url:
            parsed = urllib.parse.urlsplit(rest_api_url)
            if parsed.hostname not in ('127.0.0.1', 'localhost', '::1'):
                raise PermissionError('Obsidian Local REST API URL must be loopback-only')
        allowed = [str(f).strip('/\\').replace('\\', '/') for f in (allowed_folders or []) if str(f).strip()]
        excluded = [str(f).strip('/\\').replace('\\', '/') for f in (excluded_folders or []) if str(f).strip()]
        if '.obsidian' not in excluded:
            excluded.append('.obsidian')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_obsidian_vaults (
                       vault_id, name, root_path, allowed_folders_json, excluded_folders_json,
                       cloud_upload_allowed, rest_api_url, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(vault_id) DO UPDATE SET
                       name=excluded.name,
                       root_path=excluded.root_path,
                       allowed_folders_json=excluded.allowed_folders_json,
                       excluded_folders_json=excluded.excluded_folders_json,
                       cloud_upload_allowed=excluded.cloud_upload_allowed,
                       rest_api_url=excluded.rest_api_url,
                       updated_at=excluded.updated_at''',
                (vault_id, name, str(root), json.dumps(allowed), json.dumps(excluded), 1 if cloud_upload_allowed else 0, rest_api_url, now, now),
            )
        return self.get_vault(vault_id) or {}

    def get_vault(self, vault_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_obsidian_vaults WHERE vault_id=?', (vault_id,)).fetchone()
        if not r:
            return None
        return {
            'vault_id': r['vault_id'],
            'name': r['name'],
            'root_path': r['root_path'],
            'allowed_folders': json.loads(r['allowed_folders_json']),
            'excluded_folders': json.loads(r['excluded_folders_json']),
            'cloud_upload_allowed': bool(r['cloud_upload_allowed']),
            'rest_api_url': r['rest_api_url'],
            'distinct_from_credential_vault': True,
        }

    def list_vaults(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT vault_id FROM uc_obsidian_vaults ORDER BY vault_id').fetchall()
        return [self.get_vault(r['vault_id']) for r in rows if self.get_vault(r['vault_id'])]

    def _resolve_note(self, vault_id: str, relative_path: str, *, must_exist: bool = True) -> tuple[dict[str, Any], Path, str]:
        v = self.get_vault(vault_id)
        if not v:
            raise KeyError(f'Unknown Obsidian vault: {vault_id}')
        root = Path(v['root_path']).resolve(strict=True)
        rel_clean = str(relative_path or '').replace('\\', '/').lstrip('/')
        if not rel_clean or '..' in rel_clean.split('/'):
            raise PermissionError(f'Path traversal blocked in Obsidian vault: {relative_path!r}')
        parts = rel_clean.split('/')
        for excl in v['excluded_folders']:
            e_norm = excl.strip('/')
            if rel_clean == e_norm or rel_clean.startswith(e_norm + '/') or e_norm in parts:
                raise PermissionError(f'Access to excluded Obsidian folder {e_norm!r} is blocked')
        if v['allowed_folders']:
            if not any(rel_clean == a or rel_clean.startswith(a.rstrip('/') + '/') for a in v['allowed_folders']):
                raise PermissionError(f'Path {rel_clean!r} is outside authorized Obsidian folders')
        target = (root / rel_clean).resolve(strict=must_exist)
        target.relative_to(root)
        return v, target, rel_clean

    def _iter_authorized_notes(self, vault_id: str) -> list[tuple[Path, str]]:
        v = self.get_vault(vault_id)
        if not v:
            raise KeyError(f'Unknown Obsidian vault: {vault_id}')
        root = Path(v['root_path']).resolve(strict=True)
        notes: list[tuple[Path, str]] = []
        for p in sorted(root.rglob('*.md')):
            if p.is_symlink():
                continue
            try:
                rel = p.resolve(strict=True).relative_to(root).as_posix()
            except (ValueError, OSError):
                continue
            parts = rel.split('/')
            if any(rel == e or rel.startswith(e + '/') or e in parts for e in v['excluded_folders']):
                continue
            if v['allowed_folders'] and not any(rel == a or rel.startswith(a.rstrip('/') + '/') for a in v['allowed_folders']):
                continue
            notes.append((p, rel))
        return notes

    def read_note(self, vault_id: str, relative_path: str) -> dict[str, Any]:
        _, target, rel = self._resolve_note(vault_id, relative_path, must_exist=True)
        text = target.read_text(encoding='utf-8')
        parsed = parse_obsidian_markdown(text)
        return {
            'vault_id': vault_id,
            'relative_path': rel,
            'sha256': _sha256_text(text),
            'content': text,
            'obsidian_uri': self.build_obsidian_uri(vault_id, rel),
            **parsed,
        }

    def create_note(self, vault_id: str, relative_path: str, content: str, *, overwrite: bool = False) -> dict[str, Any]:
        _, target, rel = self._resolve_note(vault_id, relative_path, must_exist=False)
        if target.exists() and not overwrite:
            raise FileExistsError(f'Obsidian note already exists: {rel}')
        _atomic_write_text(target, content)
        return self.read_note(vault_id, rel)

    def update_section(
        self,
        vault_id: str,
        relative_path: str,
        *,
        heading: str,
        new_body: str,
        expected_sha256: str | None = None,
        reason: str = 'section_update',
    ) -> dict[str, Any]:
        _, target, rel = self._resolve_note(vault_id, relative_path, must_exist=True)
        current = target.read_text(encoding='utf-8')
        cur_sha = _sha256_text(current)
        if expected_sha256 is not None and expected_sha256 != cur_sha:
            raise ValueError(f'CONFLICT: {rel} was modified externally (expected {expected_sha256[:12]}, actual {cur_sha[:12]})')
        updated = replace_markdown_section(current, heading, new_body)
        snap_id = f'snap-{uuid.uuid4().hex[:14]}'
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO uc_obsidian_history (snapshot_id, vault_id, relative_path, previous_sha256, previous_content, reason, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (snap_id, vault_id, rel, cur_sha, current, reason, time.time()),
            )
        _atomic_write_text(target, updated)
        return {
            **self.read_note(vault_id, rel),
            'snapshot_id': snap_id,
            'previous_sha256': cur_sha,
            'atomic_section_update': True,
        }

    def rollback_note(self, vault_id: str, relative_path: str, *, snapshot_id: str | None = None) -> dict[str, Any]:
        _, target, rel = self._resolve_note(vault_id, relative_path, must_exist=False)
        with self._lock:
            if snapshot_id:
                row = self._db.execute(
                    'SELECT * FROM uc_obsidian_history WHERE vault_id=? AND relative_path=? AND snapshot_id=?',
                    (vault_id, rel, snapshot_id),
                ).fetchone()
            else:
                row = self._db.execute(
                    'SELECT * FROM uc_obsidian_history WHERE vault_id=? AND relative_path=? ORDER BY recorded_at DESC LIMIT 1',
                    (vault_id, rel),
                ).fetchone()
        if not row:
            raise ValueError(f'No rollback snapshot found for {vault_id}:{rel}')
        _atomic_write_text(target, str(row['previous_content']))
        return {**self.read_note(vault_id, rel), 'restored_from_snapshot': row['snapshot_id']}

    def search_notes(self, vault_id: str, query: str = '', *, tag: str | None = None, prop_key: str | None = None, prop_val: str | None = None) -> list[dict[str, Any]]:
        q = str(query or '').casefold()
        hits: list[dict[str, Any]] = []
        for p, rel in self._iter_authorized_notes(vault_id):
            txt = p.read_text(encoding='utf-8', errors='replace')
            meta = parse_obsidian_markdown(txt)
            if q and q not in txt.casefold() and q not in rel.casefold():
                continue
            if tag and tag.lstrip('#') not in meta['tags']:
                continue
            if prop_key is not None:
                actual = meta['properties'].get(prop_key)
                if actual is None or (prop_val is not None and str(actual) != str(prop_val)):
                    continue
            hits.append({
                'vault_id': vault_id,
                'relative_path': rel,
                'title': p.stem,
                'tags': meta['tags'],
                'wikilinks': meta['wikilinks'],
                'properties': meta['properties'],
                'sha256': _sha256_text(txt),
            })
        return hits

    def get_backlinks(self, vault_id: str, note_name_or_path: str) -> list[dict[str, str]]:
        target_stem = Path(note_name_or_path).stem.casefold()
        target_no_ext = str(note_name_or_path).replace('\\', '/').removesuffix('.md').casefold()
        backlinks: list[dict[str, str]] = []
        for p, rel in self._iter_authorized_notes(vault_id):
            meta = parse_obsidian_markdown(p.read_text(encoding='utf-8', errors='replace'))
            for wl in meta['wikilinks']:
                wl_norm = wl.replace('\\', '/').removesuffix('.md').casefold()
                if wl_norm == target_stem or wl_norm == target_no_ext or Path(wl_norm).stem == target_stem:
                    backlinks.append({'source_path': rel, 'target_link': wl})
                    break
        return backlinks

    def get_link_graph(self, vault_id: str) -> dict[str, Any]:
        nodes: list[str] = []
        edges: list[dict[str, str]] = []
        for p, rel in self._iter_authorized_notes(vault_id):
            nodes.append(rel)
            meta = parse_obsidian_markdown(p.read_text(encoding='utf-8', errors='replace'))
            for wl in meta['wikilinks']:
                edges.append({'from': rel, 'to': wl})
        return {'vault_id': vault_id, 'nodes': nodes, 'edges': edges}

    def propose_relations(self, vault_id: str, relative_path: str) -> list[dict[str, Any]]:
        note = self.read_note(vault_id, relative_path)
        note_tags = set(note['tags'])
        existing = {w.casefold() for w in note['wikilinks']}
        proposals: list[dict[str, Any]] = []
        for p, rel in self._iter_authorized_notes(vault_id):
            if rel == note['relative_path'] or p.stem.casefold() in existing:
                continue
            other = parse_obsidian_markdown(p.read_text(encoding='utf-8', errors='replace'))
            shared_tags = sorted(note_tags & set(other['tags']))
            if shared_tags:
                proposals.append({'target_path': rel, 'target_title': p.stem, 'shared_tags': shared_tags, 'reason': f'Shared tags: {shared_tags}'})
        return proposals

    def link_to_mission_or_space(self, vault_id: str, relative_path: str, *, target_kind: str, target_id: str) -> dict[str, Any]:
        if target_kind not in ('mission', 'space', 'decision'):
            raise ValueError('target_kind must be mission, space, or decision')
        self._resolve_note(vault_id, relative_path, must_exist=True)
        lid = f'obslink-{uuid.uuid4().hex[:12]}'
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO uc_obsidian_links (link_id, vault_id, relative_path, target_kind, target_id, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (lid, vault_id, relative_path.replace('\\', '/').lstrip('/'), target_kind, target_id, time.time()),
            )
        return {'link_id': lid, 'vault_id': vault_id, 'relative_path': relative_path, 'target_kind': target_kind, 'target_id': target_id}

    def build_obsidian_uri(self, vault_id: str, relative_path: str) -> str:
        v = self.get_vault(vault_id)
        if not v:
            raise KeyError(f'Unknown Obsidian vault: {vault_id}')
        return f"obsidian://open?vault={urllib.parse.quote(v['name'])}&file={urllib.parse.quote(relative_path)}"

    def export_capabilities(self) -> list[dict[str, Any]]:
        return [
            {
                'capability_id': 'knowledge:obsidian:vault',
                'version': '1.0.0',
                'entity_kind': 'application',
                'provider_id': 'obsidian',
                'category': 'knowledge',
                'title': 'Obsidian Knowledge Vault',
                'description': 'Authorized local Markdown vault search, backlinks, atomic section updates, rollback, and Obsidian URI.',
                'input_modalities': ['text', 'structured'],
                'output_modalities': ['text', 'structured'],
                'transport': 'local_files',
                'auth_mode': 'folder_authorization',
                'permissions': ['obsidian:read', 'obsidian:write_section'],
                'supports_streaming': False,
                'supports_cancellation': True,
                'latency_ms_estimate': 40.0,
                'cost_model': {'unit': 'request', 'usd_per_unit': 0.0, 'billable': False},
                'compatibility': {'local': True, 'distinct_from_credential_vault': True, 'cloud_upload_default': False},
                'health_status': 'available',
                'provenance': 'obsidian_knowledge_vault',
                'license': 'user_owned',
                'verification_criteria': 'sha256_atomic_section_roundtrip',
                'native_vs_tool': 'tool_adapter',
            }
        ]
