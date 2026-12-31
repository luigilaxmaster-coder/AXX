"""Unit/fixture tests for the optional Laya /v1/systemone adapter (no model download)."""
from __future__ import annotations

import json
import unittest

from backend.inference import systemone
from backend.inference.systemone import (
    LayaSystemOne,
    SystemOneError,
    build_questions,
    from_profile,
    validate_endpoint,
)


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds

    def wall(self) -> float:
        return 1700000000.0 + self.t


def reply(choice: str, confidence: float = 0.91, *, kind: str = 'attention', extra_answer: str | None = None,
          extra_confidence: float = 0.88) -> dict:
    if kind == 'attention':
        return {'answers': {'attention': {'choice': choice, 'confidence': confidence},
                            'needs_response': {'choice': extra_answer or 'A', 'confidence': extra_confidence}},
                'routing': {'model': 'multilingual'}}
    if kind == 'intent':
        return {'answers': {'intent': {'choice': choice, 'confidence': confidence},
                            'needs_confirmation': {'choice': extra_answer or 'B', 'confidence': extra_confidence}}}
    if kind == 'backchannel':
        return {'answers': {'backchannel': {'choice': choice, 'confidence': confidence},
                            'intent_after': {'choice': extra_answer or 'continue_working', 'confidence': extra_confidence}}}
    if kind == 'correction':
        return {'answers': {'correction': {'choice': choice, 'confidence': confidence},
                            'is_correction': {'choice': extra_answer or 'A', 'confidence': extra_confidence}}}
    if kind == 'quick_decision':
        return {'answers': {'decision': {'choice': choice, 'confidence': confidence},
                            'is_executable': {'choice': extra_answer or 'A', 'confidence': extra_confidence}}}
    if kind == 'semantic_endpoint':
        return {'answers': {'endpoint': {'choice': choice, 'confidence': confidence},
                            'is_complete': {'choice': extra_answer or ('A' if choice == 'complete' else 'B'),
                                            'confidence': extra_confidence}}}
    if kind == 'stale_context':
        return {'answers': {'context_freshness': {'choice': choice, 'confidence': confidence},
                            'should_abstain': {'choice': extra_answer or ('A' if choice != 'fresh' else 'B'),
                                               'confidence': extra_confidence}}}
    return {'answers': {}}


class SchemaTests(unittest.TestCase):
    def test_all_kinds_have_bounded_spanish_schemas(self):
        for kind in systemone.DECISION_KINDS:
            with self.subTest(kind=kind):
                questions = build_questions(kind)
                self.assertTrue(1 <= len(questions) <= systemone.MAX_QUESTIONS)
                for name, question in questions.items():
                    self.assertIn(question['type'], ('choice', 'score', 'noul'))
                    if question['type'] == 'choice':
                        self.assertLessEqual(len(question['criteria']), 20, name)
                        self.assertTrue(all(isinstance(v, str) and v for v in question['criteria'].values()))
                    self.assertIn('instructions', question)
        with self.assertRaises(SystemOneError):
            build_questions('unknown')

    def test_endpoint_validation_requires_https_off_loopback(self):
        self.assertEqual(validate_endpoint('http://127.0.0.1:8000', '/v1/systemone'),
                         'http://127.0.0.1:8000/v1/systemone')
        self.assertEqual(validate_endpoint('https://laya.example.com/', '/v1/systemone'),
                         'https://laya.example.com/v1/systemone')
        for url in ('http://laya.example.com', 'ftp://127.0.0.1', 'https://user:pass@laya.example.com',
                    'https://laya.example.com?x=1', 'not-a-url'):
            with self.subTest(url=url), self.assertRaises(SystemOneError):
                validate_endpoint(url, '/v1/systemone')
        with self.assertRaises(SystemOneError):
            validate_endpoint('http://127.0.0.1:8000', 'v1/systemone')


