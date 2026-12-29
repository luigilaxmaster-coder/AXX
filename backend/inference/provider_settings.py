"""User-managed endpoints. Credentials remain in the native backend, protected by DPAPI."""
import copy
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import threading
import urllib.parse
import urllib.request
import uuid

from .router import NoRedirect, Router, parse_strict_json, profile_id, source_context_reason
from .vault import CredentialVault, connection_binding
from backend.spend_budget import set_budget_mode, uncapped_authorized

LOCK = threading.RLock()
ANTHROPIC_EFFORTS = {
    'claude-opus-4-1': ('low', 'medium', 'high'),
    'claude-opus-4-5': ('low', 'medium', 'high'),
    'claude-opus-4-6': ('low', 'medium', 'high', 'xhigh', 'max'),
    'claude-sonnet-4-6': ('low', 'medium', 'high', 'xhigh', 'max'),
    'claude-opus-5-5': ('low', 'medium', 'high', 'xhigh', 'max'),
    'claude-sonnet-5-5': ('low', 'medium', 'high', 'xhigh', 'max'),
    'claude-haiku-5-5': ('low', 'medium', 'high', 'xhigh', 'max'),
    'claude-fable-5-1': ('low', 'medium', 'high', 'xhigh', 'max'),
    'claude-mythos-5-1': ('low', 'medium', 'high', 'xhigh', 'max'),
}


def anthropic_efforts(model):
    """Return documented effort levels only for known model IDs (including dated suffixes)."""
    if not isinstance(model, str):
        return []
    base = next((name for name in ANTHROPIC_EFFORTS if model == name or model.startswith(name + '-')), None)
    return list(ANTHROPIC_EFFORTS.get(base, ()))


PRESETS = {
    'ollama': ('http://127.0.0.1:11434/v1', 'openai'),
    'ollama_cloud': ('https://ollama.com/v1', 'openai'),
    'compat': ('http://127.0.0.1:1234/v1', 'openai'),
    'freellmapi': ('', 'openai'),
    'groq': ('https://api.groq.com/openai/v1', 'openai'),
    'anthropic': ('https://api.anthropic.com/v1', 'anthropic'),
    'openrouter': ('https://openrouter.ai/api/v1', 'openai'),
    'openai': ('https://api.openai.com/v1', 'openai'),
    'gemini': ('https://generativelanguage.googleapis.com/v1beta/openai', 'openai'),
    'nvidia': ('https://integrate.api.nvidia.com/v1', 'openai'),
    'huggingface': ('https://router.huggingface.co/v1', 'openai'),
    'deepseek': ('https://api.deepseek.com/v1', 'openai'),
    'mistral': ('https://api.mistral.ai/v1', 'openai'),
    'qwen': ('https://dashscope-intl.aliyuncs.com/compatible-mode/v1', 'openai'),
    'minimax': ('https://api.minimax.chat/v1', 'openai'),
    'xai': ('https://api.x.ai/v1', 'openai'),
    'cohere': ('https://api.cohere.ai/compatibility/v1', 'openai'),
    'zhipu': ('https://open.bigmodel.cn/api/paas/v4', 'openai'),
    'litellm': ('http://127.0.0.1:4000/v1', 'openai'),
    'cerebras': ('https://api.cerebras.ai/v1', 'openai'),
    'together': ('https://api.together.xyz/v1', 'openai'),
    'fireworks': ('https://api.fireworks.ai/inference/v1', 'openai'),
    'replicate': ('https://api.replicate.com/v1', 'openai'),
    'vllm': ('http://127.0.0.1:8000/v1', 'openai'),
    'lmstudio': ('http://127.0.0.1:1234/v1', 'openai'),
    'llamacpp': ('http://127.0.0.1:8080/v1', 'openai'),
    'custom': ('', 'openai'),
}

def local_address(host):
    if host == 'localhost':
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or (ip.is_private and not ip.is_link_local and not ip.is_unspecified and not ip.is_multicast)
    except ValueError:
        return False

