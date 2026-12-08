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


if __name__ == '__main__':
    unittest.main()
