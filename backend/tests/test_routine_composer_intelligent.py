"""Tests for Intelligent Routine Composer: free NL compilation, code safety, and file-change dispatch."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.agents.http_api import EvolutionHttpRuntime
from backend.agents.routine_composer import (
    check_file_trigger_and_dispatch,
    compose_routine_draft,
    simulate_routine,
)
from backend.agents.syndicate import authorize_operational_syndicate
from backend.chat_store import ChatStore


class IntelligentRoutineComposerTests(unittest.TestCase):
    def _runtime(self, root: Path):
        db_path = root / 'state.db'
        chats = ChatStore(db_path)
        rt = EvolutionHttpRuntime(db_path=db_path, chat_store=chats)
        rt.flags.set_flag('agent_profiles_v1', True, reason='test')
        rt.flags.set_flag('team_chat_v1', True, reason='test')
        config = {'providers': [{'name': 'ollama-cloud', 'kind': 'ollama_cloud', 'model': 'mimo-v2.6-flash', 'enabled': True}]}
        authorize_operational_syndicate(rt.registry, config, root)
        cid = chats.mutate('create', {'title': 'OMEGA Routine Test'})['id']
        return rt, chats, cid

    def test_free_form_nl_and_router_compilation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rt, chats, cid = self._runtime(root)
            try:
                instruction = (
                    'AXX, conviértelo en una rutina que detecte nuevos materiales, '
                    'actualice el presupuesto, verifique los cálculos y organice una copia del informe automáticamente.'
                )
                # Deterministic NL fallback when no model is called.
                draft = compose_routine_draft(rt, instruction, cid, allow_intelligent=True)
                self.assertEqual(draft['compilation_mode'], 'deterministic_nl')
                routine = draft['routine']
                self.assertFalse(routine['enabled'])
                self.assertTrue(routine['requires_approval'])
                self.assertEqual(routine['trigger_meta']['kind'], 'file_change')
                self.assertGreaterEqual(len(routine['trigger_meta']['task_graph']), 3)
                sim = simulate_routine(rt, routine['routine_id'])
                self.assertEqual(sim['side_effects'], 0)

                # Model Router structured JSON path.
                def mock_model(_msgs):
                    return json.dumps({
                        'trigger_kind': 'file_change',
                        'schedule_spec': 'every:5m',
                        'agent_name': 'FLOW',
                        'team_title': 'Architectural Atelier',
                        'prompt': 'Detectar cambios en materiales_v2.json, actualizar presupuesto y respaldar.',
                        'conditions': {'watch_path': 'materials_v2.json'},
                        'variables': {'contingency': 0.1},
                        'dependencies': [],
                        'capabilities': ['workspace_read'],
                        'budget_usd': 0.4,
                        'task_graph': [
                            {'id': 'n1', 'act': 'FLOW', 'tool': 'axx.computer', 'action': 'Leer materiales_v2.json', 'depends_on': []},
                            {'id': 'n2', 'act': 'LEDGER', 'tool': 'ledger.budget', 'action': 'Recalcular presupuesto', 'depends_on': ['n1']},
                            {'id': 'n3', 'act': 'SENTINEL', 'tool': 'sentinel.verify', 'action': 'Verificar totales', 'depends_on': ['n2']},
                        ],
                    })

                routed = compose_routine_draft(
                    rt,
                    'Cuando cambien los materiales recalcula con el equipo de arquitectura',
                    cid,
                    model_call=mock_model,
                )
                self.assertEqual(routed['compilation_mode'], 'intelligent_router')
                self.assertEqual(len(routed['task_graph']), 3)
            finally:
                rt.close()
                chats.close()

    def test_rejects_arbitrary_code_and_unregistered_tools(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            rt, chats, cid = self._runtime(root)
            try:
                with self.assertRaises(ValueError):
                    compose_routine_draft(rt, 'Cada 5m ejecuta eval(__import__("os").system("whoami"))', cid)
                with self.assertRaises(ValueError):
                    compose_routine_draft(
                        rt,
                        'Detecta nuevos materiales',
                        cid,
                        model_call=lambda _m: json.dumps({
                            'trigger_kind': 'schedule',
                            'agent_name': 'FLOW',
                            'prompt': 'Validar',
                            'task_graph': [{'id': 'x', 'act': 'FLOW', 'tool': 'evil.shell', 'action': 'run', 'depends_on': []}],
                        }),
                    )
            finally:
                rt.close()
                chats.close()

    def test_file_change_dedup_pause_resume_and_restart_recovery(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            watch = root / 'materials.json'
            watch.write_text(json.dumps({'items': [1]}), encoding='utf-8')
            rt, chats, cid = self._runtime(root)
            try:
                draft = compose_routine_draft(
                    rt,
                    'Convierte esto en una rutina que detecte nuevos materiales y actualice el presupuesto',
                    cid,
                )
                rid = draft['routine']['routine_id']
                # Paused initially -> must not dispatch.
                self.assertEqual(check_file_trigger_and_dispatch(rt, rid, watch)['reason'], 'routine_paused')

                rt.routines.resume_routine(rid)
                calls = []
                res1 = check_file_trigger_and_dispatch(
                    rt, rid, watch,
                    executor_fn=lambda r, p, h: calls.append(h) or {'executed': True, 'status': 'completed'},
                )
                self.assertTrue(res1['triggered'])
                # Same hash -> deduplicated.
                res_dup = check_file_trigger_and_dispatch(rt, rid, watch)
                self.assertFalse(res_dup['triggered'])
                self.assertEqual(res_dup['reason'], 'unchanged_sha256')
            finally:
                rt.close()
                chats.close()

            # Reopen after simulated restart -> deduplication & hash persistence remain intact until file changes.
            chats2 = ChatStore(root / 'state.db')
            rt2 = EvolutionHttpRuntime(db_path=root / 'state.db', chat_store=chats2)
            try:
                still_dup = check_file_trigger_and_dispatch(rt2, rid, watch)
                self.assertFalse(still_dup['triggered'])
                self.assertEqual(still_dup['reason'], 'unchanged_sha256')
                # Mutate file with unseen dataset -> triggers cleanly.
                watch.write_text(json.dumps({'items': [1, 2]}), encoding='utf-8')
                res2 = check_file_trigger_and_dispatch(
                    rt2, rid, watch,
                    executor_fn=lambda r, p, h: {'executed': True, 'status': 'completed', 'hash': h},
                )
                self.assertTrue(res2['triggered'])
            finally:
                rt2.close()
                chats2.close()


if __name__ == '__main__':
    unittest.main()