def endpoint(value, kind):
    if kind not in PRESETS:
        raise ValueError('Proveedor no compatible')
    value = (value or PRESETS[kind][0]).strip().rstrip('/')
    if '://' not in value:
        value = 'http://' + value
    u = urllib.parse.urlsplit(value)
    if not u.hostname or u.username or u.password or u.query or u.fragment or u.scheme not in ('http', 'https'):
        raise ValueError('Usa una URL o IP sin claves, parámetros ni fragmentos')
    if u.scheme == 'http' and not local_address(u.hostname):
        raise ValueError('Los servicios de Internet requieren HTTPS; HTTP se admite para IP local o privada')
    if u.port is not None and not 1 <= u.port <= 65535:
        raise ValueError('Puerto inválido')
    if not u.path or u.path == '/':
        value += '/v1'
    return value

def credentials_dir(config_path):
    return Path(config_path).parent / 'credentials'

def load_credentials(config_path):
    if os.name != 'nt':
        return
    try: entries = parse_strict_json(Path(config_path).read_bytes()).get('providers', [])
    except (OSError, ValueError, AttributeError): return
    vault = CredentialVault(config_path)
    for entry in entries:
        reference = entry.get('api_key_env', '')
        if not reference.startswith('AXX_API_'): continue
        try:
            if not vault._path(reference).is_file(): continue
            os.environ[reference] = vault.api_key(entry)
        except Exception:
            # Unreadable keys remain unavailable; never log their content.
            os.environ.pop(reference, None)
            continue

def public_entries(config):
    return [{k: p.get(k) for k in ('name', 'kind', 'base_url', 'model', 'enabled', 'protocol', 'billing_allowed',
                                 'free_confirmed', 'capabilities', 'tasks', 'context_window', 'image_context_tokens',
                                 'task_priority', 'quota_scope_id', 'scope_limit', 'gateway_free_model_ids',
                                 'gateway_attempt_limit', 'gateway_timeout_ms', 'gateway_profile_verified', 'gateway_keyless', 'candidate_only',
                                 'fallback_models', 'specialization', 'quality_profile', 'temperature', 'retries', 'budget_mode')}
            | {'cost_evidence': p.get('cost_evidence', 'unknown'), 'route_kind': p.get('route_kind', 'unknown')}
            | {'profile_id': profile_id(p), 'source_context_eligible': source_context_reason(p) == 'eligible',
               'source_context_reason': source_context_reason(p), 'allow_sensitive': p.get('allow_sensitive') is True,
               'uncapped_authorized': p.get('budget_mode') == 'pay_as_you_go' and uncapped_authorized(p)}
            | {'has_key': bool(os.environ.get(p.get('api_key_env', '')))} for p in config.get('providers', [])]

def describe(body):
    kind = body.get('provider', 'custom')
    url = endpoint(body.get('base_url', ''), kind)
    protocol = PRESETS[kind][1] if kind != 'custom' else body.get('protocol', 'openai')
    if protocol not in ('openai', 'anthropic'):
        raise ValueError('Protocolo no compatible')
    return kind, url, protocol

