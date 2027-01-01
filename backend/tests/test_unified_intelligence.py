"""Tests for UnifiedIntelligencePolicy and the adapter reasoner bridge."""
from __future__ import annotations

import unittest

from backend.live.unified import UnifiedIntelligencePolicy, make_adapter_reasoner


class UnifiedPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = UnifiedIntelligencePolicy()

    def test_reflex_priority_overrides_systemone_and_calls_no_model(self):
        decision = self.policy.decide_task(
            'Abre Chrome', analysis={'executable': True},
            semantic={'kind': 'reflex', 'action': 'open_app'},
            systemone={'ok': True, 'provider': 'laya_http', 'kind': 'quick_decision',
                       'decision': 'delegate_reasoning', 'route': 'auto', 'confidence': 0.99})
        self.assertEqual(decision['route'], 'R0')
        self.assertEqual(decision['engine'], 'reflex')
        self.assertFalse(decision['inference'])
        self.assertTrue(decision['reflex_priority'])
        self.assertTrue(decision['systemone_overridden'])
        self.assertEqual(decision['models_called'], [])
        self.assertFalse(decision['single_model_call'])

    def test_question_or_negation_never_executes_reflex(self):
        decision = self.policy.decide_task(
            'Abre Chrome', analysis={'executable': False},
            semantic=None)
        self.assertEqual(decision['route'], 'R1')
        self.assertEqual(decision['model'], 'deepseek-v4.1-flash:1214')
        self.assertTrue(decision['inference'])
        self.assertEqual(decision['models_called'], ['deepseek-v4.1-flash:1214'])

    def test_fast_task_and_complex_reasoning_use_single_distinct_model(self):
        fast = self.policy.decide_task('Resume este correo', task='writing')
        self.assertEqual(fast['route'], 'R1')
        self.assertEqual(fast['model'], 'deepseek-v4.1-flash:1214')
        self.assertEqual(fast['models_called'], ['deepseek-v4.1-flash:1214'])
        self.assertEqual(fast['engine'], 'ollama_cloud')

        complex_decision = self.policy.decide_task('Planifica una arquitectura y analiza riesgos')
        self.assertEqual(complex_decision['route'], 'R2')
        self.assertEqual(complex_decision['model'], 'mimo-v2.6-pro')
        self.assertEqual(complex_decision['models_called'], ['mimo-v2.6-pro'])
        self.assertTrue(complex_decision['single_model_call'])

    def test_vision_route_uses_r3(self):
        decision = self.policy.decide_task('¿Qué hay en pantalla?', needs_vision=True)
        self.assertEqual(decision['route'], 'R3')
        self.assertEqual(decision['model'], 'gemma4:31b')
        self.assertEqual(decision['models_called'], ['gemma4:31b'])

    def test_systemone_review_or_clarify_avoids_generative_call(self):
        for label in ('review', 'clarify', 'do_not_act'):
            with self.subTest(label=label):
                decision = self.policy.decide_task(
                    'eso', systemone={'ok': True, 'provider': 'laya_http', 'kind': 'quick_decision',
                                      'decision': label, 'route': 'auto', 'confidence': 0.95})
                self.assertEqual(decision['route'], 'REVIEW')
                self.assertFalse(decision['inference'])
                self.assertEqual(decision['models_called'], [])
                self.assertEqual(decision['engine'], 'systemone')

    def test_review_decision_precedes_vision_inference(self):
        for label in ('review', 'clarify', 'do_not_act'):
            with self.subTest(label=label):
                decision = self.policy.decide_task(
                    'mira la pantalla', needs_vision=True,
                    systemone={'ok': True, 'kind': 'quick_decision', 'decision': label})
                self.assertEqual(decision['route'], 'REVIEW')
                self.assertFalse(decision['inference'])

    def test_systemone_delegation_hints_map_to_bounded_routes(self):
        fast = self.policy.decide_task(
            'haz esto', systemone={'ok': True, 'provider': 'laya_http', 'kind': 'quick_decision',
                                   'decision': 'delegate_fast', 'route': 'auto', 'confidence': 0.9})
        self.assertEqual(fast['route'], 'R1')
        self.assertEqual(fast['models_called'], ['deepseek-v4.1-flash:1214'])
        deep = self.policy.decide_task(
            'planifica', systemone={'ok': True, 'provider': 'laya_http', 'kind': 'quick_decision',
                                    'decision': 'delegate_reasoning', 'route': 'auto', 'confidence': 0.9})
        self.assertEqual(deep['route'], 'R2')
        self.assertEqual(deep['models_called'], ['mimo-v2.6-pro'])

    def test_advisory_systemone_is_normalized_and_failed_adapter_falls_through(self):
        failed = self.policy.decide_task('resume esto', systemone={'ok': False, 'kind': 'quick_decision'})
        self.assertEqual(failed['route'], 'R1')
        self.assertEqual(failed['advisory_systemone']['provider'], None)
        self.assertFalse(failed['single_model_call'] if failed['route'] == 'R0' else False)
        self.assertTrue(failed['single_model_call'])

    def test_decide_reasoning_never_returns_reflex_or_review_generative(self):
        decision = self.policy.decide_reasoning('planifica el despliegue')
        self.assertEqual(decision['route'], 'R2')
        self.assertEqual(decision['model'], 'mimo-v2.6-pro')
        self.assertEqual(decision['models_called'], ['mimo-v2.6-pro'])
        review = self.policy.decide_reasoning(
            'algo', systemone={'ok': True, 'provider': 'laya_http', 'kind': 'quick_decision',
                               'decision': 'clarify', 'route': 'auto', 'confidence': 0.9})
        self.assertEqual(review['route'], 'REVIEW')
        self.assertFalse(review['inference'])

    def test_describe_declares_roles_and_no_fan_out(self):
        description = self.policy.describe()
        self.assertFalse(description['fan_out'])
        self.assertTrue(description['reflex_priority'])
        self.assertIn('Ollama Cloud', description['roles']['operational_reasoning'])
        self.assertIn('laya-multilingual', description['roles']['system_one_classifier'])


