"""Real Google OAuth 2.0 PKCE Loopback Engine backed by Windows DPAPI CredentialVault.

Internal backend API never returns raw access_token, refresh_token, or client_secret.
Supports fast MCP reuse via backend-only `get_access_token()` and unlocks Google
Workspace / Gemini capabilities in UniversalCapabilityRegistry upon verified callback.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import html
import json
import os
from pathlib import Path
import secrets
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from backend.inference.vault import CredentialVault, connection_binding

GOOGLE_TOKEN_REF = 'AXX_OAUTH_GOOGLE_WORKSPACE'
GOOGLE_CLIENT_REF = 'AXX_OAUTH_GOOGLE_CLIENT'

GOOGLE_SCOPE_PRESETS: dict[str, list[str]] = {
    'mcp_fast': [
        'openid',
        'email',
        'profile',
        'https://www.googleapis.com/auth/gmail.readonly',
        'https://www.googleapis.com/auth/calendar.readonly',
        'https://www.googleapis.com/auth/drive.readonly',
    ],
    'workspace': [
        'openid',
        'email',
        'profile',
        'https://www.googleapis.com/auth/gmail.modify',
        'https://www.googleapis.com/auth/calendar',
        'https://www.googleapis.com/auth/drive.readonly',
        'https://www.googleapis.com/auth/documents',
        'https://www.googleapis.com/auth/spreadsheets',
    ],
    'gemini': [
        'openid',
        'email',
        'profile',
        'https://www.googleapis.com/auth/generative-language.retriever',
    ],
}

_GOOGLE_CAP_SPECS: tuple[dict[str, Any], ...] = (
    {
        'capability_id': 'google:workspace',
        'title': 'Google Workspace',
        'category': 'applications',
        'description': 'Cuenta Google unificada con Gmail, Drive, Calendar y puente rápido MCP',
        'icon_id': 'brand-gemini',
        'icon_color': 'ocean',
        'endpoint_url': 'https://www.googleapis.com/oauth2/v3/userinfo',
        'permissions': ['google:profile', 'mcp:google_auth'],
    },
    {
        'capability_id': 'google:gmail',
        'title': 'Gmail',
        'category': 'applications',
        'description': 'Lectura, búsqueda y gestión autorizada de correos en Gmail',
        'icon_id': 'globe',
        'icon_color': 'rose',
        'endpoint_url': 'https://gmail.googleapis.com/gmail/v1/users/me/profile',
        'permissions': ['gmail:read'],
    },
    {
        'capability_id': 'google:drive',
        'title': 'Google Drive',
        'category': 'knowledge',
        'description': 'Acceso de lectura y búsqueda a archivos autorizados de Google Drive',
        'icon_id': 'database',
        'icon_color': 'mint',
        'endpoint_url': 'https://www.googleapis.com/drive/v3/about?fields=user',
        'permissions': ['drive:read'],
    },
    {
        'capability_id': 'google:calendar',
        'title': 'Google Calendar',
        'category': 'applications',
        'description': 'Agenda, eventos y disponibilidad sincronizados con Chronos',
        'icon_id': 'compass',
        'icon_color': 'indigo',
        'endpoint_url': 'https://www.googleapis.com/calendar/v3/users/me/calendarList',
        'permissions': ['calendar:read'],
    },
)


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')


def _success_html(title: str, subtitle: str, ok: bool = True) -> bytes:
    dot = '#30d158' if ok else '#ff6961'
    safe_t = html.escape(title)
    safe_s = html.escape(subtitle)
    doc = (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<title>AXX — Google Auth</title>'
        '<style>'
        'body{margin:0;height:100vh;display:grid;place-items:center;'
        'background:#070709;color:#f5f5f7;'
        'font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","Segoe UI",sans-serif;}'
        '.card{padding:32px 36px;border-radius:22px;background:#15151a;'
        'border:1px solid rgba(255,255,255,0.1);text-align:center;max-width:420px;'
        'box-shadow:0 24px 64px rgba(0,0,0,0.65);}'
        f'.dot{{width:12px;height:12px;border-radius:50%;background:{dot};margin:0 auto 14px;}}'
        'h1{margin:0 0 8px;font-size:20px;font-weight:660;letter-spacing:-0.02em;}'
        'p{margin:0;font-size:13.5px;color:#9e9ea6;line-height:1.45;}'
        '</style></head><body><div class="card">'
        f'<div class="dot"></div><h1>{safe_t}</h1><p>{safe_s}</p>'
        '</div></body></html>'
    )
    return doc.encode('utf-8')


class GoogleOAuthManager:
    """Loopback OAuth 2.0 PKCE manager for Google Workspace & fast MCP auth reuse."""

    def __init__(
        self,
        vault_base_dir: Path | str,
        registry: Any,
        *,
        token_endpoint: str = 'https://oauth2.googleapis.com/token',
        userinfo_endpoint: str = 'https://openidconnect.googleapis.com/v1/userinfo',
        authorize_endpoint: str = 'https://accounts.google.com/o/oauth2/v2/auth',
    ) -> None:
        self.base_dir = Path(vault_base_dir).resolve()
        self.registry = registry
        self.token_endpoint = token_endpoint
        self.userinfo_endpoint = userinfo_endpoint
        self.authorize_endpoint = authorize_endpoint
        self.vault = CredentialVault(self.base_dir / 'convergence-vault.json')
        self._lock = threading.RLock()
        self._server: HTTPServer | None = None
        self._timer: threading.Timer | None = None
        self._pending: dict[str, Any] | None = None
        self._last_error: str = ''

    def _token_binding(self) -> str:
        return connection_binding({
            'name': 'google_oauth_workspace',
            'kind': 'oauth',
            'base_url': self.token_endpoint,
            'protocol': 'oauth2_pkce',
            'api_key_env': GOOGLE_TOKEN_REF,
        })

    def _client_binding(self) -> str:
        return connection_binding({
            'name': 'google_oauth_client',
            'kind': 'oauth_client',
            'base_url': self.authorize_endpoint,
            'protocol': 'oauth2_pkce',
            'api_key_env': GOOGLE_CLIENT_REF,
        })

    def _load_client(self) -> tuple[str, str]:
        try:
            rec = self.vault.get(GOOGLE_CLIENT_REF, self._client_binding())
            cid = str(rec.get('client_id') or '').strip()
            csec = str(rec.get('client_secret') or '').strip()
            if cid:
                return cid, csec
        except Exception:
            pass
        cid = (os.environ.get('AXX_GOOGLE_CLIENT_ID') or os.environ.get('GOOGLE_OAUTH_CLIENT_ID') or '').strip()
        csec = (os.environ.get('AXX_GOOGLE_CLIENT_SECRET') or os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET') or '').strip()
        return cid, csec

    def _load_token_record(self) -> dict[str, Any] | None:
        try:
            rec = self.vault.get(GOOGLE_TOKEN_REF, self._token_binding())
            return rec if isinstance(rec, dict) and rec.get('access_token') else None
        except Exception:
            return None

    def configure_client(self, client_id: str, client_secret: str = '') -> dict[str, Any]:
        cid = str(client_id or '').strip()
        csec = str(client_secret or '').strip()
        if not cid or len(cid) > 256 or any(ord(c) < 32 for c in cid):
            raise ValueError('Google OAuth Client ID inválido')
        if len(csec) > 512 or any(ord(c) < 32 for c in csec):
            raise ValueError('Google OAuth Client Secret inválido')
        self.vault.put(GOOGLE_CLIENT_REF, {'client_id': cid, 'client_secret': csec}, self._client_binding())
        return {'configured': True, 'client_id_configured': True, 'vault_protected': True}

    def _unlocked_cap_ids(self, rec: dict[str, Any] | None) -> list[str]:
        if not rec:
            return []
        scopes = set(rec.get('scopes') or [])
        ids = ['google:workspace']
        if any('gmail' in s for s in scopes):
            ids.append('google:gmail')
        if any('drive' in s for s in scopes):
            ids.append('google:drive')
        if any('calendar' in s for s in scopes):
            ids.append('google:calendar')
        return ids

    def _sync_registry_capabilities(self, rec: dict[str, Any]) -> list[str]:
        unlocked = set(self._unlocked_cap_ids(rec))
        email = str(rec.get('email') or '').strip()
        registered: list[str] = []
        for spec in _GOOGLE_CAP_SPECS:
            cid = spec['capability_id']
            if cid not in unlocked:
                continue
            self.registry.register_entity(
                entity_id=f'conn:{cid}',
                entity_kind='account' if cid == 'google:workspace' else 'application',
                name=spec['title'],
                provider_id='google_oauth',
                category=spec['category'],
                health_status='verified',
                metadata={'email': email, 'icon_id': spec['icon_id'], 'icon_color': spec['icon_color']},
            )
            self.registry.register_capability({
                'capability_id': cid,
                'version': '1.0.0',
                'entity_kind': 'application',
                'provider_id': 'google_oauth',
                'connection_id': f'conn:{cid}',
                'category': spec['category'],
                'title': spec['title'],
                'description': spec['description'],
                'input_modalities': ['text', 'structured'],
                'output_modalities': ['text', 'structured'],
                'transport': 'rest_openapi',
                'auth_mode': 'oauth_google_pkce',
                'permissions': list(spec['permissions']),
                'supports_streaming': False,
                'supports_cancellation': True,
                'cost_model': {'unit': 'request', 'usd_per_unit': 0.0, 'billable': False},
                'compatibility': {
                    'endpoint_url': spec['endpoint_url'],
                    'icon_id': spec['icon_id'],
                    'icon_color': spec['icon_color'],
                    'account_email': email,
                    'google_linked': True,
                    'has_credential': True,
                    'vault_ref': GOOGLE_TOKEN_REF,
                },
                'health_status': 'verified',
                'provenance': 'google_oauth_pkce',
                'license': 'user_authorized',
                'verification_criteria': 'oauth2_pkce_token',
                'native_vs_tool': 'tool_adapter',
            })
            self.registry.authorize_capability(cid, scopes=list(spec['permissions']), account_id=email)
            registered.append(cid)
        return registered

    def status(self) -> dict[str, Any]:
        cid, _ = self._load_client()
        rec = self._load_token_record()
        with self._lock:
            pending = self._pending is not None
            last_err = self._last_error
        return {
            'connected': rec is not None,
            'email': str((rec or {}).get('email') or ''),
            'name': str((rec or {}).get('name') or ''),
            'scopes': list((rec or {}).get('scopes') or []),
            'preset': str((rec or {}).get('preset') or ''),
            'expires_at': (rec or {}).get('expires_at'),
            'client_id_configured': bool(cid),
            'pending_flow': pending,
            'unlocked_capabilities': self._unlocked_cap_ids(rec),
            'auth_mechanism': 'oauth2_pkce_loopback',
            'vault_protected': True,
            'last_error': last_err,
            'presets': {k: list(v) for k, v in GOOGLE_SCOPE_PRESETS.items()},
        }

    def _shutdown_server_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        srv = self._server
        self._server = None
        self._pending = None
        if srv is not None:
            threading.Thread(target=srv.shutdown, daemon=True).start()
            try:
                srv.server_close()
            except OSError:
                pass

    def _is_loopback_url(self, url: str) -> bool:
        host = (urllib.parse.urlsplit(url).hostname or '').casefold()
        return host in ('127.0.0.1', 'localhost', '::1')

    def _exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        verifier: str,
        client_id: str,
        client_secret: str,
        preset: str,
        requested_scopes: list[str],
    ) -> dict[str, Any]:
        form: dict[str, str] = {
            'code': code,
            'client_id': client_id,
            'code_verifier': verifier,
            'redirect_uri': redirect_uri,
            'grant_type': 'authorization_code',
        }
        if client_secret:
            form['client_secret'] = client_secret
        data = urllib.parse.urlencode(form).encode('utf-8')
        req = urllib.request.Request(
            self.token_endpoint,
            data=data,
            headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
            method='POST',
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if self._is_loopback_url(self.token_endpoint) else urllib.request.build_opener()
        with opener.open(req, timeout=10.0) as resp:
            tok = json.loads(resp.read().decode('utf-8'))
        access_token = str(tok.get('access_token') or '').strip()
        if not access_token:
            raise ValueError('Google no devolvió access_token')
        expires_in = float(tok.get('expires_in') or 3600)
        granted_scopes = str(tok.get('scope') or '').split() or list(requested_scopes)

        email = ''
        name = ''
        try:
            u_req = urllib.request.Request(
                self.userinfo_endpoint,
                headers={'Authorization': f'Bearer {access_token}', 'Accept': 'application/json'},
                method='GET',
            )
            u_opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if self._is_loopback_url(self.userinfo_endpoint) else urllib.request.build_opener()
            with u_opener.open(u_req, timeout=6.0) as u_resp:
                uinfo = json.loads(u_resp.read().decode('utf-8'))
            email = str(uinfo.get('email') or '')
            name = str(uinfo.get('name') or '')
        except Exception:
            pass

        record = {
            'access_token': access_token,
            'refresh_token': str(tok.get('refresh_token') or ''),
            'expires_at': time.time() + max(60.0, expires_in),
            'scopes': granted_scopes,
            'preset': preset,
            'email': email,
            'name': name,
            'updated_at': time.time(),
        }
        self.vault.put(GOOGLE_TOKEN_REF, record, self._token_binding())
        self._sync_registry_capabilities(record)
        return record

    def start_flow(
        self,
        *,
        preset: str = 'mcp_fast',
        client_id: str = '',
        client_secret: str = '',
        open_browser: bool = True,
        timeout_s: float = 180.0,
    ) -> dict[str, Any]:
        if client_id.strip():
            self.configure_client(client_id, client_secret)
        cid, csec = self._load_client()
        if not cid:
            raise ValueError('CLIENT_ID_REQUIRED: Indica tu Google OAuth Desktop Client ID o define AXX_GOOGLE_CLIENT_ID')
        preset_key = preset if preset in GOOGLE_SCOPE_PRESETS else 'mcp_fast'
        scopes = list(GOOGLE_SCOPE_PRESETS[preset_key])
        verifier = secrets.token_urlsafe(48)
        challenge = _pkce_challenge(verifier)
        state = secrets.token_urlsafe(24)

        mgr = self

        class _CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                if parsed.path != '/oauth/google/callback':
                    self.send_response(404)
                    self.end_headers()
                    return
                params = urllib.parse.parse_qs(parsed.query)
                got_state = str((params.get('state') or [''])[0])
                code = str((params.get('code') or [''])[0])
                err = str((params.get('error') or [''])[0])
                with mgr._lock:
                    pend = mgr._pending
                if not pend or not hmac.compare_digest(got_state, pend['state']):
                    body = _success_html('Estado OAuth inválido', 'La solicitud expiró o no coincide. Vuelve a intentarlo en AXX.', ok=False)
                    self.send_response(400)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if err or not code:
                    with mgr._lock:
                        mgr._last_error = err or 'missing_code'
                        mgr._shutdown_server_locked()
                    body = _success_html('Autorización cancelada', f'Google devolvió: {err or "sin código"}.', ok=False)
                    self.send_response(400)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.end_headers()
                    self.wfile.write(body)
                    return
                try:
                    rec = mgr._exchange_code(
                        code=code,
                        redirect_uri=pend['callback_url'],
                        verifier=pend['verifier'],
                        client_id=pend['client_id'],
                        client_secret=pend['client_secret'],
                        preset=pend['preset'],
                        requested_scopes=pend['scopes'],
                    )
                    with mgr._lock:
                        mgr._last_error = ''
                        mgr._shutdown_server_locked()
                    acct = rec.get('email') or 'tu cuenta'
                    body = _success_html('Conectado con Google', f'{acct} quedó vinculada de forma segura en DPAPI Vault. Ya puedes cerrar esta pestaña.')
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.end_headers()
                    self.wfile.write(body)
                except Exception as exc:
                    with mgr._lock:
                        mgr._last_error = f'{type(exc).__name__}: {exc}'
                        mgr._shutdown_server_locked()
                    body = _success_html('No se pudo completar la conexión', str(exc)[:180], ok=False)
                    self.send_response(500)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.end_headers()
                    self.wfile.write(body)

            def log_message(self, *_args):
                pass

        with self._lock:
            self._shutdown_server_locked()
            srv = HTTPServer(('127.0.0.1', 0), _CallbackHandler)
            port = srv.server_address[1]
            callback_url = f'http://127.0.0.1:{port}/oauth/google/callback'
            self._server = srv
            self._pending = {
                'state': state,
                'verifier': verifier,
                'callback_url': callback_url,
                'client_id': cid,
                'client_secret': csec,
                'preset': preset_key,
                'scopes': scopes,
            }
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self._timer = threading.Timer(max(10.0, float(timeout_s)), self._timeout_cleanup)
            self._timer.daemon = True
            self._timer.start()

        q = urllib.parse.urlencode({
            'client_id': cid,
            'redirect_uri': callback_url,
            'response_type': 'code',
            'scope': ' '.join(scopes),
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'access_type': 'offline',
            'prompt': 'consent',
            'state': state,
        })
        auth_url = f'{self.authorize_endpoint}?{q}'
        if open_browser:
            try:
                webbrowser.open(auth_url)
            except Exception:
                pass
        return {
            'started': True,
            'auth_url': auth_url,
            'callback_url': callback_url,
            'state': state,
            'preset': preset_key,
            'scopes': scopes,
            'expires_in': float(timeout_s),
        }

    def _timeout_cleanup(self) -> None:
        with self._lock:
            self._shutdown_server_locked()

    def get_access_token(self, *, auto_refresh: bool = True) -> str | None:
        """Internal backend-only accessor. Never return this over HTTP/IPC."""
        rec = self._load_token_record()
        if not rec:
            return None
        expires_at = float(rec.get('expires_at') or 0.0)
        if expires_at - time.time() > 60.0 or not auto_refresh:
            return str(rec['access_token'])
        refresh_token = str(rec.get('refresh_token') or '').strip()
        cid, csec = self._load_client()
        if not refresh_token or not cid:
            return str(rec['access_token']) if expires_at > time.time() else None
        try:
            form = {
                'refresh_token': refresh_token,
                'client_id': cid,
                'grant_type': 'refresh_token',
            }
            if csec:
                form['client_secret'] = csec
            req = urllib.request.Request(
                self.token_endpoint,
                data=urllib.parse.urlencode(form).encode('utf-8'),
                headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
                method='POST',
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if self._is_loopback_url(self.token_endpoint) else urllib.request.build_opener()
            with opener.open(req, timeout=8.0) as resp:
                tok = json.loads(resp.read().decode('utf-8'))
            new_access = str(tok.get('access_token') or '').strip()
            if not new_access:
                return None
            rec['access_token'] = new_access
            rec['expires_at'] = time.time() + max(60.0, float(tok.get('expires_in') or 3600))
            rec['updated_at'] = time.time()
            self.vault.put(GOOGLE_TOKEN_REF, rec, self._token_binding())
            return new_access
        except Exception:
            return None

    def disconnect(self, reason: str = 'user_revoked') -> dict[str, Any]:
        with self._lock:
            self._shutdown_server_locked()
            self._last_error = ''
        revoked = self.vault.revoke(GOOGLE_TOKEN_REF)
        revoked_caps: list[str] = []
        for spec in _GOOGLE_CAP_SPECS:
            cid = spec['capability_id']
            if self.registry.get_capability(cid):
                self.registry.revoke_authorization(cid, reason=reason)
                self.registry.update_capability_meta(cid, health_status='needs_config')
                revoked_caps.append(cid)
        return {'disconnected': True, 'vault_revoked': revoked['revoked'], 'revoked_capabilities': revoked_caps}

    def close(self) -> None:
        with self._lock:
            self._shutdown_server_locked()
