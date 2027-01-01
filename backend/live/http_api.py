"""HTTP/WebSocket routes for PROJECT FREEFALL (LIVE + P0-P6 authorization)."""
from __future__ import annotations

import json
import urllib.parse
from typing import Any

from backend import authorization as authz
from . import ws
from . import one_touch
from . import dive_setup
from . import dive_diagnostics


def _live(handler: Any) -> Any:
    live = getattr(handler, 'live', None) or getattr(handler.server, 'live', None)
    if live is None:
        raise ValueError('El servicio LIVE no está disponible en este runtime.')
    return live


def _broker(handler: Any) -> Any:
    runtime = handler._simplicity_runtime()
    broker = getattr(runtime, 'permissions', None) if runtime is not None else None
    if broker is None:
        raise ValueError('El broker de autorizaciones no está disponible.')
    return broker


def _runtime(handler: Any) -> Any:
    return handler._simplicity_runtime()


def _query(handler: Any, allowed: set[str] | None = None) -> dict[str, str]:
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path).query, keep_blank_values=True)
    if allowed is not None and set(query) - allowed:
        raise ValueError('Parámetro de consulta no admitido: ' + ', '.join(sorted(set(query) - allowed)))
    if any(len(values) != 1 for values in query.values()):
        raise ValueError('Parámetro de consulta repetido.')
    return {key: values[0] for key, values in query.items()}


# WebView2 inside the installed Tauri host is the only browser origin allowed
# to open the loopback LIVE socket; it still needs a fresh one-time ticket
# issued by the authenticated native bridge. Arbitrary web origins stay banned.
TAURI_SOCKET_ORIGINS = frozenset({'http://tauri.localhost', 'https://tauri.localhost', 'tauri://localhost'})


def allowed_socket_origin(origin: str | None) -> bool:
    if not origin:
        return True
    return origin.strip().lower() in TAURI_SOCKET_ORIGINS


def socket(handler: Any) -> None:
    """Validate the one-time ticket and upgrade to a loopback WebSocket."""
    expected_hosts = {f'127.0.0.1:{handler.server.server_port}', f'localhost:{handler.server.server_port}'}
    if handler.headers.get('Host') not in expected_hosts:
        handler._send_json(403, {'error': {'code': 'FORBIDDEN', 'message': 'Invalid loopback host'}})
        return
    if not allowed_socket_origin(handler.headers.get('Origin')):
        handler._send_json(403, {'error': {'code': 'FORBIDDEN', 'message': 'Use the native host bridge'}})
        return
    if handler.headers.get('Upgrade', '').lower() != 'websocket':
        handler._send_json(426, {'error': {'code': 'UPGRADE_REQUIRED', 'message': 'Se requiere WebSocket.'}})
        return
    try:
        query = _query(handler, {'ticket'})
    except ValueError as exc:
        handler._send_json(400, {'error': {'code': 'INVALID_REQUEST', 'message': str(exc)}})
        return
    live = getattr(handler, 'live', None) or getattr(handler.server, 'live', None)
    if live is None:
        handler._send_json(503, {'error': {'code': 'LIVE_UNAVAILABLE', 'message': 'Servicio LIVE no disponible.'}})
        return
    ticket = live.consume_ticket(query.get('ticket') or '')
    if not ticket or not ticket.get('session_id'):
        handler._send_json(401, {'error': {'code': 'TICKET_INVALID', 'message': 'Ticket LIVE inválido, usado o expirado.'}})
        return
    ws.serve_websocket(handler, live, ticket['session_id'])


