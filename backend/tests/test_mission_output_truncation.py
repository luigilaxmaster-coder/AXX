"""A cloud answer cut off by the output limit must not be retried as if the provider were busy.

Observed on the installed build (FORJA team, 2026-12-21): both models of FORGE's pack returned
finish_reason=length with no text, and the waiting loop repeated the identical paid request.
"""
import threading
import unittest
from types import SimpleNamespace

from backend.agents.mission_engine import AutonomousMissionEngine as MissionEngine

CLOUD_ARGS = ('mission_id', 'trace_id', 'act_id', 'primary_model', 'fallback_model', 'messages', 'task',
              'max_tokens', 'temperature', 'budget_state', 'deadline_ms')


def engine(responses):
    calls = []

    def route(request, trace_id=None):
        calls.append(request['model'])
        return responses[(len(calls) - 1) % len(responses)]

    cancel = threading.Event()
    fake = SimpleNamespace(
        adapter=SimpleNamespace(route=route, lock=threading.Lock(), config={'providers': []}),
        _select_healthy_cloud_provider=lambda: 'cloud', _budget_lock=threading.Lock(),
        _cloud_sem=threading.Semaphore(2), _log_event=lambda **kw: None, _daily_limit=lambda name: False,
        _cloud_auth_rejected=MissionEngine._cloud_auth_rejected,
        _mission_controls={'m1': {'cancel': cancel, 'pause': threading.Event()}},
        ambient=SimpleNamespace(update=lambda **kw: None))
    fake._route_inference = lambda **r: MissionEngine._route_cloud(fake, **{k: v for k, v in r.items() if k in CLOUD_ARGS})
    return fake, calls, cancel


def request():
    return dict(mission_id='m1', trace_id='t1', act_id='FORGE', primary_model='kimi', fallback_model='glm',
                messages=[{'role': 'user', 'content': 'x'}], max_tokens=8192, temperature=0.3,
                budget_state={'limit_usd': 10.0, 'spent_usd': 0.0, 'reserved_usd': 0.0, 'max_calls': 500, 'calls': 0},
                deadline_ms=1000)


EMPTY_AT_LIMIT = {'ok': True, 'message': {'content': ''}, 'finish_reason': 'length',
                  'usage': {'prompt_tokens': 1, 'completion_tokens': 8192}}
ERROR_AT_LIMIT = {'ok': False, 'error': {'code': 'UPSTREAM_TEMPORARY', 'retryable': True, 'finish_reason': 'length',
                                         'message': 'Response message contains neither valid text content nor tool_calls (finish_reason=length)'},
                  'usage': {'prompt_tokens': 27, 'completion_tokens': 8192}}


class OutputTruncationTest(unittest.TestCase):
    def test_both_models_cut_off_is_reported_once_not_waited_out(self):
        fake, calls, _ = engine([EMPTY_AT_LIMIT, ERROR_AT_LIMIT])
        result = MissionEngine._route_waiting(fake, **request())
        self.assertEqual(result['error'], 'OUTPUT_TRUNCATED')
        self.assertEqual(calls, ['kimi', 'glm'])

    def test_a_truncation_detected_only_from_the_message_counts_too(self):
        no_field = {**ERROR_AT_LIMIT, 'error': {k: v for k, v in ERROR_AT_LIMIT['error'].items() if k != 'finish_reason'}}
        fake, calls, _ = engine([no_field])
        self.assertEqual(MissionEngine._route_waiting(fake, **request())['error'], 'OUTPUT_TRUNCATED')
        self.assertEqual(len(calls), 2)

    def test_a_real_temporary_failure_is_still_waited_out(self):
        busy = {'ok': False, 'error': {'code': 'UPSTREAM_TEMPORARY', 'message': 'HTTP 503'}}
        ok = {'ok': True, 'message': {'content': '{"tool": "finish"}'}, 'finish_reason': 'stop', 'usage': {}}
        fake, calls, cancel = engine([busy, busy, ok])
        # Shorten the wait: the first retry delay is one second.
        result = MissionEngine._route_waiting(fake, **request())
        self.assertTrue(result['ok'])
        self.assertEqual(calls, ['kimi', 'glm', 'kimi'])

    def test_one_model_cut_off_and_the_other_busy_keeps_the_temporary_error(self):
        busy = {'ok': False, 'error': {'code': 'UPSTREAM_TEMPORARY', 'message': 'HTTP 503'}}
        fake, calls, _ = engine([EMPTY_AT_LIMIT, busy])
        result = MissionEngine._route_cloud(fake, **{k: v for k, v in request().items() if k in CLOUD_ARGS})
        self.assertEqual(result['error'], 'UPSTREAM_TEMPORARY')


if __name__ == '__main__':
    unittest.main()