class FakeAdapter:
    def __init__(self, response=None, *, fail=False, config=None):
        self.response = response
        self.fail = fail
        self.calls = []
        self.config = config if config is not None else {
            'providers': [{'name': 'ollama-cloud', 'kind': 'ollama_cloud', 'enabled': True,
                           'model': 'deepseek-v4.1-flash:1214'}]}

    def route(self, envelope, **kwargs):
        self.calls.append((envelope, kwargs))
        if self.fail:
            raise RuntimeError('boom')
        if self.response is not None:
            return self.response
        return {'ok': True, 'message': {'role': 'assistant', 'content': 'Respuesta operativa breve.'},
                'usage': {'input_tokens': 42, 'output_tokens': 9},
                'route': {'provider_name': 'ollama-cloud', 'model': envelope.get('model')}}


class ReasonerBridgeTests(unittest.TestCase):
    def test_reasoner_calls_only_policy_selected_model_and_preserves_usage(self):
        policy = UnifiedIntelligencePolicy()
        adapter = FakeAdapter()
        reasoner = make_adapter_reasoner(adapter, policy)
        decision = policy.decide_task('planifica y analiza el riesgo', task='plan')
        result = reasoner('planifica y analiza el riesgo', decision,
                          {'live_session_id': 'live-1', 'conversation_id': 'c1', 'intent_revision': 3})
        self.assertTrue(result['ok'])
        self.assertEqual(result['route'], 'R2')
        self.assertEqual(result['model'], 'mimo-v2.6-pro')
        self.assertEqual(result['engine'], 'ollama_cloud')
        self.assertEqual(result['text'], 'Respuesta operativa breve.')
        self.assertEqual(result['tokens_in'], 42)
        self.assertEqual(result['tokens_out'], 9)
        self.assertEqual(len(adapter.calls), 1)
        envelope, kwargs = adapter.calls[0]
        self.assertEqual(envelope['provider_name'], 'ollama-cloud')
        self.assertEqual(envelope['model'], 'mimo-v2.6-pro')
        self.assertEqual(envelope['selection_mode'], 'manual')
        self.assertEqual(kwargs['budget_context']['subsystem'], 'live_native')
        self.assertFalse(policy.decide_task('x')['models_called'] == ['a', 'b'])

    def test_reasoner_prefers_provider_declaring_model_or_with_capabilities(self):
        adapter = FakeAdapter(config={'providers': [
            {'name': 'generic-cloud', 'kind': 'ollama_cloud', 'enabled': True,
             'model': 'gemma4:31b', 'capabilities': ['text']},
            {'name': 'axx1.1', 'kind': 'ollama_cloud', 'enabled': True,
             'model': 'deepseek-v4.1-flash:1214', 'capabilities': ['text', 'vision', 'tools']},
        ]})
        policy = UnifiedIntelligencePolicy()
        reasoner = make_adapter_reasoner(adapter, policy)
        fast = reasoner('resume esto', policy.decide_task('resume esto'), {})
        self.assertTrue(fast['ok'])
        self.assertEqual(adapter.calls[-1][0]['provider_name'], 'axx1.1')
        self.assertEqual(adapter.calls[-1][0]['model'], 'deepseek-v4.1-flash:1214')
        plan = reasoner('planifica y analiza el riesgo', policy.decide_task('x', task='plan'), {})
        self.assertTrue(plan['ok'])
        self.assertEqual(plan['route'], 'R2')
        self.assertEqual(adapter.calls[-1][0]['provider_name'], 'axx1.1')
        self.assertEqual(adapter.calls[-1][0]['model'], 'mimo-v2.6-pro')
        self.assertEqual(len(adapter.calls), 2)

    def test_missing_ollama_cloud_provider_blocks_without_fan_out(self):
        adapter = FakeAdapter(config={'providers': []})
        reasoner = make_adapter_reasoner(adapter)
        decision = UnifiedIntelligencePolicy().decide_task('resume esto')
        result = reasoner('resume esto', decision, {})
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'NO_OLLAMA_CLOUD_PROVIDER')
        self.assertEqual(adapter.calls, [])

    def test_route_review_or_reflex_not_sent_to_adapter(self):
        adapter = FakeAdapter()
        reasoner = make_adapter_reasoner(adapter)
        for decision in ({'route': 'R0', 'model': None, 'engine': 'reflex'},
                         {'route': 'REVIEW', 'model': None, 'engine': 'systemone'}):
            result = reasoner('x', decision, {})
            self.assertFalse(result['ok'])
            self.assertEqual(result['error'], 'ROUTE_NOT_GENERATIVE')
        self.assertEqual(adapter.calls, [])

    def test_internal_type_error_never_retries_without_budget_context(self):
        class TypeErrorAdapter(FakeAdapter):
            def route(self, envelope, **kwargs):
                self.calls.append((envelope, kwargs))
                raise TypeError('internal provider failure after submission')

        adapter = TypeErrorAdapter()
        decision = UnifiedIntelligencePolicy().decide_task('resume esto')
        result = make_adapter_reasoner(adapter)('resume esto', decision)
        self.assertFalse(result['ok'])
        self.assertIn('TypeError', result['error'])
        self.assertEqual(len(adapter.calls), 1)
        self.assertEqual(adapter.calls[0][1]['budget_context']['subsystem'], 'live_native')

    def test_adapter_error_and_empty_response_are_bounded(self):
        decision = UnifiedIntelligencePolicy().decide_task('resume esto')
        failed = make_adapter_reasoner(FakeAdapter(fail=True))('resume esto', decision, {})
        self.assertFalse(failed['ok'])
        self.assertIn('RuntimeError', failed['error'])
        empty = make_adapter_reasoner(FakeAdapter(response={'ok': True, 'message': {'content': '  '}}))(
            'resume esto', decision, {})
        self.assertFalse(empty['ok'])
        self.assertEqual(empty['error'], 'EMPTY_REASONER_RESPONSE')
        denied = make_adapter_reasoner(FakeAdapter(response={'ok': False, 'error': {'code': 'NO_PROVIDER_AVAILABLE'}}))(
            'resume esto', decision, {})
        self.assertFalse(denied['ok'])
        self.assertEqual(denied['error'], 'NO_PROVIDER_AVAILABLE')

    def test_provider_auth_block_does_not_retry_or_fall_back(self):
        policy = UnifiedIntelligencePolicy()
        decision = policy.decide_task('resume esto')
        config = {'providers': [
            {'name': 'AX Connect reserve', 'kind': 'compat', 'enabled': True,
             'model': 'reserve-model'},
            {'name': 'local Ollama', 'kind': 'ollama', 'enabled': True,
             'model': 'local-model'},
            {'name': 'ollama-cloud', 'kind': 'ollama_cloud', 'enabled': True,
             'model': 'deepseek-v4.1-flash:1214'},
        ]}
        for status in (401, 403):
            with self.subTest(status=status):
                adapter = FakeAdapter(config=config, response={
                    'ok': False,
                    'error': {'code': 'UPSTREAM_AUTH', 'upstream_http_status': status,
                              'message': 'provider credential rejected'},
                })
                result = make_adapter_reasoner(adapter, policy)('resume esto', decision, {})
                self.assertFalse(result['ok'])
                self.assertEqual(result['error'], 'BLOCKED_PROVIDER_AUTH')
                self.assertEqual(result['provider_status'], status)
                self.assertEqual(len(adapter.calls), 1)
                self.assertEqual(adapter.calls[0][0]['provider_name'], 'ollama-cloud')

    def test_policy_403_stays_a_policy_block(self):
        policy = UnifiedIntelligencePolicy()
        adapter = FakeAdapter(response={
            'ok': False,
            'error': {'code': 'UPSTREAM_POLICY', 'upstream_http_status': 403,
                      'message': 'provider policy rejected request'},
        })
        result = make_adapter_reasoner(adapter, policy)('resume esto', policy.decide_task('resume esto'), {})
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'UPSTREAM_POLICY')
        self.assertEqual(len(adapter.calls), 1)


