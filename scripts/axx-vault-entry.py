"""Protected local entry surface for AXX Secure Vault (DPAPI).

Serves a one-time, token-authenticated localhost (127.0.0.1) masked password
page, verifies the key against Ollama Cloud's /v1/chat/completions endpoint
(minimal max_tokens=1 check), encrypts it with Windows user DPAPI (AXXVAULT1
envelope) bound to the exact connection, atomically updates providers.json,
and exits. Never prints or logs secret material.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.inference.router import NoRedirect
from backend.inference.vault import CredentialVault, connection_binding


def _verify_ollama_cloud_key(base_url: str, model: str, api_key: str) -> tuple[bool, str]:
    chat_url = base_url.rstrip('/') + '/chat/completions'
    payload = json.dumps({
        'model': model,
        'messages': [{'role': 'user', 'content': 'ok'}],
        'max_tokens': 1,
        'stream': False,
    }).encode('utf-8')
    req = urllib.request.Request(
        chat_url,
        data=payload,
        headers={
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + api_key,
        },
        method='POST',
    )
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as resp:
            resp.read(64 * 1024)
            return True, f'Autenticación verificada (HTTP {resp.status}).'
    except urllib.error.HTTPError as exc:
        detail = ''
        try:
            detail = exc.read(300).decode('utf-8', errors='replace').strip()
        except Exception:
            pass
        if exc.code in (401, 403):
            return False, f'Ollama Cloud rechazó la clave (HTTP {exc.code}): {detail or "unauthorized"}'
        return False, f'Respuesta de Ollama Cloud (HTTP {exc.code}): {detail}'
    except Exception as exc:
        return False, f'Error de red al verificar: {type(exc).__name__}'


def _save_protected_key(config_path: Path, profile_name: str, model: str, api_key: str) -> dict:
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    providers = config.get('providers', [])
    existing = next((p for p in providers if p.get('name') == profile_name), None)

    new_env = 'AXX_API_' + hashlib.sha256((profile_name + uuid.uuid4().hex).encode()).hexdigest()[:24].upper()
    if existing is not None:
        updated = copy.deepcopy(existing)
        updated['api_key_env'] = new_env
        updated['credential_revision'] = int(existing.get('credential_revision', 0)) + 1
    else:
        updated = {
            'name': profile_name,
            'kind': 'ollama_cloud',
            'base_url': 'https://ollama.com/v1',
            'protocol': 'openai',
            'model': model,
            'api_key_env': new_env,
            'enabled': True,
            'free_confirmed': False,
            'billing_allowed': True,
            'daily_attempt_limit': 1000,
            'max_output_tokens': 16384,
            'auth_optional': False,
            'cost_evidence': 'paid',
            'route_kind': 'direct',
            'capabilities': ['text', 'tools', 'vision'],
            'credential_revision': 1,
        }

    vault = CredentialVault(config_path)
    vault.put(new_env, {'api_key': api_key}, connection_binding(updated))

    new_config = copy.deepcopy(config)
    if existing is not None:
        new_config['providers'] = [updated if p.get('name') == profile_name else p for p in providers]
    else:
        new_config['providers'] = [*providers, updated]

    tmp = config_path.with_suffix('.tmp')
    tmp.write_text(json.dumps(new_config, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(config_path)

    status = vault.status(updated)
    return {
        'ok': True,
        'provider': profile_name,
        'kind': updated.get('kind'),
        'base_url': updated.get('base_url'),
        'model': updated.get('model'),
        'credential_revision': updated['credential_revision'],
        'vault_state': status.get('state'),
        'auth_verified': True,
    }


def _render_html(profile_name: str, base_url: str, model: str, token: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>AXX Secure Vault — {profile_name}</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{
    margin: 0; min-height: 100vh; display: grid; place-items: center;
    background: radial-gradient(circle at top, #1b2234 0%, #0d1017 65%);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #f3f4f6;
  }}
  .card {{
    width: min(480px, 92vw); padding: 28px 30px; border-radius: 18px;
    background: rgba(22, 26, 36, 0.88);
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
    backdrop-filter: blur(16px);
  }}
  h1 {{ margin: 0 0 6px; font-size: 20px; font-weight: 600; }}
  .sub {{ margin: 0 0 18px; color: #9ca3af; font-size: 13px; line-height: 1.45; }}
  .meta {{
    display: grid; grid-template-columns: auto 1fr; gap: 6px 12px;
    background: rgba(255,255,255,0.04); padding: 12px 14px; border-radius: 10px;
    font-size: 12.5px; margin-bottom: 18px;
  }}
  .meta b {{ color: #9ca3af; font-weight: 500; }}
  label {{ display: block; font-size: 13px; margin-bottom: 8px; color: #e5e7eb; }}
  input[type=password] {{
    width: 100%; box-sizing: border-box; padding: 11px 13px; border-radius: 10px;
    border: 1px solid rgba(255,255,255,0.16); background: #0f131c; color: #fff;
    font-family: Consolas, monospace; font-size: 14px; outline: none;
  }}
  input[type=password]:focus {{ border-color: #60a5fa; box-shadow: 0 0 0 3px rgba(96,165,250,0.2); }}
  .actions {{ display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; }}
  button {{
    border: 0; border-radius: 10px; padding: 10px 18px; font-size: 13.5px; font-weight: 600;
    cursor: pointer; background: #2563eb; color: #fff;
  }}
  button:disabled {{ opacity: 0.55; cursor: wait; }}
  #status {{ margin-top: 14px; font-size: 13px; min-height: 20px; color: #93c5fd; }}
  #status.err {{ color: #fca5a5; }}
  #status.ok {{ color: #86efac; }}
</style>
</head>
<body>
  <div class="card">
    <h1>AXX Secure Vault (DPAPI)</h1>
    <p class="sub">Introduce tu nueva API Key de Ollama Cloud para <strong>{profile_name}</strong>. Se valida con una comprobación mínima de 1 token en <code>/v1/chat/completions</code>, se cifra con Windows DPAPI y nunca se registra ni pasa por el chat.</p>
    <div class="meta">
      <b>Conexión</b><span>{profile_name}</span>
      <b>Proveedor</b><span>ollama_cloud</span>
      <b>Endpoint</b><span>{base_url}</span>
      <b>Modelo</b><span>{model}</span>
    </div>
    <form id="f" autocomplete="off">
      <label for="k">API Key de Ollama Cloud</label>
      <input id="k" type="password" placeholder="Pega tu nueva clave aquí..." autofocus required>
      <div class="actions">
        <button id="btn" type="submit">Verificar y Guardar</button>
      </div>
    </form>
    <div id="status">Listo para verificar y guardar en Secure Vault.</div>
  </div>
<script>
const form = document.getElementById('f');
const inp = document.getElementById('k');
const btn = document.getElementById('btn');
const st = document.getElementById('status');
form.addEventListener('submit', async (e) => {{
  e.preventDefault();
  const key = inp.value.trim();
  if (!key) return;
  btn.disabled = true;
  st.className = '';
  st.textContent = 'Verificando autenticación real con Ollama Cloud (1 token)...';
  try {{
    const res = await fetch('/save?token={token}', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ api_key: key }})
    }});
    const data = await res.json();
    if (!res.ok || !data.ok) {{
      st.className = 'err';
      st.textContent = data.error || 'Error al verificar la clave.';
      btn.disabled = false;
      return;
    }}
    inp.value = '';
    st.className = 'ok';
    st.textContent = 'Clave verificada y guardada con DPAPI para {profile_name}. Ya puedes cerrar esta pestaña y volver a Antigravity.';
  }} catch (err) {{
    st.className = 'err';
    st.textContent = 'Error local al contactar AXX Secure Vault.';
    btn.disabled = false;
  }}
}});
</script>
</body>
</html>"""


