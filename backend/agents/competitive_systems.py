"""Integrated AXX Competitive & Cognitive Subsystems.

Provides cohesive local authorities over shared SQLite state without duplicating
TaskGraph, CommandService, ActionExecutor, EventHub, or Memory permissions:
- ChronosService (temporal activity log + absence context recovery)
- EntityResolution & KnowledgeFabricService (conservative linking + contradictions)
- UniversalSearchService (cross-file, symbol, scene, memory, and fabric search)
- MeetingIntelligenceService (consent-gated transcript & brief structuring)
- ResearchEngineService (multi-source ingestion + injection sanitization + citations)
- DataIntelligenceService (CSV/JSON normalization, reconciliation & quote comparison)
- DocumentStudioService (Markdown/HTML/CSV/SVG/PDF/DOCX/XLSX/PPTX + readback verifier)
- ExecutiveControlService (hierarchical goals, priorities, budgets, preemption)
- SkillForgeService (parameterized demos, study notes/quizzes, holdout candidate eval)
- TimeMachineService & DigitalTwinService & HumanCollaborationService
"""
from __future__ import annotations

import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import html as html_lib
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from pypdf import PdfReader

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text

COLLABORATION_MODES = frozenset({'observe', 'guide', 'collaborate', 'delegate', 'review'})


def _utc_iso(ts: float | None = None) -> str:
    return dt.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=dt.timezone.utc).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _missing_value(value: Any) -> bool:
    return value is None or isinstance(value, str) and not value.strip()


def _currency_code(value: Any) -> str | None:
    code = value.strip().upper() if isinstance(value, str) else ''
    return code if re.fullmatch(r'[A-Z]{3}', code) else None


def _decimal_amount(value: Any) -> Decimal | None:
    try:
        amount = Decimal(str(value).strip())
        if not amount.is_finite():
            return None
        reported = float(amount)
        return amount if math.isfinite(reported) and (reported != 0 or amount == 0) else None
    except (InvalidOperation, ValueError, OverflowError):
        return None


def _report_amount(amount: Decimal) -> float:
    if not math.isfinite(amount):
        raise ValueError('Amount exceeds the supported numeric range')
    return round(float(amount), 4)


def _safe_resolve_under(path: str | Path, allowed_roots: list[Path] | None) -> Path:
    resolved = Path(path).resolve(strict=False)
    if allowed_roots:
        ok = False
        for root in allowed_roots:
            root_resolved = Path(root).resolve(strict=False)
            try:
                resolved.relative_to(root_resolved)
                ok = True
                break
            except ValueError:
                continue
        if not ok:
            raise PermissionError(f'Path outside allowed workspace roots: {resolved}')
    return resolved


def _atomic_write_bytes(target: Path, payload: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix='.axx_doc_', dir=str(target.parent))
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _pdf_escape(text: str) -> str:
    ascii_text = text.encode('latin-1', 'replace').decode('latin-1')
    return ascii_text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def _build_minimal_pdf(title: str, lines: list[str]) -> bytes:
    all_lines = [title] + [line for line in lines if str(line).strip()]
    stream_cmds = ['BT', '/F1 11 Tf', '54 750 Td']
    first = True
    for raw in all_lines[:42]:
        line = _pdf_escape(str(raw)[:110])
        if first:
            stream_cmds.append(f'({line}) Tj')
            first = False
        else:
            stream_cmds.append(f'0 -16 Td ({line}) Tj')
    stream_cmds.append('ET')
    stream_bytes = '\n'.join(stream_cmds).encode('latin-1')

    objects = [
        b'1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
        b'2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n',
        b'3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n',
        f'4 0 obj << /Length {len(stream_bytes)} >>\nstream\n'.encode('ascii') + stream_bytes + b'\nendstream\nendobj\n',
        b'5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode('ascii'))
    for off in offsets:
        out.extend(f'{off:010d} 00000 n \n'.encode('ascii'))
    out.extend(f'trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n'.encode('ascii'))
    return bytes(out)


def _xml_escape(text: str) -> str:
    return html_lib.escape(str(text), quote=True)


def _build_docx_bytes(title: str, paragraphs: list[str]) -> bytes:
    buf = io.BytesIO()
    body_paras = [f'<w:p><w:r><w:t>{_xml_escape(title)}</w:t></w:r></w:p>']
    for para in paragraphs:
        body_paras.append(f'<w:p><w:r><w:t>{_xml_escape(para)}</w:t></w:r></w:p>')
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body_paras)}<w:sectPr/></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', rels)
        zf.writestr('word/document.xml', doc_xml)
    return buf.getvalue()


def _col_letter(idx: int) -> str:
    name = ''
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        name = chr(65 + rem) + name
    return name


def _build_xlsx_bytes(sheet_name: str, rows: list[list[Any]]) -> bytes:
    buf = io.BytesIO()
    row_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells = []
        for c_idx, val in enumerate(row):
            ref = f'{_col_letter(c_idx)}{r_idx}'
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{_xml_escape(val)}</t></is></c>')
        row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>'
    )
    safe_name = _xml_escape((sheet_name or 'Data')[:31])
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{safe_name}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', root_rels)
        zf.writestr('xl/workbook.xml', workbook_xml)
        zf.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        zf.writestr('xl/worksheets/sheet1.xml', sheet_xml)
    return buf.getvalue()


