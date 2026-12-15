import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.connect.provider import CodexProvider, ProviderError
from backend.connect.session_transport import codex_usage, escalation_capacity


def reading(used):
    return {'ordinaryUsageAllowed':True, 'rateLimits':{'primary':{'usedPercent':used}}}


class QuotaTests(unittest.TestCase):
    def test_all_windows_and_freshness(self):
        for used, tier in [(0,'selective'), (30,'prefer_ollama'), (50,'critical_only'), (70,'protected'), (100,'protected')]:
            self.assertEqual(escalation_capacity(codex_usage(reading(used)), 'm')[0],tier)
        raw = reading(10)
        raw['rateLimitsByLimitId'] = {'extra':{'normalModelSlug':'m','secondary':{'usedPercent':92}}}
        snapshot = codex_usage(raw)
        self.assertEqual(escalation_capacity(snapshot,'m'), ('protected',8))
        self.assertEqual(escalation_capacity(snapshot,'other'), ('selective',90))
        self.assertEqual(escalation_capacity(snapshot,'m',now=snapshot['checked_at']+61)[0],'unknown')
        for raw in (None, {}, reading(True), reading(-1), reading(float('nan')), reading(110)):
            self.assertEqual(escalation_capacity(codex_usage(raw),'m')[0],'unknown')

    def test_shared_reserve_and_event_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = CodexProvider(None,Path(tmp)/'test.db',tmp)
            try:
                provider.set_personal_reserve(40)
                with patch.object(provider,'_rpc',return_value=reading(5)) as read:
                    provider._included_usage('m',act_run={'_cancel':threading.Event()})
                    with self.assertRaises(ProviderError):
                        provider._included_usage('n',act_run={'_cancel':threading.Event()})
                    self.assertEqual(read.call_count,1)
                    provider._notification({'method':'account/rateLimits/updated'})
                    self.assertIsNone(provider._quota_snapshot)
            finally:
                provider.close()
            provider = CodexProvider(None,Path(tmp)/'test.db',tmp)
            try:
                self.assertEqual(provider._personal_reserve(),40)
                with patch.object(provider,'_rpc',return_value=reading(65)), self.assertRaises(ProviderError):
                    provider._included_usage('n',act_run={'_cancel':threading.Event()})
            finally:
                provider.close()
