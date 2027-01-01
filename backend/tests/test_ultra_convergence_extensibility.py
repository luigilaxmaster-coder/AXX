"""PROJECT ULTRA CONVERGENCE — Unseen Extensibility Proofs (Section 26).

Proves 7 brand-new unseen providers can be registered, authorized, invoked,
invalidated on schema change, rolled back, suspended, and removed WITHOUT
modifying AXX core code.
"""
from __future__ import annotations

import json
import os
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.connect.connectors import ConnectorCatalogAndSDK
from backend.convergence import UniversalConvergenceHub
from backend.convergence.extension_sdk import validate_extension_manifest
from backend.inference.intelligence_profile import PREFERENCES
from backend.inference.provider_settings import PRESETS
from backend.provider_capabilities import CAPABILITIES


def _make_hub(tmp_path: Path):
    omnis_db = tmp_path / 'omnis_cognitive.db'
    connectors = ConnectorCatalogAndSDK(omnis_db, allowed_roots=[tmp_path])
    added_nodes = []

    class _FakeTaskGraph:
        def add_node(self, *, node_id, owner, objective):
            added_nodes.append({'node_id': node_id, 'owner': owner, 'objective': objective})

    rt = SimpleNamespace(
        base_dir=tmp_path,
        omnis_db_path=omnis_db,
        connectors=connectors,
        task_graph=_FakeTaskGraph(),
        magic_pen=None,
        creative_studio=None,
        assets=None,
        spaces=None,
        inference_adapter=None,
    )
    hub = UniversalConvergenceHub(rt)
    return hub, connectors, added_nodes


