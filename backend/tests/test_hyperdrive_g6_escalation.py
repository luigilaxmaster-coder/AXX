import time
import unittest

from backend.agents.resource_governor import ResourceGovernor
from backend.inference.escalation import HyperdriveEscalationPolicy


def _codex_snapshot(remaining_percent: int) -> dict:
    now = time.time()
    return {
        'ordinary_usage_allowed': True,
        'checked_at': now,
        'groups': [{
            'id': 'codex',
            'model': None,
            'blocked': False,
            'complete': True,
            'windows': [{'remaining_percent': remaining_percent, 'resets_at': now + 3600}],
        }],
    }


class EscalationAndGovernorTests(unittest.TestCase):
    def test_vram_and_hardware_profiles(self):
        gov = ResourceGovernor()
        gov.set_hardware_profile('laptop_iris_xe')
        igpu = gov.evaluate_vram_admission(3078, requires_cuda=True)
        self.assertFalse(igpu['allowed'])
        self.assertEqual(igpu['reason'], 'CUDA_UNAVAILABLE_ON_IGPU')

        gov.set_hardware_profile('desktop_rtx_8gb')
        dexter_only = gov.evaluate_vram_admission(3078, requires_cuda=True, active_models=())
        self.assertTrue(dexter_only['allowed'])

        # Keeping both Dexter (3078 MB) + VLX (5866 MB) on 8 GB RTX 4060 Ti must be rejected
        both = gov.evaluate_vram_admission(5866, requires_cuda=True, active_models=({'name': 'dexter', 'vram_mb': 3078},))
        self.assertFalse(both['allowed'])
        self.assertIn(both['reason'], ('MAX_CONCURRENT_VLM_RESIDENT', 'VRAM_BUDGET_EXCEEDED'))

    def test_three_tier_escalation_reserve_and_401_circuit_breaker(self):
        clock = [100.0]
        policy = HyperdriveEscalationPolicy(auth_cooldown_s=300.0, clock=lambda: clock[0])

        # 1. Fast path needs 0 model calls even offline
        fast = policy.select_route('scroll', deterministic_ok=True)
        self.assertEqual((fast['allowed'], fast['tier'], fast['model_calls']), (True, 'fast', 0))

        # 2. Unimplemented capability returns NOT_IMPLEMENTED (distinct from MODEL_UNAVAILABLE)
        missing_cap = policy.select_route('rea_reverse', implemented=False)
        self.assertEqual(missing_cap['error_code'], 'NOT_IMPLEMENTED')

        # 3. ChatGPT with healthy quota -> selective advanced path
        healthy_snap = _codex_snapshot(80)
        adv = policy.select_route(
            'architecture', complexity='advanced', ollama_models=['llama3.2:1b'],
            connect_snapshot=healthy_snap, personal_reserve=30, chatgpt_model='gpt-6-astra',
        )
        self.assertEqual((adv['tier'], adv['provider'], adv['model']), ('advanced', 'axx-connect', 'gpt-6-astra'))

        # 4. ChatGPT near 30% reserve (e.g. 13% remaining -> protected) -> falls back to Ollama
        low_snap = _codex_snapshot(13)
        fallback = policy.select_route(
            'architecture', complexity='advanced', ollama_models=['qwen2.5:7b-instruct'],
            connect_snapshot=low_snap, personal_reserve=30,
        )
        self.assertEqual((fallback['tier'], fallback['provider'], fallback['model']), ('intelligent', 'ollama-local', 'qwen2.5:7b-instruct'))

        # 5. 401 circuit breaker blocks ollama-cloud without repeated retries
        policy.record_auth_failure('ollama-cloud', status_code=401, detail='unauthorized')
        self.assertTrue(policy.is_auth_blocked('ollama-cloud'))
        offline = policy.select_route(
            'chat', complexity='normal', ollama_models=(), ollama_cloud_models=('cloud-model',),
            connect_snapshot=_codex_snapshot(5), personal_reserve=30,
        )
        self.assertFalse(offline['allowed'])
        self.assertEqual(offline['error_code'], 'MODEL_UNAVAILABLE')
        self.assertTrue(offline['auth_blocked']['ollama-cloud'])

        # Cooldown expiry clears block
        clock[0] += 301.0
        self.assertFalse(policy.is_auth_blocked('ollama-cloud'))


if __name__ == '__main__':
    unittest.main()
