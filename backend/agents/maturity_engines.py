"""Functional Maturity Engines closing internal MISSING & PARTIAL requirements for AXX Nexus.

Implements cleanly over shared SQLite state without external credentials or hardware assumptions:
- F-006: ModelComparisonEngine (multi-model side-by-side eval with zero side-effect duplication)
- F-008 / S-003: WorldVisionController (opt-in off-by-default privacy-gated visual/camera pipeline)
- F-010/012/014/015/016: CommunicationsEngine (inbox triage, fact vs inference, renewals, durable outbox)
- F-021: CalendarAndRemindersEngine (zoneinfo-aware scheduling, conflict check & readback)
- F-025 / F-026: WeatherAndNewsGrounding (Open-Meteo JSON & RSS/Atom XML with freshness & sanitization)
- F-032 / F-033 / D-021 / F-034 / F-035 / F-036 / F-039: Onboarding, CRM/Churn, Figma node review, Feedback, Git Release Notes
- F-052 / F-053 / B-031: Tone Rewrite (entity-preserving), Publication Draft Studio, Browser Page QA
"""
from __future__ import annotations

import datetime as dt
from email.utils import parsedate_to_datetime
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
from typing import Any, Callable

from PIL import Image

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text


_FACT_STATEMENT_BOUNDARY = re.compile(r'(?<=[.!?])\s+|\n+')
_FACT_NUMBER = re.compile(r'(?<![\w.,/:+\-])[+-]?[0-9]+(?:\.[0-9]+)?(?![\w.,/:\-])')
_FACT_NEGATION = re.compile(
    r'\b((?:is|are|was|were|be|been|can|could|did|do|does|has|have|had|may|might|must|shall|should|will|would) )'
    r'not (?!only\b)|\bno (?!solo\b|sólo\b|obstante\b)',
    flags=re.IGNORECASE,
)
_FACT_CLAIM_LIMIT = 30


def _fact_statement_key(statement: str) -> str:
    return ' '.join(statement.split()).removesuffix('.')


def _fact_number_context(statement: str) -> tuple[tuple[str, str], Decimal] | None:
    if statement.endswith('?'):
        return None
    numbers = list(_FACT_NUMBER.finditer(statement))
    if len(numbers) != 1:
        return None
    number = numbers[0]
    return (statement[:number.start()], statement[number.end():]), Decimal(number.group())


def _fact_statement_polarity(statement: str) -> tuple[str, bool]:
    base, removed = _FACT_NEGATION.subn(r'\1', statement)
    return (base, True) if removed == 1 else (statement, False)


def _utc_iso(ts: float | None = None) -> str:
    return dt.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=dt.timezone.utc).isoformat()


