"""Authenticated HTTP route dispatcher for /axx-api/agents/v1/convergence/*."""
from __future__ import annotations

import ipaddress
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_FORBIDDEN_HOSTS = frozenset({'169.254.169.254', 'metadata.google.internal', 'metadata.azure.internal'})
_PROTECTED_PREFIXES = ('security:', 'guardian:', 'vault:', 'sentinel:')
_SAFE_SLUG_RE = re.compile(r'[^a-z0-9_-]+')
_SAFE_COLOR_RE = re.compile(r'^(#[0-9a-fA-F]{6}|obsidian|indigo|ocean|mint|amber|rose|violet|graphite|teal|coral)$')
_UNSAFE_ICON_CHARS_RE = re.compile(r'[\x00-\x1f\x7f<>&"\'`]+')


def _sanitize_icon_id(raw: Any, fallback: str = 'plug') -> str:
    cleaned = _UNSAFE_ICON_CHARS_RE.sub('', str(raw or '')).strip()[:48]
    return cleaned or fallback


def _validate_endpoint_url(url: str) -> str:
    clean = str(url or '').strip()
    if not clean or clean.startswith('local://'):
        return clean
    parsed = urllib.parse.urlsplit(clean)
    host = (parsed.hostname or '').casefold()
    if parsed.scheme not in ('https', 'http') or not host:
        raise ValueError(f'URL inválida: {clean!r}')
    if parsed.username or parsed.password:
        raise PermissionError('La URL no puede contener credenciales embebidas')
    if host in _FORBIDDEN_HOSTS:
        raise PermissionError(f'Host bloqueado por SSRF: {host}')
    is_loopback = host in ('127.0.0.1', 'localhost', '::1')
    try:
        ip = ipaddress.ip_address(host)
        if (ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast) and not ip.is_loopback:
            raise PermissionError(f'IP privada/reservada bloqueada por SSRF: {host}')
        is_loopback = is_loopback or ip.is_loopback
    except ValueError:
        pass
    if parsed.scheme == 'http' and not is_loopback:
        raise PermissionError('Los servicios remotos requieren HTTPS; HTTP solo se admite en loopback local')
    return clean


def _probe_capability(hub: Any, cap: dict[str, Any]) -> dict[str, Any]:
    cid = cap['capability_id']
    compat = cap.get('compatibility') or {}
    vault_path = str(compat.get('vault_path') or '').strip()
    if vault_path:
        p = Path(vault_path)
        ok = p.is_dir()
        new_status = 'verified' if ok else 'degraded'
        hub.registry.update_capability_meta(cid, health_status=new_status, latency_ms_estimate=5.0)
        return {
            'capability_id': cid,
            'health_status': new_status,
            'probe_kind': 'vault_directory',
            'latency_ms': 5.0,
            'reachable': ok,
            'detail': 'Directorio accesible' if ok else 'No se encontró la carpeta del vault',
            'authorization': hub.registry.check_authorization(cid),
        }
    endpoint = str(cap.get('endpoint_url') or compat.get('endpoint_url') or '').strip()
    if endpoint and endpoint.startswith(('http://', 'https://')):
        _validate_endpoint_url(endpoint)
        t0 = time.perf_counter()
        status_code = 0
        reachable = False
        new_status = 'degraded'
        detail = ''
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(endpoint, headers={'User-Agent': 'AXX-Convergence-Probe/1.0'}, method='GET')
        try:
            with opener.open(req, timeout=2.5) as resp:
                status_code = int(getattr(resp, 'status', 200))
                reachable = 200 <= status_code < 400
                new_status = 'verified' if reachable else 'degraded'
                detail = f'HTTP {status_code}'
        except urllib.error.HTTPError as exc:
            status_code = int(exc.code)
            exc.close()
            if status_code in (401, 403):
                reachable = True
                new_status = 'needs_config'
                detail = f'HTTP {status_code} (requiere autenticación)'
            elif status_code in (404, 405):
                reachable = True
                new_status = 'connected'
                detail = f'Servidor alcanzable (HTTP {status_code})'
            else:
                new_status = 'degraded'
                detail = f'HTTP {status_code}'
        except Exception as exc:
            new_status = 'degraded'
            detail = f'Sin conexión ({type(exc).__name__})'
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        hub.registry.update_capability_meta(cid, health_status=new_status, latency_ms_estimate=latency_ms)
        return {
            'capability_id': cid,
            'health_status': new_status,
            'probe_kind': 'http_get',
            'http_status': status_code,
            'latency_ms': latency_ms,
            'reachable': reachable,
            'detail': detail,
            'authorization': hub.registry.check_authorization(cid),
        }
    return {
        'capability_id': cid,
        'health_status': cap['health_status'],
        'probe_kind': 'registry_state',
        'latency_ms': cap.get('latency_ms_estimate', 0.0),
        'reachable': cap['health_status'] in ('verified', 'connected', 'available'),
        'detail': 'Estado actual del registro (sin endpoint HTTP directo)',
        'authorization': hub.registry.check_authorization(cid),
    }