def verify_auth(body, config):
    """Zero-billing authentication check for a provider connection.

    For Ollama Cloud, /api/tags and /v1/models are public, so /api/ps is probed
    with Authorization: Bearer to verify the API key without generating tokens.
    """
    kind, url, protocol = describe(body)
    old = next((p for p in config.get('providers', []) if p['name'] == body.get('name')), None)
    key = str(body.get('api_key') or '').strip()
    if not key and old and old['base_url'] == url and old.get('protocol', 'openai') == protocol:
        key = os.environ.get(old['api_key_env'], '')
    if not key and not local_address(urllib.parse.urlsplit(url).hostname):
        raise ValueError('No hay clave configurada para comprobar la autenticación.')
    headers = {'Accept': 'application/json'}
    if protocol == 'anthropic':
        headers.update({'x-api-key': key, 'anthropic-version': '2023-06-01'})
        check_url = url + '/models'
        req = urllib.request.Request(check_url, headers=headers)
    elif kind == 'ollama_cloud':
        headers.update({'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
        # Zero-generation authentication check against the documented official API.
        check_url = 'https://ollama.com/api/balance'
        req = urllib.request.Request(check_url, headers=headers, method='GET')
    elif kind == 'ollama':
        check_url = url.removesuffix('/v1') + '/api/tags'
        req = urllib.request.Request(check_url, headers=headers)
    else:
        if key:
            headers['Authorization'] = 'Bearer ' + key
        if kind == 'gemini' and key:
            headers['x-goog-api-key'] = key
        check_url = url + '/models'
        req = urllib.request.Request(check_url, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            response.read(64 * 1024)
            return {'ok': True, 'auth_verified': True, 'http_status': response.status, 'kind': kind}
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError(f'Autenticación rechazada por {kind} (HTTP {exc.code}). Revisa tu API Key.') from None
        raise ValueError(f'No se pudo verificar la autenticación (HTTP {exc.code}).') from None
    except Exception:
        raise ValueError('No se pudo conectar para verificar la autenticación.') from None


def discover(body, config, *, loopback_only=False):
    if body.get('provider') == 'freellmapi':
        from .freellmapi import discover as discover_gateway
        return discover_gateway(body, config)
    kind, url, protocol = describe(body)
    if loopback_only:
        from .adapter import legacy_local_provider
        parsed = urllib.parse.urlsplit(url)
        checked = legacy_local_provider({'kind': kind, 'base_url': f'{parsed.scheme}://{parsed.netloc}'},
                                        'legacy-discovery', {})
        if url != checked['base_url'] or body.get('api_key'):
            raise ValueError('Invalid loopback discovery request')
    old = next((p for p in config.get('providers', []) if p['name'] == body.get('name')), None)
    key = str(body.get('api_key') or '').strip()
    # A saved credential must never follow an edited endpoint.
    if not key and old and old['base_url'] == url and old.get('protocol', 'openai') == protocol:
        key = os.environ.get(old['api_key_env'], '')
    headers = {'Accept': 'application/json'}
    if protocol == 'anthropic':
        headers.update({'x-api-key': key, 'anthropic-version': '2023-06-01'})
    elif key:
        headers['Authorization'] = 'Bearer ' + key
    if kind == 'gemini' and key:
        headers['x-goog-api-key'] = key
    ollama = kind in ('ollama', 'ollama_cloud')
    catalog_url = url.removesuffix('/v1') + '/api/tags' if ollama else url + '/models'
    req = urllib.request.Request(catalog_url, headers=headers)
    try:
        handlers = [NoRedirect(), urllib.request.ProxyHandler({})] if loopback_only else [NoRedirect()]
        with urllib.request.build_opener(*handlers).open(req, timeout=10) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError('Catálogo demasiado grande')
        data = parse_strict_json(raw)
        catalog = data.get('models') if ollama and 'models' in data else data.get('data')
        if catalog is None and data.get('object') == 'list':
            catalog = []
        if not isinstance(catalog, list):
            raise ValueError('El servidor no devolvió un catálogo válido')
        models = []
        for item in catalog:
            if not isinstance(item, dict):
                continue
            if ollama and item.get('capabilities') and 'completion' not in item['capabilities']:
                continue
            model = item.get('name', item.get('id')) if ollama else item.get('id')
            if isinstance(model, str) and 0 < len(model) <= 200:
                if kind == 'gemini':
                    model = model.removeprefix('models/')
                models.append(model)
        return {'models': list(dict.fromkeys(models))[:300]}
    except Exception as exc:
        code = getattr(exc, 'code', None)
        if kind == 'ollama_cloud' and code in (401, 403):
            raise ValueError(f'Clave de Ollama Cloud rechazada (HTTP {code}). Verifica tu API Key en ollama.com/settings/keys.') from None
        raise ValueError('No se pudo consultar el catálogo' + (f' (HTTP {code})' if code else '') + '. Revisa dirección y clave; también puedes escribir el modelo manualmente.') from None

def save(body, adapter, config_path):
    with LOCK, adapter.lock:
        if adapter.active_requests:
            raise ValueError('Espera a que termine la respuesta antes de cambiar conexiones')
        kind, url, protocol = describe(body)
        name, model = str(body.get('name') or '').strip(), str(body.get('model') or '').strip()
        if not re.fullmatch(r'[\w .-]{1,80}', name) or not model or len(model) > 200:
            raise ValueError('Indica un nombre (letras, números, espacios, guion) y un modelo válido')
        if re.fullmatch(r'[0-9a-fA-F]{24,}\.[A-Za-z0-9_-]{16,}', model) or model.startswith(('sk-', 'AIza')):
            raise ValueError('Ese valor parece una clave de API. Pégala en Clave de API y selecciona un modelo de la lista.')
        config = copy.deepcopy(adapter.config)
        rename_from = str(body.get('rename_from') or '').strip()
        old = next((p for p in config.get('providers', []) if p['name'] == (rename_from or name)), None)
        if rename_from and rename_from != name and any(p['name'] == name for p in config.get('providers', [])):
            raise ValueError('Ya existe otro perfil con ese nombre.')
        if old and (old['base_url'] != url or old.get('protocol', 'openai') != protocol):
            raise ValueError('Para cambiar el servidor, crea una conexión con otro nombre y su propia clave')
        key = str(body.get('api_key') or '').strip()
        if len(key) > 8192 or any(ord(c) < 32 for c in key):
            raise ValueError('Clave inválida')
        inherit_from = str(body.get('inherit_key_from') or '').strip()
        inherited = next((p for p in config.get('providers', []) if p['name'] == inherit_from and p['base_url'] == url and p.get('protocol', 'openai') == protocol), None) if inherit_from else None
        if inherit_from and not inherited:
            raise ValueError('La conexión de origen no coincide con servidor y protocolo.')
        if key or (inherited and not old):
            env = 'AXX_API_' + hashlib.sha256((name + uuid.uuid4().hex).encode()).hexdigest()[:24].upper()
        else:
            env = old['api_key_env'] if old else 'AXX_API_' + hashlib.sha256(name.encode()).hexdigest()[:24].upper()
        local = local_address(urllib.parse.urlsplit(url).hostname)
        # Legacy manual eligibility; automatic mode also requires explicit downstream cost evidence.
        free = local or (kind == 'openrouter' and (model.endswith(':free') or model == 'openrouter/free'))
        model_lower = model.lower()
        is_vision = (protocol == 'anthropic' or kind == 'gemini'
                     or (kind == 'openai' and any(m in model_lower for m in ('gpt-4', 'o1', 'o3', 'o4')))
                     or (kind == 'ollama_cloud' and any(m in model_lower for m in ('gemma4', 'glm-5.4', 'glm-5.3-flash', 'kimi-k3', 'kimi-k2', 'deepseek-v4.1', 'mistral-large-4', 'mimo-v2.6', 'minimax-m3', 'hy4', 'muse-spark', 'inkling', 'clef')))
                     or any(k in model_lower for k in ('vision', 'vl', 'llava', 'minicpm', 'pixtral', 'qwen2-vl', 'qwen2.5-vl')))
        capabilities = list(old['capabilities']) if old and old['model'] == model else (['text', 'vision'] if is_vision else ['text'])
        entry = dict(enabled=True, free_confirmed=free, billing_allowed=False, daily_attempt_limit=1000,
                     max_output_tokens=16384,  # the router clamps every request to this; a detailed 3D plan can need 8-10k tokens and the owner's budget, not this ceiling, caps the spend
                     auth_optional=local, cost_evidence='unknown',
                     route_kind='proxy' if kind == 'freellmapi' else 'unknown')
        if old:
            entry.update(old)
            if old['model'] != model:
                for field in ('tasks', 'context_window', 'image_context_tokens', 'task_priority'):
                    entry.pop(field, None)
                entry.update(free_confirmed=free, cost_evidence='unknown')
        entry.update(name=name, kind=kind, base_url=url, protocol=protocol, model=model, api_key_env=env,
                     capabilities=capabilities)
        if key: entry['credential_revision'] = int((old or {}).get('credential_revision', 0)) + 1
        if protocol == 'anthropic' and 'tools' not in entry['capabilities']:
            entry['capabilities'].append('tools')
        if kind == 'gemini':
            if entry['model'].startswith('models/'):
                entry['model'] = entry['model'].removeprefix('models/')
            if 'vision' not in entry['capabilities']:
                entry['capabilities'].append('vision')
            if 'tasks' not in entry or not entry['tasks']:
                entry['tasks'] = ['chat', 'vision', 'plan', 'parameters', 'repair', 'code', 'writing', 'translation']
            elif 'vision' not in entry['tasks']:
                entry['tasks'].append('vision')
        if 'candidate_only' in entry and not body.get('candidate_only'):
            entry['candidate_only'] = False
        if 'allow_sensitive' in body:
            if type(body['allow_sensitive']) is not bool:
                raise ValueError('allow_sensitive debe ser un consentimiento booleano explícito')
            entry['allow_sensitive'] = body['allow_sensitive']
        for field in ('enabled', 'free_confirmed', 'billing_allowed', 'cost_evidence', 'route_kind', 'capabilities',
                      'tasks', 'context_window', 'image_context_tokens', 'task_priority', 'gateway_free_model_ids',
                      'prompt_caching', 'cache_ttl', 'cache_control',
                      'fallback_models', 'specialization', 'quality_profile', 'temperature', 'retries', 'budget_mode'):
            if field in body:
                entry[field] = body[field]
        if body.get('native_only') is True or (kind == 'gemini' and str(model) in ('gemini-live-1', 'gemini-live-duplex-1')):
            # Una credencial de Gemini Live nunca es un modelo de chat OpenAI:
            # conserva su binding de Vault pero queda fuera del catálogo/router
            # conversacional (solo Native Live la resuelve por nombre).
            entry.update(native_only=True, enabled=False, candidate_only=True, free_confirmed=False,
                         billing_allowed=False, cost_evidence='unknown', route_kind='unknown',
                         capabilities=[], tasks=[])
            entry.pop('task_priority', None)
        # route_kind is also part of the recipient identity. A changed route
        # cannot inherit consent unless the human explicitly supplied it.
        if old and profile_id(old) != profile_id(entry) and 'allow_sensitive' not in body:
            entry['allow_sensitive'] = False
        if entry.get('budget_mode') is not None:
            set_budget_mode(entry, entry['budget_mode'], authorize_uncapped=body.get('authorize_uncapped') is True)
        else:
            entry.pop('uncapped_authorization', None)
        match_name = rename_from or name
        config['providers'] = [entry if p['name'] == match_name else p for p in config.get('providers', [])]
        if not old:
            config['providers'].append(entry)
        if kind == 'freellmapi':
            entry.update(route_kind='proxy', gateway_profile_verified=False)
        Router._validate_config(None, config)
        if kind == 'freellmapi' and (body.get('dashboard_token') or (entry.get('cost_evidence') == 'free_tier'
                and entry.get('free_confirmed') and not entry.get('billing_allowed'))):
            from .freellmapi import configure_gateway_credentials, verify_provider
            dashboard_env = configure_gateway_credentials(body, config_path, name)
            if dashboard_env:
                entry['gateway_dashboard_env'] = dashboard_env
            if entry.get('cost_evidence') == 'free_tier' and entry.get('free_confirmed') and not entry.get('billing_allowed'):
                previous_key = os.environ.get(env)
                try:
                    if key:
                        os.environ[env] = key
                    entry.update(verify_provider(entry))
                finally:
                    if previous_key is None:
                        os.environ.pop(env, None)
                    else:
                        os.environ[env] = previous_key
            Router._validate_config(None, config)
        if key or (inherited and not old):
            if os.name != 'nt':
                raise ValueError('En este sistema configura la clave mediante variables de entorno')
            vault = CredentialVault(config_path)
            if key:
                vault.put(env, {'api_key': key}, connection_binding(entry))
            elif inherited and not old:
                # Copy an explicitly selected same-endpoint credential into a
                # new reference bound to this connection; do not alias bindings.
                secret = vault.get(inherited['api_key_env'], connection_binding(inherited))
                vault.put(env, secret, connection_binding(entry))
        path = Path(config_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)
        if key: os.environ[env] = key
        adapter.update_config(config)
        return {'ok': True, 'model': model, 'message': 'Conexión guardada. Consulta el catálogo y selecciona el modelo.'}


def normalize_native_entries(adapter, config_path):
    """Migrate legacy Gemini Live provider rows out of the chat router.

    Older ONE TOUCH builds saved the Gemini Live API key as a generic Gemini
    chat connection with model ``gemini-live-1``, which made the router report
    ``NO_PROVIDER_AVAILABLE``/API errors.  The Vault binding only covers
    name/kind/base_url/protocol/api_key_env, so disabling chat tasks here keeps
    the protected credential usable by Native Live without touching the secret.
    """
    path = Path(config_path)
    if not path.is_file():
        return {'changed': False, 'entries': []}
    try:
        config = parse_strict_json(path.read_bytes())
    except (OSError, ValueError):
        return {'changed': False, 'entries': []}
    changed_entries = []
    for entry in config.get('providers', []):
        if not isinstance(entry, dict):
            continue
        if entry.get('kind') != 'gemini' or str(entry.get('model') or '') not in (
                'gemini-live-1', 'gemini-live-duplex-1'):
            continue
        if (entry.get('enabled') is False and entry.get('native_only') is True
                and not entry.get('tasks') and not entry.get('capabilities')):
            continue
        entry.update(native_only=True, enabled=False, candidate_only=True, free_confirmed=False,
                     billing_allowed=False, cost_evidence='unknown', route_kind='unknown',
                     capabilities=[], tasks=[])
        entry.pop('task_priority', None)
        changed_entries.append(str(entry.get('name') or ''))
    if not changed_entries:
        return {'changed': False, 'entries': []}
    backup = path.with_name(path.name + '.pre-native-normalize.bak')
    if not backup.exists():
        try:
            backup.write_bytes(path.read_bytes())
        except OSError:
            pass
    Router._validate_config(None, config)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)
    if adapter is not None and hasattr(adapter, 'update_config'):
        adapter.update_config(config)
    return {'changed': True, 'entries': changed_entries, 'backup': str(backup)}


def revoke(name, adapter, config_path):
    """Revoke and delete a connection's DPAPI credential without ever returning plaintext."""
    with LOCK, adapter.lock:
        if adapter.active_requests:
            raise ValueError('Espera a que termine la respuesta antes de revocar credenciales')
        if not isinstance(name, str) or not name.strip():
            raise ValueError('Indica el nombre de la conexión')
        entry = next((p for p in adapter.config.get('providers', []) if p.get('name') == name.strip()), None)
        if not entry:
            raise ValueError('Conexión no encontrada')
        ref = entry.get('api_key_env', '')
        result = CredentialVault(config_path).revoke(ref) if ref.startswith('AXX_API_') else {'revoked': False, 'reference': ref}
        if ref:
            os.environ.pop(ref, None)
        return {'ok': True, 'name': entry['name'], 'revoked': result['revoked']}
