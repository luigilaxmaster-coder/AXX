"""G1-CAPABILITY-AUTHORITY tests across files, browser, UIA, command and system families."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.actions.tools import get_tool
from backend.tests.test_acts_inference import act_spec
from backend.tests.test_evolution3_full_functional_audit import (
    _HttpTestClient, _start_bound_server, _stop_bound_server,
)


class G1CapabilityAuthorityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.services = _start_bound_server(self.root / 'state.db', self.root)
        self.addCleanup(self._close)
        server, self.chats, _, self.executor, self.commands, _ = self.services
        self.runtime = server.evolution_runtime
        self.client = _HttpTestClient(server.server_port, server.host_token)
        self.runtime.flags.set_flag('team_chat_v1', True, reason='g1 capability authority fixture')
        self.runtime.flags.set_flag('agent_profiles_v1', True, reason='g1 capability authority fixture')

        self.allowed_dir = self.root / 'allowed'
        self.allowed_dir.mkdir()
        self.outside_dir = self.root / 'outside'
        self.outside_dir.mkdir()
        self.sample = self.allowed_dir / 'note.txt'
        self.sample.write_text('hello nexus', encoding='utf-8')
        self.other = self.allowed_dir / 'other.txt'
        self.other.write_text('hello nexus', encoding='utf-8')
        self.outside_file = self.outside_dir / 'secret.txt'
        self.outside_file.write_text('outside', encoding='utf-8')

        self.runtime.registry.create_profile(act_spec(
            'act-ops', 'Ops', 'Core', 'fixture-local', 'fixture-model',
            workspace={
                'runtime': 'none',
                'foreground_policy': 'deny',
                'allowed_roots': [str(self.allowed_dir), str(self.executor.workspace_root)],
            },
        ))

    def _close(self):
        if self.services is not None:
            services, self.services = self.services, None
            _stop_bound_server(*services)

    def _post(self, route, body, status=200):
        actual, payload = self.client.request('POST', f'/axx-api/agents/v1/{route}', body)
        self.assertEqual(actual, status, payload)
        return payload

    def _start_and_approve(self, run_id, task_id, op_id, tool_name, inputs, *, command_id=None, approve_status=200):
        spec = {'tool_name': tool_name, 'inputs': inputs}
        if command_id is not None:
            spec['command_id'] = command_id
        self._post('runs/start', {
            'run_id': run_id,
            'conversation_id': f'conv-{run_id}',
            'lead_agent_id': 'axx-lead',
            'nodes': [{'task_id': task_id, 'agent_id': 'act-ops', 'max_attempts': 1, 'action_spec': spec}],
        })
        resp = self._post('approvals/request', {
            'conversation_id': f'conv-{run_id}',
            'run_id': run_id,
            'task_id': task_id,
            'agent_id': 'act-ops',
            'operation_id': op_id,
            'tool_name': tool_name,
            'parameters': inputs,
        }, status=approve_status)
        if approve_status == 200:
            self._post('approvals/resolve', {'operation_id': op_id, 'approved': True})
        return resp

    def test_files_family_find_inspect_and_bundle_enforce_allowed_roots_and_grants(self):
        # Missing grant blocks file_find at approval time
        self._start_and_approve('run-find-deny', 't-find-deny', 'op-find-deny', 'file_find',
                                {'directory': str(self.allowed_dir), 'pattern': '*.txt'}, approve_status=403)
        self.assertEqual(self.runtime.task_graph.get_task('t-find-deny')['attempt'], 0)

        # Grant files only on allowed_dir and workspace_root
        self.runtime.registry.grant_permission(
            grant_id='g-files-allowed', agent_id='act-ops', tool_id='axx.computer',
            resource_pattern=str(self.allowed_dir / '*'), operation_kinds=['files'],
        )
        self.runtime.registry.grant_permission(
            grant_id='g-files-allowed-dir', agent_id='act-ops', tool_id='axx.computer',
            resource_pattern=str(self.allowed_dir), operation_kinds=['files'],
        )
        self.runtime.registry.grant_permission(
            grant_id='g-files-ws', agent_id='act-ops', tool_id='axx.computer',
            resource_pattern=str(self.executor.workspace_root / '*'), operation_kinds=['files'],
        )

        # Outside root is still blocked even if wildcard pattern were granted
        self._start_and_approve('run-find-out', 't-find-out', 'op-find-out', 'file_find',
                                {'directory': str(self.outside_dir), 'pattern': '*.txt'}, approve_status=403)
        self.assertEqual(self.runtime.task_graph.get_task('t-find-out')['attempt'], 0)

        # Allowed file_find executes once and verifies
        card = self._start_and_approve('run-find-ok', 't-find-ok', 'op-find-ok', 'file_find',
                                       {'directory': str(self.allowed_dir), 'pattern': '*.txt'})['approval']
        self.assertEqual(card['capability_id'], 'axx.file.find')
        done = self._post('runs/execute-task', {'task_id': 't-find-ok', 'operation_id': 'op-find-ok'})['task']
        self.assertEqual((done['state'], done['attempt']), ('completed', 1))
        self.assertEqual(len(done['result']['files']), 2)

        # file_inspection disambiguates axx.file.sha256 vs axx.file.compare
        c1 = self._start_and_approve('run-sha', 't-sha', 'op-sha', 'file_inspection',
                                     {'path': str(self.sample)})['approval']
        self.assertEqual(c1['capability_id'], 'axx.file.sha256')
        r1 = self._post('runs/execute-task', {'task_id': 't-sha', 'operation_id': 'op-sha'})['task']
        self.assertEqual(r1['state'], 'completed')
        self.assertEqual(r1['result']['files'][0]['sha256'], hashlib.sha256(b'hello nexus').hexdigest())

        c2 = self._start_and_approve('run-cmp', 't-cmp', 'op-cmp', 'file_inspection',
                                     {'path': str(self.sample), 'other_path': str(self.other)})['approval']
        self.assertEqual(c2['capability_id'], 'axx.file.compare')
        r2 = self._post('runs/execute-task', {'task_id': 't-cmp', 'operation_id': 'op-cmp'})['task']
        self.assertEqual(r2['state'], 'completed')
        self.assertTrue(r2['result']['equal'])

        # file_bundle validates both source and relative destination under workspace_root
        cb = self._start_and_approve('run-bnd', 't-bnd', 'op-bnd', 'file_bundle', {
            'paths': [str(self.sample)],
            'destination': 'bundle_out',
            'archive_name': 'pack.zip',
        })['approval']
        self.assertEqual(cb['capability_id'], 'axx.file.bundle')
        rb = self._post('runs/execute-task', {'task_id': 't-bnd', 'operation_id': 'op-bnd'})['task']
        self.assertEqual(rb['state'], 'completed')
        self.assertTrue((self.executor.workspace_root / 'bundle_out' / 'pack.zip').is_file())

    def test_commands_and_system_command_families_enforce_distinct_grants(self):
        # No axx.commands grant -> system_telemetry blocked
        self._start_and_approve('run-tel-no', 't-tel-no', 'op-tel-no', 'system_telemetry', {}, approve_status=403)
        self.assertEqual(self.runtime.task_graph.get_task('t-tel-no')['attempt'], 0)

        # Grant axx.commands/read -> system_telemetry succeeds, desktop_powershell still blocked
        self.runtime.registry.grant_permission(
            grant_id='g-cmd-read', agent_id='act-ops', tool_id='axx.commands',
            resource_pattern='*', operation_kinds=['read'],
        )
        ct = self._start_and_approve('run-tel-ok', 't-tel-ok', 'op-tel-ok', 'system_telemetry', {})['approval']
        self.assertEqual(ct['capability_id'], 'axx.system.telemetry')
        rt = self._post('runs/execute-task', {'task_id': 't-tel-ok', 'operation_id': 'op-tel-ok'})['task']
        self.assertEqual((rt['state'], rt['attempt']), ('completed', 1))

        # read grant does NOT authorize desktop_powershell (requires system_command + foreground_policy != deny)
        self._start_and_approve('run-ps-no1', 't-ps-no1', 'op-ps-no1', 'desktop_powershell',
                                {'script': 'Write-Output 1'}, approve_status=403)

        # Grant system_command, but foreground_policy is still 'deny' -> still blocked
        self.runtime.registry.grant_permission(
            grant_id='g-cmd-sys', agent_id='act-ops', tool_id='axx.commands',
            resource_pattern='axx.shell.powershell', operation_kinds=['system_command'],
        )
        self._start_and_approve('run-ps-no2', 't-ps-no2', 'op-ps-no2', 'desktop_powershell',
                                {'script': 'Write-Output 1'}, approve_status=403)

        # Allow foreground_policy='ask', open review, then revoke grant before execute -> attempt 0!
        prof = self.runtime.registry.get_profile('act-ops')
        self.runtime.registry.update_profile(
            'act-ops', {'workspace': prof['workspace'] | {'foreground_policy': 'ask'}}, expected_revision=prof['revision'],
        )
        cp = self._start_and_approve('run-ps-rev', 't-ps-rev', 'op-ps-rev', 'desktop_powershell',
                                     {'script': 'Write-Output 1'})['approval']
        self.assertEqual(cp['capability_id'], 'axx.shell.powershell')
        self.assertEqual(cp['delivery_mode'], 'foreground')
        self.assertTrue(self.runtime.registry.revoke_permission('act-ops', 'g-cmd-sys'))
        self._post('runs/execute-task', {'task_id': 't-ps-rev', 'operation_id': 'op-ps-rev'}, status=403)
        self.assertEqual(self.runtime.task_graph.get_task('t-ps-rev')['attempt'], 0)
        self.assertIsNone(self.executor.get_operation('op-ps-rev'))

    def test_browser_and_uia_families_enforce_runtime_grants_and_image_opt_in(self):
        # browser_tabs requires workspace.runtime in ('browser', 'isolated_vm') AND axx.computer/browser
        self.runtime.registry.grant_permission(
            grant_id='g-br', agent_id='act-ops', tool_id='axx.computer',
            resource_pattern='*', operation_kinds=['browser'],
        )
        self._start_and_approve('run-br-no', 't-br-no', 'op-br-no', 'browser_tabs', {}, approve_status=403)

        prof = self.runtime.registry.get_profile('act-ops')
        self.runtime.registry.update_profile(
            'act-ops', {'workspace': prof['workspace'] | {'runtime': 'browser'}}, expected_revision=prof['revision'],
        )
        cb = self._start_and_approve('run-br-ok', 't-br-ok', 'op-br-ok', 'browser_tabs', {})['approval']
        self.assertEqual(cb['capability_id'], 'axx.browser.tabs')

        # browser_download_pdf also enforces axx.computer/files on destination
        self._start_and_approve('run-dl-no', 't-dl-no', 'op-dl-no', 'browser_download_pdf', {
            'browser_session': 'sess-1', 'tab_id': 'tab-1', 'document_id': 'doc-1',
            'expected_url': 'https://example.com/a', 'link_name': 'Report',
            'download_url': 'https://example.com/a.pdf', 'destination': 'dl.pdf',
        }, approve_status=403)

        # UIA requires axx.computer/uia; computer_ground also requires image_authorized=True
        self._start_and_approve('run-uia-no', 't-uia-no', 'op-uia-no', 'desktop_inspect_window',
                                {'window_id': '0x1', 'pid': 1}, approve_status=403)
        self.runtime.registry.grant_permission(
            grant_id='g-uia', agent_id='act-ops', tool_id='axx.computer',
            resource_pattern='*', operation_kinds=['uia'],
        )
        cu = self._start_and_approve('run-uia-ok', 't-uia-ok', 'op-uia-ok', 'desktop_inspect_window',
                                     {'window_id': '0x1', 'pid': 1})['approval']
        self.assertEqual(cu['capability_id'], 'axx.desktop.window.inspect')

        self._start_and_approve('run-gnd-no', 't-gnd-no', 'op-gnd-no', 'computer_ground', {
            'window_id': 1, 'pid': 1, 'observation_id': 'obs-1', 'goal': 'find',
            'provider_name': 'ollama', 'model': 'llava', 'image_authorized': False,
        }, approve_status=403)

    def test_disabled_catalog_and_expected_contract_mismatch_block_before_effect(self):
        self.runtime.registry.grant_permission(
            grant_id='g-cmd', agent_id='act-ops', tool_id='axx.commands',
            resource_pattern='*', operation_kinds=['read'],
        )
        self._start_and_approve('run-dis', 't-dis', 'op-dis', 'architecture_status', {})
        self.commands.commands['axx.architecture.status']['execution_enabled'] = False
        self._post('runs/execute-task', {'task_id': 't-dis', 'operation_id': 'op-dis'}, status=403)
        self.assertEqual(self.runtime.task_graph.get_task('t-dis')['attempt'], 0)

        # Restore enabled and test ActionExecutor _expected_contract pinning on tool version change
        self.commands.commands['axx.architecture.status']['execution_enabled'] = True
        self._start_and_approve('run-ver', 't-ver', 'op-ver', 'architecture_status', {})
        tool = get_tool('architecture_status')
        with patch.object(tool, 'version', '9.9.9'):
            # Re-review happened with 1.0.0; version mismatch before dispatch rejects before attempt
            self._post('runs/execute-task', {'task_id': 't-ver', 'operation_id': 'op-ver'}, status=403)
        self.assertEqual(self.runtime.task_graph.get_task('t-ver')['attempt'], 0)

        direct = self.executor.execute_action(
            'architecture_status', {}, operation_id='op-direct-mismatch', delivery_mode='background',
            _expected_contract=('architecture_status', '0.0.0', '{}'),
        )
        self.assertEqual((direct['state'], direct['dispatch_status']), ('failed', 'not_attempted'))
        self.assertIsNone(self.executor.get_operation('op-direct-mismatch'))