class ConvergenceRoutes:
    PREFIX = '/axx-api/agents/v1/convergence/'

    def __init__(self, handler: Any, runtime: Any):
        self.handler = handler
        self.rt = runtime
        self.hub = getattr(runtime, 'convergence', None)

    def get(self, path: str) -> bool:
        if not path.startswith(self.PREFIX):
            return False
        if self.hub is None:
            self.handler._send_json(503, {'error': {'code': 'CONVERGENCE_UNAVAILABLE', 'message': 'Convergence hub not initialized'}})
            return True
        sub = path[len(self.PREFIX):]
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.handler.path).query, keep_blank_values=True)

        def _q(name: str, default: str = '') -> str:
            return str((query.get(name) or [default])[0] or default)

        if sub == 'overview':
            adapter = getattr(self.rt, 'inference_adapter', None)
            cfg = getattr(adapter, 'config', None) if adapter is not None else None
            self.handler._send_json(200, self.hub.overview(providers_config=cfg, mcp_host=getattr(self.handler, 'mcp_host', None)))
            return True
        if sub == 'capabilities':
            self.handler._send_json(200, {
                'capabilities': self.hub.registry.list_capabilities(
                    category=_q('category') or None,
                    provider_id=_q('provider_id') or None,
                    entity_kind=_q('entity_kind') or None,
                    health_status=_q('health_status') or None,
                )
            })
            return True
        if sub == 'connections':
            self.handler._send_json(200, {
                'entities': self.hub.registry.list_entities(entity_kind=_q('entity_kind') or None),
                'capabilities': self.hub.registry.list_capabilities(category=_q('category') or None),
            })
            return True
        if sub == 'graph/resolve':
            res = self.hub.graph.resolve(
                category=_q('category') or None,
                input_modality=_q('input_modality') or None,
                output_modality=_q('output_modality') or None,
                required_format=_q('format') or None,
                precision_required=_q('precision') in ('1', 'true'),
                authorized_only=_q('authorized_only') in ('1', 'true'),
                allow_paid=_q('allow_paid') in ('1', 'true'),
                profile=_q('profile', 'auto'),
            )
            self.handler._send_json(200, res)
            return True
        if sub == 'voice/status':
            self.handler._send_json(200, self.hub.voice.status())
            return True
        if sub == 'creative/jobs':
            self.handler._send_json(200, {'jobs': self.hub.creative.list_jobs()})
            return True
        if sub == 'spatial/engines':
            self.handler._send_json(200, {'engines': self.hub.spatial.list_engines()})
            return True
        if sub == 'assets':
            self.handler._send_json(200, {
                'sources': self.hub.assets.list_sources(),
                'assets': self.hub.assets.search(
                    _q('q'),
                    kind=_q('kind') or None,
                    source_id=_q('source_id') or None,
                    favorites_only=_q('favorites') in ('1', 'true'),
                ),
            })
            return True
        if sub == 'obsidian/vaults':
            self.handler._send_json(200, {'vaults': self.hub.obsidian.list_vaults(), 'distinct_from_credential_vault': True})
            return True
        if sub == 'obsidian/backlinks':
            self.handler._send_json(200, {'backlinks': self.hub.obsidian.get_backlinks(_q('vault_id'), _q('note'))})
            return True
        if sub == 'engineering/tools':
            self.handler._send_json(200, {'libraries': self.hub.engineering.probe_libraries(), 'tools': self.hub.engineering.export_capabilities()})
            return True
        if sub == 'a2a/agents':
            self.handler._send_json(200, {'agents': self.hub.a2a.list_agents()})
            return True
        if sub == 'openapi/specs':
            self.handler._send_json(200, {'specs': self.hub.openapi.list_specs()})
            return True
        if sub == 'extensions':
            self.handler._send_json(200, {'extensions': self.hub.extensions.list_extensions()})
            return True
        if sub == 'acts/capabilities':
            self.handler._send_json(200, {
                'acts': self.hub.get_act_capabilities(
                    _q('act_id') or None,
                    authorized_only=_q('authorized_only') in ('1', 'true'),
                )
            })
            return True
        if sub == 'spaces/templates':
            self.handler._send_json(200, {'templates': self.hub.get_space_templates()})
            return True
        if sub == 'ledger':
            self.handler._send_json(200, self.hub.cost_ledger.summary())
            return True
        if sub == 'telemetry/recommendations':
            self.handler._send_json(200, {
                'stats': self.hub.telemetry.stats_by_capability(),
                'proposals': self.hub.telemetry.list_proposals(),
            })
            return True
        self.handler._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': f'Unknown convergence GET route: {sub}'}})
        return True

    def post(self, path: str, body: dict[str, Any]) -> bool:
        if not path.startswith(self.PREFIX):
            return False
        if self.hub is None:
            self.handler._send_json(503, {'error': {'code': 'CONVERGENCE_UNAVAILABLE', 'message': 'Convergence hub not initialized'}})
            return True
        sub = path[len(self.PREFIX):]
        try:
            if sub == 'connections/pause':
                self.handler._send_json(200, self.hub.registry.set_paused(str(body['capability_id']), True))
                return True
            if sub == 'connections/resume':
                self.handler._send_json(200, self.hub.registry.set_paused(str(body['capability_id']), False))
                return True
            if sub == 'connections/disconnect':
                cid = str(body['capability_id'])
                revoked = self.hub.registry.revoke_authorization(cid, reason=str(body.get('reason') or 'user_disconnected'))
                self.handler._send_json(200, {'capability_id': cid, 'revoked_grants': revoked})
                return True
            if sub == 'connections/permissions':
                res = self.hub.registry.authorize_capability(
                    str(body['capability_id']),
                    scopes=list(body.get('scopes') or []),
                    account_id=str(body.get('account_id') or ''),
                    expires_at=body.get('expires_at'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'connections/create':
                name = str(body.get('name') or '').strip()
                if not name:
                    raise ValueError('El nombre de la conexión es obligatorio')
                category = str(body.get('category') or 'custom').strip().lower()
                flow = str(body.get('flow') or 'url').strip().lower()
                desc = str(body.get('description') or '').strip()[:500]
                icon_id = _sanitize_icon_id(body.get('icon_id') or category or 'plug')
                raw_color = str(body.get('icon_color') or 'indigo').strip()
                icon_color = raw_color if _SAFE_COLOR_RE.fullmatch(raw_color) else 'indigo'
                slug = _SAFE_SLUG_RE.sub('-', name.lower()).strip('-')[:48] or f'conn-{int(time.time())}'
                endpoint_url = _validate_endpoint_url(str(body.get('endpoint_url') or ''))
                vault_path = str(body.get('vault_path') or '').strip()
                transport = str(body.get('transport') or {
                    'preset': 'openai_compat',
                    'url': 'openai_compat',
                    'mcp': 'mcp_remote',
                    'openapi': 'rest_openapi',
                    'a2a': 'a2a',
                    'obsidian': 'local_files',
                    'sdk': 'sdk',
                    'webhook': 'webhook',
                }.get(flow, 'native_api'))
                if flow == 'obsidian':
                    target_dir = vault_path or endpoint_url
                    if not target_dir:
                        raise ValueError('Indica la ruta local del vault de Obsidian')
                    vault_info = self.hub.obsidian.authorize_vault(vault_id=slug, name=name, root_path=target_dir)
                    cap_id = f'knowledge:obsidian:{slug}'
                    self.hub.registry.register_entity(
                        entity_id=f'conn:{cap_id}', entity_kind='application', name=name,
                        provider_id=f'obsidian:{slug}', category='knowledge', health_status='available',
                        metadata={'icon_id': icon_id, 'icon_color': icon_color},
                    )
                    cap = self.hub.registry.register_capability({
                        'capability_id': cap_id, 'version': '1.0.0', 'entity_kind': 'application',
                        'provider_id': f'obsidian:{slug}', 'connection_id': f'conn:{cap_id}',
                        'category': 'knowledge', 'title': name, 'description': desc or 'Vault autorizado de Obsidian',
                        'input_modalities': ['text', 'structured'], 'output_modalities': ['text', 'structured'],
                        'transport': 'local_files', 'auth_mode': 'folder_authorization',
                        'permissions': ['obsidian:read', 'obsidian:write_section'],
                        'compatibility': {'vault_path': vault_info['root_path'], 'icon_id': icon_id, 'icon_color': icon_color, 'local': True, 'custom_created': True},
                        'health_status': 'available', 'provenance': 'user_created', 'license': 'user_owned',
                        'verification_criteria': 'vault_directory', 'native_vs_tool': 'tool_adapter',
                    })
                elif flow == 'a2a':
                    if not endpoint_url:
                        raise ValueError('Indica la URL del agente A2A')
                    disc = self.hub.a2a.discover_agent(endpoint_url)
                    cap_id = f'a2a:{disc["agent_id"]}'
                    if disc.get('skills'):
                        cap_id = f'a2a:{disc["agent_id"]}:{disc["skills"][0]["id"]}'
                    cap = self.hub.registry.update_capability_meta(
                        cap_id, title=name, description=desc or None, icon_id=icon_id, icon_color=icon_color, endpoint_url=disc['url']
                    )
                elif flow == 'openapi':
                    if 'openapi_spec' not in body:
                        raise ValueError('Incluye openapi_spec (JSON OpenAPI 3.0/3.1)')
                    imp = self.hub.openapi.import_spec(spec_id=slug, spec=body['openapi_spec'], override_base_url=endpoint_url or None)
                    cap_id = f'openapi:{imp["spec_id"]}'
                    cap = self.hub.registry.register_capability({
                        'capability_id': cap_id, 'version': imp['version'], 'entity_kind': 'provider',
                        'provider_id': cap_id, 'connection_id': f'conn:{cap_id}',
                        'category': category, 'title': name, 'description': desc or f'{imp["operations_discovered"]} operaciones importadas',
                        'transport': 'rest_openapi', 'auth_mode': 'bearer_vault',
                        'compatibility': {'endpoint_url': imp['base_url'], 'icon_id': icon_id, 'icon_color': icon_color, 'custom_created': True},
                        'health_status': 'needs_config', 'provenance': 'user_created', 'native_vs_tool': 'tool_adapter',
                    })
                else:
                    cap_id = f'custom:{slug}'
                    native_vs_tool = 'native_model' if category == 'intelligence' else 'tool_adapter'
                    is_local = endpoint_url.startswith(('http://127.0.0.1', 'http://localhost', 'local://')) or not endpoint_url
                    self.hub.registry.register_entity(
                        entity_id=f'conn:{cap_id}', entity_kind='connection', name=name,
                        provider_id=slug, category=category, health_status='available' if not endpoint_url else 'connected',
                        metadata={'icon_id': icon_id, 'icon_color': icon_color, 'endpoint_url': endpoint_url},
                    )
                    cap = self.hub.registry.register_capability({
                        'capability_id': cap_id, 'version': '1.0.0',
                        'entity_kind': 'model' if native_vs_tool == 'native_model' else 'tool',
                        'provider_id': slug, 'connection_id': f'conn:{cap_id}',
                        'category': category, 'title': name, 'description': desc or f'Conexión {flow} creada por el usuario',
                        'input_modalities': list(body.get('input_modalities') or ['text']),
                        'output_modalities': list(body.get('output_modalities') or ['text']),
                        'transport': transport, 'auth_mode': str(body.get('auth_mode') or ('none' if is_local else 'api_key_vault')),
                        'permissions': list(body.get('permissions') or [f'{category}:use']),
                        'supports_streaming': flow in ('preset', 'url'),
                        'supports_cancellation': True,
                        'cost_model': {'unit': 'request', 'usd_per_unit': 0.0, 'billable': False},
                        'compatibility': {'endpoint_url': endpoint_url, 'flow': flow, 'local': is_local, 'icon_id': icon_id, 'icon_color': icon_color, 'custom_created': True},
                        'health_status': 'available' if is_local else 'needs_config',
                        'provenance': 'user_created', 'license': 'user_configured',
                        'verification_criteria': 'http_probe' if endpoint_url.startswith(('http://', 'https://')) else 'manual_config',
                        'native_vs_tool': native_vs_tool,
                    })
                # NEVER store or echo raw API keys sent in the request body.
                probe = _probe_capability(self.hub, cap) if body.get('auto_test') else None
                if probe is not None:
                    cap = self.hub.registry.get_capability(cap['capability_id']) or cap
                self.handler._send_json(200, {'created': True, 'capability': cap, 'probe': probe, 'secret_persisted_in_registry': False})
                return True
            if sub == 'connections/update':
                cid = str(body['capability_id'])
                raw_color = body.get('icon_color')
                safe_color = None
                if raw_color is not None:
                    rc = str(raw_color).strip()
                    safe_color = rc if _SAFE_COLOR_RE.fullmatch(rc) else 'indigo'
                ep = _validate_endpoint_url(str(body['endpoint_url'])) if 'endpoint_url' in body else None
                safe_icon_id = _sanitize_icon_id(body['icon_id']) if 'icon_id' in body and body['icon_id'] is not None else None
                updated = self.hub.registry.update_capability_meta(
                    cid,
                    title=body.get('title'),
                    description=body.get('description'),
                    category=body.get('category'),
                    icon_id=safe_icon_id,
                    icon_color=safe_color,
                    endpoint_url=ep,
                )
                self.handler._send_json(200, {'updated': True, 'capability': updated})
                return True
            if sub == 'connections/delete':
                cid = str(body['capability_id'])
                if cid.startswith(_PROTECTED_PREFIXES):
                    raise PermissionError('No se puede eliminar una autoridad de seguridad protegida')
                self.hub.registry.unregister_capability(cid)
                self.handler._send_json(200, {'deleted': True, 'capability_id': cid})
                return True
            if sub == 'connections/test':
                cid = str(body['capability_id'])
                cap = self.hub.registry.get_capability(cid)
                if not cap:
                    raise KeyError(f'Unknown capability_id: {cid}')
                self.handler._send_json(200, _probe_capability(self.hub, cap))
                return True
            if sub == 'openapi/import':
                res = self.hub.openapi.import_spec(
                    spec_id=str(body['spec_id']),
                    spec=body['spec'],
                    allowed_hosts=body.get('allowed_hosts'),
                    override_base_url=body.get('override_base_url'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'openapi/enable':
                res = self.hub.openapi.enable_operation(
                    str(body['spec_id']),
                    str(body['operation_id']),
                    approved_scopes=body.get('approved_scopes'),
                    read_only=body.get('read_only'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'openapi/invoke':
                res = self.hub.openapi.invoke(str(body['spec_id']), str(body['operation_id']), body.get('params'))
                self.handler._send_json(200, res)
                return True
            if sub == 'a2a/discover':
                res = self.hub.a2a.discover_agent(body['agent'], allowed_hosts=body.get('allowed_hosts'))
                self.handler._send_json(200, res)
                return True
            if sub == 'a2a/delegate':
                res = self.hub.a2a.delegate_task(
                    agent_id=str(body['agent_id']),
                    skill_id=str(body['skill_id']),
                    instruction=str(body['instruction']),
                    granted_scopes=list(body.get('granted_scopes') or []),
                    budget_usd=float(body.get('budget_usd') or 0.0),
                    artifact_refs=body.get('artifact_refs'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'a2a/cancel':
                self.handler._send_json(200, self.hub.a2a.cancel_task(str(body['delegation_id'])))
                return True
            if sub == 'extensions/suspend':
                self.handler._send_json(200, self.hub.extensions.suspend(str(body['extension_id'])))
                return True
            if sub == 'extensions/resume':
                self.handler._send_json(200, self.hub.extensions.resume(str(body['extension_id'])))
                return True
            if sub == 'extensions/rollback':
                self.handler._send_json(200, self.hub.extensions.rollback(str(body['extension_id'])))
                return True
            if sub == 'extensions/uninstall':
                self.handler._send_json(200, self.hub.extensions.uninstall(str(body['extension_id'])))
                return True
            if sub == 'voice/act-identity':
                res = self.hub.voice.set_act_voice_identity(
                    str(body['act_id']),
                    tts_provider=str(body['tts_provider']),
                    voice_id=str(body['voice_id']),
                    language=str(body.get('language') or 'es'),
                    speed=float(body.get('speed', 1.0)),
                    expressiveness=float(body.get('expressiveness', 0.5)),
                    pronunciations=body.get('pronunciations'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'creative/jobs/submit':
                res = self.hub.creative.submit_job(
                    provider_id=str(body['provider_id']),
                    prompt=str(body['prompt']),
                    modality=body.get('modality'),
                    model_id=str(body.get('model_id') or ''),
                    parameters=body.get('parameters'),
                    seed=body.get('seed'),
                    allow_paid=bool(body.get('allow_paid', False)),
                    space_id=str(body.get('space_id') or ''),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'creative/jobs/cancel':
                self.handler._send_json(200, self.hub.creative.cancel_job(str(body['job_id'])))
                return True
            if sub == 'creative/workflows/run':
                res = self.hub.creative.run_pipeline(
                    title=str(body['title']),
                    idea=str(body['idea']),
                    space_id=str(body.get('space_id') or ''),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'spatial/verify':
                res = self.hub.spatial.verify_spatial_exchange(
                    str(body['path']),
                    declared_format=str(body['format']),
                    expected_units=str(body.get('units') or 'meters'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'obsidian/vaults/authorize':
                res = self.hub.obsidian.authorize_vault(
                    vault_id=str(body['vault_id']),
                    name=str(body['name']),
                    root_path=str(body['root_path']),
                    allowed_folders=body.get('allowed_folders'),
                    excluded_folders=body.get('excluded_folders'),
                    cloud_upload_allowed=bool(body.get('cloud_upload_allowed', False)),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'obsidian/search':
                res = self.hub.obsidian.search_notes(
                    str(body['vault_id']),
                    str(body.get('query') or ''),
                    tag=body.get('tag'),
                )
                self.handler._send_json(200, {'hits': res})
                return True
            if sub == 'obsidian/update-section':
                res = self.hub.obsidian.update_section(
                    str(body['vault_id']),
                    str(body['relative_path']),
                    heading=str(body['heading']),
                    new_body=str(body['new_body']),
                    expected_sha256=body.get('expected_sha256'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'obsidian/rollback':
                res = self.hub.obsidian.rollback_note(
                    str(body['vault_id']),
                    str(body['relative_path']),
                    snapshot_id=body.get('snapshot_id'),
                )
                self.handler._send_json(200, res)
                return True
            if sub == 'engineering/invoke':
                res = self.hub.engineering.invoke(str(body['tool_id']), dict(body.get('params') or {}))
                self.handler._send_json(200, res)
                return True
            if sub == 'spaces/instantiate-template':
                res = self.hub.create_space_from_template(str(body['template_id']), name=body.get('name'))
                self.handler._send_json(200, res)
                return True
            if sub == 'live/dispatch':
                res = self.hub.live_dispatcher.plan_utterance(
                    str(body['utterance']),
                    profile=str(body.get('profile') or 'auto'),
                    allow_paid=bool(body.get('allow_paid', False)),
                )
                self.handler._send_json(200, res)
                return True
            self.handler._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': f'Unknown convergence POST route: {sub}'}})
            return True
        except PermissionError as exc:
            self.handler._send_json(403, {'error': {'code': 'FORBIDDEN', 'message': str(exc)}})
            return True
        except KeyError as exc:
            self.handler._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': str(exc)}})
            return True
        except (ValueError, TypeError) as exc:
            self.handler._send_json(400, {'error': {'code': 'INVALID_REQUEST', 'message': str(exc)}})
            return True
