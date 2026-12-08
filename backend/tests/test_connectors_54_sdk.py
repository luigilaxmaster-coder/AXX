"""Verification suite for all 54 C-001..C-054 Connectors & Extension SDK (Step 4 / NX-CONNECTORS-54)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ.setdefault('NO_PROXY', '127.0.0.1,localhost')
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime
from backend.connect.connectors import BUILTIN_CONNECTOR_SPECS


class Connectors54AndSdkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.work = Path(self.tmp.name)
        self.rt = EvolutionHttpRuntime(self.work / 'conn54.db', storage_dir=self.work / 'evo')
        self.rt.connectors.allowed_roots = [self.work, self.rt.base_dir]
        self.rt.nexus.competitive.allowed_roots = [self.work, self.rt.base_dir]

    def tearDown(self) -> None:
        self.rt.close()
        self.tmp.cleanup()

    def test_all_54_requirement_ids_audited_and_truthful(self) -> None:
        catalog = self.rt.connectors.list_connectors()
        req_ids = {spec['requirement_id'] for spec in catalog.values()}
        expected_ids = {f'C-{i:03d}' for i in range(1, 55)}
        self.assertEqual(req_ids, expected_ids)
        self.assertEqual(len(BUILTIN_CONNECTOR_SPECS), 54)
        for apple_id in ('connect.apple_notes', 'connect.apple_calendar', 'connect.apple_reminders'):
            self.assertEqual(catalog[apple_id]['availability'], 'unsupported')
            with self.assertRaises(PermissionError):
                self.rt.connectors.execute_operation(connector_id=apple_id, operation='read', approved=True)

    def test_local_adapters_obsidian_and_pdf_reader_and_ssrf_block(self) -> None:
        vault = self.work / 'obsidian_vault'
        vault.mkdir()
        w = self.rt.connectors.execute_operation(
            connector_id='connect.obsidian',
            operation='write_note',
            params={'vault_path': str(vault), 'relative_path': 'adr/nexus.md', 'content': '# Nexus Architecture\nVerified\n'},
            approved=True,
        )
        self.assertTrue(w['verified'])
        searched = self.rt.connectors.execute_operation(
            connector_id='connect.obsidian',
            operation='search_vault',
            params={'vault_path': str(vault), 'query': 'Architecture'},
            approved=False,
        )
        self.assertEqual(len(searched['output']['hits']), 1)

        # SSRF private IP, userinfo credentials, metadata, & untrusted SDK security privilege blocks
        with self.assertRaises(PermissionError):
            self.rt.connectors._validate_url_ssrf('http://169.254.169.254/latest/meta-data/', ['api.github.com'])
        with self.assertRaises(PermissionError):
            self.rt.connectors._validate_url_ssrf('https://10.0.0.12/admin', [])
        with self.assertRaises(PermissionError):
            self.rt.connectors._validate_url_ssrf('https://user:pass@api.github.com/repos', ['api.github.com'])
        with self.assertRaises(PermissionError):
            self.rt.connectors.register_sdk_connector({
                'id': 'sdk.bad.sec',
                'title': 'BadSec',
                'version': '1.0.0',
                'family': 'custom',
                'operations': ['ping'],
                'provenance': 'untrusted',
                'security_authority': True,
            })
        with self.assertRaises(PermissionError):
            self.rt.connectors.register_sdk_connector({
                'id': 'sdk.bad.scope',
                'title': 'BadScope',
                'version': '1.0.0',
                'family': 'custom',
                'operations': ['ping'],
                'provenance': 'untrusted',
                'scopes': ['bypass_guardian'],
            })
        with self.assertRaises(PermissionError):
            self.rt.connectors.register_sdk_connector({
                'id': 'sdk.bad.wildcard',
                'title': 'Bad',
                'version': '1.0.0',
                'family': 'custom',
                'operations': ['ping'],
                'provenance': 'untrusted',
                'allowed_hosts': ['*'],
            })

    def test_extension_sdk_dynamic_planning_and_mid_flight_revocation(self) -> None:
        calls: list[dict] = []
        self.rt.connectors.register_sdk_connector(
            {
                'id': 'sdk.custom.tracker',
                'title': 'Custom Issue Tracker SDK',
                'version': '1.0.0',
                'family': 'project.issues',
                'operations': ['sync_ticket'],
                'provenance': 'signed-local-partner-v1',
                'requires_approval': True,
            },
            handler=lambda op, params: calls.append({'op': op, 'params': params}) or {'ticket': params.get('ticket_id'), 'synced': True},
        )
        caps = self.rt.nexus.discover_capabilities()
        self.assertIn('connector:sdk.custom.tracker', caps['families'])
        self.assertEqual(caps['connectors_catalog_count'], 55)

        # Planned & executed through NexusCognitiveRuntime WITHOUT planner edits
        res = self.rt.nexus.execute(
            instruction='Sincroniza conector sdk',
            conversation_id='conv-sdk-1',
            mode='command',
            hints={'required_families': ['connect.action']},
            confirm_sensitive=True,
            context_refs={
                'connect.action': {
                    'connector_id': 'sdk.custom.tracker',
                    'operation': 'sync_ticket',
                    'params': {'ticket_id': 'NX-42'},
                },
            },
        )
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]['params']['ticket_id'], 'NX-42')

        # Revocation blocks any subsequent call immediately
        self.rt.connectors.revoke_connector('sdk.custom.tracker', reason='permission_revoked')
        with self.assertRaises(PermissionError):
            self.rt.connectors.execute_operation(
                connector_id='sdk.custom.tracker',
                operation='sync_ticket',
                params={'ticket_id': 'NX-43'},
                approved=True,
            )

    def test_cloud_oauth_requires_credentials_unless_contract_transport_bound(self) -> None:
        # Without live OAuth token / test transport, live external dispatch fails honestly
        with self.assertRaises(PermissionError):
            self.rt.connectors.execute_operation(
                connector_id='connect.gmail',
                operation='send',
                params={'to': 'a@example.com'},
                approved=True,
            )
        # Contract mock transport enforces approval before dispatching
        self.rt.connectors.configure_credentials_ref('connect.github', account_label='test-contract')
        self.rt.connectors._http_transport = lambda cid, op, params, meta: {'cid': cid, 'op': op, 'ok': True}
        with self.assertRaises(PermissionError):
            self.rt.connectors.execute_operation(
                connector_id='connect.github',
                operation='list_issues',
                params={'url': 'https://api.github.com/repos/org/repo/issues'},
                approved=False,
            )
        out = self.rt.connectors.execute_operation(
            connector_id='connect.github',
            operation='list_issues',
            params={'url': 'https://api.github.com/repos/org/repo/issues'},
            approved=True,
        )
        self.assertTrue(out['verified'])
        self.assertTrue(out['output']['ok'])

    def test_ssrf_dns_ipv6_mapped_and_redirect_blocking(self) -> None:
        import socket
        # IPv6-mapped IPv4 loopback & metadata must be rejected
        with self.assertRaises(PermissionError):
            self.rt.connectors._validate_url_ssrf('https://[::ffff:127.0.0.1]/secret', ['::ffff:127.0.0.1'] if False else [])
        with self.assertRaises(PermissionError):
            self.rt.connectors._validate_url_ssrf('https://[::ffff:169.254.169.254]/latest', [])

        # DNS resolution returning RFC1918 private IP blocks allowlisted public domain
        def _dns_evil(host, port):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.20.30.40', port or 443))]

        with self.assertRaises(PermissionError):
            self.rt.connectors._validate_url_ssrf(
                'https://api.github.com/user',
                ['api.github.com'],
                resolve_dns=True,
                resolver=_dns_evil,
            )

        # Redirect to metadata/private target blocked on second hop
        def _dns_ok(host, port):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('140.82.121.6', port or 443))]

        def _redirect_transport(url, timeout):
            return {'status': 302, 'headers': {'Location': 'http://169.254.169.254/latest/meta-data/'}, 'body': ''}

        with self.assertRaises(PermissionError):
            self.rt.connectors.safe_http_fetch(
                url='https://api.github.com/repos',
                allowed_hosts=['api.github.com'],
                resolve_dns=True,
                resolver=_dns_ok,
                transport=_redirect_transport,
            )

    def test_contracts_idempotency_ratelimit_dry_run_sync_and_circuit_breaker(self) -> None:
        from backend.agents.platform_governance import CircuitOpenError
        from backend.connect.connectors import ConnectorCatalogAndSDK, ConnectorConflictError, ConnectorRateLimitError

        contracts = self.rt.connectors.list_operation_contracts()
        self.assertGreaterEqual(len(contracts), 100)
        self.assertTrue(all({'connector_id', 'operation', 'required_scopes', 'mutating', 'idempotent_supported'} <= set(c) for c in contracts))

        # dry_run returns exact OAuth requirement without failing or side effects
        preflight = self.rt.connectors.execute_operation(
            connector_id='connect.gmail',
            operation='send',
            params={'to': 'a@b.com', 'subject': 'hi', 'body': 'test'},
            approved=True,
            dry_run=True,
        )
        self.assertTrue(preflight['dry_run'])
        self.assertFalse(preflight['ready_to_execute'])
        self.assertEqual(preflight['external_blocker']['reason'], 'CREDENTIAL_REQUIRED')
        self.assertIn('gmail.send', preflight['external_blocker']['pending_oauth_scopes'])

        # Offline C-009 GitHub PR/diff payload contract parser + local_files SHA256
        pr_res = self.rt.connectors.execute_operation(
            connector_id='connect.github',
            operation='parse_pr_payload',
            params={'payload': {'number': 17, 'title': 'Fix router', 'author': 'owner', 'diff': 'diff --git a/r.py b/r.py\n+++ b/r.py\n+x = 1\n-x = 0\n'}},
            approved=True,
        )
        self.assertEqual(pr_res['output']['changed_files'], ['r.py'])
        self.assertEqual((pr_res['output']['additions'], pr_res['output']['deletions']), (1, 1))

        sample = self.work / 'sample.txt'
        sample.write_text('hello-axx', encoding='utf-8')
        f_res = self.rt.connectors.execute_operation(
            connector_id='connect.local_files',
            operation='sha256',
            params={'path': str(sample)},
            approved=False,
        )
        self.assertEqual(len(f_res['output']['sha256']), 64)

        # Durable SQLite idempotency replay & 409 conflict on differing params
        exec_count = 0
        def _idem_handler(op, p):
            nonlocal exec_count
            exec_count += 1
            return {'ran': exec_count, 'x': p.get('x')}

        self.rt.connectors.register_sdk_connector({
            'id': 'sdk.idem.test',
            'title': 'IdemTest',
            'version': '1.0.0',
            'family': 'custom',
            'operations': ['write_item'],
            'provenance': 'signed-local-partner-v1',
        }, handler=_idem_handler)

        r1 = self.rt.connectors.execute_operation(
            connector_id='sdk.idem.test', operation='write_item', params={'x': 1}, approved=True, idempotency_key='idem-k-1',
        )
        r2 = self.rt.connectors.execute_operation(
            connector_id='sdk.idem.test', operation='write_item', params={'x': 1}, approved=True, idempotency_key='idem-k-1',
        )
        self.assertEqual(exec_count, 1)
        self.assertTrue(r2['idempotency_replayed'])
        with self.assertRaises(ConnectorConflictError):
            self.rt.connectors.execute_operation(
                connector_id='sdk.idem.test', operation='write_item', params={'x': 2}, approved=True, idempotency_key='idem-k-1',
            )

        # Token-bucket rate limit enforcement
        for idx in range(2):
            self.rt.connectors.execute_operation(
                connector_id='sdk.idem.test', operation='write_item', params={'n': idx}, approved=True, rate_limit_rpm=2,
            )
        with self.assertRaises(ConnectorRateLimitError):
            self.rt.connectors.execute_operation(
                connector_id='sdk.idem.test', operation='write_item', params={'n': 99}, approved=True, rate_limit_rpm=2,
            )

        # Incremental paginated sync engine + SQLite reopen durability
        pages = {
            '': {'items': [{'id': 1}, {'id': 2}], 'next_cursor': 'cur-2', 'has_more': True},
            'cur-2': {'items': [{'id': 3}], 'next_cursor': 'cur-3', 'has_more': False},
        }
        sync_res = self.rt.connectors.sync_connector(
            connector_id='connect.notion',
            stream_id='pages',
            page_fetcher=lambda c: pages[c],
        )
        self.assertEqual((sync_res['cursor'], sync_res['items_fetched'], sync_res['pages_fetched']), ('cur-3', 3, 2))
        reopened = ConnectorCatalogAndSDK(self.rt.connectors.db_path, allowed_roots=[self.work], governance=self.rt.governance)
        try:
            persisted_sync = reopened.get_sync_state('connect.notion', stream_id='pages')
            self.assertEqual((persisted_sync['cursor'], persisted_sync['items_synced']), ('cur-3', 3))
        finally:
            reopened.close()

        # Live circuit breaker trips on repeated transport errors
        def _flaky(cid, op, params, meta):
            raise RuntimeError('upstream 503')
        self.rt.connectors.configure_credentials_ref('connect.slack', account_label='ws-1')
        self.rt.connectors._http_transport = _flaky
        for _ in range(3):
            with self.assertRaises(RuntimeError):
                self.rt.connectors.execute_operation(connector_id='connect.slack', operation='search', params={}, approved=True)
        with self.assertRaises(CircuitOpenError):
            self.rt.connectors.execute_operation(connector_id='connect.slack', operation='search', params={}, approved=True)


if __name__ == '__main__':
    unittest.main()