def get(handler: Any, path: str) -> bool:
    if not path.startswith('/axx-api/live/') and not path.startswith('/axx-api/authorization/'):
        return False
    live = _live(handler)
    if path == '/axx-api/live/profile':
        handler._send_json(200, live.profile_evidence())
        return True
    if path == '/axx-api/live/engine':
        handler._send_json(200, live.engine_status())
        return True
    if path == '/axx-api/live/systemone':
        handler._send_json(200, live.systemone_status())
        return True
    if path == '/axx-api/live/readiness':
        query = _query(handler, {'conversation_id'})
        handler._send_json(200, live.live_readiness(query.get('conversation_id')))
        return True
    if path == '/axx-api/live/setup':
        _query(handler, set())
        handler._send_json(200, live.setup_status())
        return True
    if path == '/axx-api/live/dive-setup/discover':
        query = _query(handler, {'probe'})
        runtime = _runtime(handler)
        hub = getattr(runtime, 'convergence', None) if runtime is not None else None
        cfg_path = getattr(handler, 'config_path', None)
        handler._send_json(200, dive_setup.discover_dive_environment(
            live,
            convergence_hub=hub,
            mcp_host=getattr(handler, 'mcp_host', None),
            config_path=cfg_path,
            probe_network=query.get('probe', '1') not in ('0', 'false'),
        ))
        return True
    if path == '/axx-api/live/dive-setup/profiles':
        _query(handler, set())
        handler._send_json(200, dive_setup.list_dive_profiles())
        return True
    if path == '/axx-api/live/dive-setup/evaluate':
        query = _query(handler, {'probe'})
        runtime = _runtime(handler)
        hub = getattr(runtime, 'convergence', None) if runtime is not None else None
        handler._send_json(200, dive_setup.evaluate_dive_stack(
            live,
            convergence_hub=hub,
            mcp_host=getattr(handler, 'mcp_host', None),
            config_path=getattr(handler, 'config_path', None),
            probe_network=query.get('probe', '0') in ('1', 'true'),
        ))
        return True
    if path == '/axx-api/live/status':
        query = _query(handler, {'live_session_id', 'conversation_id'})
        if query.get('live_session_id'):
            snapshot = live.get_session(query['live_session_id'], query.get('conversation_id'))
            if snapshot is None:
                handler._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': 'Sesión LIVE inexistente.'}})
                return True
            handler._send_json(200, {'session': snapshot})
            return True
        handler._send_json(200, {'sessions': live.list_sessions(query.get('conversation_id')),
                                 'active': live.list_active_presence(),
                                 'latency': live.latency_summary()})
        return True
    if path == '/axx-api/live/providers':
        query = _query(handler, {'probe', 'refresh'})
        refresh = query.get('refresh', '0') in ('1', 'true')
        probe = query.get('probe', '0') in ('1', 'true') or refresh
        handler._send_json(200, live.provider_matrix(probe=probe, refresh=refresh))
        return True
    if path == '/axx-api/live/latency':
        _query(handler, set())
        handler._send_json(200, live.snapshot_metrics())
        return True
    if path == '/axx-api/live/traces':
        query = _query(handler, {'live_session_id', 'limit'})
        sid = query.get('live_session_id')
        limit = int(query.get('limit') or 40)
        handler._send_json(200, live.trace_report(sid, limit=limit))
        return True
    if path == '/axx-api/live/budget':
        query = _query(handler, {'live_session_id'})
        handler._send_json(200, live.budget(query.get('live_session_id')))
        return True
    if path == '/axx-api/live/events':
        query = _query(handler, {'live_session_id', 'limit'})
        events = live.events_export(query.get('live_session_id'))
        handler._send_json(200, {'events': events})
        return True
    if path == '/axx-api/live/actions':
        query = _query(handler, {'live_session_id'})
        handler._send_json(200, {'actions': live.actions_export(query.get('live_session_id'))})
        return True
    if path == '/axx-api/live/presence':
        query = _query(handler, {'live_session_id'})
        if not query.get('live_session_id'):
            raise ValueError('Indica live_session_id.')
        handler._send_json(200, live.presence(query['live_session_id']))
        return True
    if path == '/axx-api/live/learning':
        _query(handler, set())
        handler._send_json(200, live.learning_status())
        return True
    if path == '/axx-api/live/missions':
        query = _query(handler, {'live_session_id'})
        if not query.get('live_session_id'):
            raise ValueError('Indica live_session_id.')
        handler._send_json(200, {'missions': live.missions(query['live_session_id'])})
        return True
    if path == '/axx-api/live/cycle-history':
        query = _query(handler, {'live_session_id', 'limit'})
        limit = int(query.get('limit') or 50)
        handler._send_json(200, {'cycles': live.presence_cycle_history(query.get('live_session_id'), limit=limit)})
        return True
    if path == '/axx-api/live/perception':
        query = _query(handler, {'live_session_id'})
        if not query.get('live_session_id'):
            raise ValueError('Indica live_session_id.')
        handler._send_json(200, live.perception_status(query['live_session_id']))
        return True
    if path == '/axx-api/live/routes':
        query = _query(handler, {'probe'})
        matrix = live.provider_matrix(probe=query.get('probe', '0') in ('1', 'true'))
        handler._send_json(200, {'routes': matrix.get('routes'), 'candidates': matrix.get('candidates'),
                                 'ax_connect_reserve_percent': 30})
        return True
    if path == '/axx-api/authorization/matrix':
        handler._send_json(200, authz.matrix_document())
        return True
    if path == '/axx-api/authorization/profiles':
        broker = _broker(handler)
        payload = broker.public_profiles()
        payload['schema_version'] = 1
        payload['auto_grant'] = False
        handler._send_json(200, payload)
        return True
    if path == '/axx-api/authorization/center':
        query = _query(handler, {'conversation_id'})
        broker = _broker(handler)
        runtime = _runtime(handler)
        cid = query.get('conversation_id')
        chat = handler.chats.get(cid) if (cid and handler.chats) else None
        if cid and handler.chats is not None and chat is None:
            raise ValueError('La conversación no existe.')
        payload = broker.authorization_center(
            cid, computer_use=getattr(runtime, 'computer_use', None),
            sentinel=getattr(runtime, 'sentinel', None),
            connect_id=chat.get('connect_id') if chat else None,
            config=handler.adapter.config if getattr(handler, 'adapter', None) is not None else None)
        handler._send_json(200, payload)
        return True
    if path == '/axx-api/authorization/audit':
        query = _query(handler, {'conversation_id', 'limit'})
        broker = _broker(handler)
        limit = int(query.get('limit') or 100)
        handler._send_json(200, {'entries': broker.policy_store.audit_entries(limit=limit, conversation_id=query.get('conversation_id'))})
        return True
    return False


