import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.actions.executor import ActionExecutor
from backend.commands import CommandService, ApprovalRequired
from backend.action_learning import ActionLearning


class Model:
    calls = 0
    def __init__(self, answer): self.answer = answer
    def route(self, request):
        self.calls += 1
        return {'ok': True, 'message': {'content': json.dumps(self.answer)},'route':{'upstream_attempts':1,'attempt_budget_used':1}}


class ActionLearningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.executor = ActionExecutor(self.root / 'state.db', self.root / 'artifacts')
        self.commands = CommandService(self.executor)
        self.model = Model({'title': 'Estado local', 'steps': [{'command_id': 'axx.system.telemetry', 'inputs': {}}]})
        self.learning = ActionLearning(self.commands, self.model)
        self.commands.learning = self.learning

    def tearDown(self):
        self.learning.close(); self.commands.close(); self.executor.close(); self.temp.cleanup()

    def test_chat_origin_is_durable_and_cannot_be_rebound(self):
        plan=self.learning.propose('prepara un diagnóstico', operation_id='chat-plan', conversation_id='chat-a')
        self.assertEqual(self.learning.get(plan['operation_id'])['conversation_id'],'chat-a')
        self.assertEqual(plan['state'],'awaiting_approval')
        with self.assertRaises(ValueError):
            self.learning.propose('prepara un diagnóstico', operation_id='chat-plan', conversation_id='chat-b')

    def test_api_plan_without_chat_uses_valid_stable_inference_identity(self):
        original=self.model.route;requests=[]
        def checked(request):
            requests.append(request)
            self.assertIsInstance(request['conversation_id'],str)
            self.assertTrue(1<=len(request['conversation_id'])<=128)
            return original(request)
        self.model.route=checked
        plan=self.learning.propose('prepara un diagnóstico',operation_id='api-plan')
        self.assertEqual(plan['state'],'awaiting_approval')
        self.assertEqual(requests[0]['conversation_id'],'api-plan')
        self.assertEqual(self.executor.list_operations(),[])

    def test_external_authorization_is_rechecked_before_each_dispatch(self):
        plan = self.learning.prepare_steps('consulta el estado del equipo',
            [{'command_id': 'axx.system.telemetry', 'inputs': {}}], operation_id='telegram-auth-check')
        checked = []
        def revoked():
            checked.append(True)
            raise ValueError('Telegram permission revoked')
        with patch.object(self.executor, 'execute_action') as dispatch:
            result = self.learning.execute(plan['operation_id'], approved=True, authorization_check=revoked)
        self.assertEqual(checked, [True])
        self.assertEqual(result['state'], 'failed')
        dispatch.assert_not_called()

    def test_model_receives_ordered_clauses_and_cannot_drop_the_suffix(self):
        seen=[];original=self.model.route
        def capture(request):
            seen.append(request);return original(request)
        self.model.route=capture
        plan=self.learning.propose('abre YouTube y busca Faint y abre calculadora')
        self.assertEqual(plan['state'],'needs_input')
        user=json.loads(seen[0]['messages'][-1]['content'])
        self.assertEqual(user['requested_steps'],['abre YouTube','busca Faint','abre calculadora'])
        self.assertEqual(self.model.calls,2)
        self.assertEqual(self.executor.list_operations(),[])

    def test_model_can_correct_an_incomplete_plan_once_before_review(self):
        requests=[]
        def answer(request):
            requests.append(request)
            steps=[{'command_id':'axx.desktop.open_url','inputs':{'url':'https://www.youtube.com/'}}]
            if len(requests)==2: steps.append({'command_id':'axx.desktop.search','inputs':{'engine':'youtube','query':'Faint'}})
            return {'ok':True,'message':{'content':json.dumps({'title':'Abrir y buscar','steps':steps})},'route':{'upstream_attempts':1,'attempt_budget_used':1}}
        self.model.route=answer
        plan=self.learning.propose('abre YouTube y busca Faint')
        self.assertEqual(plan['state'],'awaiting_approval')
        self.assertEqual(len(plan['steps']),2)
        self.assertEqual(plan['model_calls_used'],2)
        self.assertEqual([r['provider_name'] for r in requests],['',''])
        self.assertTrue(all(r['allow_paid'] is False for r in requests))
        self.assertEqual(self.executor.list_operations(),[])

    def test_parameter_contract_reaches_model_and_invalid_path_is_corrected_before_effects(self):
        requests=[]
        def answer(request):
            requests.append(request)
            path=str(self.executor.workspace_root/'training.txt') if len(requests)==1 else 'training.txt'
            return {'ok':True,'message':{'content':json.dumps({'title':'Crear prueba','steps':[
                {'command_id':'axx.artifact.write','inputs':{'path':path,'content':'TRAINING'}}]})},'route':{'upstream_attempts':1,'attempt_budget_used':1}}
        self.model.route=answer
        plan=self.learning.propose('crea un archivo de prueba training.txt con el texto TRAINING')
        self.assertEqual(plan['state'],'awaiting_approval')
        self.assertEqual(plan['steps'][0]['inputs']['path'],'training.txt')
        self.assertEqual(plan['model_calls_used'],2)
        prompt=requests[0]['messages'][0]['content']
        contract=json.loads(requests[0]['messages'][1]['content'])
        command=next(c for c in contract['capabilities'] if c['command_id']=='axx.artifact.write')
        self.assertIn('relativa',command['parameters']['path']['description'])
        self.assertEqual(command['parameters']['path']['maxLength'],240)
        self.assertEqual(command['parameters']['content']['maxBytes'],65536)
        digest=next(c for c in contract['capabilities'] if c['command_id']=='axx.file.sha256')
        self.assertIn('absoluta',digest['parameters']['path']['description'])
        self.assertFalse((self.executor.workspace_root/'training.txt').exists())
        self.assertEqual(self.executor.list_operations(),[])

    def test_cold_application_inventory_timeout_allows_independent_file_planning(self):
        requests = []
        self.model.answer = {'title': 'Crear prueba', 'steps': [
            {'command_id': 'axx.artifact.write', 'inputs': {'path': 'inventory-independent.txt', 'content': 'OK'}}]}
        original = self.model.route
        def capture(request):
            requests.append(request)
            return original(request)
        self.model.route = capture
        with patch('backend.actions.windows_apps.installed_apps', side_effect=subprocess.TimeoutExpired('Get-StartApps', 12)) as inventory:
            plan = self.learning.propose('Crea inventory-independent.txt con el texto OK. No abras aplicaciones.')
        self.assertEqual(plan['state'], 'awaiting_approval', plan)
        self.assertEqual(plan['model_calls_used'], 1)
        self.assertEqual(len(requests), 1)
        inventory.assert_called_once_with()
        context = json.loads(requests[0]['messages'][-1]['content'])
        self.assertEqual(context['installed_applications'], [])
        self.assertEqual(context['previous_action']['installed_applications_inventory'],
                         {'state': 'unavailable', 'reason': 'timeout', 'requires_fresh_observation': True})
        self.assertEqual(plan['steps'], self.model.answer['steps'])
        self.assertFalse((self.executor.workspace_root / 'inventory-independent.txt').exists())
        self.assertEqual(self.executor.list_operations(), [])

    def test_optional_application_inventory_distinguishes_failure_empty_and_unrequested(self):
        for failure in (OSError('PRIVATE OS DETAIL'), ValueError('PRIVATE INVENTORY DETAIL')):
            with self.subTest(error=type(failure).__name__), patch('backend.actions.windows_apps.installed_apps', side_effect=failure):
                context = json.loads(self.learning._prompt('abrir una aplicación', {})[-1]['content'])
                self.assertEqual(context['installed_applications'], [])
                self.assertEqual(context['previous_action']['installed_applications_inventory']['state'], 'unavailable')
                self.assertNotIn('PRIVATE', json.dumps(context))
        with patch('backend.actions.windows_apps.installed_apps', return_value=[]):
            context = json.loads(self.learning._prompt('abrir una aplicación', {})[-1]['content'])
            self.assertEqual(context['previous_action']['installed_applications_inventory'],
                             {'state': 'available', 'returned_count': 0, 'limit': 120})
        with patch('backend.actions.windows_apps.installed_apps') as inventory:
            context = json.loads(self.learning._prompt('crear un archivo', {})[-1]['content'])
            inventory.assert_not_called()
            self.assertEqual(context['previous_action']['installed_applications_inventory'], {'state': 'not_requested'})
        with patch('backend.actions.windows_apps.installed_apps', side_effect=RuntimeError('implementation bug')):
            with self.assertRaisesRegex(RuntimeError, 'implementation bug'):
                self.learning._prompt('abrir una aplicación', {})

    def test_optional_inventory_fallback_never_authorizes_unobserved_application_ids(self):
        with patch('backend.actions.windows_apps.installed_apps', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'Windows no ha detectado'):
                self.learning._validate_steps([{'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': 'unobserved-app'}}])
        self.assertEqual(self.executor.list_operations(), [])

    def test_non_json_model_reply_can_be_repaired_without_executing_a_promise(self):
        requests=[]
        def answer(request):
            requests.append(request)
            content='Voy a hacerlo.' if len(requests)==1 else json.dumps({'title':'Consultar estado','steps':[{'command_id':'axx.system.telemetry','inputs':{}}]})
            return {'ok':True,'message':{'content':content},'route':{'upstream_attempts':1,'attempt_budget_used':1}}
        self.model.route=answer
        plan=self.learning.propose('consulta el estado del equipo')
        self.assertEqual(plan['state'],'awaiting_approval')
        self.assertEqual(plan['model_calls_used'],2)
        self.assertEqual(plan['steps'],[{'command_id':'axx.system.telemetry','inputs':{}}])
        self.assertEqual(self.executor.list_operations(),[])

    def test_invented_final_check_is_repaired_before_creating_the_file(self):
        requests=[]
        def answer(request):
            requests.append(request)
            check={'path':'output','text':'sha256'} if len(requests)==1 else {'path':'training.txt','text':'TRAINING'}
            data={'title':'Crear prueba','goal_spec':{'intent':'Crear prueba','checks':[check]},'steps':[
                {'command_id':'axx.artifact.write','inputs':{'path':'training.txt','content':'TRAINING'}}]}
            return {'ok':True,'message':{'content':json.dumps(data)},'route':{'upstream_attempts':1,'attempt_budget_used':1}}
        self.model.route=answer
        plan=self.learning.propose('crea un archivo de prueba training.txt con el texto TRAINING')
        self.assertEqual(plan['state'],'awaiting_approval',plan)
        self.assertEqual(plan['model_calls_used'],2)
        self.assertEqual(plan['goal_spec']['checks'],[{'path':'training.txt','text':'TRAINING'}])
        self.assertFalse((self.executor.workspace_root/'training.txt').exists())
        done=self.learning.execute(plan['operation_id'],approved=True)
        self.assertEqual(done['state'],'succeeded',done)
        self.assertTrue(done['goal_verification']['passed'])

    def test_inconsistent_literal_final_check_never_executes(self):
        self.model.answer={'title':'Crear prueba','goal_spec':{'intent':'Crear prueba','checks':[{'path':'training.txt','text':'WRONG'}]},'steps':[
            {'command_id':'axx.artifact.write','inputs':{'path':'training.txt','content':'TRAINING'}}]}
        plan=self.learning.propose('crea un archivo de prueba training.txt con el texto TRAINING')
        self.assertEqual(plan['state'],'failed',plan)
        self.assertEqual(plan['model_calls_used'],2)
        self.assertFalse((self.executor.workspace_root/'training.txt').exists())
        self.assertEqual(self.executor.list_operations(),[])

    def test_binding_only_step_accepts_omitted_empty_inputs_and_reads_verified_path(self):
        self.model.answer={'title':'Crear y comprobar','steps':[
            {'command_id':'axx.artifact.write','inputs':{'path':'training.txt','content':'TRAINING'}},
            {'command_id':'axx.file.sha256','bindings':{'path':{'step':0,'path':['output','path']}}}]}
        plan=self.learning.propose('crea training.txt y luego comprueba su hash')
        self.assertEqual(plan['state'],'awaiting_approval',plan)
        self.assertEqual(plan['steps'][1]['inputs'],{})
        done=self.learning.execute(plan['operation_id'],approved=True)
        self.assertEqual(done['state'],'succeeded',done)
        self.assertEqual(done['results'][0]['output']['sha256'],done['results'][1]['output']['files'][0]['sha256'])

    def test_model_plan_writes_real_file_hashes_it_and_learns_only_after_execution(self):
        self.model.answer = {'title': 'Crear y comprobar saludo', 'steps': [
            {'command_id': 'axx.artifact.write', 'inputs': {'path': 'saludo.txt', 'content': 'hola real'}},
            {'command_id': 'axx.file.sha256', 'inputs': {'path': str(self.executor.workspace_root / 'saludo.txt')}}]}
        plan = self.learning.propose('prepara un saludo y comprueba su hash')
        self.assertEqual(plan['state'], 'awaiting_approval', plan)
        self.assertEqual(self.learning.list_actions(), [])
        self.assertFalse((self.executor.workspace_root / 'saludo.txt').exists())
        with self.assertRaises(ApprovalRequired): self.learning.execute(plan['operation_id'])
        result = self.learning.execute(plan['operation_id'], True)
        self.assertEqual(result['state'], 'succeeded', result)
        self.assertEqual((self.executor.workspace_root / 'saludo.txt').read_text(), 'hola real')
        self.assertEqual(result['results'][1]['evidence']['verification'], 'stable_file_sha256')
        self.assertEqual(len(self.learning.list_actions()), 1)
        self.assertEqual(self.commands.resolve('prepara un saludo y comprueba su hash')['match'], 'learned')
        self.assertEqual(self.learning.execute(plan['operation_id'], True)['results'], result['results'])
        self.assertEqual(len(self.executor.list_operations()), 2)

    def test_candidate_requires_approved_revalidation_and_rollback_preserves_verified_evidence(self):
        self.model.answer = {'title': 'Crear y comprobar versión base', 'steps': [
            {'command_id': 'axx.artifact.write', 'inputs': {'path': 'baseline.txt', 'content': 'BASELINE'}},
            {'command_id': 'axx.file.sha256', 'inputs': {'path': str(self.executor.workspace_root / 'baseline.txt')}}]}
        plan = self.learning.propose('crea baseline.txt y comprueba el hash')
        self.assertEqual(plan['state'], 'awaiting_approval', plan)
        completed = self.learning.execute(plan['operation_id'], approved=True)
        self.assertEqual(completed['state'], 'succeeded', completed)
        action_id = completed['learned_action_id']
        original = self.learning.skills.get(action_id, 1)
        self.assertTrue(original['effect_verified'])
        self.assertTrue(original['environment_matches'])

        candidate = self.learning.configure(action_id, {
            'version': 1,
            'title': 'Crear candidato cambiado',
            'steps': [{'command_id': 'axx.artifact.write',
                       'inputs': {'path': 'candidate.txt', 'content': 'CANDIDATE'}}],
            'correction': 'Cambio deliberado de contenido para exigir una revalidación.'
        })
        self.assertEqual(candidate['version'], 2)
        self.assertFalse(candidate['effect_verified'])
        self.assertEqual(candidate['status'], 'candidate')
        asked_by_name = self.learning.propose(candidate['title'])
        self.assertEqual((asked_by_name['state'], asked_by_name['steps'][0]['inputs']['path']), ('awaiting_approval', 'candidate.txt'), asked_by_name)
        with self.assertRaises(ApprovalRequired):
            self.learning.execute(asked_by_name['operation_id'])
        self.assertFalse(self.learning.skills.get(action_id, 2)['effect_verified'])
        self.assertEqual(self.learning._candidates(candidate['title'], ''), [])

        holdout = self.learning.prepare_revalidation(
            action_id, 2, {}, project_id='', conversation_id='chat-holdout-v2', operation_id='holdout-v2')
        self.assertEqual(holdout['state'], 'awaiting_approval', holdout)
        with self.assertRaises(ApprovalRequired):
            self.learning.execute(holdout['operation_id'])
        self.assertFalse((self.executor.workspace_root / 'candidate.txt').exists())
        revalidated = self.learning.execute(holdout['operation_id'], approved=True)
        self.assertEqual(revalidated['state'], 'succeeded', revalidated)
        active_candidate = self.learning.skills.get(action_id, 2)
        self.assertTrue(active_candidate['effect_verified'])
        self.assertEqual(active_candidate['status'], 'verified')

        with self.assertRaises(ApprovalRequired):
            self.learning.rollback_verified_version(action_id, 1, expected_current_version=2)
        with self.assertRaisesRegex(ValueError, 'versión actual cambió'):
            self.learning.rollback_verified_version(
                action_id, 1, expected_current_version=1, approved=True)
        operations_before_rollback = len(self.executor.list_operations())
        rolled_back = self.learning.rollback_verified_version(
            action_id, 1, expected_current_version=2, approved=True)
        self.assertEqual(rolled_back['version'], 3)
        self.assertEqual(rolled_back['templates'], original['templates'])
        self.assertTrue(rolled_back['effect_verified'])
        self.assertTrue(rolled_back['environment_matches'])
        self.assertEqual(rolled_back['outcome_history'][-1]['inherited_from_version'], 1)
        self.assertEqual(self.learning.skills.get(action_id, 1)['templates'], original['templates'])
        self.assertTrue(self.learning.skills.get(action_id, 1)['effect_verified'])
        self.assertEqual(len(self.executor.list_operations()), operations_before_rollback)

    def test_learned_action_persists_and_repeats_without_a_model_call(self):
        plan = self.learning.propose('prepara un diagnóstico')
        self.assertEqual(self.learning.execute(plan['operation_id'], True)['state'], 'succeeded')
        self.learning.close()
        self.learning = ActionLearning(self.commands, self.model)
        self.commands.learning = self.learning
        repeat = self.learning.propose('prepara un diagnóstico')
        self.assertEqual(repeat['model_calls_used'], 0)
        self.assertEqual(self.model.calls, 1)
        self.assertEqual(self.learning.execute(repeat['operation_id'], True)['state'], 'succeeded')
        saved = self.learning.list_actions()[0]
        for phrase in (saved['id'], saved['title']):
            repeated = self.learning.propose(phrase)
            self.assertEqual(self.learning.execute(repeated['operation_id'], True)['state'], 'succeeded')
        self.assertEqual(len(self.learning.list_actions()), 1)
        self.assertEqual(self.model.calls, 1)

    def test_new_literal_content_is_not_replaced_by_a_case_folded_memory(self):
        plan = self.learning.propose('prepara Hola')
        self.assertEqual(self.learning.execute(plan['operation_id'], True)['state'], 'succeeded')
        self.assertIsNone(self.learning.find('prepara hola'))

    def test_local_cancel_remains_effective_if_provider_cancel_fails(self):
        plan = self.learning.propose('prepara diagnóstico cancelable')
        with patch.object(self.model, 'cancel', side_effect=RuntimeError('offline'), create=True):
            self.assertEqual(self.learning.cancel(plan['operation_id'])['state'], 'cancelled')
        self.assertEqual(self.learning.execute(plan['operation_id'], True)['state'], 'cancelled')
        self.assertEqual(self.executor.list_operations(), [])

    def test_model_cannot_invent_tools_run_shell_or_claim_evidence(self):
        for answer in (
            {'title': 'Fake', 'steps': [{'command_id': 'desktop_click_anything', 'inputs': {}}]},
            {'title': 'Shell', 'steps': [{'command_id': 'axx.shell.powershell', 'inputs': {'script': 'Write-Output NO'}}]},
            {'title': 'Claim', 'steps': [], 'state': 'succeeded'},
            {'title': 'Invalid', 'steps': [{'command_id': 'axx.artifact.write', 'inputs': {'path': '../escape', 'content': 'x'}}]},
        ):
            self.model.answer = answer
            plan = self.learning.propose('prepara algo nuevo')
            self.assertEqual(plan['state'], 'failed', plan)
        self.assertEqual(self.executor.list_operations(), [])
        self.assertEqual(self.learning.list_actions(), [])

    @unittest.skipUnless(os.name == 'nt','Executes the Windows command interpreter')
    def test_model_generated_cmd_requires_explicit_terminal_request_and_fresh_approval(self):
        self.model.answer = {'title': 'Ver estado', 'steps': [{'command_id': 'axx.shell.cmd',
                             'inputs': {'script': 'echo AXX_MODEL_CMD_OK'}}]}
        self.assertEqual(self.learning.propose('ver estado del sistema')['state'], 'failed')
        plan = self.learning.propose('usa CMD para ver el estado del sistema')
        self.assertEqual(plan['state'], 'awaiting_approval', plan)
        self.assertEqual(plan['steps'][0]['inputs']['script'], 'echo AXX_MODEL_CMD_OK')
        self.assertEqual(self.executor.list_operations(), [])
        with self.assertRaises(ApprovalRequired): self.learning.execute(plan['operation_id'])
        self.assertEqual(self.executor.list_operations(), [])
        result = self.learning.execute(plan['operation_id'], approved=True)
        self.assertEqual(result['state'], 'succeeded', result)
        self.assertIn('AXX_MODEL_CMD_OK', str(result['results'][0]['output']))
        self.assertEqual(self.learning.list_actions(), [])
        self.assertIsNone(result.get('learned_action_id'))
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_terminal_request_never_permits_powershell_or_saved_shell_recipe(self):
        self.model.answer = {'title': 'No permitido', 'steps': [{'command_id': 'axx.shell.powershell',
                             'inputs': {'script': 'Write-Output NO'}}]}
        self.assertEqual(self.learning.propose('usa CMD para ver el estado')['state'], 'failed')
        self.model.answer['steps'][0]['command_id'] = 'axx.shell.cmd'
        self.assertEqual(self.learning.propose('no uses CMD; dame el estado')['state'], 'failed')
        self.assertEqual(self.executor.list_operations(), [])

    def test_failure_stops_later_steps_and_does_not_learn(self):
        self.model.answer = {'title': 'No completar', 'steps': [
            {'command_id': 'axx.file.sha256', 'inputs': {'path': str(self.root / 'missing.txt')}},
            {'command_id': 'axx.artifact.write', 'inputs': {'path': 'unexpected.txt', 'content': 'x'}}]}
        plan = self.learning.propose('prepara una prueba incompleta')
        result = self.learning.execute(plan['operation_id'], True)
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(self.learning.list_actions(), [])
        self.assertFalse((self.executor.workspace_root / 'unexpected.txt').exists())

    def test_cancel_during_model_response_blocks_late_execution(self):
        entered = threading.Event(); release = threading.Event()
        original = self.model.route
        def slow(request):
            entered.set(); release.wait(3); return original(request)
        result = []
        with patch.object(self.model, 'route', side_effect=slow):
            worker = threading.Thread(target=lambda: result.append(self.learning.propose('prepara diagnóstico', 'cancel-model')))
            worker.start(); self.assertTrue(entered.wait(3))
            self.learning.cancel('cancel-model'); release.set(); worker.join(5)
        self.assertEqual(result[0]['state'], 'cancelled')
        self.assertEqual(self.learning.execute('cancel-model', True)['state'], 'cancelled')
        self.assertEqual(self.executor.list_operations(), [])
