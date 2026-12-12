"""Verification suite for all 54 C-001..C-054 Connectors & Extension SDK (Step 4 / NX-CONNECTORS-54)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault('NO_PROXY', '127.0.0.1,localhost')
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.connect.connectors import BUILTIN_CONNECTOR_SPECS


class Connectors54AndSdkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.work = Path(self.tmp.name)
        self.executor = ActionExecutor(self.work / 'conn54.db', workspace_root=self.work)
        self.commands = CommandService(self.executor)
        self.rt = EvolutionHttpRuntime(self.work / 'conn54.db', storage_dir=self.work / 'evo',
            action_executor=self.executor, command_service=self.commands)
        self.rt.connectors.allowed_roots = [self.work, self.rt.base_dir]
        self.rt.nexus.competitive.allowed_roots = [self.work, self.rt.base_dir]

    def tearDown(self) -> None:
        self.rt.close()
        self.commands.close()
        self.executor.close()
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

    def test_office_verification_does_not_accept_a_foreign_package(self):
        path = self.work / 'foreign.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('[Content_Types].xml', '<Types/>')
            archive.writestr('unrelated/document.xml', '<document/>')
        for connector, operation in (('connect.word', 'verify_docx'), ('connect.excel', 'verify_xlsx'),
                                      ('connect.powerpoint', 'verify_pptx')):
            with self.subTest(connector=connector):
                result = self.rt.connectors.execute_operation(
                    connector_id=connector, operation=operation, params={'path': str(path)}, approved=False,
                )
                self.assertFalse(result['verified'], result)
                self.assertFalse(result['output']['valid_openxml'])
                with self.assertRaises(ValueError):
                    self.rt.connectors.execute_operation(connector_id=connector, operation=operation,
                                                         params={}, approved=False)

    def test_pdf_reader_local_scope_extraction_and_audit(self):
        from pypdf import PdfWriter
        source = self.work / 'reader-fixture.pdf'
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        with source.open('wb') as stream:
            writer.write(stream)
        catalog = self.rt.connectors.list_connectors()['connect.pdf_reader']
        self.assertEqual(catalog['availability'], 'operational')
        self.assertFalse(catalog['requires_oauth'])
        self.assertIn('workspace_read', catalog['scopes'])
        self.assertNotIn('workspace_write', catalog['scopes'])
        self.assertEqual(set(catalog['operations']), {'read_pdf', 'extract_pages'})

        read = self.rt.connectors.execute_operation(connector_id='connect.pdf_reader', operation='read_pdf',
            params={'path': str(source)}, approved=False)
        pages = self.rt.connectors.execute_operation(connector_id='connect.pdf_reader', operation='extract_pages',
            params={'path': str(source)}, approved=False)
        self.assertTrue(read['verified'], read)
        self.assertEqual(read['output']['pages'], 1)
        self.assertTrue(pages['verified'], pages)
        self.assertEqual(pages['output']['page_texts'], [''])
        audited = self.rt.connectors._db.execute(
            "SELECT COUNT(*) FROM nexus_connector_audit WHERE connector_id='connect.pdf_reader' AND status='succeeded'").fetchone()[0]
        self.assertEqual(audited, 2)
        with self.assertRaisesRegex(ValueError, 'not declared'):
            self.rt.connectors.execute_operation(connector_id='connect.pdf_reader', operation='create_pdf',
                params={}, approved=True)

        outside = self.work.parent / (self.work.name + '-outside.pdf')
        try:
            outside.write_bytes(source.read_bytes())
            with self.assertRaises(PermissionError):
                self.rt.connectors.execute_operation(connector_id='connect.pdf_reader', operation='read_pdf',
                    params={'path': str(outside)}, approved=False)
        finally:
            outside.unlink(missing_ok=True)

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

    def test_mechanism_taxonomy_and_no_false_oauth_on_local_apps(self) -> None:
        from backend.connect.connectors import (
            MECHANISM_CATEGORIES,
            build_operation_contract,
            classify_connector_mechanism,
        )

        authorized_12 = {
            'api_cloud', 'oauth', 'api_local', 'cli', 'ipc', 'native_messaging',
            'extension', 'plugin', 'native_automation', 'sdk', 'local_files', 'inference_provider',
        }
        self.assertEqual(MECHANISM_CATEGORIES, authorized_12 | {'unsupported'})

        catalog = self.rt.connectors.list_connectors()
        self.assertEqual(len(catalog), 54)
        for cid, spec in catalog.items():
            cat = classify_connector_mechanism(spec)
            self.assertIn(cat, MECHANISM_CATEGORIES)
            self.assertEqual(spec['mechanism_category'], cat)
            self.assertIsInstance(spec['requires_oauth'], bool)
            self.assertIsInstance(spec['local_alternative_available'], bool)
            self.assertIsInstance(spec['installed_binary_status'], dict)
            if cid in ('connect.apple_notes', 'connect.apple_calendar', 'connect.apple_reminders'):
                self.assertEqual(cat, 'unsupported')
            else:
                self.assertIn(cat, authorized_12)

        # Verify classify_connector_mechanism covers every one of the 12 categories cleanly
        for mech_name in authorized_12:
            self.assertEqual(
                classify_connector_mechanism({'id': f'test.{mech_name}', 'mechanism': mech_name}),
                mech_name,
            )

        local_ids = {
            'connect.pdf_reader', 'connect.browser_context', 'connect.local_files',
            'connect.word', 'connect.excel', 'connect.powerpoint', 'connect.obsidian',
            'connect.autocad', 'connect.sketchup', 'connect.blender', 'connect.revit',
            'connect.vscode', 'connect.docker', 'connect.n8n', 'connect.home_assistant',
            'connect.ollama', 'connect.spotify', 'connect.youtube',
        }
        for lid in local_ids:
            spec = catalog[lid]
            self.assertFalse(spec['requires_oauth'], f'{lid} must not require OAuth')
            for op in spec['operations']:
                contract = build_operation_contract(spec, op)
                self.assertFalse(contract['external_oauth_required'], f'{lid}.{op} must not require external OAuth')

        self.assertEqual(catalog['connect.n8n']['mechanism_category'], 'api_local')
        self.assertEqual(catalog['connect.home_assistant']['mechanism_category'], 'api_local')
        self.assertEqual(catalog['connect.browser_context']['mechanism_category'], 'extension')
        self.assertIn('native_messaging', catalog['connect.browser_context'].get('bridge_mechanisms', []))

    def test_real_blender_vscode_office_cad_docker_ollama_and_browser_companion(self) -> None:
        import struct
        from backend.connect.connectors import _find_blender_exe

        catalog = self.rt.connectors.list_connectors()

        # 1. Blender 4.5 real probe & headless GLB roundtrip when blender.exe is installed
        blender_exe = _find_blender_exe()
        probe_bl = self.rt.connectors.execute_operation(
            connector_id='connect.blender', operation='probe_blender_exe', approved=False,
        )
        self.assertTrue(probe_bl['verified'])
        if blender_exe:
            self.assertEqual(catalog['connect.blender']['availability'], 'operational')
            self.assertTrue(probe_bl['output']['available'])
            self.assertIn('Blender', probe_bl['output']['version_output'])
            out_glb = self.work / 'cube_roundtrip.glb'
            rt_bl = self.rt.connectors.execute_operation(
                connector_id='connect.blender',
                operation='export_glb_roundtrip',
                params={'output_path': str(out_glb)},
                approved=True,
            )
            self.assertTrue(rt_bl['output']['roundtrip_verified'])
            self.assertEqual(rt_bl['output']['magic'], 'glTF')
            self.assertEqual(rt_bl['output']['glb_version'], 2)
            self.assertTrue(out_glb.exists())
        else:
            self.assertEqual(probe_bl['output']['status'], 'binary_not_installed')

        # 2. VS Code workspace_status + code_studio_bridge + lsp_probe
        ws_res = self.rt.connectors.execute_operation(
            connector_id='connect.vscode',
            operation='workspace_status',
            params={'workspace_path': str(self.work)},
            approved=False,
        )
        self.assertTrue(ws_res['verified'])
        self.assertTrue(ws_res['output']['extension_manifest_present'])
        self.assertEqual(ws_res['output']['extension_name'], 'axx-vscode')
        bridge_res = self.rt.connectors.execute_operation(
            connector_id='connect.vscode', operation='code_studio_bridge', approved=False,
        )
        self.assertIn('/axx-api/code/v1/fim-suggest', bridge_res['output']['endpoints'])
        self.assertIn('/axx-api/code/v1/hunk-preview', bridge_res['output']['endpoints'])
        self.assertIn('/axx-api/code/v1/context/build', bridge_res['output']['endpoints'])

        # 3. Ollama loopback probe (NO_PROXY / ProxyHandler({})), graceful daemon_stopped if serve is off
        ol_health = self.rt.connectors.execute_operation(
            connector_id='connect.ollama', operation='health_check', params={'timeout': 0.8}, approved=False,
        )
        self.assertIn(ol_health['output']['status'], ('running', 'daemon_stopped'))
        self.assertFalse(ol_health['output']['requires_oauth'])
        ol_models = self.rt.connectors.execute_operation(
            connector_id='connect.ollama', operation='list_models', params={'timeout': 0.8}, approved=False,
        )
        self.assertIn(ol_models['output']['status'], ('running', 'daemon_stopped'))
        self.assertIsInstance(ol_models['output'].get('models', []), list)

        # 4. Office COM registration probe (headless winreg check, never launches GUI) + OpenXML operational
        for cid, expected_progid in (
            ('connect.word', 'Word.Application'),
            ('connect.excel', 'Excel.Application'),
            ('connect.powerpoint', 'PowerPoint.Application'),
        ):
            self.assertEqual(catalog[cid]['availability'], 'operational')
            com_res = self.rt.connectors.execute_operation(
                connector_id=cid, operation='office_com_probe', approved=False,
            )
            self.assertEqual(com_res['output']['progid'], expected_progid)
            self.assertTrue(com_res['output']['openxml_operational'])

        # 5. Docker, AutoCAD, SketchUp, Revit honest status & file contract checks
        dk_res = self.rt.connectors.execute_operation(
            connector_id='connect.docker', operation='probe_daemon', approved=False,
        )
        self.assertIn(dk_res['output']['status'], ('cli_missing', 'daemon_stopped', 'running'))
        self.assertFalse(dk_res['output']['requires_oauth'])

        dxf_file = self.work / 'sample_plan.dxf'
        dxf_file.write_text('0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n0\nENDSEC\n0\nEOF\n', encoding='utf-8')
        acad_res = self.rt.connectors.execute_operation(
            connector_id='connect.autocad', operation='dxf_export_prepare', params={'path': str(dxf_file)}, approved=False,
        )
        self.assertTrue(acad_res['output']['valid_dxf'])
        self.assertEqual(acad_res['output']['entity_count'], 1)
        self.assertIn(acad_res['output']['binary_status'], ('binary_not_installed', 'installed'))

        glb_file = self.work / 'sample_model.glb'
        glb_payload = b'{"asset":{"version":"2.0"}}   '
        glb_chunk = struct.pack('<II', len(glb_payload), 0x4E4F534A) + glb_payload
        glb_total = 12 + len(glb_chunk)
        glb_file.write_bytes(struct.pack('<4sII', b'glTF', 2, glb_total) + glb_chunk)
        skp_res = self.rt.connectors.execute_operation(
            connector_id='connect.sketchup', operation='glb_exchange_check', params={'path': str(glb_file)}, approved=False,
        )
        self.assertTrue(skp_res['output']['valid_glb'])
        self.assertEqual(skp_res['output']['magic'], 'glTF')

        ifc_file = self.work / 'building.ifc'
        ifc_file.write_text(
            "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');\n"
            "FILE_NAME('building.ifc','2026-12-08T00:00:00',('Architect'),('AXX'),'IFC4','','');\n"
            "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCPROJECT('0',$,'Demo',$,$,$,$,$,$);\n"
            "#2=IFCWALL('1',$,'Wall-1',$,$,$,$,$);\nENDSEC;\nEND-ISO-10303-21;\n",
            encoding='utf-8',
        )
        revit_res = self.rt.connectors.execute_operation(
            connector_id='connect.revit', operation='ifc_scene_contract', params={'path': str(ifc_file)}, approved=False,
        )
        self.assertTrue(revit_res['output']['valid_ifc'])
        self.assertEqual(revit_res['output']['schema'], 'IFC4')
        self.assertEqual(revit_res['output']['entity_count'], 2)

        # 6. Browser companion manifest check & local API connectors (n8n / Home Assistant)
        br_res = self.rt.connectors.execute_operation(
            connector_id='connect.browser_context', operation='extension_status', approved=False,
        )
        self.assertEqual(br_res['output']['mechanism_category'], 'extension')
        self.assertIn('native_messaging', br_res['output']['bridge_mechanisms'])

        for local_api_cid, op_name in (('connect.n8n', 'list_workflows'), ('connect.home_assistant', 'get_states')):
            api_res = self.rt.connectors.execute_operation(
                connector_id=local_api_cid, operation=op_name, approved=True,
            )
            self.assertIn(api_res['output']['status'], ('daemon_stopped', 'running'))
            self.assertFalse(api_res['output']['requires_oauth'])

    def test_axx_vscode_extension_manifest_and_guards(self) -> None:
        import shutil
        import subprocess

        ext_dir = ROOT / 'extensions' / 'axx-vscode'
        pkg_path = ext_dir / 'package.json'
        js_path = ext_dir / 'extension.js'
        readme_path = ext_dir / 'README.md'
        self.assertTrue(pkg_path.exists())
        self.assertTrue(js_path.exists())
        self.assertTrue(readme_path.exists())

        pkg = json.loads(pkg_path.read_text(encoding='utf-8'))
        self.assertEqual(pkg['name'], 'axx-vscode')
        self.assertEqual(pkg['engines']['vscode'], '^1.85.0')
        self.assertEqual(pkg['main'], './extension.js')
        cmd_ids = {c['command'] for c in pkg['contributes']['commands']}
        self.assertEqual(
            cmd_ids,
            {'axx.explainSelection', 'axx.inlineSuggest', 'axx.previewHunks', 'axx.openCodeStudio'},
        )
        props = pkg['contributes']['configuration']['properties']
        self.assertIn('axx.baseUrl', props)
        self.assertEqual(props['axx.baseUrl']['default'], 'http://127.0.0.1:8765')
        self.assertIn('axx.bearerToken', props)

        js_text = js_path.read_text(encoding='utf-8')
        for endpoint in ('/axx-api/code/v1/fim-suggest', '/axx-api/code/v1/hunk-preview', '/axx-api/code/v1/context/build'):
            self.assertIn(endpoint, js_text)
        self.assertIn('Authorization: `Bearer ${token}`', js_text)
        self.assertIn('modal: true', js_text)

        node_exe = shutil.which('node')
        if node_exe:
            kw = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
            proc = subprocess.run([node_exe, '--check', str(js_path)], capture_output=True, text=True, timeout=5, check=False, **kw)
            self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == '__main__':
    unittest.main()