def post(handler: Any, path: str, body: dict[str, Any]) -> bool:
    if not path.startswith('/axx-api/live/') and not path.startswith('/axx-api/authorization/'):
        return False
    if not isinstance(body, dict):
        raise ValueError('Cuerpo JSON inválido.')
    live = _live(handler)

    if path == '/axx-api/live/session/start':
        if set(body) - {'conversation_id', 'resume_session_id', 'client', 'level'}:
            raise ValueError('Campos de inicio LIVE no admitidos.')
        cid = body.get('conversation_id')
        if not isinstance(cid, str) or not cid:
            raise ValueError('Indica conversation_id.')
        if handler.chats is not None:
            chat = handler.chats.get(cid)
            if not chat:
                raise ValueError('La conversación no existe.')
        client = body.get('client') if isinstance(body.get('client'), dict) else None
        if client is not None and len(json.dumps(client, ensure_ascii=False)) > 8000:
            raise ValueError('client.info demasiado grande.')
        result = live.create_session(cid, resume_session_id=body.get('resume_session_id'),
                                     client=client, level=body.get('level'))
        handler._send_json(200, {**result, 'ws_path': result.get('ws_path')})
        return True
    if path == '/axx-api/live/session/stop':
        if set(body) - {'live_session_id', 'reason'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        result = live.stop_session(body['live_session_id'], str(body.get('reason') or 'user_stop'))
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/shutdown':
        if body:
            raise ValueError('Esta acción no lleva datos.')
        handler._send_json(200, live.stop_all_sessions('application_exit'))
        return True
    if path == '/axx-api/live/session/text':
        if set(body) - {'live_session_id', 'text', 'source'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id y text.')
        result = live.handle_text(body['live_session_id'], body.get('text'), source=str(body.get('source') or 'text'))
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/traces/mark':
        allowed = {'live_session_id', 'stage', 'turn_id', 'execution_id', 'bridge_phrase', 'meta'}
        if set(body) - allowed or not isinstance(body.get('live_session_id'), str) or not isinstance(body.get('stage'), str):
            raise ValueError('Indica live_session_id y stage.')
        result = live.mark_trace(
            body['live_session_id'],
            body['stage'],
            turn_id=body.get('turn_id') if isinstance(body.get('turn_id'), str) else None,
            execution_id=body.get('execution_id') if isinstance(body.get('execution_id'), str) else None,
            bridge_phrase=bool(body.get('bridge_phrase')),
            meta=body.get('meta') if isinstance(body.get('meta'), dict) else None,
        )
        handler._send_json(200, {'ok': True, 'mark': result})
        return True
    if path == '/axx-api/live/ticket':
        if set(body) != {'live_session_id'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        live.session(body['live_session_id'])
        handler._send_json(200, live.issue_ticket(body['live_session_id']))
        return True
    if path == '/axx-api/live/native/start':
        if set(body) != {'live_session_id'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        handler._send_json(200, live.start_native_session(body['live_session_id']))
        return True
    if path == '/axx-api/live/native/stop':
        if set(body) - {'live_session_id', 'reason'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        handler._send_json(200, live.stop_native_session(
            body['live_session_id'], str(body.get('reason') or 'user_stop')))
        return True
    if path == '/axx-api/live/systemone/decide':
        if (set(body) - {'live_session_id', 'kind', 'text', 'state'}
                or not isinstance(body.get('live_session_id'), str)
                or not isinstance(body.get('kind'), str) or not isinstance(body.get('text'), str)):
            raise ValueError('Indica live_session_id, kind y text.')
        state = body.get('state') if isinstance(body.get('state'), dict) else None
        handler._send_json(200, live.systemone_evaluate(
            body['live_session_id'], body['kind'], body['text'], state=state))
        return True
    if path == '/axx-api/live/control':
        allowed = {'live_session_id', 'message', 'control'}
        if set(body) - allowed or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id y message.')
        message = body.get('message') if isinstance(body.get('message'), dict) else body.get('control')
        if not isinstance(message, dict):
            raise ValueError('message debe ser un objeto.')
        if message.get('type') in ('control.takeover', 'control.release'):
            # Initialize/access the existing runtime owner before its injected
            # broker/Guardian callbacks run; no new authority is constructed here.
            try:
                _runtime(handler)
            except Exception:
                # A failed runtime initialization must still reach LIVE's hold.
                # Injected callbacks report unavailable authorities explicitly.
                pass
        result = live.handle_control(body['live_session_id'], message)
        ok = result.get('ok', False) if message.get('type') in ('control.takeover', 'control.release') else True
        handler._send_json(200, {'ok': ok, 'result': result,
                                 'session': live.get_session(body['live_session_id'])})
        return True
    if path == '/axx-api/live/profile':
        live_session_id = body.get('live_session_id')
        allowed_profile_fields = {'patch', 'reason', 'live_session_id'} if 'patch' in body else None
        if 'patch' in body:
            if set(body) - allowed_profile_fields or not isinstance(body['patch'], dict):
                raise ValueError('patch debe ser un objeto de perfil.')
            patch = body['patch']
        else:
            patch = body
        if live_session_id is not None and not isinstance(live_session_id, str):
            raise ValueError('live_session_id inválido.')
        reason = str(body.get('reason') or 'owner_update') if isinstance(body.get('reason'), str) else 'owner_update'
        if isinstance(live_session_id, str) and live_session_id:
            result = live.update_profile(patch, live_session_id=live_session_id, reason=reason)
        else:
            result = live.save_profile(patch, reason=reason)
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/setup/step':
        if set(body) != {'step', 'data'} or type(body.get('step')) is not int or not isinstance(body.get('data'), dict):
            raise ValueError('Indica step (1-3) y data objeto.')
        result = live.save_setup_step(body['step'], body['data'])
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/setup/gemini':
        if (set(body) - {'api_key', 'model', 'name', 'base_url'}
                or not isinstance(body.get('model'), str)
                or ('api_key' in body and not isinstance(body.get('api_key'), str))):
            raise ValueError('Indica model y, si es nueva, api_key; la clave se guarda solo en Vault.')
        adapter = getattr(handler, 'adapter', None) or getattr(handler.server, 'adapter', None)
        config_path = getattr(handler, 'config_path', None)
        result = one_touch.connect_gemini_vault(adapter, config_path, body)
        live.save_profile({'native_live': {'vault_connection': result['connection']}},
                          reason='setup_gemini_vault')
        handler._send_json(200, {**result, 'live_vault_connection': result['connection']})
        return True
    if path == '/axx-api/live/engine/mode':
        allowed = {'mode', 'duplex', 'experimental_ack', 'auto_native_opt_in', 'live_session_id'}
        if set(body) - allowed or not isinstance(body.get('mode'), str):
            raise ValueError('Indica mode: automatic, hybrid o native.')
        live_session_id = body.get('live_session_id')
        if live_session_id is not None and not isinstance(live_session_id, str):
            raise ValueError('live_session_id inválido.')
        duplex = body.get('duplex', False)
        ack = body.get('experimental_ack', False)
        if type(duplex) is not bool or type(ack) is not bool:
            raise ValueError('duplex y experimental_ack deben ser booleanos.')
        opt_in = body.get('auto_native_opt_in')
        if opt_in is not None and type(opt_in) is not bool:
            raise ValueError('auto_native_opt_in debe ser booleano.')
        result = live.set_engine_mode(live_session_id or None, body['mode'], duplex=duplex,
                                      experimental_ack=ack, auto_native_opt_in=opt_in)
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/diagnostics/repair':
        if set(body) - {'conversation_id', 'live_session_id'}:
            raise ValueError('Solicitud de diagnóstico inválida.')
        conversation_id = body.get('conversation_id')
        live_session_id = body.get('live_session_id')
        if conversation_id is not None and not isinstance(conversation_id, str):
            raise ValueError('conversation_id inválido.')
        if live_session_id is not None and not isinstance(live_session_id, str):
            raise ValueError('live_session_id inválido.')
        handler._send_json(200, live.repair_live(conversation_id, live_session_id=live_session_id))
        return True
    if path == '/axx-api/live/dive-setup/apply':
        if set(body) - {'profile_id', 'overrides'} or not isinstance(body.get('profile_id'), str):
            raise ValueError('Indica profile_id (recommended, fast, quality, economy, custom).')
        runtime = _runtime(handler)
        result = dive_setup.apply_dive_profile(
            body['profile_id'],
            body.get('overrides') if isinstance(body.get('overrides'), dict) else {},
            live_service=live,
            intelligence_profile=getattr(runtime, 'intelligence_profile', None) if runtime is not None else None,
            convergence_hub=getattr(runtime, 'convergence', None) if runtime is not None else None,
        )
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/dive-setup/voice-test':
        if set(body) - {'mode', 'input_device', 'tts_engine', 'phrase'}:
            raise ValueError('Parámetros de prueba de voz no admitidos.')
        handler._send_json(200, dive_setup.run_voice_self_test(
            mode=str(body.get('mode') or 'both'),
            input_device=body.get('input_device'),
            tts_engine=body.get('tts_engine'),
            phrase=str(body.get('phrase') or 'Hola, AXX DIVE está listo para escucharte.')[:240],
        ))
        return True
    if path == '/axx-api/live/dive-setup/smoke-test':
        if set(body) - {'run_cloud'}:
            raise ValueError('Parámetros de smoke test no admitidos.')
        run_cloud = body.get('run_cloud', False)
        if type(run_cloud) is not bool:
            raise ValueError('run_cloud debe ser booleano.')
        handler._send_json(200, dive_setup.run_dive_smoke_test(
            live,
            config_path=getattr(handler, 'config_path', None),
            speech=getattr(handler, 'speech', None),
            run_cloud=run_cloud,
        ))
        return True
    if path == '/axx-api/live/dive-setup/auto-configure':
        if set(body) - {'run_cloud'}:
            raise ValueError('Parámetros de auto-configuración no admitidos.')
        run_cloud = body.get('run_cloud', False)
        if type(run_cloud) is not bool:
            raise ValueError('run_cloud debe ser booleano.')
        runtime = _runtime(handler)
        handler._send_json(200, dive_setup.auto_configure_test_and_save(
            live,
            intelligence_profile=getattr(runtime, 'intelligence_profile', None) if runtime is not None else None,
            convergence_hub=getattr(runtime, 'convergence', None) if runtime is not None else None,
            mcp_host=getattr(handler, 'mcp_host', None),
            config_path=getattr(handler, 'config_path', None),
            speech=getattr(handler, 'speech', None),
            run_cloud=run_cloud,
        ))
        return True
    if path == '/axx-api/live/dive-setup/diagnose-repair':
        if set(body) - {'probe_network', 'apply_repairs'}:
            raise ValueError('Parámetros de diagnóstico no admitidos.')
        runtime = _runtime(handler)
        handler._send_json(200, dive_diagnostics.diagnose_and_repair_axx(
            live,
            convergence_hub=getattr(runtime, 'convergence', None) if runtime is not None else None,
            mcp_host=getattr(handler, 'mcp_host', None),
            config_path=getattr(handler, 'config_path', None),
            probe_network=bool(body.get('probe_network', True)),
            apply_repairs=bool(body.get('apply_repairs', True)),
        ))
        return True
    if path == '/axx-api/live/budget/settle':
        if body:
            raise ValueError('Esta acción no lleva datos.')
        handler._send_json(200, live.settle_native_budget())
        return True
    if path == '/axx-api/live/profile/restore':
        if set(body) - {'reason'}:
            raise ValueError('Restauración de perfil sin campos desconocidos.')
        result = live.restore_profile()
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/session/share':
        if set(body) != {'live_session_id', 'enabled'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id y enabled.')
        if type(body.get('enabled')) is not bool:
            raise ValueError('enabled debe ser booleano.')
        handler._send_json(200, live.set_screen_share(body['live_session_id'], body['enabled']))
        return True
    if path == '/axx-api/live/perceive':
        if set(body) - {'live_session_id', 'mode', 'capture'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        if body.get('capture') is not None and type(body['capture']) is not bool:
            raise ValueError('capture debe ser booleano o null.')
        result = live.perceive(body['live_session_id'], mode=body.get('mode'), capture=body.get('capture'))
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/ground':
        if set(body) - {'live_session_id', 'selector'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        result = live.ground(body['live_session_id'], selector=body.get('selector'))
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/presence/attention':
        if set(body) - {'live_session_id', 'mode', 'human_speaking', 'tts_playing', 'target', 'backchannel'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Solicitud de atención inválida.')
        rest = {k: v for k, v in body.items() if k != 'live_session_id'}
        result = live.attention(body['live_session_id'], **rest)
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/presence/initiative':
        if set(body) != {'live_session_id', 'proposal'} or not isinstance(body.get('proposal'), dict):
            raise ValueError('Indica live_session_id y proposal.')
        result = live.evaluate_initiative(body['live_session_id'], body['proposal'])
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/presence/cycle':
        if set(body) - {'live_session_id', 'inputs'} or not isinstance(body.get('live_session_id'), str):
            raise ValueError('Indica live_session_id.')
        inputs = body.get('inputs') if isinstance(body.get('inputs'), dict) else {}
        result = live.tick_presence(body['live_session_id'], inputs=inputs)
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/presence/mission/create':
        if set(body) != {'live_session_id', 'title'} or not isinstance(body.get('title'), str):
            raise ValueError('Indica live_session_id y title.')
        result = live.create_mission(body['live_session_id'], title=body['title'])
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/presence/mission/update':
        if set(body) - {'live_session_id', 'mission_id', 'status', 'step'} or not isinstance(body.get('mission_id'), str):
            raise ValueError('Indica live_session_id, mission_id y cambios.')
        kwargs = {k: body[k] for k in ('status', 'step') if k in body}
        result = live.update_mission(body['live_session_id'], body['mission_id'], **kwargs)
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/learning/observe':
        if set(body) - {'item_key', 'kind', 'payload', 'validation', 'live_session_id'} or not isinstance(body.get('item_key'), str):
            raise ValueError('Observación de aprendizaje inválida.')
        result = live.observe_learning(item_key=body['item_key'], kind=str(body.get('kind') or 'fact'),
                                       payload=body.get('payload') if isinstance(body.get('payload'), dict) else {},
                                       validation=body.get('validation') if isinstance(body.get('validation'), dict) else {},
                                       live_session_id=body.get('live_session_id'))
        handler._send_json(200, result)
        return True
    if path == '/axx-api/live/learning/promote':
        if set(body) != {'item_key', 'holdout_passed'} or type(body.get('holdout_passed')) is not bool:
            raise ValueError('Indica item_key y holdout_passed booleano.')
        handler._send_json(200, live.promote_learning(body['item_key'], holdout_passed=body['holdout_passed']))
        return True
    if path == '/axx-api/live/learning/rollback':
        if set(body) != {'item_key', 'reason'} or not isinstance(body.get('reason'), str):
            raise ValueError('Indica item_key y reason.')
        handler._send_json(200, live.rollback_learning(body['item_key'], body['reason']))
        return True
    if path == '/axx-api/live/inference/record':
        required = {'live_session_id', 'route'}
        if not required <= set(body) or set(body) - required - {'model', 'tokens_in', 'tokens_out', 'estimated_cost_usd', 'inference_called'}:
            raise ValueError('Registro de inferencia inválido.')
        result = live.record_inference(body['live_session_id'], route=body['route'], model=body.get('model'),
                                       tokens_in=body.get('tokens_in', 0), tokens_out=body.get('tokens_out', 0),
                                       estimated_cost_usd=body.get('estimated_cost_usd', 0.0),
                                       inference_called=body.get('inference_called', True) is not False)
        handler._send_json(200, result)
        return True

    # ------------------------------------------------------------------
    # AUTHORIZATION P0-P6
    # ------------------------------------------------------------------
    if path == '/axx-api/authorization/profiles/activate':
        if set(body) != {'profile_id', 'owner_confirmed', 'acceptance_ref'} or not isinstance(body.get('profile_id'), str):
            raise ValueError('Indica profile_id, owner_confirmed y acceptance_ref.')
        if body.get('owner_confirmed') is not True:
            raise authz.AuthorizationError(
                'Activar un perfil persistente requiere aceptación explícita del propietario.')
        if not isinstance(body.get('acceptance_ref'), str) or not body['acceptance_ref'].strip():
            raise ValueError('Indica la referencia de aceptación del propietario.')
        broker = _broker(handler)
        profile = broker.activate_profile(body['profile_id'], owner_confirmed=True,
                                          acceptance_ref=body['acceptance_ref'])
        payload = broker.public_profiles()
        handler._send_json(200, {'profile': profile, **payload,
                                 'auto_grant': False, 'permissions_granted': False})
        return True
    if path == '/axx-api/authorization/profiles/save':
        if set(body) != {'profile_id', 'patch'} or not isinstance(body.get('profile_id'), str) or not isinstance(body.get('patch'), dict):
            raise ValueError('Indica profile_id y patch del perfil.')
        broker = _broker(handler)
        profile = broker.save_profile(body['profile_id'], body['patch'])
        handler._send_json(200, {'profile': profile, **broker.public_profiles()})
        return True
    if path == '/axx-api/authorization/profiles/resume':
        if set(body) != {'profile_id', 'owner_confirmed', 'acceptance_ref'} or not isinstance(body.get('profile_id'), str):
            raise ValueError('Indica profile_id, owner_confirmed y acceptance_ref.')
        if body.get('owner_confirmed') is not True:
            raise authz.AuthorizationError('Reanudar un perfil requiere acción del propietario.')
        broker = _broker(handler)
        profile = broker.resume_profile(body['profile_id'], owner_confirmed=True)
        handler._send_json(200, {'profile': profile, **broker.public_profiles(), 'auto_grant': False})
        return True
    if path == '/axx-api/authorization/renew':
        if set(body) != {'conversation_id', 'profile_id'} or not isinstance(body.get('conversation_id'), str) or not isinstance(body.get('profile_id'), str):
            raise ValueError('Indica conversation_id y profile_id para renovar.')
        cid = body['conversation_id']
        chat = handler.chats.get(cid) if handler.chats else None
        if handler.chats is not None and not chat:
            raise ValueError('La conversación no existe.')
        broker = _broker(handler)
        runtime = _runtime(handler)
        config = handler.adapter.config if getattr(handler, 'adapter', None) is not None else {'providers': []}
        status = broker.renew_profile_grant(
            cid, body['profile_id'],
            computer_use=getattr(runtime, 'computer_use', None) or getattr(handler, 'computer_use', None),
            sentinel=getattr(runtime, 'sentinel', None),
            connect_id=chat.get('connect_id') if chat else None, config=config,
            intelligence_profile=getattr(runtime, 'intelligence_profile', None))
        handler._send_json(200, {'permission': status, 'renewed': True,
                                 'requires_owner_dialog': False})
        return True
    if path == '/axx-api/authorization/authorize':
        if set(body) - {'conversation_id', 'level', 'scope', 'duration_minutes', 'destination', 'applications',
                        'resources', 'observe', 'input', 'live_context', 'computer_use', 'auto_window',
                        'all_apps', 'excluded_apps', 'query_text', 'dimensions', 'profile_id',
                        'owner_confirmed', 'persistent'} or not isinstance(body.get('conversation_id'), str):
            raise ValueError('Solicitud de autorización P0-P6 inválida.')
        cid = body['conversation_id']
        chat = handler.chats.get(cid) if handler.chats else None
        if handler.chats is not None and not chat:
            raise ValueError('La conversación no existe.')
        broker = _broker(handler)
        runtime = _runtime(handler)
        config = handler.adapter.config if getattr(handler, 'adapter', None) is not None else {'providers': []}
        status = broker.authorize_level(
            cid, {k: v for k, v in body.items() if k != 'conversation_id'},
            computer_use=getattr(runtime, 'computer_use', None) or getattr(handler, 'computer_use', None),
            sentinel=getattr(runtime, 'sentinel', None),
            connect_id=chat.get('connect_id') if chat else None, config=config,
            intelligence_profile=getattr(runtime, 'intelligence_profile', None), runtime=runtime,
            query_text=str(body.get('query_text') or ''))
        handler._send_json(200, {'permission': status})
        return True
    if path == '/axx-api/authorization/evaluate':
        if set(body) - {'conversation_id', 'request', 'live_session_id', 'audit'} or not isinstance(body.get('conversation_id'), str) or not isinstance(body.get('request'), dict):
            raise ValueError('Solicitud de evaluación inválida.')
        broker = _broker(handler)
        result = broker.evaluate(body['conversation_id'], body['request'],
                                 live_session_id=body.get('live_session_id'),
                                 audit=body.get('audit') is not False)
        handler._send_json(200, result)
        return True
    if path == '/axx-api/authorization/policy':
        broker = _broker(handler)
        if set(body) == {'policy'} and isinstance(body['policy'], dict):
            policy = broker.add_policy(body['policy'])
        else:
            policy = broker.add_policy(body)
        handler._send_json(200, {'policy': policy})
        return True
    if path == '/axx-api/authorization/grant':
        broker = _broker(handler)
        allowed = {'conversation_id', 'live_session_id', 'effect', 'scope', 'reason', 'duration_minutes',
                   'expires_at', 'max_uses', 'category', 'one_use'}
        if set(body) - allowed:
            raise ValueError('Concesión temporal con campos no admitidos.')
        grant = broker.add_grant({k: v for k, v in body.items() if k not in ('conversation_id',)},
                                 conversation_id=body.get('conversation_id'))
        handler._send_json(200, {'grant': grant})
        return True
    if path == '/axx-api/authorization/revoke-grant':
        if set(body) != {'grant_id'} or not isinstance(body.get('grant_id'), str):
            raise ValueError('Indica grant_id.')
        handler._send_json(200, {'revoked': _broker(handler).revoke_grant(body['grant_id'])})
        return True
    if path == '/axx-api/authorization/revoke-all':
        if body:
            raise ValueError('La detención global no acepta parámetros.')
        broker = _broker(handler)
        runtime = _runtime(handler)
        result = broker.revoke_all(computer_use=getattr(runtime, 'computer_use', None) or getattr(handler, 'computer_use', None),
                                   sentinel=getattr(runtime, 'sentinel', None),
                                   config=handler.adapter.config if getattr(handler, 'adapter', None) is not None else None)
        stopped_sessions = []
        for sid in live.list_active_presence():
            try:
                live.stop_session(sid, 'global_authorization_stop')
                stopped_sessions.append(sid)
            except Exception:
                pass
        result['live_sessions_stopped'] = stopped_sessions
        handler._send_json(200, result)
        return True
    return False
