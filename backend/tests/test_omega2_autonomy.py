import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from backend.agents.http_api import EvolutionHttpRuntime
from backend.inference.adapter import InferenceAdapter


class _FakeTransport:
    def __init__(self, fail_forge: bool = False):
        self.fail_forge = fail_forge
        self.models_seen = []

    def __call__(self, provider, payload, timeout=30.0, **kwargs):
        model = payload['model']
        self.models_seen.append(model)
        user_txt = str(payload['messages'][-1]['content'])
        if 'OK' == user_txt.strip():
            content = 'OK'
        elif 'Diseña DAG' in user_txt or ('[ATLAS]' in user_txt and ('DAG' in user_txt or 'Reglas:' in user_txt or 'Restricciones' in user_txt)):
            content = json.dumps({
                'team_name': 'Equipo OMEGA2',
                'selected_acts': ['ATLAS', 'FORGE', 'PRISM', 'LEDGER', 'SENTINEL'],
                'rationale': 'Parallel execution',
                'nodes': [
                    {'task_id': 'forge', 'act': 'FORGE', 'goal': 'Implementar app', 'depends_on': []},
                    {'task_id': 'prism', 'act': 'PRISM', 'goal': 'Crear CAD 6 piezas', 'depends_on': []},
                    {'task_id': 'ledger', 'act': 'LEDGER', 'goal': 'Verificar presupuesto', 'depends_on': []},
                    {'task_id': 'sentinel', 'act': 'SENTINEL', 'goal': 'Auditar todo', 'depends_on': ['forge', 'prism', 'ledger']},
                ],
            })
        elif 'materials_app.py' in user_txt or 'Fix failing tests' in user_txt:
            if self.fail_forge:
                content = 'def broken(: pass'
            else:
                content = (
                    "import json, sys\nfrom pathlib import Path\n"
                    "def compute_budget(data):\n"
                    "    rate = float(data['contingency_rate'])\n"
                    "    items = []\n"
                    "    sub = 0.0\n"
                    "    for m in data['materials']:\n"
                    "        t = round(float(m['quantity']) * float(m['unit_cost']), 2)\n"
                    "        sub += t\n"
                    "        items.append({'name': m['name'], 'quantity': m['quantity'], 'unit_cost': m['unit_cost'], 'total': t})\n"
                    "    sub = round(sub, 2)\n"
                    "    c = round(sub * rate, 2)\n"
                    "    return {'currency': data.get('currency', 'RD$'), 'taxes_excluded': True, 'contingency_rate': rate,\n"
                    "            'items': items, 'subtotal': sub, 'contingency': c, 'total': round(sub + c, 2)}\n"
                    "def main(argv=None):\n"
                    "    args = sys.argv[1:] if argv is None else argv\n"
                    "    d = json.loads(Path(args[0]).read_text(encoding='utf-8'))\n"
                    "    Path(args[1]).write_text(json.dumps(compute_budget(d)), encoding='utf-8')\n"
                    "if __name__ == '__main__':\n"
                    "    main()\n"
                )
        elif 'PRISM' in user_txt or 'GeometryTask' in user_txt:
            content = json.dumps({
                'task_id': 'cad-o2',
                'units': 'mm',
                'tolerance_mm': 0.5,
                'parts': [
                    {'part_id': f'p{i}', 'name': f'Part {i}', 'kind': 'box',
                     'dimensions': {'width': 1000, 'height': 200, 'depth': 1000},
                     'measured_source': 'documented', 'position': [i * 1100, 0, 100],
                     'rotation': [0, 0, 0], 'material': 'concrete', 'color': '#94a3b8'}
                    for i in range(6)
                ],
            })
        else:
            content = 'Verificación completada correctamente.'
        return {
            'model': model,
            'choices': [{'message': {'role': 'assistant', 'content': content}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 50, 'completion_tokens': 60},
        }


class Omega2AutonomyTests(unittest.TestCase):
    def setUp(self):
        os.environ['AXX_TEST_CLOUD_KEY'] = 'dummy-test-key-123456'

    def _adapter(self, tmp: str, fail_forge: bool = False):
        cfg = {
            'allow_paid': False,
            'providers': [{
                'name': 'axx 11',
                'kind': 'ollama_cloud',
                'base_url': 'https://ollama.com/v1',
                'api_key_env': 'AXX_TEST_CLOUD_KEY',
                'model': 'gemma4:31b',
                'daily_attempt_limit': 1000,
                'enabled': True,
                'free_confirmed': False,
                'billing_allowed': True,
                'capabilities': ['text', 'vision', 'tools'],
            }],
        }
        ad = InferenceAdapter(cfg, state_path=Path(tmp) / 'router.db')
        tr = _FakeTransport(fail_forge=fail_forge)
        ad.router.transport = tr
        return ad, tr

    def test_autonomous_mission_router_sandbox_scheduler_and_post_restart_nexus(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = Path(tmp) / 'state.db'
            ws = Path(tmp) / 'ws'
            ws.mkdir()
            (ws / 'materials_input.json').write_text(json.dumps({
                'currency': 'RD$', 'taxes_excluded': True, 'contingency_rate': 0.10,
                'materials': [{'name': 'A', 'quantity': 5, 'unit_cost': 200}],
            }), encoding='utf-8')

            ad, tr = self._adapter(tmp)
            rt = EvolutionHttpRuntime(db_path=db, storage_dir=Path(tmp) / 'evo', inference_adapter=ad)
            res = rt.missions.start_mission(instruction='Crea app budget, CAD 6 piezas y audita', workspace_root=ws, allow_skill_reuse=False)
            self.assertEqual(res['status'], 'completed', res['result'])
            self.assertIn('mimo-v2.6-pro', tr.models_seen)
            self.assertIn('mimo-v2.6-flash', tr.models_seen)
            self.assertNotIn('kimi-k2.7-code', tr.models_seen)  # only when FORGE's first model fails
            self.assertEqual(res['artifacts']['forge']['provenance'], 'autonomous_cloud')
            self.assertEqual(res['artifacts']['prism']['provenance'], 'autonomous_cloud')

            # Register + validate/promote skill + schedule file watcher
            app_p = res['artifacts']['forge']['path']
            rt.nexus_skills.register_skill(
                skill_id='budget-skill-1', name='Budget Skill', description='Budget calculator',
                keywords=['presupuesto', 'caribe'], input_schema={'type': 'object'},
                output_schema={'type': 'object', 'required': ['subtotal', 'contingency', 'total']},
                script_path=app_p, workspace_root=ws,
            )
            promo = rt.nexus_skills.validate_and_promote('budget-skill-1')
            self.assertEqual(promo['status'], 'active')

            r_rec = rt.routines.register_routine(
                routine_id='flow-o2-watch', agent_id='syndicate-flow', conversation_id='conv-o2-test',
                schedule_spec='every:5m', prompt_text='Recalcula',
                trigger_meta={'kind': 'file_change', 'workspace_root': str(ws), 'watch_path': 'materials_input_v2.json', 'script_path': app_p, 'output_path': str(ws / 'artifacts' / 'budget_v2.json')},
            )
            rt.routines.resume_routine(r_rec['routine_id'])
            rt.close()
            ad.close()

            # Simulate FULL RESTART with new runtime instance
            ad2, _ = self._adapter(tmp)
            rt2 = EvolutionHttpRuntime(db_path=db, storage_dir=Path(tmp) / 'evo', inference_adapter=ad2)
            (ws / 'materials_input_v2.json').write_text(json.dumps({
                'currency': 'RD$', 'taxes_excluded': True, 'contingency_rate': 0.20,
                'materials': [{'name': 'B', 'quantity': 3, 'unit_cost': 500}],
            }), encoding='utf-8')
            rt2.routines.tick_due_routines()
            b2 = json.loads((ws / 'artifacts' / 'budget_v2.json').read_text(encoding='utf-8'))
            self.assertAlmostEqual(b2['total'], 1800.0)
            runs1 = len(rt2.routines.list_runs(r_rec['routine_id']))
            rt2.routines.tick_due_routines()  # Dedup check
            self.assertEqual(len(rt2.routines.list_runs(r_rec['routine_id'])), runs1)

            # Post-restart REFLEX skill recovery (0 LLM calls)
            (ws / 'materials_input_v3.json').write_text(json.dumps({
                'currency': 'RD$', 'taxes_excluded': True, 'contingency_rate': 0.10,
                'materials': [{'name': 'C', 'quantity': 4, 'unit_cost': 250}],
            }), encoding='utf-8')
            m_reused = rt2.missions.start_mission(instruction='Ejecuta presupuesto caribe con v3', workspace_root=ws, allow_skill_reuse=True)
            self.assertEqual(m_reused['status'], 'completed')
            self.assertEqual(m_reused['result']['model_calls'], 0)
            self.assertEqual(m_reused['result']['reused_skill']['skill_id'], 'budget-skill-1')
            rt2.close()
            ad2.close()

    def test_zero_fake_fallback_when_forge_fails(self):
        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ws = Path(tmp) / 'ws_fail'
            ws.mkdir()
            (ws / 'materials_input.json').write_text(json.dumps({'currency': 'RD$', 'contingency_rate': 0.1, 'materials': [{'name': 'A', 'quantity': 1, 'unit_cost': 100}]}), encoding='utf-8')
            ad, _ = self._adapter(tmp, fail_forge=True)
            rt = EvolutionHttpRuntime(db_path=Path(tmp) / 'fail.db', storage_dir=Path(tmp) / 'evo', inference_adapter=ad)
            res = rt.missions.start_mission(instruction='Crea app budget', workspace_root=ws, allow_skill_reuse=False)
            self.assertEqual(res['status'], 'failed')
            rt.close()
            ad.close()

    def test_worker_environment_keeps_ollama_cloud_key_on_model_override(self):
        import os
        from backend.inference.adapter import worker_environment
        cfg = {
            'providers': [
                {'name': 'axx 11', 'kind': 'ollama_cloud', 'enabled': True, 'model': 'gemma4:31b', 'api_key_env': 'TEST_O2_CLOUD_KEY'},
                {'name': 'other', 'kind': 'openai', 'enabled': True, 'model': 'gpt-x', 'api_key_env': 'TEST_O2_OTHER_KEY'},
            ]
        }
        old_c, old_o = os.environ.get('TEST_O2_CLOUD_KEY'), os.environ.get('TEST_O2_OTHER_KEY')
        os.environ['TEST_O2_CLOUD_KEY'] = 'dummy-cloud-val'
        os.environ['TEST_O2_OTHER_KEY'] = 'dummy-other-val'
        try:
            env = worker_environment(cfg, {'selection_mode': 'manual', 'provider_name': 'axx 11', 'model': 'mimo-v2.6-flash'})
            self.assertEqual(env.get('TEST_O2_CLOUD_KEY'), 'dummy-cloud-val')
            self.assertNotIn('TEST_O2_OTHER_KEY', env)
        finally:
            if old_c is None: os.environ.pop('TEST_O2_CLOUD_KEY', None)
            else: os.environ['TEST_O2_CLOUD_KEY'] = old_c
            if old_o is None: os.environ.pop('TEST_O2_OTHER_KEY', None)
            else: os.environ['TEST_O2_OTHER_KEY'] = old_o

    def test_ollama_cloud_router_max_tokens_4096_and_no_cooldown_on_length(self):
        import os
        from backend.inference.router import Router, UpstreamError
        seen_max_tokens = []
        calls = {'n': 0}

        def fake_transport(provider, payload, timeout=10, **kwargs):
            calls['n'] += 1
            seen_max_tokens.append(payload.get('max_tokens'))
            if calls['n'] == 1:
                return {'choices': [{'index': 0, 'finish_reason': 'length', 'message': {'role': 'assistant', 'content': ''}}]}
            return {'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'OK_AFTER_LENGTH'}}],
                    'usage': {'prompt_tokens': 5, 'completion_tokens': 2}}

        cfg = {
            'allow_paid': False,
            'max_attempts': 1,
            'providers': [{
                'name': 'axx-cloud-test',
                'kind': 'ollama_cloud',
                'base_url': 'https://ollama.com/v1',
                'model': 'gemma4:31b',
                'api_key_env': 'TEST_O2_ROUTER_KEY',
                'daily_attempt_limit': 100,
                'capabilities': ['text', 'vision', 'tools'],
                'billing_allowed': True,
                'enabled': True,
            }],
        }
        old_k = os.environ.get('TEST_O2_ROUTER_KEY')
        os.environ['TEST_O2_ROUTER_KEY'] = 'dummy-key'
        try:
            r = Router(cfg, transport=fake_transport)
            with self.assertRaises(UpstreamError):
                r.chat({'selection_mode': 'manual', 'provider_name': 'axx-cloud-test', 'model': 'kimi-k2.7-code',
                        'messages': [{'role': 'user', 'content': 'code'}], 'max_tokens': 3072})
            self.assertEqual(seen_max_tokens[0], 3072)
            # Second call immediately succeeds (no 30s cooldown from finish_reason=length)
            ok = r.chat({'selection_mode': 'manual', 'provider_name': 'axx-cloud-test', 'model': 'deepseek-v4.1-flash',
                         'messages': [{'role': 'user', 'content': 'hi'}], 'max_tokens': 1024})
            self.assertEqual(ok['choices'][0]['message']['content'], 'OK_AFTER_LENGTH')
            r.close()
        finally:
            if old_k is None: os.environ.pop('TEST_O2_ROUTER_KEY', None)
            else: os.environ['TEST_O2_ROUTER_KEY'] = old_k


if __name__ == '__main__':
    unittest.main()
