"""Authenticated HTTP route dispatcher for /axx-api/agents/v1/convergence/*."""
from __future__ import annotations

import urllib.parse
from typing import Any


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
            if sub == 'connections/test':
                cid = str(body['capability_id'])
                cap = self.hub.registry.get_capability(cid)
                if not cap:
                    raise KeyError(f'Unknown capability_id: {cid}')
                auth = self.hub.registry.check_authorization(cid)
                self.handler._send_json(200, {'capability_id': cid, 'health_status': cap['health_status'], 'authorization': auth})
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