def _build_pptx_bytes(slides: list[dict[str, Any]]) -> bytes:
    buf = io.BytesIO()
    slides = slides or [{'title': 'AXX Presentation', 'bullets': []}]
    sld_id_entries = []
    pres_rels = []
    ct_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
    ]
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, slide in enumerate(slides, start=1):
            title = str(slide.get('title') or f'Slide {idx}')
            bullets = [str(b) for b in (slide.get('bullets') or [])]
            texts = [title] + bullets
            p_nodes = ''.join(f'<a:p><a:r><a:t>{_xml_escape(t)}</a:t></a:r></a:p>' for t in texts)
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="2" name="Content"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{p_nodes}</p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:sld>'
            )
            zf.writestr(f'ppt/slides/slide{idx}.xml', slide_xml)
            sld_id_entries.append(f'<p:sldId id="{255 + idx}" r:id="rId{idx}"/>')
            pres_rels.append(
                f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{idx}.xml"/>'
            )
            ct_overrides.append(
                f'<Override PartName="/ppt/slides/slide{idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            )
        presentation_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<p:sldIdLst>{"".join(sld_id_entries)}</p:sldIdLst></p:presentation>'
        )
        pres_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{"".join(pres_rels)}</Relationships>'
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            '</Relationships>'
        )
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'{"".join(ct_overrides)}</Types>'
        )
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('_rels/.rels', root_rels)
        zf.writestr('ppt/presentation.xml', presentation_xml)
        zf.writestr('ppt/_rels/presentation.xml.rels', pres_rels_xml)
    return buf.getvalue()


def build_document_content(*, kind: str, title: str, sections: list[str] | None = None, rows: list[list[Any]] | None = None, slides: list[dict[str, Any]] | None = None) -> bytes:
    norm_kind = kind.lower().lstrip('.')
    secs = list(sections or [])
    if norm_kind in ('md', 'markdown'):
        content = (f'# {title}\n\n' + '\n\n'.join(secs) + '\n').encode('utf-8')
    elif norm_kind == 'html':
        body = ''.join(f'<p>{html_lib.escape(s)}</p>' for s in secs)
        content = f'<!doctype html><html><head><meta charset="utf-8"><title>{html_lib.escape(title)}</title></head><body><h1>{html_lib.escape(title)}</h1>{body}</body></html>'.encode('utf-8')
    elif norm_kind == 'csv':
        sio = io.StringIO()
        writer = csv.writer(sio)
        for row in (rows or [[title]]):
            writer.writerow(row)
        content = sio.getvalue().encode('utf-8')
    elif norm_kind == 'pdf':
        content = _build_minimal_pdf(title, secs)
    elif norm_kind == 'docx':
        content = _build_docx_bytes(title, secs)
    elif norm_kind == 'xlsx':
        content = _build_xlsx_bytes(title, rows or [['Title'], [title]])
    elif norm_kind == 'pptx':
        content = _build_pptx_bytes(slides or [{'title': title, 'bullets': secs}])
    else:
        raise ValueError(f'Unsupported document format: {kind}')
    return content