class AdapterTests(unittest.TestCase):
    def test_typed_attention_decision_and_usage_without_sensitive_state(self):
        seen = {}

        def transport(url, headers, payload, timeout_s):
            seen['url'] = url
            seen['headers'] = headers
            seen['payload'] = payload
            seen['timeout'] = timeout_s
            return reply('backchannel', 0.93, kind='attention', extra_answer='B')

        clock = FakeClock()
        adapter = LayaSystemOne(transport=transport, clock=clock, wall_clock=clock.wall,
                                api_key_resolver=lambda: 'vault-secret-not-logged')
        result = adapter.evaluate(
            'Ajá, sigue', kind='attention', session_id='s1',
            state={'active_tts': True, 'has_active_operation': True, 'api_key': 'LEAK',
                   'jpeg': 'raw-image', 'ax_roles': ['button', 'edit']})
        self.assertTrue(result['ok'])
        self.assertEqual(result['decision'], 'backchannel')
        self.assertFalse(result['primary']['needs_response'])
        self.assertEqual(result['route'], 'auto')
        self.assertFalse(result['abstain'])
        self.assertEqual(result['queries'], 2)
        self.assertTrue(result['advisory_only'])
        self.assertTrue(result['reflex_priority'])
        self.assertEqual(result['usage']['estimated_cost_usd'], 0.0)
        self.assertEqual(result['usage']['requests'], 1)
        self.assertEqual(seen['url'], 'http://127.0.0.1:8000/v1/systemone')
        self.assertEqual(seen['headers']['Authorization'], 'Bearer vault-secret-not-logged')
        self.assertEqual(seen['timeout'], 0.180)
        state = seen['payload']['state']
        self.assertEqual(state['language'], 'es-DO')
        self.assertNotIn('api_key', state)
        self.assertNotIn('jpeg', state)
        self.assertEqual(state['ax_roles'], ['button', 'edit'])
        self.assertLessEqual(result['state_bytes'], systemone.MAX_STATE_BYTES)
        status = adapter.status()
        self.assertEqual(status['calls'], 1)
        self.assertEqual(status['queries'], 2)
        self.assertNotIn('vault-secret-not-logged', json.dumps(status))
        self.assertNotIn('LEAK', json.dumps(status))

    def test_low_confidence_abstain_and_ambiguous_set_route_to_review(self):
        adapter = LayaSystemOne(transport=lambda *a: reply('B', 0.55, kind='backchannel', extra_answer='cancel_task'),
                                confidence_threshold=0.72)
        low = adapter.evaluate('para', kind='backchannel')
        self.assertTrue(low['ok'])
        self.assertEqual(low['route'], 'review')
        self.assertTrue(low['abstain'])
        self.assertIn('below_threshold', low['reasons'])

        def ambiguous(*args):
            return {'answers': {'endpoint': {'choice': 'incomplete', 'confidence': 0.99},
                                'is_complete': {'choice': 'B', 'confidence': 0.99}},
                    'prediction_set': ['complete', 'incomplete']}
        adapter2 = LayaSystemOne(transport=ambiguous)
        result = adapter2.evaluate('Abre', kind='semantic_endpoint')
        self.assertEqual(result['route'], 'review')
        self.assertIn('ambiguous_prediction_set', result['reasons'])
        self.assertFalse(result['primary']['complete'])

    def test_provider_abstain_and_distribution_confidence_are_respected(self):
        def provider_abstain(*args):
            return {'answers': {'correction': {'choice': 'none', 'confidence': 0.8,
                                               'distribution': {'none': 0.8, 'change_target': 0.2}},
                                'is_correction': {'choice': 'B', 'confidence': 0.8}},
                    'route': 'review', 'abstain': True}
        result = LayaSystemOne(transport=provider_abstain).evaluate('no, mejor la otra', kind='correction')
        self.assertEqual(result['route'], 'review')
        self.assertTrue(result['abstain'])
        self.assertIn('provider_abstain', result['reasons'])

    def test_all_question_kinds_parse_primary_decision(self):
        cases = [
            ('intent', 'reflex_action', 'B', None, 'reflex_action'),
            ('backchannel', 'A', 'continue_working', None, 'backchannel'),
            ('correction', 'change_target', 'A', None, 'change_target'),
            ('quick_decision', 'reflex_priority', 'A', None, 'reflex_priority'),
            ('semantic_endpoint', 'complete', 'A', None, 'complete'),
            ('stale_context', 'stale_window', 'A', None, 'stale_window'),
        ]
        for kind, choice, extra, _, expected in cases:
            with self.subTest(kind=kind):
                adapter = LayaSystemOne(transport=lambda *a, k=kind, c=choice, e=extra: reply(c, 0.9, kind=k, extra_answer=e))
                result = adapter.evaluate('Abre Chrome', kind=kind)
                self.assertTrue(result['ok'])
                self.assertEqual(result['decision'], expected)
                if kind == 'backchannel':
                    self.assertTrue(result['primary']['continue_working'])
                if kind == 'semantic_endpoint':
                    self.assertTrue(result['primary']['complete'])
                if kind == 'stale_context':
                    self.assertTrue(result['primary']['should_abstain'])

    def test_fail_open_on_malformed_response_timeout_and_network(self):
        for transport, reason in (
            (lambda *a: {'unexpected': True}, 'invalid_response_shape'),
            (lambda *a: {'answers': {'attention': {'choice': 'not_allowed', 'confidence': 0.9}}}, 'invalid_response_shape'),
            (lambda *a: (_ for _ in ()).throw(SystemOneError('timeout')), 'timeout'),
            (lambda *a: (_ for _ in ()).throw(SystemOneError('network_error')), 'network_error'),
            (lambda *a: (_ for _ in ()).throw(ValueError('boom')), 'adapter_error'),
        ):
            with self.subTest(reason=reason):
                adapter = LayaSystemOne(transport=transport)
                result = adapter.evaluate('hola', kind='attention')
                self.assertFalse(result['ok'])
                self.assertEqual(result['route'], 'review')
                self.assertTrue(result['abstain'])
                self.assertEqual(result['decision'], None)
                self.assertEqual(adapter.status()['failures'], 1)

    def test_circuit_breaker_opens_after_three_failures_and_recovers_probe(self):
        clock = FakeClock()
        calls = []

        def failing(*args):
            calls.append(1)
            raise SystemOneError('network_error')

        adapter = LayaSystemOne(transport=failing, clock=clock, wall_clock=clock.wall)
        for _ in range(3):
            self.assertFalse(adapter.evaluate('hola', kind='attention')['ok'])
        rejected = adapter.evaluate('hola', kind='attention')
        self.assertFalse(rejected['ok'])
        self.assertEqual(rejected['error'], 'circuit_open')
        self.assertEqual(len(calls), 3)
        self.assertEqual(adapter.status()['circuit_rejected'], 1)
        clock.advance(16)
        adapter._transport = lambda *a: reply('direct_user', 0.95)
        recovered = adapter.evaluate('abre Chrome', kind='attention')
        self.assertTrue(recovered['ok'])
        self.assertFalse(adapter.status()['circuit_open'])

    def test_minute_and_session_rate_limits_fail_open_without_calls(self):
        clock = FakeClock()
        calls = []

        def ok(*args):
            calls.append(1)
            return reply('direct_user', 0.95)

        adapter = LayaSystemOne(transport=ok, clock=clock, wall_clock=clock.wall,
                                max_calls_per_minute=2, max_calls_per_session=3,
                                timeout_ms=200)
        self.assertTrue(adapter.evaluate('uno', kind='attention', session_id='s')['ok'])
        self.assertTrue(adapter.evaluate('dos', kind='attention', session_id='s')['ok'])
        limited = adapter.evaluate('tres', kind='attention', session_id='s')
        self.assertFalse(limited['ok'])
        self.assertEqual(limited['error'], 'rate_limited')
        self.assertEqual(len(calls), 2)
        clock.advance(61)
        adapter = LayaSystemOne(transport=ok, clock=clock, wall_clock=clock.wall,
                                max_calls_per_session=1)
        self.assertTrue(adapter.evaluate('uno', kind='attention', session_id='s')['ok'])
        limited = adapter.evaluate('dos', kind='attention', session_id='s')
        self.assertEqual(limited['error'], 'session_limit')

    def test_from_profile_is_disabled_by_default_and_builds_when_enabled(self):
        self.assertIsNone(from_profile({'systemone': {'enabled': False}}))
        self.assertIsNone(from_profile({}))
        built = from_profile({'systemone': {'enabled': True, 'base_url': 'http://127.0.0.1:8000',
                                            'timeout_ms': 250, 'confidence_threshold': 0.8}},
                             transport=lambda *a: reply('direct_user', 0.95))
        self.assertIsInstance(built, LayaSystemOne)
        self.assertEqual(built.timeout_s, 0.25)
        self.assertEqual(built.confidence_threshold, 0.8)
        self.assertIsNone(from_profile({'systemone': {'enabled': True, 'base_url': 'http://remote.example.com'}}))

    def test_invalid_constructor_limits_are_rejected(self):
        for kwargs in (
            {'timeout_ms': 10}, {'timeout_ms': 99999}, {'confidence_threshold': 0},
            {'confidence_threshold': 1.5}, {'max_calls_per_minute': 0},
            {'max_calls_per_session': 0}, {'model': ''},
            {'base_url': 'http://remote.example.com'},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(SystemOneError):
                LayaSystemOne(**kwargs)


if __name__ == '__main__':
    unittest.main()
