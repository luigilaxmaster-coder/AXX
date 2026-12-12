"""End-to-end integration tests wiring KnowledgeFabric, CreativeStudio, ScientificSolvers,
Win32ClipboardListener, Video/Translate/Arbitration Maturity methods, NexusCognitiveRuntime,
EvolutionHTTP endpoints, and chat_tools under EvolutionHttpRuntime."""
from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

import numpy as np

os.environ.setdefault('NO_PROXY', '127.0.0.1,localhost')
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.chat_store import ChatStore
from backend.connect import chat_tools
from backend.server import AxxBridgeHandler, ThreadedHTTPServer

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None


class FinalWiredIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.work = Path(self.tmp.name)
        db_file = self.work / 'wired.db'
        self.chats = ChatStore(db_file)
        self.executor = ActionExecutor(db_file, workspace_root=self.work / 'artifacts')
        self.commands = CommandService(self.executor)
        self.rt = EvolutionHttpRuntime(db_file, storage_dir=self.work / 'evo', chat_store=self.chats,
                                       action_executor=self.executor, command_service=self.commands)
        handler_cls = type('WiredHandler', (AxxBridgeHandler,), {'chats': self.chats})
        self.server = ThreadedHTTPServer(('127.0.0.1', 0), handler_cls)
        self.server.evolution_runtime = self.rt
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.rt.close()
        self.commands.close()
        self.executor.close()
        self.chats.close()
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        headers = {
            'Host': f'127.0.0.1:{self.port}',
            'Authorization': f'Bearer {self.server.host_token}',
            'Content-Type': 'application/json',
        }
        raw = json.dumps(body).encode('utf-8') if body is not None else None
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        try:
            conn.request(method, path, body=raw, headers=headers)
            resp = conn.getresponse()
            data = json.loads(resp.read().decode('utf-8'))
            return resp.status, data
        finally:
            conn.close()

    def test_http_routes_for_knowledge_creative_solvers_clipboard_and_maturity(self) -> None:
        # 1. Knowledge Fabric index, search, graph, stats, and scope revocation
        st, idx_res = self._req('POST', '/axx-api/agents/v1/nexus/knowledge/index', {
            'doc_id': 'doc-kf-1',
            'source_kind': 'document',
            'source_ref': 'docs/turbine_spec.md',
            'content': 'TurbineRouter uses RotorBlade cooling channel and coolant pump Alpha-7.',
            'project_id': 'proj-1',
            'scope': 'eng',
            'title': 'Turbine Cooling Spec',
        })
        self.assertEqual(st, 200, idx_res)
        self.assertGreaterEqual(idx_res['chunk_count'], 1)

        st, s_res = self._req('GET', '/axx-api/agents/v1/nexus/knowledge/search?q=RotorBlade&project_id=proj-1')
        self.assertEqual(st, 200, s_res)
        self.assertEqual(len(s_res['hits']), 1)

        st, g_res = self._req('GET', '/axx-api/agents/v1/nexus/knowledge/graph?q=TurbineRouter&project_id=proj-1')
        self.assertEqual(st, 200, g_res)
        self.assertGreaterEqual(len(g_res['related_documents']), 1)

        st, st_res = self._req('GET', '/axx-api/agents/v1/nexus/knowledge/stats?project_id=proj-1')
        self.assertEqual(st, 200)
        self.assertGreaterEqual(st_res['documents'], 1)

        st, rev_res = self._req('POST', '/axx-api/agents/v1/nexus/knowledge/revoke', {
            'scope': 'eng',
            'project_id': 'proj-1',
            'reason': 'revoke_test',
        })
        self.assertEqual(st, 200, rev_res)
        st, post_rev_search = self._req('POST', '/axx-api/agents/v1/nexus/knowledge/search', {
            'query': 'RotorBlade',
            'project_id': 'proj-1',
        })
        self.assertEqual(st, 200)
        self.assertEqual(post_rev_search['hits'], [])

        # 2. Creative Studio fail-closed guards & approved local PBR artifact readback
        st, unapproved = self._req('POST', '/axx-api/agents/v1/nexus/creative/execute', {
            'action': 'texture_map',
            'params': {'material': 'brushed_metal', 'approved': False},
        })
        self.assertEqual(st, 403, unapproved)
        self.assertEqual(unapproved['error']['code'], 'APPROVAL_REQUIRED')

        st, paid_denied = self._req('POST', '/axx-api/agents/v1/nexus/creative/execute', {
            'action': 'image_generate',
            'params': {'prompt': 'turbine concept', 'approved': True, 'allow_paid': False},
        })
        self.assertEqual(st, 403, paid_denied)
        self.assertEqual(paid_denied['error']['code'], 'PAYMENT_APPROVAL_REQUIRED')

        st, tex = self._req('POST', '/axx-api/agents/v1/nexus/creative/execute', {
            'operation_id': 'creative-http-authority-1',
            'action': 'texture_map',
            'params': {'material': 'brushed_metal', 'size': 64, 'output_stem': 'http_metal', 'approved': True},
        })
        self.assertEqual(st, 200, tex)
        self.assertEqual(tex['status'], 'completed')
        self.assertIn('albedo', tex['maps'])
        self.assertIn('sha256', tex['maps']['albedo'])
        self.assertEqual(tex['command_receipt']['command_id'], 'axx.creative.execute')
        self.assertTrue(tex['command_receipt']['postconditions_passed'])
        Path(tex['maps']['albedo']['path']).write_bytes(b'tampered')
        st, creative_replay = self._req('POST', '/axx-api/agents/v1/nexus/creative/execute', {
            'operation_id': 'creative-http-authority-1',
            'action': 'texture_map',
            'params': {'material': 'brushed_metal', 'size': 64, 'output_stem': 'http_metal', 'approved': True},
        })
        self.assertEqual(st, 409, creative_replay)
        self.assertEqual(creative_replay['command_receipt']['state'], 'unknown')
        self.assertTrue(creative_replay['command_receipt']['evidence']['reconciliation_required'])
        st, arts = self._req('GET', '/axx-api/agents/v1/nexus/creative/artifacts?modality=texture_map')
        self.assertEqual(st, 200, arts)
        self.assertGreaterEqual(len(arts['artifacts']), 3)

        # 3. Scientific solvers under /axx-api/spatial/v2/simulate (requires magic_scene_v2 flag)
        st, flags_res = self._req('GET', '/axx-api/agents/v1/flags')
        self.assertEqual(st, 200)
        magic_flag = next(f for f in flags_res['flags'] if f['flag_id'] == 'magic_scene_v2')
        if not magic_flag['enabled']:
            st, fset = self._req('POST', '/axx-api/agents/v1/flags/set', {
                'flag_id': 'magic_scene_v2',
                'enabled': True,
                'expected_revision': magic_flag['revision'],
            })
            self.assertEqual(st, 200, fset)

        st, fem_res = self._req('POST', '/axx-api/spatial/v2/simulate', {
            'discipline': 'fem_static_linear',
            'require_engineering_verified': True,
            'params': {
                'nodes': [[0.0, 0.0], [1.0, 0.0], [0.5, 0.8]],
                'elements': [
                    {'n1': 0, 'n2': 1, 'area_m2': 1e-4, 'E_pa': 2.0e11},
                    {'n1': 0, 'n2': 2, 'area_m2': 1e-4, 'E_pa': 2.0e11},
                    {'n1': 1, 'n2': 2, 'area_m2': 1e-4, 'E_pa': 2.0e11},
                ],
                'loads': {2: [0.0, -1000.0]},
                'supports': [(0, True, True), (1, False, True)],
            },
        })
        self.assertEqual(st, 200, fem_res)
        self.assertTrue(fem_res['is_engineering_verified'])

        # Kinematic mislabeled as engineering-verified must fail closed with 422
        st, mismatch = self._req('POST', '/axx-api/spatial/v2/simulate', {
            'discipline': 'kinematic_ideal',
            'require_engineering_verified': True,
            'params': {'link_lengths_m': [1.0, 0.5], 'joint_angles_rad': [0.2, 0.3]},
        })
        self.assertEqual(st, 422, mismatch)
        self.assertEqual(mismatch['error']['code'], 'SimulationContractError')

        # 4. Clipboard listener opt-in & purge lifecycle
        st, cl_status = self._req('GET', '/axx-api/agents/v1/nexus/maturity/clipboard/listener/status')
        self.assertEqual(st, 200)
        self.assertFalse(cl_status['opt_in'])
        st, cl_deny = self._req('POST', '/axx-api/agents/v1/nexus/maturity/clipboard/listener/start', {'opt_in': False})
        self.assertEqual(st, 403, cl_deny)
        st, cl_purge = self._req('POST', '/axx-api/agents/v1/nexus/maturity/clipboard/listener/purge', {})
        self.assertEqual(st, 200, cl_purge)

        # 5. Maturity HTTP endpoints: translate-diff, attention/arbitrate, video-analyze
        st, tr = self._req('POST', '/axx-api/agents/v1/nexus/maturity/translate-diff', {
            'source_text': 'API Alpha_7 uses 42.5% capacity under SLA-99.',
            'revised_text': 'La API Alpha_7 usa 42.5% de capacidad bajo SLA-99.',
        })
        self.assertEqual(st, 200, tr)
        self.assertTrue(tr['all_entities_preserved'])

        st, arb = self._req('POST', '/axx-api/agents/v1/nexus/maturity/attention/arbitrate', {
            'max_inferences_per_sec': 1.0,
            'window_seconds': 1.0,
            'stimuli': [
                {'source': 'password_manager', 'urgency': 1.0, 'relevance': 1.0},
                {'source': 'terminal', 'urgency': 0.9, 'relevance': 0.8, 'payload': {'msg': 'build failed'}},
                {'source': 'idle', 'urgency': 0.2, 'relevance': 0.2},
            ],
        })
        self.assertEqual(st, 200, arb)
        self.assertFalse(arb['per_frame_llm_inference'])
        self.assertEqual(len(arb['accepted']), 1)

        if cv2 is not None:
            vid_path = self.work / 'evo' / 'sample.avi'
            vid_path.parent.mkdir(parents=True, exist_ok=True)
            writer = cv2.VideoWriter(str(vid_path), cv2.VideoWriter_fourcc(*'MJPG'), 5.0, (64, 64))
            try:
                for i in range(10):
                    frame = np.full((64, 64, 3), 25 + i * 20, dtype=np.uint8)
                    writer.write(frame)
            finally:
                writer.release()
            st, vid_deny = self._req('POST', '/axx-api/agents/v1/nexus/maturity/video-analyze', {
                'video_path': str(vid_path),
                'consent': False,
            })
            self.assertEqual(st, 403, vid_deny)
            st, vid_ok = self._req('POST', '/axx-api/agents/v1/nexus/maturity/video-analyze', {
                'video_path': str(vid_path),
                'sample_interval_s': 0.4,
                'max_frames': 5,
                'consent': True,
            })
            self.assertEqual(st, 200, vid_ok)
            self.assertGreaterEqual(vid_ok['keyframes_sampled'], 2)

    def test_nexus_and_chat_tools_unified_dispatch(self) -> None:
        # Index doc into runtime KnowledgeFabric directly
        self.rt.knowledge_fabric.index_document(
            doc_id='kf-chat-1',
            source_kind='code_studio',
            source_ref='backend/spatial/scientific_solvers.py',
            content='solve_cfd_channel_2d runs 2D laminar Chorin Navier-Stokes projection.',
            project_id='default',
            scope='default',
        )

        # Nexus plan+execute with spatial.simulate + knowledge.fabric + creative.studio
        exec_res = self.rt.nexus.execute(
            instruction='Simulate CFD flow and synthesize PBR material texture after consulting solve_cfd_channel_2d',
            conversation_id='conv-wired',
            mode='command',
            hints={'required_families': ['knowledge.fabric', 'spatial.simulate', 'creative.studio']},
            confirm_sensitive=True,
            context_refs={
                'knowledge.fabric': {'query': 'solve_cfd_channel_2d'},
                'spatial.simulate': {'discipline': 'cfd_incompressible_2d', 'nx': 16, 'ny': 16},
                'creative.studio': {'action': 'texture_map', 'material': 'pcb', 'size': 32, 'output_stem': 'nx_pcb', 'approved': True},
            },
        )
        self.assertEqual(exec_res['status'], 'completed', exec_res)
        by_fam = {v['family']: v for v in exec_res['step_results'].values()}
        self.assertGreaterEqual(len(by_fam['knowledge.fabric']['data']['hybrid_hits']), 1)
        self.assertTrue(by_fam['spatial.simulate']['data']['is_engineering_verified'])
        self.assertTrue(by_fam['creative.studio']['verified'])
        self.assertEqual(by_fam['creative.studio']['data']['status'], 'completed')
        self.assertIn('sha256', by_fam['creative.studio']['data']['maps']['albedo'])

        # Dispatch via OMNIS_CHAT_TOOLS
        tool_map = {k: (v['command_id'], v) for k, v in chat_tools.OMNIS_CHAT_TOOLS.items()}
        r_search = chat_tools.dispatch_single(
            connect=None,
            call={'id': 't1', 'type': 'function', 'function': {'name': 'axx_nexus_search_knowledge', 'arguments': '{"query":"solve_cfd_channel_2d"}'}},
            tools=tool_map,
            request_id='req-wired-1',
            policy={'conversation_id': 'conv-wired'},
            omnis_runtime=self.rt,
        )
        self.assertEqual(r_search['state'], 'succeeded')
        self.assertGreaterEqual(len(r_search['output']['knowledge_fabric_hits']), 1)

        r_sim = chat_tools.dispatch_single(
            connect=None,
            call={'id': 't2', 'type': 'function', 'function': {'name': 'axx_nexus_simulate', 'arguments': json.dumps({
                'discipline': 'educational_approximation',
                'params': {'concept': 'reynolds_estimate', 'inputs': {'density_kg_m3': 1.2, 'velocity_ms': 0.2, 'characteristic_length_m': 0.05, 'dynamic_viscosity_pa_s': 1.8e-5}},
            })}},
            tools=tool_map,
            request_id='req-wired-2',
            policy={'conversation_id': 'conv-wired'},
            omnis_runtime=self.rt,
        )
        self.assertEqual(r_sim['state'], 'succeeded')
        self.assertFalse(r_sim['output']['is_engineering_verified'])

        r_cre = chat_tools.dispatch_single(
            connect=None,
            call={'id': 't3', 'type': 'function', 'function': {'name': 'axx_nexus_creative', 'arguments': '{"action":"list_artifacts"}'}},
            tools=tool_map,
            request_id='req-wired-3',
            policy={'conversation_id': 'conv-wired'},
            omnis_runtime=self.rt,
        )
        self.assertEqual(r_cre['state'], 'succeeded')
        self.assertGreaterEqual(len(r_cre['output']['artifacts']), 3)

    def test_f050_chat_endpoint_auto_verification_hook(self) -> None:
        st, chat_res = self._req('POST', '/axx-api/chat', {
            'request_id': 'req-f050-auto',
            'selection_mode': 'tier',
            'subsystem': 'chat',
            'tier_override': 'REFLEX',
            'messages': [{'role': 'user', 'content': 'Estado del modo local'}],
        })
        self.assertEqual(st, 200, chat_res)
        self.assertIn('axx_auto_verification', chat_res)
        self.assertTrue(chat_res['axx_auto_verification']['verification_performed'])
        self.assertFalse(chat_res['axx_auto_verification']['auto_verified'])
        self.assertTrue(chat_res['axx_auto_verification']['requires_user_review'])


if __name__ == '__main__':
    unittest.main()
