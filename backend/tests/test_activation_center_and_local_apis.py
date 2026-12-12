"""Tests for Unified Capability Activation Center, Consolidated Connections, n8n/HA Local APIs, and Model Manager."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.agents.activation_center import ACTIVATION_STATES
from backend.connect.connectors import LOCAL_AUTOMATION_GROUP_ID, _verify_home_assistant_service_effect
from backend.speech import dictation_models
from backend.tests.test_evolution3_full_functional_audit import (
    _HttpTestClient,
    _start_bound_server,
    _stop_bound_server,
)


class _LoopbackMockServices(BaseHTTPRequestHandler):
    """Simulates local n8n + Home Assistant REST APIs and local GGUF model download on loopback."""

    model_payload: bytes = b'AXX-MODEL-BINARY-TEST-PAYLOAD-' * 32
    n8n_key: str = 'n8n-secret-local-key-999'
    ha_token: str = 'ha-secret-token-777'
    light_state: str = 'off'
    ignore_ha_state_change: bool = False
    webhook_hits: list[dict] = []
    request_paths: list[str] = []
    workflow_error: int | None = None
    workflow_redirect: str | None = None
    workflow_key_present: list[bool] = []

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send(self, code: int, payload: object, content_type: str = 'application/json') -> None:
        if isinstance(payload, bytes):
            raw = payload
        else:
            raw = json.dumps(payload).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        self.__class__.request_paths.append(self.path)
        if self.path == '/healthz':
            self._send(200, {'status': 'ok', 'service': 'n8n'})
            return
        if self.path.startswith('/api/v1/workflows'):
            self.__class__.workflow_key_present.append(bool(self.headers.get('X-N8N-API-KEY')))
            if self.workflow_redirect:
                self.send_response(302)
                self.send_header('Location', self.workflow_redirect)
                self.end_headers()
                return
            if self.workflow_error:
                self._send(self.workflow_error, {'error': 'fixture workflow service unavailable'})
                return
            if self.headers.get('X-N8N-API-KEY') != self.n8n_key:
                self._send(401, {'error': 'missing or invalid X-N8N-API-KEY'})
                return
            self._send(200, {'data': [{'id': 'wf-1', 'name': 'Daily Sync', 'active': True}]})
            return
        if self.path == '/api/':
            if self.headers.get('Authorization') != f'Bearer {self.ha_token}':
                self._send(401, {'message': 'Unauthorized'})
                return
            self._send(200, {'message': 'API running.'})
            return
        if self.path == '/api/states':
            if self.headers.get('Authorization') != f'Bearer {self.ha_token}':
                self._send(401, {'message': 'Unauthorized'})
                return
            self._send(200, [{'entity_id': 'light.office', 'state': self.__class__.light_state}])
            return
        if self.path == '/api/states/light.office':
            if self.headers.get('Authorization') != f'Bearer {self.ha_token}':
                self._send(401, {'message': 'Unauthorized'})
                return
            self._send(200, {'entity_id': 'light.office', 'state': self.__class__.light_state})
            return
        if self.path == '/model.gguf':
            self._send(200, self.model_payload, content_type='application/octet-stream')
            return
        if self.path == '/slow-model.gguf':
            import time as _t
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Length', str(len(self.model_payload)))
            self.end_headers()
            mid = len(self.model_payload) // 2
            self.wfile.write(self.model_payload[:mid])
            self.wfile.flush()
            _t.sleep(0.35)
            try:
                self.wfile.write(self.model_payload[mid:])
                self.wfile.flush()
            except OSError:
                pass
            return
        self._send(404, {'error': f'unknown GET {self.path}'})

    def do_POST(self) -> None:  # noqa: N802
        self.__class__.request_paths.append(self.path)
        length = int(self.headers.get('Content-Length', '0') or 0)
        body = json.loads(self.rfile.read(length).decode('utf-8')) if length > 0 else {}
        if self.path == '/webhook/deploy':
            self.__class__.webhook_hits.append(body)
            self._send(200, {'triggered': True, 'payload': body})
            return
        if self.path in ('/api/services/light/turn_on', '/api/services/light/turn_off'):
            if self.headers.get('Authorization') != f'Bearer {self.ha_token}':
                self._send(401, {'message': 'Unauthorized'})
                return
            requested_state = 'on' if self.path.endswith('/turn_on') else 'off'
            if not self.__class__.ignore_ha_state_change:
                self.__class__.light_state = requested_state
            self._send(200, [{'entity_id': 'light.office', 'state': requested_state}])
            return
        self._send(404, {'error': f'unknown POST {self.path}'})


class ActivationCenterAndLocalApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _LoopbackMockServices.webhook_hits = []
        _LoopbackMockServices.light_state = 'off'
        _LoopbackMockServices.ignore_ha_state_change = False
        cls.mock_httpd = ThreadingHTTPServer(('127.0.0.1', 0), _LoopbackMockServices)
        cls.mock_port = cls.mock_httpd.server_address[1]
        cls.mock_thread = threading.Thread(target=cls.mock_httpd.serve_forever, daemon=True)
        cls.mock_thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.mock_httpd.shutdown()
        cls.mock_httpd.server_close()

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        services = _start_bound_server(self.root / 'state.db', self.root / 'runtime')
        self.addCleanup(_stop_bound_server, *services)
        self.server = services[0]
        self.rt = self.server.evolution_runtime
        self.api = _HttpTestClient(self.server.server_port, self.server.host_token)
        ollama_isolation = patch.object(self.rt.activation, '_ollama_installed_models', return_value=(False, set()))
        ollama_isolation.start()
        self.addCleanup(ollama_isolation.stop)
        _LoopbackMockServices.request_paths.clear()
        _LoopbackMockServices.workflow_key_present.clear()
        self.addCleanup(setattr, _LoopbackMockServices, 'workflow_error', None)
        self.addCleanup(setattr, _LoopbackMockServices, 'workflow_redirect', None)
        self.addCleanup(setattr, _LoopbackMockServices, 'ignore_ha_state_change', False)

    def test_overview_consolidates_79_external_reqs_and_preserves_progressive_degradation(self) -> None:
        status, overview = self.api.request('GET', '/axx-api/agents/v1/nexus/activation/overview')
        self.assertEqual(status, 200, overview)
        self.assertTrue(overview['core_axx_operational'])
        self.assertTrue(overview['progressive_degradation'])
        self.assertEqual(set(overview['states_legend'].keys()), set(ACTIVATION_STATES.keys()))
        self.assertEqual(len(overview['states_legend']), 9)

        conns = overview['connections']
        self.assertGreaterEqual(conns['requirements_consolidated'], 79)
        self.assertEqual(conns['minimum_recommended_connections'], 5)
        self.assertLessEqual(conns['total_consolidated_groups'], 12)
        group_ids = {g['connection_id'] for g in conns['groups']}
        self.assertTrue({'google_workspace', 'microsoft_365', 'github', 'slack', 'notion', 'local_automation_n8n_ha'}.issubset(group_ids))
        for g in conns['groups']:
            self.assertTrue(g['can_disable_without_impact'])
            self.assertIn(g['state'], ACTIVATION_STATES)

        # Toggle & revoke an optional connection without affecting core capabilities
        st, tog = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/toggle', {
            'connection_id': 'slack',
            'enabled': False,
        })
        self.assertEqual(st, 200, tog)
        self.assertTrue(tog['core_axx_operational'])
        st, ov2 = self.api.request('GET', '/axx-api/agents/v1/nexus/activation/overview')
        self.assertEqual(st, 200)
        self.assertTrue(ov2['core_axx_operational'])

    def test_n8n_and_home_assistant_loopback_config_probe_execute_readback_and_revoke(self) -> None:
        base_url = f'http://127.0.0.1:{self.mock_port}'

        # Reject non-loopback SSRF URLs
        st_bad, err_bad = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/configure-local', {
            'connector_id': 'connect.n8n',
            'base_url': 'https://evil.example.com/n8n',
            'api_key': 'secret',
        })
        self.assertEqual(st_bad, 400, err_bad)

        # Configure + probe n8n via HTTP activation API
        st_n8n, res_n8n = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/configure-local', {
            'connector_id': 'connect.n8n',
            'base_url': base_url,
            'api_key': _LoopbackMockServices.n8n_key,
            'enabled': True,
        })
        self.assertEqual(st_n8n, 200, res_n8n)
        self.assertTrue(res_n8n['reachable'], res_n8n)
        self.assertNotIn(_LoopbackMockServices.n8n_key, json.dumps(res_n8n))

        # Execute list_workflows + approved trigger_webhook on n8n
        wf = self.rt.connectors.execute_operation(
            connector_id='connect.n8n',
            operation='list_workflows',
            params={},
            approved=True,
        )
        self.assertTrue(wf['verified'])
        self.assertEqual(wf['output']['workflows_count'], 1)
        self.assertEqual(wf['output']['workflows'][0]['id'], 'wf-1')

        # Unapproved write must fail closed
        with self.assertRaises(PermissionError):
            self.rt.connectors.execute_operation(
                connector_id='connect.n8n',
                operation='trigger_webhook',
                params={'webhook_path': 'deploy', 'payload': {'env': 'stage'}},
                approved=False,
            )

        trig = self.rt.connectors.execute_operation(
            connector_id='connect.n8n',
            operation='trigger_webhook',
            params={'webhook_path': 'deploy', 'payload': {'env': 'stage'}},
            approved=True,
        )
        self.assertTrue(trig['verified'])
        self.assertEqual(trig['output']['verification_scope'], 'http_dispatch_acknowledgement')
        self.assertTrue(trig['output']['readback']['triggered'])
        self.assertEqual(_LoopbackMockServices.webhook_hits[-1], {'env': 'stage'})

        # Configure + probe Home Assistant via HTTP activation API
        st_ha, res_ha = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/configure-local', {
            'connector_id': 'connect.home_assistant',
            'base_url': base_url,
            'api_key': _LoopbackMockServices.ha_token,
            'enabled': True,
        })
        self.assertEqual(st_ha, 200, res_ha)
        self.assertTrue(res_ha['reachable'], res_ha)
        self.assertNotIn(_LoopbackMockServices.ha_token, json.dumps(res_ha))

        states = self.rt.connectors.execute_operation(
            connector_id='connect.home_assistant',
            operation='get_states',
            params={},
            approved=True,
        )
        self.assertEqual(states['output']['entities_count'], 1)

        call_res = self.rt.connectors.execute_operation(
            connector_id='connect.home_assistant',
            operation='call_service',
            params={'domain': 'light', 'service': 'turn_on', 'service_data': {'entity_id': 'light.office'}},
            approved=True,
        )
        self.assertTrue(call_res['verified'])
        self.assertEqual(call_res['output']['readback']['state'], 'on')
        self.assertEqual(call_res['output']['verification_scope'], 'remote_entity_state_matches_expected')

        # A successful service HTTP response is insufficient when independent state readback disagrees.
        _LoopbackMockServices.ignore_ha_state_change = True
        mismatched = self.rt.connectors.execute_operation(
            connector_id='connect.home_assistant',
            operation='call_service',
            params={'domain': 'light', 'service': 'turn_off', 'service_data': {'entity_id': 'light.office'}},
            approved=True,
        )
        self.assertFalse(mismatched['verified'])
        self.assertEqual(mismatched['output']['verification_scope'], 'remote_state_does_not_match_expected')
        self.assertEqual(mismatched['output']['readback']['state'], 'on')

        unsupported = _verify_home_assistant_service_effect(
            'call_service',
            {'domain': 'light', 'service': 'toggle', 'service_data': {'entity_id': 'light.office'}},
            {'readback': {'entity_id': 'light.office', 'state': 'on'}},
        )
        self.assertEqual(unsupported, (False, 'unsupported_effect_for_state_verification'))

        # Overview now reports local_automation_n8n_ha AVAILABLE
        st_ov, ov = self.api.request('GET', '/axx-api/agents/v1/nexus/activation/overview')
        self.assertEqual(st_ov, 200)
        local_group = next(g for g in ov['connections']['groups'] if g['connection_id'] == 'local_automation_n8n_ha')
        self.assertEqual(local_group['state'], 'AVAILABLE')

        # Revoke cleans up token & reverts to CONFIG_REQUIRED cleanly
        st_rev, rev = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/revoke', {
            'connection_id': 'local_automation_n8n_ha',
            'reason': 'test_revoke',
        })
        self.assertEqual(st_rev, 200, rev)
        self.assertTrue(rev['core_axx_operational'])
        cfg_after = self.rt.connectors.get_local_service_config('connect.n8n')
        self.assertFalse(cfg_after['has_token'])
        self.assertFalse(cfg_after['configured'])

    def test_model_manager_metadata_opt_in_selection_and_sha256_verification(self) -> None:
        st, models_payload = self.api.request('GET', '/axx-api/agents/v1/nexus/activation/models')
        self.assertEqual(st, 200, models_payload)
        self.assertFalse(models_payload['all_models_required'])
        self.assertIn('ram_total_mb', models_payload['host_resources'])
        self.assertIn('disk_free_mb', models_payload['host_resources'])
        for m in models_payload['models']:
            for key in ('id', 'task', 'license', 'source_url', 'size_bytes', 'compatible', 'state', 'sha256'):
                self.assertIn(key, m)

        # Install without approved=True fails closed with 403
        st_no, err_no = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/install', {
            'model_id': 'whisper-small',
            'approved': False,
        })
        self.assertEqual(st_no, 403, err_no)

        # Patch whisper-small spec temporarily to point at loopback mock bytes + SHA-256 verification
        orig_models = json.loads(json.dumps(dictation_models.CATALOG['models']))
        try:
            target = next(m for m in dictation_models.CATALOG['models'] if m['id'] == 'whisper-small')
            target['sha256'] = '0' * 64  # Intentional mismatch first
            target['size'] = len(_LoopbackMockServices.model_payload)

            st_bad_sha, err_sha = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/install', {
                'model_id': 'whisper-small',
                'approved': True,
                'allow_network': True,
                'download_url': f'http://127.0.0.1:{self.mock_port}/model.gguf',
            })
            self.assertEqual(st_bad_sha, 422, err_sha)

            # Now set exact matching SHA-256 and install single selected model
            target['sha256'] = hashlib.sha256(_LoopbackMockServices.model_payload).hexdigest()
            st_ok, ok_res = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/install', {
                'model_id': 'whisper-small',
                'approved': True,
                'allow_network': True,
                'download_url': f'http://127.0.0.1:{self.mock_port}/model.gguf',
            })
            self.assertEqual(st_ok, 200, ok_res)
            self.assertTrue(ok_res['installed'])
            self.assertEqual(ok_res['state'], 'AVAILABLE')

            # Select model cleanly without touching others
            st_sel, sel_res = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/select', {
                'task': 'dictation',
                'model_id': 'whisper-small',
            })
            self.assertEqual(st_sel, 200, sel_res)
            self.assertTrue(sel_res['selected'])

            # Mid-download cancellation over HTTP cleans .part temp file and recovers on retry
            dest_file = Path(ok_res['path'])
            dest_file.unlink(missing_ok=True)
            results: list[tuple[int, dict]] = []

            def _do_install() -> None:
                results.append(self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/install', {
                    'model_id': 'whisper-small',
                    'approved': True,
                    'allow_network': True,
                    'download_url': f'http://127.0.0.1:{self.mock_port}/slow-model.gguf',
                }))

            t = threading.Thread(target=_do_install, daemon=True)
            t.start()
            import time as _t
            _t.sleep(0.12)
            st_can, can_res = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/cancel', {
                'model_id': 'whisper-small',
            })
            t.join(timeout=5.0)
            self.assertEqual(st_can, 200, can_res)
            self.assertTrue(can_res['cancelled'])
            self.assertTrue(results and results[0][0] == 422, results)
            self.assertIn('DOWNLOAD_CANCELLED', json.dumps(results[0][1]))
            self.assertFalse(dest_file.exists())
            self.assertEqual(list(dest_file.parent.glob('*.part')), [])

            # Recovery: fresh install after cancellation succeeds cleanly
            st_retry, retry_res = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/models/install', {
                'model_id': 'whisper-small',
                'approved': True,
                'allow_network': True,
                'download_url': f'http://127.0.0.1:{self.mock_port}/model.gguf',
            })
            self.assertEqual(st_retry, 200, retry_res)
            self.assertTrue(retry_res['sha256_verified'])
        finally:
            dictation_models.CATALOG['models'] = orig_models

    def test_local_group_health_requires_successful_authenticated_operation(self) -> None:
        base_url = f'http://127.0.0.1:{self.mock_port}'
        status, configured = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/configure-local', {
            'connector_id': 'connect.n8n', 'base_url': base_url, 'api_key': _LoopbackMockServices.n8n_key,
        })
        self.assertEqual(status, 200, configured)
        self.assertEqual(configured['state'], 'AVAILABLE')
        _LoopbackMockServices.workflow_error = 503
        status, probe = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/probe', {
            'connection_id': LOCAL_AUTOMATION_GROUP_ID,
        })
        self.assertEqual(status, 200, probe)
        self.assertEqual(probe['state'], 'CONFIG_REQUIRED')
        member = probe['connect.n8n']
        self.assertTrue(member['reachable'])
        self.assertEqual(member['last_probe_status'], 'http_error')
        self.assertEqual(member['probe_result']['http_status'], 503)
        status, overview = self.api.request('GET', '/axx-api/agents/v1/nexus/activation/overview')
        self.assertEqual(status, 200, overview)
        group = next(g for g in overview['connections']['groups'] if g['connection_id'] == LOCAL_AUTOMATION_GROUP_ID)
        self.assertEqual(group['state'], 'CONFIG_REQUIRED')

        status, operation = self.api.request('POST', '/axx-api/agents/v1/nexus/connectors/execute', {
            'connector_id': 'connect.n8n', 'operation': 'list_workflows', 'approved': True,
        })
        self.assertEqual(status, 200, operation)
        self.assertFalse(operation['verified'])
        self.assertEqual(operation['output']['http_status'], 503)

    def test_disabling_group_blocks_admission_and_preserves_local_core_and_configuration(self) -> None:
        base_url = f'http://127.0.0.1:{self.mock_port}'
        local_config = {'connector_id': 'connect.n8n', 'base_url': base_url}
        configure_path = '/axx-api/agents/v1/nexus/activation/connections/configure-local'
        status, configured = self.api.request('POST', configure_path, {
            **local_config, 'api_key': _LoopbackMockServices.n8n_key,
        })
        self.assertEqual(status, 200, configured)
        self.assertEqual(configured['state'], 'AVAILABLE')
        toggle_path = '/axx-api/agents/v1/nexus/activation/connections/toggle'
        status, toggle = self.api.request('POST', toggle_path, {'connection_id': LOCAL_AUTOMATION_GROUP_ID, 'enabled': False})
        self.assertEqual(status, 200, toggle)

        hits = len(_LoopbackMockServices.request_paths)
        status, blocked_config = self.api.request('POST', configure_path, local_config)
        self.assertEqual(status, 200, blocked_config)
        self.assertFalse(blocked_config['group_enabled'])
        status, probe = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/probe', {
            'connection_id': LOCAL_AUTOMATION_GROUP_ID,
        })
        self.assertEqual(status, 200, probe)
        self.assertEqual(probe['state'], 'CONFIG_REQUIRED')
        execute_path = '/axx-api/agents/v1/nexus/connectors/execute'
        request = {'connector_id': 'connect.n8n', 'operation': 'trigger_webhook', 'approved': True,
                   'params': {'webhook_path': 'deploy', 'payload': {}}}
        status, preflight = self.api.request('POST', execute_path, {**request, 'dry_run': True})
        self.assertEqual(status, 200, preflight)
        self.assertFalse(preflight['ready_to_execute'])
        self.assertEqual(preflight['external_blocker']['reason'], 'CONNECTOR_DISABLED')
        status, refusal = self.api.request('POST', execute_path, request)
        self.assertEqual(status, 403, refusal)
        self.assertIn('CONNECTOR_DISABLED', json.dumps(refusal))
        self.assertEqual(len(_LoopbackMockServices.request_paths), hits)

        file = self.rt.base_dir / 'connector-core-check.txt'
        file.write_bytes(b'core capability without local automation')
        status, core_read = self.api.request('POST', execute_path, {
            'connector_id': 'connect.local_files', 'operation': 'sha256', 'params': {'path': str(file)},
        })
        self.assertEqual(status, 200, core_read)
        self.assertEqual(core_read['output']['sha256'], hashlib.sha256(file.read_bytes()).hexdigest())

        status, toggle = self.api.request('POST', toggle_path, {'connection_id': LOCAL_AUTOMATION_GROUP_ID, 'enabled': True})
        self.assertEqual(status, 200, toggle)
        status, probe = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/probe', {
            'connection_id': LOCAL_AUTOMATION_GROUP_ID,
        })
        self.assertEqual(status, 200, probe)
        self.assertEqual(probe['state'], 'AVAILABLE')
        self.assertTrue(probe['connect.n8n']['has_token'])

    def test_local_credentials_stay_on_original_configured_endpoint(self) -> None:
        class OtherLoopbackService(_LoopbackMockServices):
            request_paths = []
            workflow_key_present = []

        configure_path = '/axx-api/agents/v1/nexus/activation/connections/configure-local'
        execute_path = '/axx-api/agents/v1/nexus/connectors/execute'
        primary_url = f'http://127.0.0.1:{self.mock_port}'
        cid = 'connect.n8n'
        status, primary = self.api.request('POST', configure_path, {
            'connector_id': cid, 'base_url': primary_url, 'api_key': _LoopbackMockServices.n8n_key,
        })
        self.assertEqual(status, 200, primary)
        self.assertTrue(primary['has_token'])

        with ThreadingHTTPServer(('127.0.0.1', 0), OtherLoopbackService) as second_server:
            thread = threading.Thread(target=second_server.serve_forever, daemon=True)
            thread.start()
            alternate_url = f'http://127.0.0.1:{second_server.server_port}'
            try:
                _LoopbackMockServices.workflow_redirect = f'{alternate_url}/api/v1/workflows'
                status, redirected = self.api.request('POST', execute_path, {
                    'connector_id': cid, 'operation': 'list_workflows', 'approved': True,
                })
                _LoopbackMockServices.workflow_redirect = None
                self.assertEqual(status, 200, redirected)
                self.assertFalse(redirected['verified'])
                self.assertEqual(OtherLoopbackService.request_paths, [])

                status, alternate = self.api.request('POST', execute_path, {
                    'connector_id': cid, 'operation': 'list_workflows', 'approved': True, 'params': {'url': alternate_url},
                })
                self.assertEqual(status, 200, alternate)
                self.assertFalse(alternate['verified'])
                self.assertEqual(OtherLoopbackService.workflow_key_present, [False])
                status, switched = self.api.request('POST', configure_path, {'connector_id': cid, 'base_url': alternate_url})
                self.assertEqual(status, 200, switched)
                self.assertFalse(switched['has_token'])
                self.assertEqual(switched['last_probe_status'], 'auth_required')
                self.assertEqual(switched['token_sha256_prefix'], '')
            finally:
                second_server.shutdown()
                thread.join(timeout=3)

    def test_provider_revocation_and_optional_local_apps_never_block_core(self) -> None:
        for cid in ('google_workspace', 'microsoft_365', 'github', 'slack', 'notion'):
            st, res = self.api.request('POST', '/axx-api/agents/v1/nexus/activation/connections/revoke', {
                'connection_id': cid,
                'reason': 'optional_disconnect',
            })
            self.assertEqual(st, 200, res)
            self.assertTrue(res['core_axx_operational'])

        st_ov, ov = self.api.request('GET', '/axx-api/agents/v1/nexus/activation/overview')
        self.assertEqual(st_ov, 200)
        self.assertTrue(ov['core_axx_operational'])
        self.assertTrue(ov['progressive_degradation'])
        apps = {a['connector_id']: a for a in ov['local_apps_and_extensions']['applications']}
        for opt_cid in ('connect.autocad', 'connect.sketchup', 'connect.revit', 'connect.docker'):
            self.assertIn(apps[opt_cid]['state'], ('AVAILABLE', 'LOCAL_APP_REQUIRED'))
            self.assertFalse(apps[opt_cid]['auto_install_allowed'])
        core_caps = {c['id']: c for c in ov['capabilities']}
        self.assertEqual(core_caps['core_nexus']['state'], 'AVAILABLE')
        self.assertEqual(core_caps['code_studio']['state'], 'AVAILABLE')
        self.assertEqual(core_caps['magic_pen_solvers']['state'], 'AVAILABLE')
        self.assertEqual(core_caps['creative_studio']['state'], 'AVAILABLE')


if __name__ == '__main__':
    unittest.main()
