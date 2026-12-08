"""Chrome/Edge Native Messaging Host for Axx Browser Companion (F-004 / B-031 / S-017).

Implements exact 4-byte little-endian uint32 length-prefixed stdin/stdout JSON framing,
strict origin isolation & schema validation, and prompt-injection quarantine via
backend.agents.handoffs.inspect_and_sanitize_untrusted_text.
Never executes page content or links as privileged commands.
"""
from __future__ import annotations

import ipaddress
import json
from pathlib import Path
import struct
import sys
from typing import Any, BinaryIO
from urllib.parse import urlsplit
import urllib.request

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text

MAX_INCOMING_BYTES = 1024 * 1024
MAX_OUTGOING_BYTES = 1024 * 1024
ALLOWED_TYPES = frozenset({'ping', 'extract_context', 'highlight_guide_ack'})
BLOCKED_HOSTNAMES = frozenset({
    'metadata.google.internal',
    'metadata.azure.internal',
    '169.254.169.254',
    '0.0.0.0',
    '::',
})


class NativeHostValidationError(ValueError):
    """Raised when an incoming Native Messaging request fails schema or origin checks."""


def _canonical_origin(raw_url: str) -> tuple[str, str, int | None, str]:
    parsed = urlsplit(raw_url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in ('http', 'https'):
        raise NativeHostValidationError(f'Blocked URL scheme: {scheme or "empty"}')
    if parsed.username is not None or parsed.password is not None:
        raise NativeHostValidationError('URL credentials are forbidden')
    host = (parsed.hostname or '').strip().lower()
    if not host:
        raise NativeHostValidationError('URL host is required')
    try:
        port = parsed.port
    except ValueError as exc:
        raise NativeHostValidationError('Invalid URL port') from exc
    default_port = 443 if scheme == 'https' else 80
    netloc = f'[{host}]' if ':' in host else host
    if port is not None and port != default_port:
        netloc = f'{netloc}:{port}'
    return f'{scheme}://{netloc}', host, port, scheme


def validate_origin_policy(
    raw_url: str,
    *,
    allowlist: list[str] | None = None,
    blocklist: list[str] | None = None,
    allow_loopback: bool = False,
) -> dict[str, Any]:
    """Validate that a target page origin is safe and permitted under isolation rules."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise NativeHostValidationError('Origin URL must be a non-empty string')

    origin, host, _, _ = _canonical_origin(raw_url)
    if host in BLOCKED_HOSTNAMES or host.endswith('.internal') or host.endswith('.local'):
        raise NativeHostValidationError(f'Blocked internal/metadata host: {host}')

    is_loopback = host == 'localhost'
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback:
            is_loopback = True
        elif ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise NativeHostValidationError(f'Blocked private/link-local IP target: {host}')
    except ValueError:
        pass

    norm_allow: set[str] = set()
    for item in allowlist or []:
        if isinstance(item, str) and item.strip():
            try:
                norm_allow.add(_canonical_origin(item)[0].lower())
            except NativeHostValidationError:
                norm_allow.add(item.strip().lower())

    norm_block: set[str] = set()
    for item in blocklist or []:
        if isinstance(item, str) and item.strip():
            try:
                norm_block.add(_canonical_origin(item)[0].lower())
            except NativeHostValidationError:
                norm_block.add(item.strip().lower())

    if origin.lower() in norm_block or host in norm_block:
        raise NativeHostValidationError(f'Origin explicitly blocked: {origin}')

    explicitly_allowed = origin.lower() in norm_allow or host in norm_allow
    if is_loopback and not allow_loopback and not explicitly_allowed:
        raise NativeHostValidationError(f'Loopback origin requires explicit allowlist: {origin}')

    if norm_allow and not explicitly_allowed:
        raise NativeHostValidationError(f'Origin not in allowlist: {origin}')

    return {'allowed': True, 'origin': origin, 'hostname': host}


def validate_loopback_bridge_url(raw_url: str) -> str:
    """Ensure HTTP bridge forwarding targets strictly loopback /axx-api/ endpoints."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise NativeHostValidationError('bridge_url must be a non-empty string')
    parsed = urlsplit(raw_url.strip())
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'http' or host not in ('127.0.0.1', 'localhost', '::1') or not parsed.port:
        raise NativeHostValidationError('bridge_url must be a literal loopback HTTP origin with explicit port')
    if parsed.username is not None or parsed.password is not None:
        raise NativeHostValidationError('bridge_url must not contain credentials')
    if not parsed.path.startswith('/axx-api/'):
        raise NativeHostValidationError('bridge_url path must start with /axx-api/')
    return raw_url.strip()


def _sanitize_links(raw_links: Any) -> tuple[list[dict[str, str]], bool, list[str]]:
    if raw_links is None:
        return [], False, []
    if not isinstance(raw_links, list):
        raise NativeHostValidationError('payload.links must be a list')
    cleaned: list[dict[str, str]] = []
    any_injection = False
    patterns: list[str] = []
    for item in raw_links[:40]:
        if not isinstance(item, dict):
            continue
        href = str(item.get('href') or '').strip()
        try:
            parsed = urlsplit(href)
            if parsed.scheme.lower() not in ('http', 'https') or not parsed.netloc:
                continue
        except ValueError:
            continue
        text_san = inspect_and_sanitize_untrusted_text(str(item.get('text') or '')[:160])
        if text_san['injection_detected']:
            any_injection = True
            patterns.extend(text_san['matched_patterns'])
        cleaned.append({'href': href[:500], 'text': text_san['sanitized_text']})
    return cleaned, any_injection, patterns


def handle_native_message(message: Any) -> dict[str, Any]:
    """Validate and process one Native Messaging request without executing untrusted data."""
    if not isinstance(message, dict):
        raise NativeHostValidationError('Message must be a JSON object')

    allowed_top_keys = {
        'schema_version',
        'type',
        'origin',
        'allowlist',
        'blocklist',
        'allow_loopback',
        'payload',
        'bridge_url',
        'bearer_token',
    }
    unknown = set(message.keys()) - allowed_top_keys
    if unknown:
        raise NativeHostValidationError(f'Unknown message fields: {sorted(unknown)}')

    if message.get('schema_version') != '1.0':
        raise NativeHostValidationError("schema_version must be '1.0'")

    msg_type = message.get('type')
    if msg_type not in ALLOWED_TYPES:
        raise NativeHostValidationError(f'Unsupported or non-readonly message type: {msg_type!r}')

    if msg_type == 'ping':
        return {
            'ok': True,
            'schema_version': '1.0',
            'type': 'pong',
            'host': 'com.axx.nexus.browser',
            'readonly': True,
        }

    origin_raw = message.get('origin')
    allowlist = message.get('allowlist') if isinstance(message.get('allowlist'), list) else None
    blocklist = message.get('blocklist') if isinstance(message.get('blocklist'), list) else None
    allow_loopback = bool(message.get('allow_loopback', False))

    origin_info = validate_origin_policy(
        origin_raw,
        allowlist=allowlist,
        blocklist=blocklist,
        allow_loopback=allow_loopback,
    )

    payload = message.get('payload')
    if not isinstance(payload, dict):
        raise NativeHostValidationError('payload must be a JSON object')

    if msg_type == 'highlight_guide_ack':
        selector = str(payload.get('selector') or '')[:300]
        return {
            'ok': True,
            'schema_version': '1.0',
            'type': 'highlight_guide_ack',
            'origin': origin_info['origin'],
            'selector': selector,
            'readonly': True,
        }

    # extract_context
    source_url = str(payload.get('source_url') or origin_raw or '').strip()
    source_info = validate_origin_policy(
        source_url,
        allowlist=allowlist,
        blocklist=blocklist,
        allow_loopback=allow_loopback,
    )
    if source_info['origin'].lower() != origin_info['origin'].lower():
        raise NativeHostValidationError('payload.source_url origin does not match declared origin')

    title_san = inspect_and_sanitize_untrusted_text(str(payload.get('title') or '')[:500])
    author_san = inspect_and_sanitize_untrusted_text(str(payload.get('author') or 'undetermined')[:200])
    pub_san = inspect_and_sanitize_untrusted_text(str(payload.get('published_at') or 'undetermined')[:120])
    sel_san = inspect_and_sanitize_untrusted_text(str(payload.get('selection') or '')[:4000])
    excerpt_san = inspect_and_sanitize_untrusted_text(str(payload.get('text_excerpt') or '')[:16000])
    question_san = inspect_and_sanitize_untrusted_text(str(payload.get('question') or '')[:500])
    links_clean, links_inj, links_pats = _sanitize_links(payload.get('links'))

    all_patterns = list(dict.fromkeys([
        *title_san['matched_patterns'],
        *author_san['matched_patterns'],
        *pub_san['matched_patterns'],
        *sel_san['matched_patterns'],
        *excerpt_san['matched_patterns'],
        *question_san['matched_patterns'],
        *links_pats,
    ]))
    injection_quarantined = any([
        title_san['injection_detected'],
        author_san['injection_detected'],
        pub_san['injection_detected'],
        sel_san['injection_detected'],
        excerpt_san['injection_detected'],
        question_san['injection_detected'],
        links_inj,
    ])

    canonical_raw = str(payload.get('canonical_url') or source_url).strip()
    try:
        canonical_info = validate_origin_policy(
            canonical_raw,
            allowlist=allowlist,
            blocklist=blocklist,
            allow_loopback=allow_loopback,
        )
        canonical_url = canonical_raw if canonical_info else source_url
    except NativeHostValidationError:
        canonical_url = source_url

    sanitized_context = {
        'content_is_untrusted': True,
        'source_url': source_url,
        'canonical_url': canonical_url,
        'title': title_san['sanitized_text'],
        'author': author_san['sanitized_text'] or 'undetermined',
        'published_at': pub_san['sanitized_text'] or 'undetermined',
        'selection': sel_san['sanitized_text'],
        'text_excerpt': excerpt_san['sanitized_text'],
        'question': question_san['sanitized_text'],
        'links': links_clean,
        'injection_quarantined': injection_quarantined,
        'quarantined_patterns': all_patterns,
        'executed_page_instructions': False,
    }

    bridge_url = message.get('bridge_url')
    if bridge_url:
        validated_bridge = validate_loopback_bridge_url(str(bridge_url))
        token = str(message.get('bearer_token') or '').strip()
        if not token:
            raise NativeHostValidationError('bearer_token is required when forwarding to bridge_url')
        req_body = json.dumps({
            'source_url': source_url,
            'question': question_san['sanitized_text'],
            'html': f"<h1>{title_san['sanitized_text']}</h1><p>{excerpt_san['sanitized_text']}</p>",
        }).encode('utf-8')
        req = urllib.request.Request(
            validated_bridge,
            data=req_body,
            method='POST',
            headers={
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {token}',
            },
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=5.0) as resp:
            bridge_result = json.loads(resp.read(MAX_OUTGOING_BYTES).decode('utf-8'))
        sanitized_context['bridge_forwarded'] = True
        sanitized_context['bridge_result'] = bridge_result

    return {
        'ok': True,
        'schema_version': '1.0',
        'type': 'extract_context_result',
        'origin': origin_info['origin'],
        'context': sanitized_context,
    }


def read_native_message(stdin_stream: BinaryIO) -> dict[str, Any] | None:
    """Read one length-prefixed JSON message (4-byte little-endian uint32 header). Returns None on EOF."""
    header = stdin_stream.read(4)
    if not header:
        return None
    if len(header) < 4:
        raise NativeHostValidationError('Truncated native messaging length header')
    (msg_len,) = struct.unpack('<I', header)
    if msg_len == 0 or msg_len > MAX_INCOMING_BYTES:
        raise NativeHostValidationError(f'Invalid native messaging payload size: {msg_len}')
    raw_bytes = stdin_stream.read(msg_len)
    if len(raw_bytes) != msg_len:
        raise NativeHostValidationError('Truncated native messaging payload body')
    try:
        decoded = json.loads(raw_bytes.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NativeHostValidationError('Invalid UTF-8/JSON in native messaging payload') from exc
    if not isinstance(decoded, dict):
        raise NativeHostValidationError('Native messaging payload must decode to a JSON object')
    return decoded


def write_native_message(stdout_stream: BinaryIO, payload: dict[str, Any]) -> None:
    """Write one length-prefixed JSON message (4-byte little-endian uint32 header)."""
    encoded = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    if len(encoded) > MAX_OUTGOING_BYTES:
        encoded = json.dumps({
            'ok': False,
            'error': 'response_exceeds_native_messaging_limit',
        }).encode('utf-8')
    stdout_stream.write(struct.pack('<I', len(encoded)))
    stdout_stream.write(encoded)
    stdout_stream.flush()


def serve_forever(stdin_stream: BinaryIO | None = None, stdout_stream: BinaryIO | None = None) -> int:
    """Process Native Messaging frames until EOF."""
    in_bin = stdin_stream or sys.stdin.buffer
    out_bin = stdout_stream or sys.stdout.buffer
    while True:
        try:
            msg = read_native_message(in_bin)
        except NativeHostValidationError as exc:
            write_native_message(out_bin, {'ok': False, 'error': str(exc)})
            return 1
        if msg is None:
            return 0
        try:
            response = handle_native_message(msg)
        except Exception as exc:
            response = {'ok': False, 'error': str(exc)}
        write_native_message(out_bin, response)


if __name__ == '__main__':
    raise SystemExit(serve_forever())