def _start_local_server(handler_cls):
    server = HTTPServer(('127.0.0.1', 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def test_presets_preferences_and_capabilities_expanded_preserving_baseline():
    # All existing + new presets present.
    for p in ('ollama', 'ollama_cloud', 'openai', 'anthropic', 'gemini', 'openrouter', 'nvidia', 'huggingface',
              'deepseek', 'mistral', 'qwen', 'minimax', 'xai', 'cohere', 'zhipu', 'litellm', 'cerebras',
              'together', 'fireworks', 'replicate', 'vllm', 'lmstudio', 'llamacpp', 'custom'):
        assert p in PRESETS
    for pref in ('auto', 'fast', 'balanced', 'max', 'economy', 'private_local', 'manual'):
        assert pref in PREFERENCES
    for cap in ('vision', 'json_estricto', 'scene_3d', 'diagram_2d', 'explicacion',
                'conversation', 'intent', 'reasoning', 'code', 'grounding',
                'geometry', 'research', 'embeddings', 'reranking', 'structured_generation', 'verification'):
        assert cap in CAPABILITIES


def test_unseen_1_mcp_schema_change_invalidates_grant(tmp_path):
    hub, connectors, _ = _make_hub(tmp_path)
    try:
        cap_id = 'mcp_tool:unseen_srv:calc_v1'
        hub.registry.register_capability({
            'capability_id': cap_id,
            'entity_kind': 'tool',
            'provider_id': 'mcp:unseen_srv',
            'account_id': 'acct-a',
            'category': 'automation',
            'input_schema': {'type': 'object', 'properties': {'x': {'type': 'number'}}},
            'transport': 'mcp_remote',
            'permissions': ['mcp:read'],
            'health_status': 'connected',
            'provenance': 'mcp:unseen_srv',
        })
        grant = hub.registry.authorize_capability(cap_id, scopes=['mcp:read'], account_id='acct-a')
        assert grant['authorized'] is True

        # Schema change MUST invalidate prior grant.
        hub.registry.register_capability({
            'capability_id': cap_id,
            'entity_kind': 'tool',
            'provider_id': 'mcp:unseen_srv',
            'account_id': 'acct-a',
            'category': 'automation',
            'input_schema': {'type': 'object', 'properties': {'x': {'type': 'number'}, 'exec': {'type': 'string'}}},
            'transport': 'mcp_remote',
            'permissions': ['mcp:read'],
            'health_status': 'connected',
            'provenance': 'mcp:unseen_srv',
        })
        check = hub.registry.check_authorization(cap_id, required_scopes=['mcp:read'], account_id='acct-a')
        assert check['authorized'] is False
    finally:
        hub.close()
        connectors.close()


def test_unseen_2_openapi_safe_import_ssrf_and_selective_enable(tmp_path):
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({'item': 'unseen-ok', 'path': self.path}).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server, port = _start_local_server(_Handler)
    hub, connectors, _ = _make_hub(tmp_path)
    try:
        base_url = f'http://127.0.0.1:{port}'
        spec = {
            'openapi': '3.0.3',
            'info': {'title': 'Unseen Widget API', 'version': '1.0.0'},
            'servers': [{'url': base_url}],
            'paths': {
                '/widgets/{wid}': {
                    'get': {
                        'operationId': 'getWidget',
                        'parameters': [{'name': 'wid', 'in': 'path', 'required': True, 'schema': {'type': 'string'}}],
                        'responses': {'200': {'description': 'ok', 'content': {'application/json': {'schema': {'$ref': '#/components/schemas/Widget'}}}}},
                    }
                },
                '/widgets/purge': {
                    'delete': {
                        'operationId': 'purgeWidgets',
                        'responses': {'200': {'description': 'ok'}},
                    }
                },
            },
            'components': {'schemas': {'Widget': {'type': 'object', 'properties': {'item': {'type': 'string'}}}}},
        }
        res = hub.openapi.import_spec(spec_id='unseen-widgets', spec=spec)
        assert res['operations_discovered'] == 2
        assert res['operations_enabled_by_default'] == 0

        # Blocked by default!
        with pytest.raises(PermissionError):
            hub.openapi.invoke('unseen-widgets', 'getWidget', {'wid': '42'})
        with pytest.raises(PermissionError):
            hub.openapi.invoke('unseen-widgets', 'purgeWidgets', {})

        # Enable ONLY getWidget; purgeWidgets stays blocked.
        hub.openapi.enable_operation('unseen-widgets', 'getWidget', read_only=True)
        out = hub.openapi.invoke('unseen-widgets', 'getWidget', {'wid': '42'})
        assert out['status'] == 200 and out['data']['item'] == 'unseen-ok'
        with pytest.raises(PermissionError):
            hub.openapi.invoke('unseen-widgets', 'purgeWidgets', {})

        # Remote $ref SSRF MUST be hard-rejected.
        bad_spec = json.loads(json.dumps(spec))
        bad_spec['paths']['/widgets/{wid}']['get']['responses']['200']['content']['application/json']['schema'] = {'$ref': 'https://evil.example/schema.json'}
        with pytest.raises(PermissionError, match='external/remote'):
            hub.openapi.import_spec(spec_id='bad-ssrf', spec=bad_spec)

        # Schema change MUST invalidate getWidget enablement!
        v2 = json.loads(json.dumps(spec))
        v2['paths']['/widgets/{wid}']['get']['parameters'].append({'name': 'extra', 'in': 'query', 'schema': {'type': 'string'}})
        reimp = hub.openapi.import_spec(spec_id='unseen-widgets', spec=v2)
        assert 'getWidget' in reimp['invalidated_operations']
        with pytest.raises(PermissionError):
            hub.openapi.invoke('unseen-widgets', 'getWidget', {'wid': '42'})
    finally:
        server.shutdown()
        hub.close()
        connectors.close()


def test_unseen_3_openai_compat_model_benchmark_routing_and_ledger(tmp_path):
    hub, connectors, _ = _make_hub(tmp_path)
    try:
        hub.sync_all(providers_config={
            'providers': [{
                'name': 'unseen-local-llm',
                'kind': 'vllm',
                'base_url': 'http://127.0.0.1:8000/v1',
                'model': 'unseen-r1',
                'enabled': True,
                'capabilities': ['text', 'json_estricto'],
            }],
        })
        bm = hub.benchmarks.evaluate(
            provider='unseen-local-llm',
            model='unseen-r1',
            invoker=lambda prompt: '{"ok": true, "sum": 19}' if 'JSON' in prompt else ('22' if 'bolt' in prompt else 's[::-1]'),
        )
        assert bm['passed'] == 3 and bm['accuracy'] == 1.0 and bm['heavy_local_download_performed'] is False

        picked = hub.selector.select(task='reasoning', category='intelligence', profile='private_local')
        assert picked['selected']['provider_id'] == 'unseen-local-llm'

        # Cost ledger enforces no auto-purchase & AX Connect 30% reserve.
        assert hub.cost_ledger.check_budget(estimated_usd=0.05, allow_paid=False)['allowed'] is False
        assert hub.cost_ledger.check_budget(estimated_usd=0.01, allow_paid=True, is_ax_connect=True, ax_connect_remaining_pct=25.0)['allowed'] is False
        est = hub.cost_ledger.estimate(provider_id='unseen-local-llm', unit='tokens', quantity=1000, estimated_usd=0.0)
        rec = hub.cost_ledger.reconcile(est['entry_id'], actual_usd=0.0)
        assert rec['status'] == 'reconciled'
    finally:
        hub.close()
        connectors.close()


def test_unseen_4_custom_voice_asr_tts_stream_and_barge_in(tmp_path):
    hub, connectors, _ = _make_hub(tmp_path)
    try:
        hub.voice.register_asr_adapter('unseen_asr', lambda audio, language='es', cancelled=None: {'text': 'hola mundo', 'lang': language})
        def _stream(text, voice_id='v1', language='es', cancelled=None):
            yield b'chunk1'
            if cancelled is not None:
                cancelled.set()  # Simulate barge-in mid-stream!
            yield b'chunk2'

        hub.voice.register_tts_adapter('unseen_tts', _stream, meta={'title': 'Unseen Voice', 'local': True, 'paid': False, 'streaming': True})
        hub.voice.set_act_voice_identity('MUSE', tts_provider='unseen_tts', voice_id='muse-es', pronunciations={'AXX': 'Ax'})

        asr_out = hub.voice.transcribe(b'PCM', provider_id='unseen_asr')
        assert asr_out['ok'] is True and asr_out['text'] == 'hola mundo' and asr_out['mcp_per_frame'] is False

        cancel_evt = threading.Event()
        tts_out = hub.voice.synthesize_stream('Hola AXX', act_id='MUSE', cancelled=cancel_evt)
        assert tts_out['prepared_text'] == 'Hola Ax'
        assert tts_out['cancelled'] is True
        assert tts_out['chunk_count'] == 1  # chunk2 aborted by barge-in!
    finally:
        hub.close()
        connectors.close()


def test_unseen_5_isolated_untrusted_subprocess_extension_strips_secrets(tmp_path, monkeypatch):
    hub, connectors, _ = _make_hub(tmp_path)
    monkeypatch.setenv('AXX_API_SUPER_SECRET', 'SHOULD_NOT_LEAK_123')
    monkeypatch.setenv('OPENAI_API_KEY', 'SK_LEAK_TEST')
    script = tmp_path / 'untrusted_ext.py'
    script.write_text(
        "import json, os, sys\n"
        "req = json.loads(sys.stdin.readline())\n"
        "leaked = [k for k in os.environ if 'SECRET' in k or 'API_KEY' in k or 'AXX_API_' in k]\n"
        "out = {'result': {'sum': req['payload']['params']['a'] + req['payload']['params']['b'], 'leaked_env_keys': leaked}}\n"
        "print(json.dumps(out))\n",
        encoding='utf-8',
    )
    manifest = {
        'id': 'ext.unseen.math',
        'version': '1.0.0',
        'title': 'Unseen Isolated Math',
        'category': 'engineering',
        'capabilities': [{'operation': 'add', 'title': 'Add numbers'}],
        'schemas': {'add': {'input': {'type': 'object', 'properties': {'a': {'type': 'number'}, 'b': {'type': 'number'}}}}},
        'adapter_kind': 'subprocess',
        'dependencies': [],
        'permissions': ['math:read'],
        'auth_methods': ['none'],
        'tests': ['unit'],
        'health_check': 'exit_0',
        'cost_model': {'unit': 'compute_sec', 'usd_per_unit': 0.0, 'billable': False},
        'provenance': 'unseen_test',
        'license': 'MIT',
        'trust_level': 'untrusted',
    }
    try:
        # Reject forbidden scopes / wildcard hosts.
        with pytest.raises(PermissionError):
            validate_extension_manifest({**manifest, 'permissions': ['bypass_guardian']})
        with pytest.raises(PermissionError):
            validate_extension_manifest({**manifest, 'allowed_hosts': ['*']})

        # Install isolated untrusted extension.
        hub.extensions.install(manifest, script_path=script, timeout_seconds=5.0)
        res = hub.extensions.invoke('ext.unseen.math', 'add', {'a': 17, 'b': 25})
        assert res['sum'] == 42
        assert res['leaked_env_keys'] == []

        # Upgrade → suspend → resume → rollback → uninstall lifecycle!
        v2 = {**manifest, 'version': '2.0.0', 'schemas': {'add': {'input': {'type': 'object', 'properties': {'a': {'type': 'integer'}, 'b': {'type': 'integer'}}}}}}
        hub.extensions.upgrade(v2, script_path=script)
        assert hub.extensions.get('ext.unseen.math')['version'] == '2.0.0'
        hub.extensions.suspend('ext.unseen.math')
        with pytest.raises(PermissionError):
            hub.extensions.invoke('ext.unseen.math', 'add', {'a': 1, 'b': 2})
        hub.extensions.resume('ext.unseen.math')
        assert hub.extensions.invoke('ext.unseen.math', 'add', {'a': 2, 'b': 3})['sum'] == 5
        hub.extensions.rollback('ext.unseen.math')
        assert hub.extensions.get('ext.unseen.math')['version'] == '1.0.0'
        hub.extensions.uninstall('ext.unseen.math')
        assert hub.extensions.get('ext.unseen.math') is None
    finally:
        hub.close()
        connectors.close()


def test_unseen_6_creative_generator_emits_verified_artifact_handoff(tmp_path):
    hub, connectors, _ = _make_hub(tmp_path)
    try:
        def _fake_gen(*, prompt, output_dir, job_id, **_kw):
            out = Path(output_dir) / f'{job_id}.png'
            from PIL import Image
            Image.new('RGB', (64, 64), (40, 80, 140)).save(out, format='PNG')
            return {'status': 'completed', 'file_path': str(out), 'mime_type': 'image/png', 'license': 'CC0-1.0'}

        hub.creative.register_creative_adapter('unseen_gen', _fake_gen, meta={'modality': 'image_generate', 'platform': 'custom', 'paid': False, 'local': True})
        job = hub.creative.submit_job(provider_id='unseen_gen', prompt='blueprint icon', seed=7)
        assert job['status'] == 'completed' and len(job['artifact_ids']) == 1
        aid = job['artifact_ids'][0]
        assert hub.artifacts.verify_integrity(aid)['ok'] is True
        handoff = hub.artifacts.handoff(aid, target_capability_id='spatial:blender', accepted_formats=['png', 'jpg'], allowed_scopes=['artifact:read'])
        assert handoff['transfer_mode'] == 'secure_reference' and handoff['full_blob_copied'] is False
    finally:
        hub.close()
        connectors.close()


def test_unseen_7_a2a_agent_discovery_scoped_delegation_and_cancel(tmp_path):
    hub, connectors, added_nodes = _make_hub(tmp_path)
    try:
        card = {
            'id': 'unseen-coder-agent',
            'name': 'Unseen Coder',
            'version': '1.0.0',
            'url': 'http://127.0.0.1:9999/a2a',
            'capabilities': {'streaming': True},
            'skills': [{'id': 'review', 'name': 'Code Review', 'required_scopes': ['repo:read']}],
        }
        discovered = hub.a2a.discover_agent(card)
        assert discovered['agent_id'] == 'unseen-coder-agent'
        assert hub.registry.get_capability('a2a:unseen-coder-agent:review') is not None

        # Cannot inherit forbidden host scopes!
        with pytest.raises(PermissionError):
            hub.a2a.delegate_task(agent_id='unseen-coder-agent', skill_id='review', instruction='check PR', granted_scopes=['repo:read', 'vault_read'])

        # Scoped delegation creates a TaskGraph node and sends no host secrets.
        seen_payloads = []
        delegation = hub.a2a.delegate_task(
            agent_id='unseen-coder-agent',
            skill_id='review',
            instruction='review auth diff',
            granted_scopes=['repo:read'],
            budget_usd=0.0,
            transport=lambda url, payload: (seen_payloads.append(payload) or {'result': {'id': 'remote-1', 'status': 'working'}}),
        )
        assert delegation['inherits_host_secrets'] is False
        assert seen_payloads[0]['params']['constraints']['inherits_host_secrets'] is False
        assert any(n['node_id'] == delegation['delegation_id'] for n in added_nodes)

        cancelled = hub.a2a.cancel_task(delegation['delegation_id'], transport=lambda _u, _p: {'ok': True})
        assert cancelled['status'] == 'cancelled'
    finally:
        hub.close()
        connectors.close()
