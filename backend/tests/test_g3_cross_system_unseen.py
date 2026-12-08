"""G3 cross-system unseen workflow integration test (Chat/Orchestrator + Code Studio + Spatial/Magic Pen + Artifact/Command readback)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from backend.spatial.scene_document import import_presentation_plan_v1
from backend.tests.test_acts_inference import _Server, act_spec


def _unseen_git_repo(root: Path) -> Path:
    repo = root / 'unseen_repo'
    repo.mkdir()
    subprocess.run(['git', 'init'], cwd=repo, check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.email', 'g3@example.com'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 'G3 Fixture'], cwd=repo, check=True)
    (repo / 'sensor_fusion.py').write_text('def calibrate(v):\n    return v * 1.0\n', encoding='utf-8')
    subprocess.run(['git', 'add', '.'], cwd=repo, check=True)
    subprocess.run(['git', 'commit', '-m', 'init unseen repo'], cwd=repo, check=True, capture_output=True)
    return repo


class G3CrossSystemUnseenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        self.srv = _Server(self.root, [])
        for flag in ('agent_profiles_v1', 'team_chat_v1', 'code_studio_v1', 'magic_scene_v2', 'omnis_core_v1'):
            self.srv.rt.flags.set_flag(flag, True, reason='g3 unseen cross-system fixture')

    def tearDown(self) -> None:
        self.srv.close()
        self.tmp.cleanup()

    def test_unseen_multi_pillar_mission_with_independent_readback_recovery_and_revocation(self) -> None:
        rt = self.srv.rt
        api = self.srv.api
        conv_id = 'conv-g3-unseen'

        # Acts: lead, dev (author), qa (independent reviewer & verifier).
        for aid, role in (('lead', 'Core'), ('dev', 'Core'), ('qa', 'Core')):
            rt.registry.create_profile(act_spec(
                aid, aid.title(), role, 'fixture-local', 'fixture-model',
                workspace={
                    'runtime': 'none',
                    'foreground_policy': 'deny',
                    'allowed_roots': [str(self.root / 'artifacts'), str(rt.action_executor.workspace_root)],
                },
            ))
        artifacts_dir = Path(rt.action_executor.workspace_root).resolve() / 'g3_artifacts'
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        rt.registry.grant_permission(
            agent_id='dev', grant_id='g-code', tool_id='axx.code',
            resource_pattern='proj-unseen', operation_kinds=['worktree', 'patch'], approval_mode='ask',
        )
        rt.registry.grant_permission(
            agent_id='dev', grant_id='g-files', tool_id='axx.computer',
            resource_pattern=str(artifacts_dir / '*'), operation_kinds=['files'], approval_mode='ask',
        )
        rt.registry.grant_permission(
            agent_id='qa', grant_id='g-qa-files', tool_id='axx.computer',
            resource_pattern=str(artifacts_dir / '*'), operation_kinds=['files'], approval_mode='ask',
        )

        # Pillar 1: Code Studio unseen repo context packet -> isolated worktree patch (main repo untouched).
        repo = _unseen_git_repo(self.root)
        rt.code_projects.register_project('proj-unseen', str(repo))
        code, pkt_resp = api.request('POST', '/axx-api/code/v1/context/build', {
            'project_id': 'proj-unseen',
            'act_id': 'dev',
            'selections': [{'path': 'sensor_fusion.py'}],
        })
        self.assertEqual(code, 200, pkt_resp)
        packet = pkt_resp['context']
        wt = rt.code_git.create_agent_worktree(
            workspace_id='wt-unseen', project_id='proj-unseen', agent_id='dev', task_slug='calibrate',
        )
        proposal = {
            'context_sha256': packet['packet_sha256'],
            'file_edits': [{
                'path': 'sensor_fusion.py',
                'expected_base_sha256': packet['files'][0]['sha256'],
                'hunks': [{'old_text': 'return v * 1.0', 'new_text': 'return v * 1.25'}],
            }],
        }
        code, patch_resp = api.request('POST', '/axx-api/code/v1/worktrees/apply-proposal', {
            'act_id': 'dev',
            'workspace_id': 'wt-unseen',
            'changeset_id': 'cs-unseen-1',
            'context': packet,
            'proposal_text': json.dumps(proposal),
        })
        self.assertEqual(code, 200, patch_resp)
        patched_file = Path(wt['worktree_path']) / 'sensor_fusion.py'
        self.assertIn('1.25', patched_file.read_text(encoding='utf-8'))
        self.assertIn('1.0', (repo / 'sensor_fusion.py').read_text(encoding='utf-8'))
        patched_sha = hashlib.sha256(patched_file.read_bytes()).hexdigest()

        # Pillar 2: Magic Pen Spatial v2 unseen multi-part assembly + asset registration.
        plan = import_presentation_plan_v1({
            'scene': {
                'objects': [
                    {'id': 'gimbal_base', 'shape': 'cylinder', 'size': [2, 0.5, 2], 'position': [0, 0, 0], 'color': '#2b4c7e'},
                    {'id': 'sensor_pod', 'shape': 'box', 'size': [1, 1, 1], 'position': [0, 1.2, 0], 'color': '#49a09d'},
                ],
                'arrows': [{'from': 'gimbal_base', 'to': 'sensor_pod', 'label': 'mount'}],
            },
        }, document_id='unseen-rig', source_id='unseen-capture')
        doc = rt.scenes.create_document(plan)
        gltf_json = json.dumps({'asset': {'version': '2.0'}}).encode('utf-8')
        gltf_json += b' ' * ((-len(gltf_json)) % 4)
        glb_bytes = struct.pack('<IIII', 0x46546C67, 2, 12 + 8 + len(gltf_json), len(gltf_json)) + struct.pack('<I', 0x4E4F534A) + gltf_json
        asset = rt.assets.register_asset(
            asset_id='asset-unseen-rig',
            logical_name='Unseen Sensor Rig',
            raw_bytes=glb_bytes,
            mime_type='model/gltf-binary',
            license_id='MIT',
            asset_source='local_procedural',
        )
        asset_sha = asset['sha256']

        # Pillar 3: Orchestrator + TaskGraph + ActionExecutor + EventHub Outbox across 2 dependent nodes.
        manifest_rel = 'g3_artifacts/g3_release_manifest.json'
        manifest_path = artifacts_dir / 'g3_release_manifest.json'
        manifest_body = json.dumps({
            'project': 'proj-unseen',
            'patched_sha256': patched_sha,
            'spatial_doc_id': doc['document_id'],
            'spatial_revision': doc['revision'],
            'asset_sha256': asset_sha,
        }, sort_keys=True)
        rt.orchestrator.start_run(
            run_id='run-g3-1',
            conversation_id=conv_id,
            lead_agent_id='lead',
            goal_spec={'objective': 'Export unseen cross-pillar release manifest and independently hash-verify'},
            nodes=[
                {
                    'task_id': 't-write-manifest',
                    'agent_id': 'dev',
                    'action_spec': {
                        'tool_name': 'file_artifact_writer',
                        'command_id': 'axx.artifact.write',
                        'inputs': {'path': manifest_rel, 'content': manifest_body},
                    },
                },
                {
                    'task_id': 't-hash-readback',
                    'agent_id': 'qa',
                    'depends_on': ['t-write-manifest'],
                    'action_spec': {
                        'tool_name': 'file_inspection',
                        'command_id': 'axx.file.sha256',
                        'inputs': {'path': str(manifest_path)},
                    },
                },
            ],
        )

        # Node 1: approve, dispatch, verify, complete.
        card1 = rt.orchestrator.request_task_approval(
            conversation_id=conv_id,
            run_id='run-g3-1',
            task_id='t-write-manifest',
            agent_id='dev',
            operation_id='op-g3-write',
            tool_name='file_artifact_writer',
            risk_class='write',
            parameters={'path': manifest_rel, 'content': manifest_body},
            delivery_mode='background',
        )
        rt.orchestrator.resolve_human_approval(operation_id=card1['operation_id'], approved=True, actor='owner')
        v1_task = rt.orchestrator.dispatch_approved_task(
            't-write-manifest', operation_id='op-g3-write', lease_id='lease-g3-1', delivery_mode='background',
        )
        verdict1 = rt.verifier.verify_task(v1_task, verifier_agent_id='qa')
        self.assertTrue(verdict1['verified'])
        done1 = rt.task_graph.complete_verified_task('t-write-manifest', verifier_evidence=verdict1)
        self.assertEqual(done1['state'], 'completed')

        # Node 2 (depends on Node 1): promote via ready_tasks, approve, dispatch, independent readback.
        ready = rt.task_graph.ready_tasks('run-g3-1')
        self.assertEqual([t['task_id'] for t in ready], ['t-hash-readback'])
        card2 = rt.orchestrator.request_task_approval(
            conversation_id=conv_id,
            run_id='run-g3-1',
            task_id='t-hash-readback',
            agent_id='qa',
            operation_id='op-g3-readback',
            tool_name='file_inspection',
            risk_class='read',
            parameters={'path': str(manifest_path)},
            delivery_mode='background',
        )
        rt.orchestrator.resolve_human_approval(operation_id=card2['operation_id'], approved=True, actor='owner')
        v2_task = rt.orchestrator.dispatch_approved_task(
            't-hash-readback', operation_id='op-g3-readback', lease_id='lease-g3-2', delivery_mode='background',
        )
        verdict2 = rt.verifier.verify_task(v2_task, verifier_agent_id='lead')
        self.assertTrue(verdict2['verified'])
        done2 = rt.task_graph.complete_verified_task('t-hash-readback', verifier_evidence=verdict2)
        self.assertEqual(done2['state'], 'completed')
        expected_manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        self.assertEqual(done2['result']['files'][0]['sha256'], expected_manifest_sha)

        # Causal trace & crash recovery preserve verified prefix without duplicate execution.
        trace = rt.event_hub.export_flight_recorder(conv_id, run_id='run-g3-1')
        self.assertGreaterEqual(trace['event_count'], 4)
        reconciled = rt.task_graph.reconcile_after_crash()
        self.assertEqual(reconciled, {
            'reconciled_unknown': [],
            'requeued_safe': [],
            'completed_from_journal': [],
            'verifying_from_journal': [],
        })
        self.assertEqual(rt.task_graph.get_task('t-write-manifest')['attempt'], 1)
        self.assertEqual(rt.task_graph.get_task('t-hash-readback')['attempt'], 1)

        # Cross-pillar permission revocation blocks both Code Studio and artifact writes.
        second_rel = 'g3_artifacts/second.json'
        rt.orchestrator.start_run(
            run_id='run-g3-2',
            conversation_id=conv_id,
            lead_agent_id='lead',
            goal_spec={'objective': 'Verify revoked file grant blocks new artifact write'},
            nodes=[{
                'task_id': 't-write-second',
                'agent_id': 'dev',
                'action_spec': {
                    'tool_name': 'file_artifact_writer',
                    'command_id': 'axx.artifact.write',
                    'inputs': {'path': second_rel, 'content': '{}'},
                },
            }],
        )
        rt.registry.revoke_permission('dev', 'g-code')
        rt.registry.revoke_permission('dev', 'g-files')
        denied_code, _ = api.request('POST', '/axx-api/code/v1/worktrees/apply-proposal', {
            'act_id': 'dev', 'workspace_id': 'wt-unseen', 'changeset_id': 'cs-unseen-2',
            'context': packet, 'proposal_text': json.dumps(proposal),
        })
        self.assertEqual(denied_code, 403)
        denied_art, _ = api.request('POST', '/axx-api/agents/v1/approvals/request', {
            'conversation_id': conv_id,
            'run_id': 'run-g3-2',
            'task_id': 't-write-second',
            'agent_id': 'dev',
            'operation_id': 'op-g3-write-2',
            'tool_name': 'file_artifact_writer',
            'parameters': {'path': second_rel, 'content': '{}'},
            'delivery_mode': 'background',
        })
        self.assertEqual(denied_art, 403)


if __name__ == '__main__':
    unittest.main()