class ScriptedAdapter(FakeAdapter):
    def __init__(self, responses, **kwargs):
        super().__init__(**kwargs)
        self.responses = list(responses)

    def route(self, envelope, **kwargs):
        self.calls.append((envelope, kwargs))
        return self.responses.pop(0)


EXHAUSTED = {'ok': False, 'error': {'code': 'NO_PROVIDER_AVAILABLE', 'finish_reason': 'length',
             'message': 'Response message contains neither valid text content nor tool_calls (finish_reason=length)'}}
ANSWER = {'ok': True, 'message': {'role': 'assistant', 'content': 'Plan listo.'},
          'usage': {'input_tokens': 50, 'output_tokens': 1800}}


class ReasonerLengthRetryTests(unittest.TestCase):
    def setUp(self):
        self.policy = UnifiedIntelligencePolicy()

    def test_r2_thinking_exhaustion_retries_once_with_bounded_budget(self):
        adapter = ScriptedAdapter([EXHAUSTED, ANSWER])
        result = make_adapter_reasoner(adapter, self.policy)('planifica', self.policy.decide_task('x', task='plan'), {})
        self.assertTrue(result['ok'])
        self.assertEqual(result['text'], 'Plan listo.')
        self.assertEqual([c[0]['generation']['max_tokens'] for c in adapter.calls], [512, 4096])
        self.assertEqual(result['length_retry'], {'from_max_tokens': 512, 'to_max_tokens': 4096})
        self.assertTrue(all(c[1]['budget_context']['subsystem'] == 'live_native' for c in adapter.calls))

    def test_retry_happens_at_most_once(self):
        adapter = ScriptedAdapter([EXHAUSTED, EXHAUSTED])
        result = make_adapter_reasoner(adapter, self.policy)('planifica', self.policy.decide_task('x', task='plan'), {})
        self.assertFalse(result['ok'])
        self.assertEqual(len(adapter.calls), 2)

    def test_other_failures_do_not_retry(self):
        denied = {'ok': False, 'error': {'code': 'POLICY_BLOCKED', 'message': 'HTTP 402'}}
        adapter = ScriptedAdapter([denied])
        result = make_adapter_reasoner(adapter, self.policy)('planifica', self.policy.decide_task('x', task='plan'), {})
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'POLICY_BLOCKED')
        self.assertEqual(len(adapter.calls), 1)

    def test_fast_route_uses_smaller_retry_budget(self):
        adapter = ScriptedAdapter([EXHAUSTED, ANSWER])
        result = make_adapter_reasoner(adapter, self.policy)('resume esto', self.policy.decide_task('resume esto'), {})
        self.assertTrue(result['ok'])
        self.assertEqual([c[0]['generation']['max_tokens'] for c in adapter.calls], [384, 2048])


if __name__ == '__main__':
    unittest.main()