def main() -> int:
    parser = argparse.ArgumentParser(description='AXX Secure Vault — Protected Local Entry')
    parser.add_argument(
        '--config',
        type=Path,
        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json',
    )
    parser.add_argument('--profile', default='axx 11')
    parser.add_argument('--model', default='gemma4:31b')
    parser.add_argument('--port', type=int, default=4199)
    parser.add_argument(
        '--receipt',
        type=Path,
        default=ROOT / 'build/omnis/increment-05/vault-entry-status.json',
    )
    args = parser.parse_args()

    base_url = 'https://ollama.com/v1'
    token = secrets.token_urlsafe(24)
    html_bytes = _render_html(args.profile, base_url, args.model, token).encode('utf-8')
    saved_receipt = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _fmt, *_args):
            pass

        def _send(self, status: int, content_type: str, payload: bytes):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path != '/' or qs.get('token') != [token]:
                self._send(403, 'text/plain; charset=utf-8', b'Forbidden')
                return
            self._send(200, 'text/html; charset=utf-8', html_bytes)

        def do_POST(self):
            parsed = urllib.parse.urlsplit(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path != '/save' or qs.get('token') != [token]:
                self._send(403, 'application/json', b'{"ok":false,"error":"Forbidden"}')
                return
            length = int(self.headers.get('Content-Length', '0') or '0')
            if length <= 0 or length > 16384:
                self._send(400, 'application/json', b'{"ok":false,"error":"Invalid payload"}')
                return
            body = json.loads(self.rfile.read(length).decode('utf-8'))
            raw = str(body.get('api_key') or '').strip()
            if raw.lower().startswith('bearer '):
                raw = raw[7:].strip()
            if not raw or len(raw) > 8192 or any(ord(c) < 32 for c in raw):
                self._send(400, 'application/json', b'{"ok":false,"error":"Clave invalida."}')
                return
            ok, msg = _verify_ollama_cloud_key(base_url, args.model, raw)
            if not ok:
                self._send(401, 'application/json', json.dumps({'ok': False, 'error': msg}).encode('utf-8'))
                return
            receipt = _save_protected_key(args.config, args.profile, args.model, raw)
            args.receipt.parent.mkdir(parents=True, exist_ok=True)
            args.receipt.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
            saved_receipt.update(receipt)
            self._send(200, 'application/json', json.dumps(receipt).encode('utf-8'))
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    server = HTTPServer(('127.0.0.1', args.port), Handler)
    url = f'http://127.0.0.1:{server.server_port}/?token={token}'
    print(json.dumps({'ready': True, 'url': url}), flush=True)
    try:
        webbrowser.open(url, new=2)
    except Exception:
        pass
    try:
        server.serve_forever()
    finally:
        server.server_close()

    if saved_receipt.get('ok'):
        print(json.dumps(saved_receipt), flush=True)
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