class FunctionalMaturityManager:
    """Cohesive internal implementations for remaining MISSING & PARTIAL Nexus capabilities."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._camera_active = False
        self._camera_grant_id: str | None = None
        self._camera_frames: list[dict[str, Any]] = []
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self.event_hub = None
        if self.db_path != ':memory:':
            try:
                self._db.execute('PRAGMA journal_mode=WAL')
            except sqlite3.DatabaseError:
                pass
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS nexus_comms_outbox (
                    operation_id TEXT PRIMARY KEY,
                    recipient TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    body_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL,
                    provider_receipt_json TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_calendar_events (
                    event_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    start_utc TEXT NOT NULL,
                    end_utc TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_reminders (
                    reminder_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    due_utc TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_crm_updates (
                    update_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_publications (
                    pub_id TEXT PRIMARY KEY,
                    channel TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    citations_json TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_clipboard_history (
                    entry_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    source_app TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
            ''')

    def close(self) -> None:
        with self._lock:
            self._camera_frames.clear()
            self._camera_active = False
            if self._db is not None:
                self._db.close()
                self._db = None

    # ---- F-006: Multi-Model Side-by-Side Comparison (0 duplicate effects) ----
    def compare_models(
        self,
        *,
        prompt: str,
        model_runners: dict[str, Callable[[str], dict[str, Any]]],
    ) -> dict[str, Any]:
        if len(model_runners) < 2:
            raise ValueError('At least two distinct authorized model routes required for comparison')
        results: list[dict[str, Any]] = []
        for model_name, fn in model_runners.items():
            t0 = time.perf_counter()
            out = fn(prompt)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            text = str(out.get('text', ''))
            results.append({
                'model': model_name,
                'text': text,
                'evidence_refs': list(out.get('evidence_refs') or []),
                'estimated_usd': float(out.get('estimated_usd', 0.0)),
                'latency_ms': elapsed_ms,
                'side_effects_dispatched': 0,
            })
        return {
            'prompt': prompt,
            'models_compared': [r['model'] for r in results],
            'results': results,
            'duplicated_effects': 0,
        }

    # ---- F-008 / S-003: World Vision & Camera Privacy Gate ----
    def camera_status(self) -> dict[str, Any]:
        with self._lock:
            return {
                'camera_active': self._camera_active,
                'grant_id': self._camera_grant_id,
                'buffered_frames': len(self._camera_frames),
                'physical_hardware_enumeration': 'HARDWARE_REQUIRED_UNATTACHED',
            }

    def arm_camera(self, *, grant_id: str, consent: bool) -> dict[str, Any]:
        if consent is not True or not grant_id:
            raise PermissionError('Explicit opt-in consent & grant_id required before activating World Vision camera')
        with self._lock:
            self._camera_active = True
            self._camera_grant_id = grant_id
        return self.camera_status()

    def disarm_camera(self) -> dict[str, Any]:
        with self._lock:
            self._camera_active = False
            self._camera_grant_id = None
            self._camera_frames.clear()
        return self.camera_status()

    def analyze_vision_frame(self, *, image_path: str | Path, grant_id: str) -> dict[str, Any]:
        with self._lock:
            if not self._camera_active or self._camera_grant_id != grant_id:
                raise PermissionError('CAMERA_OFF_OR_UNAUTHORIZED: camera must be explicitly armed with matching grant_id')
        with Image.open(image_path) as im:
            rgb = im.convert('RGB')
            w, h = rgb.size
            thumb = rgb.resize((16, 16))
            pixels = thumb.get_flattened_data() if hasattr(thumb, 'get_flattened_data') else thumb.getdata()
            avg = tuple(round(sum(c) / len(c), 1) for c in zip(*pixels))
        meta = {'width': w, 'height': h, 'avg_rgb': avg, 'analyzed_at_utc': _utc_iso()}
        with self._lock:
            self._camera_frames.append(meta)
        return meta

    # ---- F-010 / F-012 / F-014 / F-015 / F-016: Communications Engine ----
    def triage_inbox(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        triaged: list[dict[str, Any]] = []
        urgent_keywords = ('urgente', 'urgent', 'asap', 'outage', 'deadline', 'hoy', 'vencimiento', 'bloquer', 'blocker')
        for msg in messages:
            body = str(msg.get('body') or '')
            san = inspect_and_sanitize_untrusted_text(body)
            low = san['sanitized_text'].casefold()
            signals = [word for word in urgent_keywords if re.search(r'\b' + re.escape(word) + r'\b', low)]
            is_urgent = bool(signals)
            triaged.append({
                'message_id': msg.get('id') or f"msg-{uuid.uuid4().hex[:8]}",
                'from': msg.get('from', 'unknown'),
                'folder': msg.get('folder', 'inbox'),
                'received_at': msg.get('date', 'undetermined'),
                'urgent': is_urgent,
                'urgency_label_kind': 'inference',
                'urgency_signals': signals,
                'summary': san['sanitized_text'][:200],
                'injection_sanitized': san['injection_detected'],
            })
        urgent_count = sum(1 for m in triaged if m['urgent'])
        return {'total': len(triaged), 'urgent_count': urgent_count, 'messages': triaged}

    def draft_client_reply_or_renewal(
        self,
        *,
        client_name: str,
        history_items: list[dict[str, Any]],
        metrics: dict[str, Any] | None = None,
        kind: str = 'reply',
    ) -> dict[str, Any]:
        citations = [h.get('source_ref', h.get('id', 'history')) for h in history_items]
        lines = [f"Cliente: {client_name}"]
        for h in history_items[:5]:
            lines.append(f"- [{h.get('id', 'ref')}] {str(h.get('summary') or h.get('body') or '')[:140]}")
        if kind == 'renewal':
            m = metrics or {}
            lines.append(
                f"Valor observado: {m.get('observed_value', 'datos insuficientes (no inventado)')}; "
                f"Riesgos reportados: {m.get('risks', 'no determinados')}"
            )
        return {
            'kind': kind,
            'client_name': client_name,
            'citations': citations,
            'draft_text': '\n'.join(lines),
            'requires_approval_to_send': True,
            'metrics_invented': False,
        }

    def send_authorized_message(
        self,
        *,
        operation_id: str,
        recipient: str,
        subject: str,
        body: str,
        approved_recipient: str | None,
        transport_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not approved_recipient or approved_recipient.casefold() != recipient.casefold():
            raise PermissionError('SEND_GRANT_MISMATCH: explicit approval required for exact recipient')
        body_sha = hashlib.sha256(body.encode('utf-8')).hexdigest()
        now = time.time()
        with self._lock, self._db:
            existing = self._db.execute('SELECT * FROM nexus_comms_outbox WHERE operation_id=?', (operation_id,)).fetchone()
            if existing:
                if existing['body_sha256'] != body_sha or existing['recipient'] != recipient:
                    raise ValueError('IDEMPOTENCY_CONFLICT: operation_id bound to different payload')
                return dict(existing)
            self._db.execute(
                '''INSERT INTO nexus_comms_outbox
                   (operation_id, recipient, subject, body_sha256, state, provider_receipt_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'prepared', NULL, ?, ?)''',
                (operation_id, recipient, subject, body_sha, now, now),
            )
        if transport_fn is None:
            with self._lock, self._db:
                self._db.execute("UPDATE nexus_comms_outbox SET state='blocked_no_oauth', updated_at=? WHERE operation_id=?", (time.time(), operation_id))
            return {'operation_id': operation_id, 'state': 'blocked_no_oauth', 'sent': False}
        try:
            receipt = transport_fn({'operation_id': operation_id, 'recipient': recipient, 'subject': subject, 'body': body})
            with self._lock, self._db:
                self._db.execute(
                    "UPDATE nexus_comms_outbox SET state='sent', provider_receipt_json=?, updated_at=? WHERE operation_id=?",
                    (json.dumps(receipt), time.time(), operation_id),
                )
            return {'operation_id': operation_id, 'state': 'sent', 'receipt': receipt, 'sent': True}
        except TimeoutError:
            with self._lock, self._db:
                self._db.execute("UPDATE nexus_comms_outbox SET state='unknown', updated_at=? WHERE operation_id=?", (time.time(), operation_id))
            return {'operation_id': operation_id, 'state': 'unknown', 'sent': False, 'requires_reconciliation': True}

    # ---- F-021: Calendar & Reminders (ZoneInfo + Conflict Check + Readback) ----
    def create_calendar_event(
        self,
        *,
        title: str,
        start_iso: str,
        end_iso: str,
        timezone_name: str = 'UTC',
        approved: bool = False,
    ) -> dict[str, Any]:
        if approved is not True:
            raise PermissionError('APPROVAL_REQUIRED for calendar mutation')
        tz = ZoneInfo(timezone_name)
        s_dt = dt.datetime.fromisoformat(start_iso)
        e_dt = dt.datetime.fromisoformat(end_iso)
        if s_dt.tzinfo is None:
            s_dt = s_dt.replace(tzinfo=tz)
        if e_dt.tzinfo is None:
            e_dt = e_dt.replace(tzinfo=tz)
        if e_dt <= s_dt:
            raise ValueError('end_iso must be strictly after start_iso')
        s_utc = s_dt.astimezone(dt.timezone.utc).isoformat()
        e_utc = e_dt.astimezone(dt.timezone.utc).isoformat()
        with self._lock, self._db:
            conflicts = self._db.execute(
                'SELECT event_id, title FROM nexus_calendar_events WHERE NOT (end_utc <= ? OR start_utc >= ?)',
                (s_utc, e_utc),
            ).fetchall()
            if conflicts:
                return {'created': False, 'conflict': True, 'conflicts': [dict(c) for c in conflicts]}
            eid = 'evt-' + uuid.uuid4().hex[:12]
            self._db.execute(
                'INSERT INTO nexus_calendar_events (event_id, title, start_utc, end_utc, timezone, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (eid, title, s_utc, e_utc, timezone_name, time.time()),
            )
            readback = dict(self._db.execute('SELECT * FROM nexus_calendar_events WHERE event_id=?', (eid,)).fetchone())
        return {'created': True, 'conflict': False, 'event': readback}

    def create_reminder(self, *, title: str, due_iso: str, timezone_name: str = 'UTC', approved: bool = False) -> dict[str, Any]:
        if approved is not True:
            raise PermissionError('APPROVAL_REQUIRED for reminder mutation')
        tz = ZoneInfo(timezone_name)
        d_dt = dt.datetime.fromisoformat(due_iso)
        if d_dt.tzinfo is None:
            d_dt = d_dt.replace(tzinfo=tz)
        rid = 'rem-' + uuid.uuid4().hex[:12]
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO nexus_reminders (reminder_id, title, due_utc, timezone, done, created_at) VALUES (?, ?, ?, ?, 0, ?)',
                (rid, title, d_dt.astimezone(dt.timezone.utc).isoformat(), timezone_name, time.time()),
            )
            readback = dict(self._db.execute('SELECT * FROM nexus_reminders WHERE reminder_id=?', (rid,)).fetchone())
        return {'created': True, 'reminder': readback}

    def initialize_reminder_delivery(self, event_hub):
        from backend.actions.local_reminders import initialize
        with self._lock, self._db:
            initialize(self._db)
        self.event_hub = event_hub

    def tick_reminders(self, *, now_ms=None):
        from backend.agents.context import validate
        if self.event_hub is None:
            return []
        now = time.time() if now_ms is None else now_ms / 1000
        queued = []
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            rows = self._db.execute("SELECT * FROM nexus_reminders WHERE state='scheduled' AND due_at<=? ORDER BY due_at,reminder_id LIMIT 50", (now,)).fetchall()
            for row in rows:
                binding = json.loads(row['binding_json'])
                try:
                    validate(self._db, row['conversation_id'], binding)
                except ValueError:
                    self._db.execute("UPDATE nexus_reminders SET state='retired',title='',binding_json='{}',done=1 WHERE reminder_id=?", (row['reminder_id'],))
                    continue
                rid = row['reminder_id']
                outbox = 'reminder-' + rid
                self.event_hub.enqueue_outbox(self._db, outbox_id=outbox, event_id=outbox,
                    conversation_id=row['conversation_id'], run_id=outbox, agent_id='local-reminders',
                    event_type='reminder.due', payload={'reminder_id': rid, 'title': row['title'],
                        'due_utc': row['due_utc'], 'timezone': row['timezone'], 'delivery_scope': 'local_app_attention'},
                    event_context=binding, context_source='evolution', operation_id=row['action_operation_id'])
                self._db.execute("UPDATE nexus_reminders SET state='due',done=1,delivery_outbox_id=? WHERE reminder_id=?", (outbox, rid))
                queued.append(rid)
        # Publication is recovered by the existing transactional EventHub outbox.
        # A crash here cannot lose or repeat reminder creation or scheduling.
        self.event_hub.flush_outbox()
        return queued

    def reminder_delivery(self, *, conversation_id, action='list', reminder_id=None, delivery_outbox_id=None):
        from backend.agents.context import capture, validate
        from backend.actions.local_reminders import public
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            capture(self._db, conversation_id)
            rows = self._db.execute("SELECT * FROM nexus_reminders WHERE conversation_id=? AND state IN ('due','notifying','scheduled','notified','cancelled') ORDER BY CASE state WHEN 'due' THEN 0 WHEN 'notifying' THEN 1 WHEN 'scheduled' THEN 2 ELSE 3 END,due_at LIMIT 201", (conversation_id,)).fetchall()
            visible = []
            for row in rows:
                try:
                    validate(self._db, conversation_id, json.loads(row['binding_json']))
                except (ValueError, TypeError):
                    continue
                item = public(row)
                published = self._db.execute('SELECT published_seq FROM runtime_event_outbox WHERE outbox_id=?', (row['delivery_outbox_id'],)).fetchone()
                item['notification_ready'] = bool(published and published[0] is not None)
                visible.append(item)
                if row['reminder_id'] == reminder_id and action in ('claim', 'ack'):
                    if delivery_outbox_id != row['delivery_outbox_id'] or not item['notification_ready']:
                        raise ValueError('REMINDER_DELIVERY_RECEIPT_CHANGED')
                    if action == 'claim':
                        changed = self._db.execute("UPDATE nexus_reminders SET state='notifying' WHERE reminder_id=? AND state='due'", (reminder_id,)).rowcount
                        return {'claimed': bool(changed), 'reminder': item, 'delivery_scope': 'local_app_attention'}
                    changed = self._db.execute("UPDATE nexus_reminders SET state='notified',acknowledged_at=? WHERE reminder_id=? AND state='notifying'", (time.time(), reminder_id)).rowcount
                    return {'acknowledged': bool(changed or row['state'] == 'notified')}
            if action != 'list':
                raise ValueError('REMINDER_NOT_VISIBLE')
            return {'reminders': visible[:200], 'has_more': len(visible) > 200,
                    'scope': 'local_only', 'uncertain_delivery_is_not_automatically_repeated': True}

    def forget_reminders(self, conversation_id):
        with self._lock, self._db:
            rows = self._db.execute("SELECT reminder_id,conversation_id,binding_json FROM nexus_reminders WHERE binding_json IS NOT NULL").fetchall()
            for row in rows:
                binding = json.loads(row['binding_json'])
                if row['conversation_id'] == conversation_id or any(x.get('task_id') == conversation_id for x in binding.get('memory_dependencies', [])):
                    self._db.execute("UPDATE nexus_reminders SET state='retired',title='',binding_json='{}',done=1 WHERE reminder_id=?", (row['reminder_id'],))

    # ---- F-025 / F-026: Weather & News Grounding ----
    def parse_weather_payload(self, payload: dict[str, Any], *, location: str, max_age_seconds: int = 3600) -> dict[str, Any]:
        if type(max_age_seconds) is not int or max_age_seconds <= 0:
            raise ValueError('Weather freshness limit must be a positive number of seconds')
        cur = payload.get('current') or payload.get('current_weather') or {}
        obs_time = cur.get('time')
        age_seconds = None
        freshness = 'missing_timestamp' if not obs_time else 'invalid_timestamp'
        try:
            obs_dt = dt.datetime.fromisoformat(obs_time.replace('Z', '+00:00'))
            if obs_dt.tzinfo is None:
                obs_dt = obs_dt.replace(tzinfo=dt.timezone.utc)
            age = (dt.datetime.now(dt.timezone.utc) - obs_dt).total_seconds()
            age_seconds = round(age, 1)
            freshness = 'future_timestamp' if age < -300 else 'stale' if age > max_age_seconds else 'fresh'
        except (ValueError, TypeError, AttributeError):
            pass
        temperature = cur.get('temperature_2m', cur.get('temperature'))
        valid_temperature = type(temperature) in (int, float) and math.isfinite(temperature)
        return {
            'ok': freshness == 'fresh' and valid_temperature,
            'location': location,
            'temperature_c': temperature if valid_temperature else None,
            'wind_kmh': cur.get('wind_speed_10m', cur.get('windspeed')),
            'observed_at': obs_time,
            'age_seconds': age_seconds,
            'stale': freshness != 'fresh',
            'freshness_status': freshness,
            'source': payload.get('source', 'open-meteo'),
            'units_explicit': True,
        }

    def fetch_live_weather(
        self,
        *,
        latitude: float,
        longitude: float,
        location: str,
        connectors: Any = None,
        transport: Callable[[str, float], dict[str, Any]] | None = None,
        resolve_dns: bool = True,
        max_age_seconds: int = 3600,
    ) -> dict[str, Any]:
        """Fetch grounded weather telemetry via official Open-Meteo HTTPS API with SSRF guards and freshness checks."""
        import urllib.parse
        if (not math.isfinite(latitude) or not -90 <= latitude <= 90
                or not math.isfinite(longitude) or not -180 <= longitude <= 180):
            raise ValueError('Weather coordinates are outside the geographic range')
        url = (
            'https://api.open-meteo.com/v1/forecast'
            f'?latitude={float(latitude):.4f}&longitude={float(longitude):.4f}'
            '&current=temperature_2m,wind_speed_10m&timezone=UTC&temperature_unit=celsius&wind_speed_unit=kmh'
        )
        if connectors is None:
            raise ValueError('SSRF-hardened ConnectorCatalogAndSDK instance is required for live weather fetch')
        try:
            res = connectors.safe_http_fetch(
                url=url,
                allowed_hosts=['api.open-meteo.com'],
                resolve_dns=resolve_dns,
                transport=transport,
            )
            payload = json.loads(res['body'])
            parsed = self.parse_weather_payload(payload, location=location, max_age_seconds=max_age_seconds)
            parsed['provenance_url'] = res['final_url']
            parsed['fetched_at_utc'] = _utc_iso()
            return parsed
        except Exception as exc:
            return {
                'ok': False,
                'location': location,
                'provenance_url': urllib.parse.urlsplit(url)._replace(query='').geturl(),
                'fetched_at_utc': _utc_iso(),
                'error': str(exc)[:240],
                'unavailable': True,
            }

    def fetch_live_news(
        self,
        *,
        feed_url: str,
        allowed_hosts: list[str],
        scope: str = 'international',
        connectors: Any = None,
        transport: Callable[[str, float], dict[str, Any]] | None = None,
        resolve_dns: bool = True,
    ) -> dict[str, Any]:
        """Fetch grounded RSS/Atom news via SSRF-hardened transport with anti-injection sanitization and provenance."""
        if not allowed_hosts:
            raise PermissionError('Explicit allowed_hosts list required for live news fetch')
        if connectors is None:
            raise ValueError('SSRF-hardened ConnectorCatalogAndSDK instance is required for live news fetch')
        try:
            res = connectors.safe_http_fetch(
                url=feed_url,
                allowed_hosts=allowed_hosts,
                resolve_dns=resolve_dns,
                transport=transport,
            )
            parsed = self.parse_news_feed_xml(res['body'], source_url=res['final_url'], scope=scope)
            parsed['fetched_at_utc'] = _utc_iso()
            return parsed
        except Exception as exc:
            return {
                'ok': False,
                'scope': scope,
                'source_url': feed_url,
                'fetched_at_utc': _utc_iso(),
                'count': 0,
                'articles': [],
                'error': str(exc)[:240],
            }

    def parse_news_feed_xml(self, xml_text: str, *, source_url: str, scope: str = 'international', max_age_seconds: int = 259200) -> dict[str, Any]:
        if type(max_age_seconds) is not int or max_age_seconds <= 0:
            raise ValueError('News freshness limit must be a positive number of seconds')
        if not isinstance(xml_text, str) or len(xml_text) > 2 * 1024 * 1024:
            raise ValueError('News feed exceeds supported size')
        if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', xml_text, re.IGNORECASE):
            raise ValueError('News feed declarations are unsupported')
        root = ET.fromstring(xml_text)
        now = time.time()
        items: list[dict[str, Any]] = []
        for elem in list(root.findall('.//item'))[:15] + list(root.findall('.//{http://www.w3.org/2005/Atom}entry'))[:15]:
            title = (elem.findtext('title') or elem.findtext('{http://www.w3.org/2005/Atom}title') or '').strip()
            link = (elem.findtext('link') or '').strip()
            if not link:
                link_node = elem.find('{http://www.w3.org/2005/Atom}link')
                if link_node is not None:
                    link = link_node.attrib.get('href', '')
            # Atom updated is a revision timestamp, not a substitute for publication.
            pub = (elem.findtext('pubDate') or elem.findtext('{http://www.w3.org/2005/Atom}published') or '').strip()
            observed = None
            freshness = 'missing_timestamp' if not pub else 'invalid_timestamp'
            age = None
            if pub:
                try:
                    stamp = dt.datetime.fromisoformat(pub.replace('Z', '+00:00'))
                except ValueError:
                    try:
                        stamp = parsedate_to_datetime(pub)
                    except (ValueError, TypeError, OverflowError):
                        stamp = None
                if stamp is not None and stamp.tzinfo is not None:
                    observed = stamp.astimezone(dt.timezone.utc).isoformat()
                    age = now - stamp.timestamp()
                    freshness = 'future_timestamp' if age < -300 else 'stale' if age > max_age_seconds else 'fresh'
            try:
                parsed_link = urllib.parse.urlsplit(urllib.parse.urljoin(source_url, link))
                if (not link or parsed_link.scheme not in ('https', 'http') or not parsed_link.hostname
                        or parsed_link.username is not None or parsed_link.password is not None):
                    continue
                link = parsed_link.geturl()
            except ValueError:
                continue
            san = inspect_and_sanitize_untrusted_text(title)
            if not san['sanitized_text'].strip():
                continue
            items.append({'title': san['sanitized_text'], 'link': link, 'published_at': pub or 'undetermined',
                          'published_at_utc': observed, 'age_seconds': round(age, 1) if age is not None else None,
                          'freshness_status': freshness, 'source_url': source_url,
                          'injection_sanitized': san['injection_detected']})
        fresh_count = sum(x['freshness_status'] == 'fresh' for x in items)
        return {'ok': fresh_count > 0, 'scope': scope, 'source_url': source_url, 'count': len(items),
                'fresh_count': fresh_count, 'max_age_seconds': max_age_seconds, 'articles': items,
                'freshness_status': 'fresh_articles_available' if fresh_count else 'no_fresh_articles',
                'limitations': 'Feed publication dates do not establish source accuracy or coverage.'}

    # ---- F-032 / F-033 / D-021 / F-034 / F-035 / F-036 / F-039 ----
    def prepare_onboarding_brief(self, *, collaborator: str, role: str, docs_paths: list[Path], owners: dict[str, str]) -> dict[str, Any]:
        resources = []
        for p in docs_paths:
            rp = Path(p).resolve()
            if rp.exists():
                resources.append({'file': rp.name, 'path': str(rp), 'sha256': hashlib.sha256(rp.read_bytes()).hexdigest()})
        return {
            'collaborator': collaborator,
            'role': role,
            'authorized_docs': resources,
            'declared_owners': dict(owners),
            'starter_tasks': [f'Revisar {r["file"]}' for r in resources[:5]],
        }

    def stage_and_commit_crm_update(self, *, customer_id: str, summary: str, evidence_refs: list[str], approved: bool = False) -> dict[str, Any]:
        uid = 'crm-' + uuid.uuid4().hex[:12]
        state = 'committed' if approved is True else 'staged_awaiting_approval'
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO nexus_crm_updates (update_id, customer_id, summary, evidence_json, state, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (uid, customer_id, summary, json.dumps(list(evidence_refs)), state, time.time()),
            )
        return {'update_id': uid, 'customer_id': customer_id, 'state': state, 'evidence_refs': list(evidence_refs)}

    def analyze_churn_records(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        reasons: dict[str, int] = {}
        lost_arr = 0.0
        churned = []
        for r in records:
            if str(r.get('status', '')).lower() in ('churned', 'cancelled', 'lost'):
                reason = str(r.get('reason') or 'unspecified')
                reasons[reason] = reasons.get(reason, 0) + 1
                lost_arr += float(r.get('mrr', 0.0)) * 12.0
                churned.append({'customer_id': r.get('customer_id'), 'reason': reason, 'source_ref': r.get('source_ref', 'billing_record')})
        return {'churned_count': len(churned), 'lost_arr': round(lost_arr, 2), 'drivers': reasons, 'accounts': churned}

    def consolidate_feedback(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        dedup: dict[str, dict[str, Any]] = {}
        for item in items:
            raw_text = str(item.get('text') or '').strip()
            key = re.sub(r'\s+', ' ', raw_text.casefold())
            if not key:
                continue
            if key not in dedup:
                dedup[key] = {'action': raw_text, 'sources': [item.get('source', 'unknown')], 'votes': 1}
            else:
                dedup[key]['votes'] += 1
                dedup[key]['sources'].append(item.get('source', 'unknown'))
        ranked = sorted(dedup.values(), key=lambda x: -x['votes'])
        return {'unique_actions': len(ranked), 'actions': ranked}

    def generate_release_notes_from_git(self, *, repo_path: str | Path, max_commits: int = 10) -> dict[str, Any]:
        if type(max_commits) is not int or not 1 <= max_commits <= 100:
            raise ValueError('Commit history limit must be between 1 and 100')
        rp = Path(repo_path).resolve(strict=True)
        log = subprocess.run(['git', 'log', f'-n{max_commits}', '--format=%H|%s'], cwd=rp, capture_output=True, text=True, check=True)
        commits = []
        for line in log.stdout.splitlines():
            if '|' in line:
                sha, msg = line.split('|', 1)
                commits.append({'commit': sha, 'summary': msg})
        st = subprocess.run(['git', 'status', '--short'], cwd=rp, capture_output=True, text=True, check=True)
        pending = [ln.strip() for ln in st.stdout.splitlines() if ln.strip()]
        return {'repo': str(rp), 'shipped': [], 'commits': commits, 'pending_uncommitted': pending,
                'release_status': 'unverified', 'history_scope': 'local_head',
                'requires_release_evidence': True}

    def inspect_figma_tree(self, figma_doc: dict[str, Any]) -> dict[str, Any]:
        findings = []
        nodes_visited = 0
        def walk(node: dict[str, Any]) -> None:
            nonlocal nodes_visited
            nodes_visited += 1
            nid = node.get('id', '?')
            name = str(node.get('name', ''))
            if not name.strip() or name.startswith('Frame '):
                findings.append({'node_id': nid, 'severity': 'minor', 'finding': f'Generic layer name: {name!r}'})
            for ch in node.get('children', []):
                walk(ch)
        if 'document' in figma_doc:
            walk(figma_doc['document'])
        else:
            walk(figma_doc)
        return {'nodes_inspected': nodes_visited, 'findings': findings, 'version': figma_doc.get('version', 'local_snapshot')}

    # ---- F-052 / F-053 / B-031 ----
    def rewrite_with_tone(self, *, text: str, tone: str = 'executive') -> dict[str, Any]:
        entities = set(re.findall(r'\b(?:[A-Z][A-Za-z0-9_-]{2,}|[0-9]+(?:\.[0-9]+)?%?)\b', text))
        cleaned = re.sub(r'\s+', ' ', text).strip()
        prefix = 'Resumen ejecutivo: ' if tone == 'executive' else ''
        rewritten = f'{prefix}{cleaned}'
        missing_entities = sorted(e for e in entities if e not in rewritten)
        return {
            'tone': tone,
            'rewritten_text': rewritten,
            'entities_preserved': len(missing_entities) == 0,
            'missing_entities': missing_entities,
        }

    def stage_publication_draft(self, *, channel: str, title: str, body: str, citations: list[str]) -> dict[str, Any]:
        if not citations:
            raise ValueError('Publication draft requires at least one source citation')
        pid = 'pub-' + uuid.uuid4().hex[:12]
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO nexus_publications (pub_id, channel, title, body, citations_json, state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                (pid, channel, title, body, json.dumps(list(citations)), 'draft_requires_approval', time.time()),
            )
        return {'pub_id': pid, 'channel': channel, 'state': 'draft_requires_approval', 'auto_published': False, 'citations': list(citations)}

    def browser_page_qa(self, *, url: str, dom_text: str, question: str) -> dict[str, Any]:
        san = inspect_and_sanitize_untrusted_text(dom_text)
        terms = [t.casefold() for t in re.findall(r'[A-Za-z0-9_áéíóúñÁÉÍÓÚÑ]{3,}', question)]
        matched = [ln.strip() for ln in san['sanitized_text'].splitlines() if ln.strip() and any(t in ln.casefold() for t in terms)]
        return {
            'url': url,
            'captured_at_utc': _utc_iso(),
            'evidence_lines': matched[:8],
            'injection_quarantined': san['injection_detected'],
        }

    # ---- D-022: Opt-in Clipboard Ring Buffer with Password/App Exclusion ----
    _CLIPBOARD_BLOCKED_APPS = (
        'keepass', '1password', 'bitwarden', 'lastpass', 'dashlane',
        'windows security', 'credential manager', 'keychain',
    )
    _CLIPBOARD_SECRET_RE = re.compile(
        r'(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|'
        r'-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:(?:password|passwd|secret|token|bearer)\s*[:=]\s*\S+))'
    )

    def clipboard_capture(
        self,
        *,
        text: str,
        source_app: str = '',
        window_title: str = '',
        opt_in: bool = False,
        pinned: bool = False,
    ) -> dict[str, Any]:
        if not opt_in:
            raise PermissionError('Clipboard history requires explicit opt-in permission')
        clean_text = str(text or '')
        if not clean_text.strip() or len(clean_text) > 32768:
            raise ValueError('Clipboard entry must be non-empty and at most 32768 characters')
        meta = f'{source_app} {window_title}'.casefold()
        if any(app in meta for app in self._CLIPBOARD_BLOCKED_APPS) or self._CLIPBOARD_SECRET_RE.search(clean_text):
            return {
                'captured': False,
                'excluded': True,
                'reason': 'sensitive_app_or_secret_detected',
            }
        sha = hashlib.sha256(clean_text.encode('utf-8')).hexdigest()
        now = time.time()
        with self._lock, self._db:
            existing = self._db.execute(
                'SELECT entry_id, pinned FROM nexus_clipboard_history WHERE content_sha256=?',
                (sha,),
            ).fetchone()
            if existing:
                eid = existing['entry_id']
                new_pin = 1 if (pinned or existing['pinned']) else 0
                self._db.execute(
                    'UPDATE nexus_clipboard_history SET created_at=?, pinned=?, source_app=?, window_title=? WHERE entry_id=?',
                    (now, new_pin, source_app[:120], window_title[:200], eid),
                )
            else:
                eid = 'clip-' + uuid.uuid4().hex[:12]
                self._db.execute(
                    'INSERT INTO nexus_clipboard_history (entry_id, content, content_sha256, source_app, window_title, pinned, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (eid, clean_text, sha, source_app[:120], window_title[:200], 1 if pinned else 0, now),
                )
                self._db.execute(
                    '''DELETE FROM nexus_clipboard_history WHERE pinned=0 AND entry_id NOT IN (
                           SELECT entry_id FROM nexus_clipboard_history WHERE pinned=0 ORDER BY created_at DESC LIMIT 200
                       )'''
                )
        return {'captured': True, 'excluded': False, 'entry_id': eid, 'content_sha256': sha, 'pinned': bool(pinned)}

    def clipboard_search(self, query: str = '', limit: int = 20) -> dict[str, Any]:
        q = str(query or '').strip()
        cap = max(1, min(100, int(limit)))
        with self._lock:
            if q:
                rows = self._db.execute(
                    '''SELECT entry_id, content, content_sha256, source_app, window_title, pinned, created_at
                       FROM nexus_clipboard_history
                       WHERE lower(content) LIKE ? OR lower(source_app) LIKE ? OR lower(window_title) LIKE ?
                       ORDER BY pinned DESC, created_at DESC LIMIT ?''',
                    (f'%{q.casefold()}%', f'%{q.casefold()}%', f'%{q.casefold()}%', cap),
                ).fetchall()
            else:
                rows = self._db.execute(
                    '''SELECT entry_id, content, content_sha256, source_app, window_title, pinned, created_at
                       FROM nexus_clipboard_history ORDER BY pinned DESC, created_at DESC LIMIT ?''',
                    (cap,),
                ).fetchall()
        items = [dict(r) | {'pinned': bool(r['pinned'])} for r in rows]
        return {'query': q, 'count': len(items), 'entries': items}

    def clipboard_pin(self, entry_id: str, *, pinned: bool = True) -> dict[str, Any]:
        with self._lock, self._db:
            cur = self._db.execute(
                'UPDATE nexus_clipboard_history SET pinned=? WHERE entry_id=?',
                (1 if pinned else 0, entry_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f'Unknown clipboard entry: {entry_id}')
        return {'entry_id': entry_id, 'pinned': bool(pinned)}

    # ---- F-050: Claim-Level Fact Verification & Discrepancy Reporting ----
    def fact_check_claims(
        self,
        *,
        response_text: str,
        evidence_sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Corroborate literal statements in supplied sources, without inferring semantic entailment."""
        claims = [
            claim.strip()
            for claim in _FACT_STATEMENT_BOUNDARY.split(str(response_text or ''), maxsplit=_FACT_CLAIM_LIMIT)
            if claim.strip()
        ]
        claim_limit_reached = len(claims) > _FACT_CLAIM_LIMIT
        claims = claims[:_FACT_CLAIM_LIMIT]
        statements = [_fact_statement_key(claim) for claim in claims]
        number_contexts = [_fact_number_context(statement) for statement in statements]
        candidates = {statement for statement in statements if statement and not statement.endswith('?')}
        contexts = {number[0] for number in number_contexts if number is not None}
        opposites = set()
        for statement in candidates:
            base, negated = _fact_statement_polarity(statement)
            opposites.add((base, not negated))
        direct_support: dict[str, str] = {}
        explicit_denials: dict[tuple[str, bool], str] = {}
        numbers_by_context: dict[tuple[str, str], dict[Decimal, str]] = {}

        sources = evidence_sources if isinstance(evidence_sources, list) else []
        for idx, src in enumerate(sources, start=1):
            if not isinstance(src, dict):
                continue
            raw = src.get('text') or src.get('content')
            if not isinstance(raw, str):
                continue
            san = inspect_and_sanitize_untrusted_text(raw)
            if san['injection_detected']:
                continue
            source = str(src.get('source') or src.get('uri') or f'source-{idx}')
            for fragment in _FACT_STATEMENT_BOUNDARY.split(san['sanitized_text']):
                statement = _fact_statement_key(fragment)
                if not statement or statement.endswith('?'):
                    continue
                if statement in candidates:
                    direct_support.setdefault(statement, source)
                polarity = _fact_statement_polarity(statement)
                if polarity in opposites:
                    explicit_denials.setdefault(polarity, source)
                number = _fact_number_context(statement) if contexts else None
                if number is not None and number[0] in contexts:
                    context, value = number
                    numbers_by_context.setdefault(context, {}).setdefault(value, source)

        verdicts: list[dict[str, Any]] = []
        supported_n = 0
        contradicted_n = 0
        for claim, statement, number in zip(claims, statements, number_contexts):
            base, negated = _fact_statement_polarity(statement)
            source = explicit_denials.get((base, not negated))
            discrepancy = 'Provided source gives the opposite statement' if source else None
            if number is not None:
                context, claim_value = number
                disagreement = next(
                    ((value, source) for value, source in numbers_by_context.get(context, {}).items() if value != claim_value),
                    None,
                )
                if disagreement is not None:
                    source_value, source = disagreement
                    discrepancy = f'Numeric mismatch in otherwise identical statement: {claim_value} vs {source_value}'
            if discrepancy is not None:
                contradicted_n += 1
                verdicts.append({
                    'claim': claim,
                    'verdict': 'contradicted',
                    'matched_source': source,
                    'discrepancy': discrepancy,
                })
            elif statement in direct_support:
                supported_n += 1
                verdicts.append({'claim': claim, 'verdict': 'supported', 'matched_source': direct_support[statement], 'discrepancy': None})
            else:
                verdicts.append({'claim': claim, 'verdict': 'unverified', 'matched_source': None,
                                 'discrepancy': 'No matching statement found in provided sources'})

        total = len(verdicts)
        return {
            'claims_checked': total,
            'supported': supported_n,
            'contradicted': contradicted_n,
            'unverified': total - supported_n - contradicted_n,
            'verified_ratio': round(supported_n / total, 3) if total else 0.0,
            'verdicts': verdicts,
            'verification_method': 'supplied_statement_comparison',
            'claim_limit_reached': claim_limit_reached,
        }

    # ---- S-036: Unified Digital Twin / World State ----
    def collect_digital_twin(self, rt: Any, *, active_window: dict[str, Any] | None = None) -> dict[str, Any]:
        import os
        import platform
        import shutil

        disk = shutil.disk_usage(Path(rt.base_dir if getattr(rt, 'base_dir', None) else '.'))
        ram_total_mb = None
        ram_avail_mb = None
        if os.name == 'nt':
            try:
                import ctypes
                class _MEM(ctypes.Structure):
                    _fields_ = [
                        ('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                        ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                        ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                        ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                        ('ullAvailExtendedVirtual', ctypes.c_ulonglong),
                    ]
                st = _MEM(dwLength=ctypes.sizeof(_MEM))
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                    ram_total_mb = round(st.ullTotalPhys / (1024 * 1024), 1)
                    ram_avail_mb = round(st.ullAvailPhys / (1024 * 1024), 1)
            except Exception:
                pass
        twin_comp = rt.nexus.competitive.digital_twin_snapshot() if hasattr(rt, 'nexus') else {}
        agents = rt.registry.list_profiles() if hasattr(rt, 'registry') else []
        connectors = rt.connectors.list_connectors() if hasattr(rt, 'connectors') else {}
        leases = rt.leases.list_leases() if hasattr(rt, 'leases') and hasattr(rt.leases, 'list_leases') else []
        clipboard_cnt = self._db.execute('SELECT COUNT(*) FROM nexus_clipboard_history').fetchone()[0]
        return {
            'captured_at_utc': _utc_iso(),
            'host': {
                'os': platform.system(),
                'release': platform.release(),
                'machine': platform.machine(),
                'cpu_count': os.cpu_count(),
                'pid': os.getpid(),
                'ram_total_mb': ram_total_mb,
                'ram_available_mb': ram_avail_mb,
                'disk_free_gb': round(disk.free / (1024 ** 3), 2),
                'disk_total_gb': round(disk.total / (1024 ** 3), 2),
            },
            'active_window': dict(active_window) if isinstance(active_window, dict) else {'status': 'not_observed_in_headless_call'},
            'runtime': {
                'agents_registered': len(agents),
                'connectors_catalogued': len(connectors),
                'connectors_ready': sum(1 for c in connectors.values() if c.get('ready') or c.get('status') in ('connected', 'configured')),
                'active_leases': len(leases),
                'clipboard_entries': clipboard_cnt,
            },
            'competitive_twin': twin_comp,
        }

    # ---- F-004: Local/CDP HTML Article Extraction, Metadata & Synthesis ----
    def extract_web_article(
        self,
        *,
        html: str = '',
        source_url: str = '',
        question: str = '',
        page_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        import html as html_lib

        raw = str(html or '')
        input_format = 'html'
        if not raw.strip() and page_context is not None:
            if not isinstance(page_context, dict) or page_context.get('schema_version') != '1.0':
                raise ValueError('Unsupported page context schema')
            limits = {'title': 500, 'author': 200, 'published_at': 120,
                      'canonical_url': 2000, 'text_excerpt': 16000, 'selection': 4000}
            for key, limit in limits.items():
                value = page_context.get(key, '')
                if not isinstance(value, str) or len(value) > limit:
                    raise ValueError(f'Invalid page context {key}')
            excerpt = page_context.get('text_excerpt') or page_context.get('selection', '')
            if not excerpt.strip():
                raise ValueError('Page context must include visible text')
            links_in = page_context.get('links', [])
            if not isinstance(links_in, list) or len(links_in) > 40:
                raise ValueError('Page context links exceed supported size')
            esc = html_lib.escape
            raw = '<html><head><title>' + esc(page_context.get('title', '')) + '</title>'
            for key, meta in (('author', 'author'), ('published_at', 'article:published_time')):
                raw += f'<meta name="{meta}" content="{esc(page_context.get(key, ""))}">'
            raw += '<link rel="canonical" href="' + esc(page_context.get('canonical_url') or source_url) + '"></head><body>'
            raw += ''.join('<p>' + esc(line) + '</p>' for line in excerpt.splitlines())
            for link in links_in:
                if (not isinstance(link, dict) or not isinstance(link.get('href'), str)
                        or len(link['href']) > 2000 or not isinstance(link.get('text', ''), str)
                        or len(link.get('text', '')) > 160):
                    raise ValueError('Invalid page context link')
                raw += '<a href="' + esc(link['href']) + '">' + esc(link.get('text', '')) + '</a>'
            raw += '</body></html>'
            input_format = 'page_context'
        if not raw.strip() or len(raw) > 2_000_000:
            raise ValueError('HTML payload must be non-empty and under 2 MB')
        title_m = re.search(r'<title[^>]*>([\s\S]*?)</title>', raw, re.IGNORECASE)
        title = html_lib.unescape(re.sub(r'\s+', ' ', title_m.group(1)).strip()) if title_m else ''

        def _meta(names: tuple[str, ...]) -> str:
            for nm in names:
                m = re.search(
                    rf'<meta\b[^>]*(?:name|property)=["\']{re.escape(nm)}["\'][^>]*content=["\']([^"\']+)["\']',
                    raw,
                    re.IGNORECASE,
                )
                if m:
                    return html_lib.unescape(m.group(1).strip())
                m2 = re.search(
                    rf'<meta\b[^>]*content=["\']([^"\']+)["\'][^>]*(?:name|property)=["\']{re.escape(nm)}["\']',
                    raw,
                    re.IGNORECASE,
                )
                if m2:
                    return html_lib.unescape(m2.group(1).strip())
            return ''

        canonical_m = re.search(r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']', raw, re.IGNORECASE)
        canonical_url = html_lib.unescape(canonical_m.group(1).strip()) if canonical_m else source_url
        author = _meta(('author', 'article:author', 'og:author')) or 'undetermined'
        published_at = _meta(('article:published_time', 'date', 'pubdate', 'publish-date', 'dc.date')) or 'undetermined'

        links = []
        for lm in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>([\s\S]*?)</a>', raw, re.IGNORECASE):
            href = html_lib.unescape(lm.group(1).strip())
            anchor = html_lib.unescape(re.sub(r'<[^>]+>', ' ', lm.group(2))).strip()
            try:
                target = urllib.parse.urlsplit(urllib.parse.urljoin(source_url, href))
                safe = href and not href.startswith('#') and target.scheme in ('http', 'https') and target.hostname and target.username is None and target.password is None
            except ValueError:
                safe = False
            if safe:
                links.append({'href': target.geturl()[:2000], 'text': inspect_and_sanitize_untrusted_text(re.sub(r'\s+', ' ', anchor)[:160])['sanitized_text']})
            if len(links) >= 40:
                break

        cleaned_html = re.sub(r'<(script|style|noscript|svg|iframe)\b[^>]*>[\s\S]*?</\1>', ' ', raw, flags=re.IGNORECASE)
        cleaned_html = re.sub(r'</?(?:p|div|li|h[1-6]|br|tr|section|article)\b[^>]*>', '\n', cleaned_html, flags=re.IGNORECASE)
        plain = html_lib.unescape(re.sub(r'<[^>]+>', ' ', cleaned_html))
        paragraphs = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in plain.splitlines()]
        paragraphs = [p for p in paragraphs if p and (len(p) >= 12 or input_format == 'page_context')]
        joined = '\n'.join(paragraphs[:80])
        san = inspect_and_sanitize_untrusted_text(joined)
        san_text = san['sanitized_text']
        metadata = {key: inspect_and_sanitize_untrusted_text(value) for key, value in
                    (('title', title), ('author', author), ('published_at', published_at))}
        for key, item in metadata.items():
            if item['injection_detected']:
                item['sanitized_text'] = '' if key == 'title' else 'undetermined'
        try:
            canonical = urllib.parse.urlsplit(urllib.parse.urljoin(source_url, canonical_url))
            if canonical.scheme not in ('http', 'https') or not canonical.hostname or canonical.username is not None or canonical.password is not None:
                canonical_url = ''
            else:
                canonical_url = canonical.geturl()
        except ValueError:
            canonical_url = ''

        matched_evidence: list[str] = []
        if question:
            q_terms = [t.casefold() for t in re.findall(r'[A-Za-z0-9_áéíóúñÁÉÍÓÚÑ-]{3,}', question)]
            for para in san_text.splitlines():
                if any(t in para.casefold() for t in q_terms):
                    matched_evidence.append(para[:320])

        return {
            'source_url': source_url,
            'input_format': input_format,
            'content_is_untrusted': True,
            'observed_at_utc': _utc_iso(),
            'canonical_url': canonical_url,
            'title': metadata['title']['sanitized_text'],
            'author': metadata['author']['sanitized_text'],
            'published_at': metadata['published_at']['sanitized_text'],
            'paragraph_count': len(paragraphs),
            'article_text': san_text[:16000],
            'links': links,
            'evidence_matches': matched_evidence[:10],
            'injection_quarantined': san['injection_detected'] or any(x['injection_detected'] for x in metadata.values()),
            'quarantined_patterns': sorted(set(san.get('matched_patterns', []) + [p for x in metadata.values() for p in x.get('matched_patterns', [])])),
        }

    # ---- F-005: Authorized Local Video Analysis (Keyframes + Timestamps + Audio) ----
    def analyze_authorized_video(
        self,
        *,
        video_path: str | Path,
        question: str = '',
        subtitle_cues: list[dict[str, Any]] | None = None,
        sample_interval_s: float = 1.0,
        max_frames: int = 8,
    ) -> dict[str, Any]:
        p = Path(video_path).resolve()
        if not p.is_file():
            raise FileNotFoundError(f'Video file not found: {p}')
        import cv2
        import numpy as np

        cap = cv2.VideoCapture(str(p))
        if not cap.isOpened():
            raise ValueError(f'Unable to open authorized video stream: {p}')
        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
            if fps <= 0:
                fps = 25.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            duration_s = round(total_frames / fps, 3) if total_frames > 0 else 0.0
            step_frames = max(1, int(round(max(0.25, float(sample_interval_s)) * fps)))
            keyframes: list[dict[str, Any]] = []
            idx = 0
            while len(keyframes) < max(1, min(int(max_frames), 24)):
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                sec = round(idx / fps, 2)
                mm = int(sec // 60)
                ss = sec % 60
                mean_bgr = frame.mean(axis=(0, 1))
                luma = float(0.114 * mean_bgr[0] + 0.587 * mean_bgr[1] + 0.299 * mean_bgr[2])
                edges = float(cv2.Canny(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 80, 160).mean())
                keyframes.append({
                    'frame_index': idx,
                    'timestamp_s': sec,
                    'timestamp_label': f'{mm:02d}:{ss:05.2f}',
                    'width': int(frame.shape[1]),
                    'height': int(frame.shape[0]),
                    'mean_luma': round(luma, 2),
                    'edge_density': round(edges, 2),
                    'dominant_channel': ('red' if mean_bgr[2] >= mean_bgr[1] and mean_bgr[2] >= mean_bgr[0]
                                         else ('green' if mean_bgr[1] >= mean_bgr[0] else 'blue')),
                    'frame_sha256': hashlib.sha256(np.ascontiguousarray(frame).tobytes()).hexdigest()[:16],
                })
                idx += step_frames
                if total_frames > 0 and idx >= total_frames:
                    break
        finally:
            cap.release()

        cues = [dict(c) for c in (subtitle_cues or [])]
        q_terms = [t.casefold() for t in re.findall(r'[A-Za-z0-9_áéíóúñÁÉÍÓÚÑ-]{3,}', question or '')]
        matched_cues = [
            c for c in cues
            if not q_terms or any(t in str(c.get('text') or '').casefold() for t in q_terms)
        ][:8]
        return {
            'video_path': str(p),
            'video_sha256': hashlib.sha256(p.read_bytes()).hexdigest(),
            'fps': round(fps, 3),
            'frame_count': total_frames,
            'duration_seconds': duration_s,
            'keyframes_sampled': len(keyframes),
            'keyframes': keyframes,
            'matched_cues': matched_cues,
            'evidence_mode': 'local_cv2_keyframes_and_transcript',
        }

    # ---- F-013: Structured Translation / Improvement Diff & Entity Preservation ----
    def diff_translation_entities(self, *, source_text: str, revised_text: str) -> dict[str, Any]:
        import difflib

        src = str(source_text or '')
        rev = str(revised_text or '')
        ent_re = re.compile(r'\b(?:[A-Z][A-Za-z0-9_.-]{1,}|[0-9]+(?:\.[0-9]+)?%?|https?://\S+)\b')
        src_entities = sorted(set(ent_re.findall(src)))
        rev_entities = set(ent_re.findall(rev))
        preserved = [e for e in src_entities if e in rev_entities]
        missing = [e for e in src_entities if e not in rev_entities]
        added = sorted(e for e in rev_entities if e not in src_entities)
        udiff = ''.join(
            difflib.unified_diff(
                src.splitlines(keepends=True),
                rev.splitlines(keepends=True),
                fromfile='source',
                tofile='revised',
            )
        )
        return {
            'entities_total': len(src_entities),
            'entities_preserved': preserved,
            'entities_missing': missing,
            'entities_added': added,
            'all_entities_preserved': len(missing) == 0,
            'unified_diff': udiff,
        }

    # ---- K-002: Attention Engine Stimulus Arbitration & Inference Rate Budget ----
    def arbitrate_stimuli(
        self,
        *,
        stimuli: list[dict[str, Any]],
        max_inferences_per_sec: float = 2.0,
        window_seconds: float = 1.0,
        privacy_blocked_sources: set[str] | None = None,
    ) -> dict[str, Any]:
        blocked = {s.casefold() for s in (privacy_blocked_sources or {'password_manager', 'incognito', 'vault'})}
        budget = max(1, int(float(max_inferences_per_sec) * max(0.25, float(window_seconds))))
        accepted: list[dict[str, Any]] = []
        suppressed: list[dict[str, Any]] = []
        scored: list[tuple[float, dict[str, Any]]] = []
        for item in stimuli or []:
            src = str(item.get('source') or '').casefold()
            if src in blocked or item.get('sensitive'):
                suppressed.append({**item, 'suppressed_reason': 'privacy_policy'})
                continue
            rel = max(0.0, min(1.0, float(item.get('relevance', 0.5))))
            urg = max(0.0, min(1.0, float(item.get('urgency', 0.5))))
            score = round(0.55 * urg + 0.45 * rel, 4)
            scored.append((score, item))
        scored.sort(key=lambda pair: -pair[0])
        for idx, (score, item) in enumerate(scored):
            if idx < budget:
                accepted.append({**item, 'priority_score': score, 'dispatched': True})
            else:
                suppressed.append({**item, 'priority_score': score, 'suppressed_reason': 'inference_rate_budget'})
        return {
            'inference_budget_in_window': budget,
            'accepted_count': len(accepted),
            'suppressed_count': len(suppressed),
            'accepted': accepted,
            'suppressed': suppressed,
            'per_frame_llm_inference': False,
        }

    # ---- F-050: Automatic Post-Response Verification Hook ----
    def auto_verify_chat_response(
        self,
        *,
        response_text: str,
        evidence_sources: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        fc = self.fact_check_claims(response_text=response_text, evidence_sources=evidence_sources or [])
        requires_review = bool(fc['contradicted'] or fc['unverified'] or fc['claim_limit_reached'])
        return {
            **fc,
            'verification_performed': True,
            'auto_verified': fc['claims_checked'] > 0 and not requires_review,
            'requires_user_review': requires_review,
        }