class CompetitiveSystemsManager:
    """Cohesive manager for Chronos, Knowledge Fabric, Search, Meeting, Research, Data, Document, Goal, Skill Forge, Time Machine & Twin."""

    def __init__(self, db_path: str | Path, *, runtime=None, allowed_roots: list[Path] | None = None):
        self.db_path = str(db_path)
        self.runtime = runtime
        self.allowed_roots = [Path(r).resolve() for r in (allowed_roots or [])]
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS nexus_chronos_events (
                    entry_id TEXT PRIMARY KEY,
                    conversation_id TEXT,
                    project_ref TEXT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    memory_generation INTEGER NOT NULL DEFAULT 0,
                    occurred_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_knowledge_entities (
                    entity_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    scope TEXT NOT NULL DEFAULT 'workspace',
                    source_ref TEXT NOT NULL,
                    attributes_json TEXT NOT NULL DEFAULT '{}',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_knowledge_edges (
                    edge_id TEXT PRIMARY KEY,
                    from_entity TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    to_entity TEXT NOT NULL,
                    evidence_ref TEXT NOT NULL,
                    contradiction_note TEXT,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_executive_goals (
                    goal_id TEXT PRIMARY KEY,
                    parent_goal_id TEXT,
                    conversation_id TEXT,
                    title TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 50,
                    state TEXT NOT NULL DEFAULT 'active',
                    budget_usd REAL NOT NULL DEFAULT 1.0,
                    spent_usd REAL NOT NULL DEFAULT 0.0,
                    deadline_utc TEXT,
                    criteria_json TEXT NOT NULL DEFAULT '[]',
                    verified_criteria INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_skill_forge (
                    skill_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    stage TEXT NOT NULL DEFAULT 'candidate',
                    fingerprint TEXT NOT NULL,
                    parameters_schema_json TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    holdout_score REAL,
                    holdout_cases INTEGER NOT NULL DEFAULT 0,
                    source_ref TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_time_machine (
                    snapshot_id TEXT PRIMARY KEY,
                    target_path TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    content_blob BLOB NOT NULL,
                    label TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_collab_modes (
                    scope_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    updated_by TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    # ---- Chronos & Absence Recovery ----
    def record_chronos(
        self,
        *,
        kind: str,
        title: str,
        source_ref: str,
        detail: dict[str, Any] | None = None,
        conversation_id: str | None = None,
        project_ref: str | None = None,
        occurred_at: float | None = None,
    ) -> dict[str, Any]:
        entry_id = 'chr-' + uuid.uuid4().hex[:12]
        ts = occurred_at if occurred_at is not None else time.time()
        gen = self._current_memory_generation(conversation_id)
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_chronos_events
                   (entry_id, conversation_id, project_ref, kind, title, detail_json, source_ref, memory_generation, occurred_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (entry_id, conversation_id, project_ref, kind, title[:240],
                 json.dumps(detail or {}, ensure_ascii=False), source_ref[:500], gen, ts),
            )
        return {'entry_id': entry_id, 'kind': kind, 'title': title, 'occurred_at': ts, 'occurred_at_utc': _utc_iso(ts)}

    def _current_memory_generation(self, conversation_id: str | None) -> int:
        if not conversation_id or self.runtime is None or self.runtime.chat_store is None:
            return 0
        try:
            row = self.runtime.chat_store.get_conversation(conversation_id) if hasattr(self.runtime.chat_store, 'get_conversation') else None
            if isinstance(row, dict):
                return int(row.get('memory_generation', 0))
        except Exception:
            pass
        return 0

    def absence_recovery(self, *, since_ts: float, conversation_id: str | None = None,
                        project_ref: str | None = None, before: dict[str, Any] | None = None) -> dict[str, Any]:
        if not math.isfinite(since_ts):
            raise ValueError('Recovery timestamp must be finite')
        sql = 'SELECT * FROM nexus_chronos_events WHERE occurred_at >= ?'
        params: list[Any] = [float(since_ts)]
        cur_gen = self._current_memory_generation(conversation_id)
        if conversation_id:
            sql += ' AND ((conversation_id = ? AND memory_generation >= ?) OR conversation_id IS NULL)'
            params.extend([conversation_id, cur_gen])
        if project_ref:
            sql += ' AND (project_ref = ? OR project_ref IS NULL)'
            params.append(project_ref)
        if before is not None:
            if (not isinstance(before, dict) or set(before) != {'occurred_at', 'entry_id'}
                    or type(before['occurred_at']) not in (int, float) or not math.isfinite(before['occurred_at'])
                    or not isinstance(before['entry_id'], str) or not re.fullmatch(r'chr-[a-f0-9]{12}', before['entry_id'])):
                raise ValueError('Invalid Chronos pagination cursor')
            sql += ' AND (occurred_at < ? OR (occurred_at = ? AND entry_id < ?))'
            params.extend([before['occurred_at'], before['occurred_at'], before['entry_id']])
        sql += ' ORDER BY occurred_at DESC, entry_id DESC LIMIT 201'
        with self._lock:
            rows = [dict(r) for r in self._db.execute(sql, params).fetchall()]
        has_older = len(rows) > 200
        rows = rows[:200]
        next_before = {key: rows[-1][key] for key in ('occurred_at', 'entry_id')} if has_older else None
        events = []
        for row in reversed(rows):
            events.append({
                'entry_id': row['entry_id'],
                'kind': row['kind'],
                'title': row['title'],
                'detail': json.loads(row['detail_json']),
                'source_ref': row['source_ref'],
                'occurred_at_utc': _utc_iso(row['occurred_at']),
            })
        return {
            'since_utc': _utc_iso(since_ts),
            'events_count': len(events),
            'events': events,
            'has_older': has_older,
            'next_before': next_before,
            'selection': 'most_recent_page_chronological',
            'forgotten_respect_checked': True,
        }

    def forget_conversation(self, conversation_id: str) -> None:
        with self._lock, self._db:
            self._db.execute('DELETE FROM nexus_chronos_events WHERE conversation_id = ?', (conversation_id,))
            self._db.execute('DELETE FROM nexus_executive_goals WHERE conversation_id = ?', (conversation_id,))

    # ---- Entity Resolution & Knowledge Fabric ----
    def upsert_entity(
        self,
        *,
        entity_id: str,
        kind: str,
        canonical_name: str,
        source_ref: str,
        aliases: list[str] | None = None,
        scope: str = 'workspace',
        attributes: dict[str, Any] | None = None,
        confidence: float = 1.0,
    ) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_knowledge_entities
                   (entity_id, kind, canonical_name, aliases_json, scope, source_ref, attributes_json, confidence, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(entity_id) DO UPDATE SET
                   canonical_name=excluded.canonical_name,
                   aliases_json=excluded.aliases_json,
                   scope=excluded.scope,
                   source_ref=excluded.source_ref,
                   attributes_json=excluded.attributes_json,
                   confidence=excluded.confidence,
                   updated_at=excluded.updated_at''',
                (entity_id, kind, canonical_name, json.dumps(aliases or []), scope, source_ref,
                 json.dumps(attributes or {}), float(confidence), now),
            )
        return {'entity_id': entity_id, 'kind': kind, 'canonical_name': canonical_name}

    def link_entities(
        self,
        *,
        from_entity: str,
        relation: str,
        to_entity: str,
        evidence_ref: str,
        contradiction_note: str | None = None,
    ) -> dict[str, Any]:
        edge_id = 'edge-' + uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_knowledge_edges
                   (edge_id, from_entity, relation, to_entity, evidence_ref, contradiction_note, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (edge_id, from_entity, relation, to_entity, evidence_ref, contradiction_note, now),
            )
        return {'edge_id': edge_id, 'from': from_entity, 'relation': relation, 'to': to_entity}

    def resolve_entities(self, text: str, *, extra_roots: list[Path] | None = None) -> dict[str, Any]:
        """Conservative canonical resolution: preserves ambiguity instead of guessing on multiple hits."""
        lowered = (text or '').casefold()
        with self._lock:
            entities = [dict(r) for r in self._db.execute('SELECT * FROM nexus_knowledge_entities').fetchall()]
        resolved: list[dict[str, Any]] = []
        ambiguous: list[dict[str, Any]] = []
        by_name: dict[str, list[dict[str, Any]]] = {}
        for row in entities:
            names = [row['canonical_name']] + json.loads(row['aliases_json'])
            for name in names:
                n = str(name or '').strip()
                if n and n.casefold() in lowered:
                    by_name.setdefault(n.casefold(), []).append(row)
                    break
        for key, candidates in by_name.items():
            if len(candidates) == 1:
                row = candidates[0]
                resolved.append({
                    'entity_id': row['entity_id'],
                    'kind': row['kind'],
                    'canonical_name': row['canonical_name'],
                    'source_ref': row['source_ref'],
                    'confidence': row['confidence'],
                })
            else:
                ambiguous.append({
                    'mention': key,
                    'candidates': [{'entity_id': c['entity_id'], 'kind': c['kind'], 'source_ref': c['source_ref']} for c in candidates],
                })
        # Also resolve explicit workspace file paths mentioned in text
        roots = [Path(r).resolve() for r in (extra_roots or self.allowed_roots)]
        for token in re.findall(r'[\w./\\:-]+\.(?:py|md|txt|csv|json|pdf|docx|xlsx|pptx|svg|glb|js|ts)', text or ''):
            for root in roots:
                cand = (root / token).resolve(strict=False)
                try:
                    cand.relative_to(root)
                except ValueError:
                    continue
                if cand.exists():
                    resolved.append({
                        'entity_id': f'file:{cand}',
                        'kind': 'file',
                        'canonical_name': cand.name,
                        'source_ref': str(cand),
                        'confidence': 1.0,
                    })
                    break
        return {'resolved': resolved, 'ambiguous': ambiguous}

    def query_fabric(self, entity_or_query: str) -> dict[str, Any]:
        q = f'%{entity_or_query}%'
        with self._lock:
            ents = [dict(r) for r in self._db.execute(
                'SELECT * FROM nexus_knowledge_entities WHERE entity_id LIKE ? OR canonical_name LIKE ? OR aliases_json LIKE ?',
                (q, q, q),
            ).fetchall()]
            edges = [dict(r) for r in self._db.execute(
                'SELECT * FROM nexus_knowledge_edges WHERE from_entity LIKE ? OR to_entity LIKE ? OR evidence_ref LIKE ?',
                (q, q, q),
            ).fetchall()]
        return {
            'entities': [{
                'entity_id': e['entity_id'],
                'kind': e['kind'],
                'canonical_name': e['canonical_name'],
                'source_ref': e['source_ref'],
                'attributes': json.loads(e['attributes_json']),
            } for e in ents],
            'edges': edges,
        }

    # ---- Universal Search ----
    def universal_search(
        self,
        query: str,
        *,
        roots: list[Path] | None = None,
        act_id: str | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        terms = [t.casefold() for t in re.findall(r'[A-Za-z0-9_áéíóúñÁÉÍÓÚÑ.-]{2,}', query or '')]
        if not terms:
            return {'query': query, 'hits': [], 'citations': []}
        hits: list[dict[str, Any]] = []
        # 1. Knowledge Fabric
        fabric = self.query_fabric(terms[0])
        for ent in fabric['entities']:
            hits.append({
                'source_type': 'knowledge_fabric',
                'title': ent['canonical_name'],
                'source_ref': ent['source_ref'],
                'snippet': json.dumps(ent['attributes'], ensure_ascii=False)[:180],
            })
        # 2. Local files inside allowed roots
        search_roots = [Path(r).resolve() for r in (roots or self.allowed_roots)]
        for root in search_roots:
            if not root.exists():
                continue
            for p in root.rglob('*'):
                if len(hits) >= limit:
                    break
                if not p.is_file() or p.suffix.casefold() not in {'.md', '.txt', '.py', '.json', '.csv', '.js', '.ts', '.html'}:
                    continue
                try:
                    resolved = p.resolve(strict=True)
                    resolved.relative_to(root)
                    if resolved.stat().st_size > 512 * 1024:
                        continue
                    content = resolved.read_text(encoding='utf-8', errors='replace')
                except OSError:
                    continue
                low = content.casefold()
                if all(t in low or t in resolved.name.casefold() for t in terms[:2]):
                    pos = low.find(terms[0])
                    snippet = content[max(0, pos - 40): pos + 140].replace('\n', ' ') if pos >= 0 else resolved.name
                    hits.append({
                        'source_type': 'workspace_file',
                        'title': resolved.name,
                        'source_ref': str(resolved),
                        'snippet': snippet,
                    })
        # 3. Runtime scenes / projects / private act memory
        if self.runtime is not None:
            if getattr(self.runtime, 'scenes', None) is not None:
                try:
                    with self.runtime.scenes._connect() as db:
                        for row in db.execute('SELECT document_id, doc_json FROM spatial_scenes_v2 LIMIT 50').fetchall():
                            blob = (row['document_id'] + ' ' + row['doc_json']).casefold()
                            if terms[0] in blob:
                                hits.append({
                                    'source_type': 'spatial_scene',
                                    'title': row['document_id'],
                                    'source_ref': f"scene:{row['document_id']}",
                                    'snippet': row['doc_json'][:140],
                                })
                except Exception:
                    pass
            if act_id and getattr(self.runtime, 'registry', None) is not None:
                try:
                    for item in self.runtime.registry.search_private_memory(act_id, query, limit=5):
                        hits.append({
                            'source_type': 'act_private_memory',
                            'title': f'Act {act_id}',
                            'source_ref': f"act_memory:{act_id}:{item.get('entry_id', '')}",
                            'snippet': str(item.get('content', ''))[:160],
                        })
                except Exception:
                    pass
        hits = hits[:limit]
        citations = [{'source_type': h['source_type'], 'source_ref': h['source_ref']} for h in hits]
        return {'query': query, 'count': len(hits), 'hits': hits, 'citations': citations}

    # ---- Meeting Intelligence ----
    def prepare_meeting_brief(
        self,
        *,
        title: str,
        participants: list[str],
        project_ref: str | None = None,
        decisions: list[str] | None = None,
    ) -> dict[str, Any]:
        related = self.query_fabric(project_ref or title)
        return {
            'title': title,
            'participants': list(participants),
            'project_ref': project_ref,
            'prior_decisions': list(decisions or []),
            'related_entities': related['entities'][:10],
            'open_questions': [f'Confirmar responsables y fechas para {title}'],
            'generated_at_utc': _utc_iso(),
        }

    def structure_transcript(
        self,
        *,
        transcript_text: str,
        consent_recorded: bool,
        meeting_id: str | None = None,
        participants: list[str] | None = None,
    ) -> dict[str, Any]:
        if consent_recorded is not True:
            raise PermissionError('Hidden audio/meeting capture forbidden: explicit participant consent required.')
        if not isinstance(transcript_text, str) or not 1 <= len(transcript_text.strip()) <= 200000:
            raise ValueError('Transcript must contain 1 to 200000 characters')
        resolved_meeting_id = meeting_id or f'mtg-{uuid.uuid4().hex[:8]}'
        sanitized = inspect_and_sanitize_untrusted_text(transcript_text)
        decisions: list[dict[str, Any]] = []
        action_items: list[dict[str, Any]] = []
        for idx, raw_line in enumerate(sanitized['sanitized_text'].splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            low = line.casefold()
            speaker_match = re.match(r'^([A-Za-zÁÉÍÓÚÑáéíóúñ0-9_ .-]{2,32}):\s*(.+)$', line)
            speaker = speaker_match.group(1).strip() if speaker_match else 'undetermined'
            body = speaker_match.group(2).strip() if speaker_match else line
            due_match = re.search(r'\b(20\d{2}-\d{2}-\d{2}|mañana|viernes|lunes)\b', body, re.IGNORECASE)
            due = due_match.group(1) if due_match else 'undetermined'
            if any(k in low for k in ('acordamos', 'decisión', 'decision', 'agreed', 'approved')):
                decisions.append({'line': idx, 'text': body, 'speaker': speaker, 'source_ref': f'meeting:{resolved_meeting_id}#L{idx}'})
            if any(k in low for k in ('acción', 'action:', 'todo', 'preparar', 'enviar', 'revisar', 'assign')):
                action_items.append({'line': idx, 'task': body, 'owner': speaker, 'due': due, 'source_ref': f'meeting:{resolved_meeting_id}#L{idx}'})
        return {
            'meeting_id': resolved_meeting_id,
            'source_type': 'supplied_transcript',
            'transcript_sha256': hashlib.sha256(transcript_text.encode('utf-8')).hexdigest(),
            'line_reference_basis': 'sanitized_transcript',
            'sanitized_transcript_sha256': hashlib.sha256(sanitized['sanitized_text'].encode('utf-8')).hexdigest(),
            'extraction_kind': 'heuristic_candidates_require_review',
            'participants': list(participants or []),
            'consent_recorded': True,
            'decisions': decisions,
            'action_items': action_items,
            'prompt_injection_findings': sanitized.get('matched_patterns', []),
            'follow_up_draft': {
                'subject': f'Seguimiento: {meeting_id or "reunión"}',
                'requires_approval_to_send': True,
                'summary_lines': [d['text'] for d in decisions] + [f"[{a['owner']}] {a['task']}" for a in action_items],
            },
        }

    # ---- Research Engine ----
    def compile_research(
        self,
        *,
        query: str,
        source_paths: list[str | Path],
        allowed_roots: list[Path] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(query, str) or len(query) > 4000:
            raise ValueError('Research query must be text within 4000 characters')
        if not isinstance(source_paths, list) or len(source_paths) > 16:
            raise ValueError('Research accepts at most 16 local sources')
        roots = [Path(r).resolve() for r in (allowed_roots or self.allowed_roots)]
        sources, blocked_injections, findings = [], [], []
        terms = [t.casefold() for t in re.findall(r'[A-Za-z0-9_áéíóúñÁÉÍÓÚÑ.-]{3,}', query)]
        total_bytes, matched, source_truncated = 0, 0, False
        for raw in source_paths:
            path = _safe_resolve_under(raw, roots or None)
            if not path.exists():
                sources.append({'path': str(path), 'status': 'missing'})
                continue
            with path.open('rb') as stream:
                content = stream.read(8 * 1024 * 1024 + 1)
                modified_utc = _utc_iso(os.fstat(stream.fileno()).st_mtime)
            total_bytes += len(content)
            if len(content) > 8 * 1024 * 1024 or total_bytes > 32 * 1024 * 1024:
                raise ValueError('Research source byte budget exceeded')
            source_sha = _sha256_bytes(content)
            is_pdf = path.suffix.casefold() == '.pdf'
            if is_pdf:
                reader = PdfReader(io.BytesIO(content))
                if reader.is_encrypted:
                    sources.append({'path': str(path), 'status': 'encrypted', 'sha256': source_sha})
                    continue
                page_count = len(reader.pages)
                units = ((number + 1, reader.pages[number].extract_text() or '') for number in range(min(page_count, 100)))
            else:
                page_count = None
                units = [(None, content.decode('utf-8', errors='replace'))]
            truncated = bool(is_pdf and page_count > 100)
            source_info = {'path': str(path), 'status': 'verified', 'sha256': source_sha,
                           'modified_utc': modified_utc, 'trust': 'untrusted_source',
                           'verification_scope': 'source_bytes_and_extraction_only', 'page_count': page_count}
            text_budget = 1024 * 1024
            pages_processed = 0
            for page, text in units:
                if len(text) > text_budget:
                    text = text[:text_budget]
                    truncated = True
                text_budget -= len(text)
                sanitized = inspect_and_sanitize_untrusted_text(text)
                safe_text = sanitized['sanitized_text']
                processed_sha = _sha256_bytes(safe_text.encode('utf-8'))
                pages_processed += int(page is not None)
                if sanitized.get('injection_detected'):
                    blocked_injections.append({'source': str(path), 'page': page, 'patterns': sanitized.get('matched_patterns', [])})
                for line_no, line in enumerate(safe_text.splitlines(), start=1):
                    clean = line.strip()
                    if clean and (not terms or any(term in clean.casefold() for term in terms)):
                        matched += 1
                        if len(findings) < 40:
                            locator = f'page={page}&processed_line={line_no}' if page else f'processed_line={line_no}'
                            findings.append({'claim': clean[:300], 'source_ref': f'{path}#{locator}',
                                'page': page, 'processed_line': line_no, 'source_sha256': source_sha,
                                'processed_text_sha256': processed_sha, 'reference_basis': 'sanitized_page' if page else 'sanitized_text',
                                'date_utc': modified_utc, 'date_kind': 'file_modified_time',
                                'classification': 'reported_source_claim', 'independently_verified': False,
                                'excerpt_truncated': len(clean) > 300})
                if text_budget <= 0:
                    truncated = True
                    break
            source_info.update(pages_processed=pages_processed, extraction_truncated=truncated)
            sources.append(source_info)
            source_truncated = source_truncated or truncated
        return {'query': query, 'sources': sources, 'findings': findings,
            'quarantined_injections': blocked_injections,
            'coverage': {'matching_lines': matched, 'returned_findings': len(findings),
                         'omitted_matching_lines': matched - len(findings), 'extraction_truncated': source_truncated},
            'summary_generated': False,
            'limitations': ['Local keyword evidence extraction, not a semantic summary or independent fact verification.',
                           'PDF decoder resource isolation and native long-document acceptance remain separate gates.'],
            'generated_at_utc': _utc_iso()}

    # ---- Data Intelligence ----
    def reconcile_csv_and_expenses(
        self,
        *,
        csv_path: str | Path,
        expected_total: float | None = None,
        currency: str = 'USD',
        allowed_roots: list[Path] | None = None,
    ) -> dict[str, Any]:
        path = _safe_resolve_under(csv_path, allowed_roots or self.allowed_roots or None)
        with path.open('r', encoding='utf-8-sig', newline='') as handle:
            text = handle.read(1024 * 1024 + 1)
        return reconcile_csv_text(text, source_path=str(path), expected_total=expected_total, currency=currency)

    def compare_quotes(self, quotes: list[dict[str, Any]]) -> dict[str, Any]:
        if not quotes:
            raise ValueError('At least one quote is required')
        complete: dict[str, list[tuple[Decimal, int, dict[str, Any]]]] = {}
        incomplete: list[dict[str, Any]] = []
        currencies: set[str] = set()
        for q in quotes:
            if not isinstance(q, dict):
                raise ValueError('Each quote must be an object')
            vendor = q.get('vendor')
            vendor = vendor.strip() if isinstance(vendor, str) else None
            price = _decimal_amount(q.get('total_price'))
            if price is not None and price < 0:
                price = None
            currency_code = _currency_code(q.get('currency'))
            days = _decimal_amount(q.get('delivery_days'))
            delivery_days = int(days) if days is not None and days >= 0 and days == days.to_integral_value() else None
            missing_fields = [key for key in ('vendor', 'total_price', 'currency', 'delivery_days')
                              if _missing_value(q.get(key))]
            normalized = {
                'vendor': vendor or None,
                'total_price': float(price) if price is not None else None,
                'currency': currency_code,
                'delivery_days': delivery_days,
                'terms': str(q.get('terms') or ''),
            }
            invalid_fields = [key for key in ('vendor', 'total_price', 'currency', 'delivery_days')
                              if normalized[key] is None and key not in missing_fields]
            normalized.update(missing_fields=missing_fields, invalid_fields=invalid_fields)
            if currency_code is not None:
                currencies.add(currency_code)
            if currency_code is not None and vendor and price is not None and delivery_days is not None:
                complete.setdefault(currency_code, []).append((price, delivery_days, normalized))
            else:
                incomplete.append(normalized)

        normalized_quotes = []
        lowest_complete_by_currency = {}
        for code, group in sorted(complete.items()):
            group.sort(key=lambda item: (item[0], item[1]))
            normalized_quotes.extend(item[2] for item in group)
            lowest_complete_by_currency[code] = group[0][2]['vendor']
        comparison_complete = len(currencies) == 1 and not incomplete
        normalized_quotes.extend(incomplete)
        return {
            'quotes': normalized_quotes,
            'lowest_price_vendor': normalized_quotes[0]['vendor'] if comparison_complete else None,
            'lowest_complete_quote_by_currency': lowest_complete_by_currency,
            'comparison_complete': comparison_complete,
            'mixed_currency_warning': len(currencies) > 1,
        }

    # ---- Document Studio ----
    def create_and_verify_document(
        self,
        *,
        output_path: str | Path,
        kind: str,
        title: str,
        sections: list[str] | None = None,
        rows: list[list[Any]] | None = None,
        slides: list[dict[str, Any]] | None = None,
        allowed_roots: list[Path] | None = None,
    ) -> dict[str, Any]:
        target = _safe_resolve_under(output_path, allowed_roots or self.allowed_roots or None)
        content = build_document_content(kind=kind, title=title, sections=sections, rows=rows, slides=slides)
        _atomic_write_bytes(target, content)
        return self.verify_document(target, expected_kind=kind.lower().lstrip('.'))

    @staticmethod
    def verify_document(path: str | Path, *, expected_kind: str | None = None) -> dict[str, Any]:
        target = Path(path).resolve(strict=True)
        raw = target.read_bytes()
        sha = _sha256_bytes(raw)
        kind = (expected_kind or target.suffix.lstrip('.')).lower()
        details: dict[str, Any] = {}
        if kind == 'pdf':
            reader = PdfReader(str(target))
            extracted = '\n'.join((p.extract_text() or '') for p in reader.pages)
            details = {'page_count': len(reader.pages), 'text_chars': len(extracted), 'preview': extracted[:160]}
        elif kind == 'docx':
            with zipfile.ZipFile(target, 'r') as zf:
                doc_xml = zf.read('word/document.xml')
                root = ET.fromstring(doc_xml)
                texts = [n.text or '' for n in root.iter() if n.tag.endswith('}t')]
                details = {'entries': zf.namelist(), 'paragraph_tokens': len(texts), 'preview': ' '.join(texts)[:160]}
        elif kind == 'xlsx':
            with zipfile.ZipFile(target, 'r') as zf:
                wb_xml = ET.fromstring(zf.read('xl/workbook.xml'))
                sheet_xml = ET.fromstring(zf.read('xl/worksheets/sheet1.xml'))
                sheets = [n.attrib.get('name', '') for n in wb_xml.iter() if n.tag.endswith('}sheet')]
                rows_count = sum(1 for n in sheet_xml.iter() if n.tag.endswith('}row'))
                details = {'sheets': sheets, 'rows_count': rows_count}
        elif kind == 'pptx':
            with zipfile.ZipFile(target, 'r') as zf:
                slide_files = [n for n in zf.namelist() if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
                for sf in slide_files:
                    ET.fromstring(zf.read(sf))
                details = {'slides_count': len(slide_files), 'slide_files': sorted(slide_files)}
        elif kind == 'csv':
            text = raw.decode('utf-8')
            details = {'rows_count': len(list(csv.reader(io.StringIO(text))))}
        else:
            text = raw.decode('utf-8')
            details = {'chars': len(text), 'lines': len(text.splitlines())}
        return {
            'path': str(target),
            'kind': kind,
            'bytes': len(raw),
            'sha256': sha,
            'postconditions_passed': True,
            'verification': details,
        }

    # ---- Executive Control (Goals & Priority Preemption) ----
    def upsert_goal(
        self,
        *,
        goal_id: str,
        title: str,
        conversation_id: str | None = None,
        parent_goal_id: str | None = None,
        priority: int = 50,
        budget_usd: float = 1.0,
        deadline_utc: str | None = None,
        criteria: list[str] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_executive_goals
                   (goal_id, parent_goal_id, conversation_id, title, priority, state, budget_usd, deadline_utc, criteria_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)
                   ON CONFLICT(goal_id) DO UPDATE SET
                   title=excluded.title, priority=excluded.priority, deadline_utc=excluded.deadline_utc,
                   criteria_json=excluded.criteria_json, updated_at=excluded.updated_at''',
                (goal_id, parent_goal_id, conversation_id, title, int(priority), float(budget_usd),
                 deadline_utc, json.dumps(criteria or []), now, now),
            )
        return self.list_goals(conversation_id=conversation_id)

    def set_goal_priority(self, goal_id: str, priority: int, *, state: str | None = None) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            if state is not None:
                self._db.execute('UPDATE nexus_executive_goals SET priority=?, state=?, updated_at=? WHERE goal_id=?',
                                 (int(priority), state, now, goal_id))
            else:
                self._db.execute('UPDATE nexus_executive_goals SET priority=?, updated_at=? WHERE goal_id=?',
                                 (int(priority), now, goal_id))
            row = self._db.execute('SELECT * FROM nexus_executive_goals WHERE goal_id=?', (goal_id,)).fetchone()
        if not row:
            raise ValueError(f'Unknown goal_id: {goal_id}')
        return dict(row)

    def list_goals(self, *, conversation_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            if conversation_id:
                rows = self._db.execute(
                    'SELECT * FROM nexus_executive_goals WHERE conversation_id=? ORDER BY priority DESC, updated_at DESC',
                    (conversation_id,),
                ).fetchall()
            else:
                rows = self._db.execute('SELECT * FROM nexus_executive_goals ORDER BY priority DESC, updated_at DESC').fetchall()
        return {'goals': [dict(r) for r in rows]}

    # ---- Skill Forge & Pedagogical Notes ----
    def forge_skill(
        self,
        *,
        name: str,
        parameters_schema: dict[str, Any],
        steps: list[dict[str, Any]],
        source_ref: str,
        holdout_inputs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload = json.dumps({'name': name, 'schema': parameters_schema, 'steps': steps}, sort_keys=True)
        fp = _sha256_bytes(payload.encode('utf-8'))
        skill_id = 'skf-' + fp[:12]
        passed = 0
        req_keys = set(parameters_schema.get('required', []))
        for case in (holdout_inputs or []):
            if req_keys.issubset(case.keys()):
                passed += 1
        total = len(holdout_inputs or [])
        score = round(passed / total, 3) if total else None
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_skill_forge
                   (skill_id, name, version, stage, fingerprint, parameters_schema_json, steps_json, holdout_score, holdout_cases, source_ref, created_at)
                   VALUES (?, ?, 1, 'candidate', ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(skill_id) DO UPDATE SET
                   holdout_score=excluded.holdout_score, holdout_cases=excluded.holdout_cases''',
                (skill_id, name, fp, json.dumps(parameters_schema), json.dumps(steps), score, total, source_ref, now),
            )
        return {
            'skill_id': skill_id,
            'name': name,
            'stage': 'candidate',
            'fingerprint': fp,
            'holdout_cases': total,
            'holdout_score': score,
            'auto_promoted': False,
        }

    def generate_study_package(self, *, topic: str, notes_text: str) -> dict[str, Any]:
        lines = [line.strip('-* ').strip() for line in notes_text.splitlines() if len(line.strip()) > 12]
        concepts = lines[:8]
        flashcards = []
        quiz = []
        for idx, concept in enumerate(concepts[:5], start=1):
            flashcards.append({'id': f'fc-{idx}', 'prompt': f'Explica el punto clave #{idx} sobre {topic}', 'answer': concept})
            quiz.append({'id': f'q-{idx}', 'question': f'¿Cuál afirmación corresponde a {topic} (#{idx})?', 'expected_point': concept})
        return {'topic': topic, 'concepts_count': len(concepts), 'flashcards': flashcards, 'quiz': quiz}

    # ---- Time Machine & Digital Twin & Human Collaboration ----
    def create_snapshot(self, *, target_path: str | Path, label: str = 'manual', allowed_roots: list[Path] | None = None) -> dict[str, Any]:
        path = _safe_resolve_under(target_path, allowed_roots or self.allowed_roots or None)
        raw = path.read_bytes()
        sha = _sha256_bytes(raw)
        snap_id = 'tm-' + uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO nexus_time_machine (snapshot_id, target_path, content_sha256, content_blob, label, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (snap_id, str(path), sha, raw, label, now),
            )
        return {'snapshot_id': snap_id, 'target_path': str(path), 'content_sha256': sha, 'label': label, 'created_at_utc': _utc_iso(now)}

    def restore_snapshot(self, *, snapshot_id: str, expected_current_sha256: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_time_machine WHERE snapshot_id=?', (snapshot_id,)).fetchone()
        if not row:
            raise ValueError(f'Unknown snapshot_id: {snapshot_id}')
        target = Path(row['target_path']).resolve(strict=False)
        if target.exists():
            actual_sha = _sha256_bytes(target.read_bytes())
            if actual_sha != expected_current_sha256:
                raise RuntimeError(f'TIME_MACHINE_CONFLICT: disk modified ({actual_sha} != {expected_current_sha256})')
        _atomic_write_bytes(target, bytes(row['content_blob']))
        restored_sha = _sha256_bytes(target.read_bytes())
        return {'snapshot_id': snapshot_id, 'target_path': str(target), 'restored_sha256': restored_sha, 'restored': True}

    def set_collaboration_mode(self, scope_id: str, mode: str, updated_by: str = 'user') -> dict[str, Any]:
        if mode not in COLLABORATION_MODES:
            raise ValueError(f'Unsupported collaboration mode: {mode}')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_collab_modes (scope_id, mode, updated_by, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(scope_id) DO UPDATE SET mode=excluded.mode, updated_by=excluded.updated_by, updated_at=excluded.updated_at''',
                (scope_id, mode, updated_by, now),
            )
        return {'scope_id': scope_id, 'mode': mode, 'permissions_escalated': False, 'updated_at_utc': _utc_iso(now)}

    def digital_twin_snapshot(self) -> dict[str, Any]:
        twin: dict[str, Any] = {
            'captured_at_utc': _utc_iso(),
            'active_goals': self.list_goals()['goals'][:20],
            'authorities': {},
        }
        if self.runtime is not None:
            with self.runtime.task_graph._connect() as db:
                runs = db.execute('SELECT COUNT(*) FROM task_graph_runs').fetchone()[0]
                nodes = db.execute('SELECT state, COUNT(*) AS cnt FROM task_graph_nodes GROUP BY state').fetchall()
            twin['authorities'] = {
                'task_runs': runs,
                'task_nodes_by_state': {r['state']: r['cnt'] for r in nodes},
                'code_projects': len(self.runtime.code_projects.list_projects()) if getattr(self.runtime, 'code_projects', None) else 0,
                'scenes_store': True if getattr(self.runtime, 'scenes', None) else False,
                'active_focus_leases': len(self.runtime.leases.list_active()) if hasattr(getattr(self.runtime, 'leases', None), 'list_active') else 0,
                'command_adapters': len(self.runtime.command_service.adapters) if getattr(self.runtime, 'command_service', None) else 0,
            }
        return twin


def reconcile_csv_text(text: str, *, source_path: str, expected_total=None, currency='USD'):
    """Existing Decimal reconciliation on an already approved bounded snapshot."""
    if not isinstance(text, str) or len(text.encode('utf-8')) > 1024 * 1024:
        raise ValueError('CSV exceeds 1 MiB')
    reader = csv.DictReader(io.StringIO(text, newline=''), strict=True)
    names = reader.fieldnames
    if not names or len(names) > 32 or any(not n or len(n)>128 for n in names) or len(set(names))!=len(names):
        raise ValueError('CSV needs unique bounded column names')
    currency_code = _currency_code(currency)
    if currency_code is None:
        raise ValueError('Expected an explicit three-letter currency code')
    expected = _decimal_amount(expected_total)
    if expected_total is not None and expected is None:
        raise ValueError('Expected total must be a finite number')
    rows: list[dict[str, Any]] = []
    currencies_seen: set[str] = set()
    anomalies: list[str] = []
    subtotals: dict[str, Decimal] = {}
    first_rows: dict[tuple[Any, ...], int] = {}
    potential_duplicates: list[dict[str, Any]] = []
    for idx, row in enumerate(reader, start=1):
        if idx > 500 or None in row or any(v is None or len(v)>200 for v in row.values()):
            raise ValueError('CSV exceeds 500 rows or 200 characters per cell, or has irregular columns')
        amt_raw = row.get('amount') or row.get('total') or row.get('cost')
        amount = _decimal_amount(amt_raw)
        cur_raw = row.get('currency')
        row_cur = _currency_code(cur_raw)
        label = (row.get('item') or row.get('name') or '').strip()
        if row_cur is None:
            issue = 'missing' if _missing_value(cur_raw) else 'invalid'
            anomalies.append(f'Row {idx}: {issue} currency')
        else:
            currencies_seen.add(row_cur)
            if row_cur != currency_code:
                anomalies.append(f'Row {idx}: mixed currency {row_cur} vs expected {currency_code}')
        if amount is None:
            issue = 'missing' if _missing_value(amt_raw) else 'invalid'
            anomalies.append(f'Row {idx}: {issue} amount')
        if amount is not None and row_cur is not None:
            subtotals[row_cur] = subtotals.get(row_cur, Decimal(0)) + amount
            ref = (row.get('receipt_id') or row.get('transaction_id') or '').strip()
            fingerprint = None
            if ref:
                fingerprint = ('reference', ref)
            elif label:
                fingerprint = ('values', label.casefold(), row_cur, amount)
            if fingerprint is not None:
                first = first_rows.setdefault(fingerprint, idx)
                if first != idx:
                    anomalies.append(f'Row {idx}: potential duplicate of row {first}')
                    potential_duplicates.append({'row': idx, 'first_row': first, 'basis': fingerprint[0]})
        rows.append({'row': idx, 'item': label or f'row-{idx}',
                     'amount': _report_amount(amount) if amount is not None else None, 'currency': row_cur})
    totals = {code: _report_amount(value) for code, value in sorted(subtotals.items())}
    total = subtotals.get(currency_code)
    discrepancy = _report_amount(total - expected) if total is not None and expected is not None else None
    return {
        'source_path': str(source_path),
        'row_count': len(rows),
        'currency': currency_code,
        'currencies_seen': sorted(currencies_seen),
        'computed_total': totals.get(currency_code),
        'totals_by_currency': totals,
        'expected_total': expected_total,
        'discrepancy': discrepancy,
        'reconciled': total is not None and expected is not None and total == expected and not anomalies,
        'anomalies': anomalies,
        'potential_duplicates': potential_duplicates,
        'rows': rows,
    }

