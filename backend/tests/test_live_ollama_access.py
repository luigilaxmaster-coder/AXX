"""LIVE uses private account evidence only for automatic Ollama connection selection."""
import os
import secrets
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from backend.live.unified import UnifiedIntelligencePolicy, make_adapter_reasoner, select_cloud_name
from backend.ollama_cloud import OllamaCloudCenter
from backend.tests.test_freefall_live import create_attached
from backend.tests.test_native_live_integration import make_native_service
from backend.tests.test_unified_intelligence import FakeAdapter

MODEL = 'deepseek-v4.1-flash:1214'


def profile(name, ref):
    return {'kind': 'ollama_cloud', 'name': name, 'enabled': True, 'billing_allowed': True,
            'model': MODEL, 'base_url': 'https://ollama.com/v1', 'api_key_env': ref,
            'capabilities': ['text'], 'tasks': ['chat']}


class LiveOllamaAccessTests(unittest.TestCase):
    def setUp(self):
        self.first, self.second = 'AXX_API_ACCESS_A', 'AXX_API_ACCESS_B'
        self.rows = [profile('a', self.first), profile('b', self.second)]
        self.adapter = FakeAdapter(config={'providers': self.rows})
        self.now = 0
        self.center = OllamaCloudCenter(None, self.adapter, clock=lambda: self.now)
        self.override = patch.dict(os.environ, {self.first: secrets.token_hex(), self.second: secrets.token_hex()})
        self.override.start()
        self.addCleanup(self.override.stop)
        self.addCleanup(self.center.close)
        self.center._request_json = Mock(side_effect=[
            (None, {'code': 'AUTH_FAILED', 'http_status': 401}), ({'included': {}}, {})])

    def settled(self):
        with self.center.condition:
            self.assertTrue(self.center.condition.wait_for(lambda: not self.center._live_checking, timeout=3))
        return self.center.live_auth_states(self.rows)

    def test_hybrid_and_native_use_one_verified_profile_without_replaying_or_changing_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _, events, *_ = make_native_service(tmp)
            svc.config_getter = lambda: self.adapter.config
            svc.center_getter = lambda: self.center
            svc._schedule_catalog_probe = Mock()
            try:
                sid = create_attached(svc, events)
                access = self.settled()
                self.assertEqual(access, {'a': 'REJECTED', 'b': 'VERIFIED'})
                for index in range(4):
                    svc._request_followup(svc.session(sid), 'Resume esto', source='model_followup',
                                          intent_revision=index)
                    routing = [e for e in events if e['type'] == 'followup_requested'][-1]['routing']
                    self.assertEqual((routing['provider_name'], routing['model']), ('b', MODEL))
                decision = UnifiedIntelligencePolicy().decide_reasoning('Resume esto')
                decision['ollama_access'] = access
                result = make_adapter_reasoner(self.adapter)('Resume esto', decision)
                self.assertTrue(result['ok'])
                self.assertEqual(len(self.adapter.calls), 1)
                self.assertEqual(self.adapter.calls[0][0]['provider_name'], 'b')
                self.assertEqual(self.center._request_json.call_count, 2)
                self.assertTrue(all(c.args[0] == 'https://ollama.com/api/balance'
                                    for c in self.center._request_json.call_args_list))
                self.assertEqual([p['name'] for p in self.rows], ['a', 'b'])
            finally:
                svc.close()

    def test_manual_affinity_is_not_replaced_or_silently_unpinned(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _, events, *_ = make_native_service(tmp)
            svc.config_getter = lambda: self.adapter.config
            svc.center_getter = lambda: self.center
            svc._schedule_catalog_probe = Mock()
            try:
                svc.save_profile({'provider': {'connection': 'b', 'manual_model': MODEL, 'auto_model': False}})
                sid = create_attached(svc, events)
                svc._request_followup(svc.session(sid), 'Resume esto', source='model_followup', intent_revision=1)
                routing = [e for e in events if e['type'] == 'followup_requested'][-1]['routing']
                self.assertEqual(routing['provider_name'], 'b')
                self.center._request_json.assert_not_called()
                decision = UnifiedIntelligencePolicy().decide_reasoning('Resume esto')
                decision.update(provider_name='a', ollama_access={'a': 'REJECTED', 'b': 'VERIFIED'})
                self.assertFalse(make_adapter_reasoner(self.adapter)('Resume esto', decision)['ok'])
                self.assertFalse(self.adapter.calls)
            finally:
                svc.close()

    def test_no_check_on_duplicates_and_no_inherited_evidence_after_credential_change(self):
        duplicate = 'AXX_API_ACCESS_DUPLICATE'
        os.environ[duplicate] = os.environ[self.first]
        self.rows.insert(1, profile('alias', duplicate))
        self.center.live_auth_states(self.rows)
        self.assertEqual(self.settled(), {'a': 'REJECTED', 'alias': 'REJECTED', 'b': 'VERIFIED'})
        self.assertEqual(self.center._request_json.call_count, 2)
        self.rows[-1]['enabled'] = False
        self.assertEqual(self.center.live_auth_states(self.rows), {'a': 'REJECTED', 'alias': 'REJECTED'})
        os.environ[self.first] = os.environ[duplicate] = secrets.token_hex()
        self.assertEqual(self.center.live_auth_states(self.rows), {})
        self.assertEqual(self.center._request_json.call_count, 2)

    def test_inflight_get_does_not_block_control_or_leak_after_revocation(self):
        entered, release = threading.Event(), threading.Event()
        def check(*args):
            entered.set()
            release.wait(3)
            return None, {'code': 'AUTH_FAILED', 'http_status': 401}
        self.center._request_json.side_effect = check
        try:
            self.assertEqual(self.center.live_auth_states(self.rows), {})
            self.assertTrue(entered.wait(1))
            self.assertEqual(self.center.live_auth_states(self.rows), {})
            self.rows[-1]['enabled'] = False
            self.rows[0]['candidate_only'] = True
        finally:
            release.set()
        self.assertEqual(self.settled(), {})
        self.assertEqual(self.center._request_json.call_count, 1)

    def test_non_auth_failures_stop_attempts(self):
        for code in (403, 429, 500, None):
            with self.subTest(code=code):
                center = OllamaCloudCenter(None, self.adapter)
                center._request_json = Mock(return_value=(None, {
                    'code': 'RATE_LIMITED' if code == 429 else 'UNAVAILABLE', 'http_status': code}))
                try:
                    center.live_auth_states(self.rows)
                    with center.condition:
                        self.assertTrue(center.condition.wait_for(lambda: not center._live_checking, timeout=3))
                    states = center.live_auth_states(self.rows)
                    self.assertEqual(select_cloud_name(self.rows, 'a', states, route='R1', model=MODEL), 'a')
                    center._request_json.assert_called_once()
                finally:
                    center.close()

    def test_expired_states_refresh_once_and_do_not_force_a_switch(self):
        self.center.live_auth_states(self.rows)
        self.assertEqual(self.settled()['a'], 'REJECTED')
        self.now = 301
        self.center._request_json.side_effect = [({}, {}), ({}, {})]
        self.assertEqual(self.center.live_auth_states(self.rows), {})
        self.assertEqual(self.settled(), {'a': 'VERIFIED', 'b': 'VERIFIED'})
        self.assertEqual(self.center._request_json.call_count, 4)

    def test_cached_balance_does_not_mask_subsequent_auth_rejection(self):
        self.center._request_json.side_effect = [({}, {}), ({}, {}),
                                                 (None, {'http_status': 401}), ({}, {})]
        self.center.live_auth_states(self.rows)
        self.assertEqual(self.settled(), {'a': 'VERIFIED', 'b': 'VERIFIED'})
        self.now = 301
        self.center.live_auth_states(self.rows)
        self.assertEqual(self.settled(), {'a': 'REJECTED', 'b': 'VERIFIED'})
        self.assertEqual(self.center._request_json.call_count, 4)

    def test_guardrails_on_alternate(self):
        states = {'a': 'REJECTED', 'b': 'VERIFIED'}
        for change in ({'kind': 'compat'}, {'candidate_only': True}, {'native_only': True},
                       {'enabled': False}, {'tasks': ['vision']}, {'billing_allowed': False}):
            with self.subTest(change=change):
                rows = [self.rows[0], {**self.rows[1], **change}]
                self.assertIsNone(select_cloud_name(rows, 'a', states, route='R1', model=MODEL))
        self.assertIsNone(select_cloud_name(self.rows, 'a', states, route='R3', model=MODEL))
        self.assertIsNone(select_cloud_name(self.rows, 'a', states, route='R1', model='unknown'))
        self.assertIsNone(select_cloud_name(self.rows, 'a', states, route='R1', model=MODEL, pinned='a'))
        self.assertEqual(select_cloud_name(self.rows, 'a', states, route='R1', model=MODEL, pinned='b'), 'b')
