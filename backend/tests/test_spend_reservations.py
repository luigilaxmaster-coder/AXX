import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from backend.spend_budget import SpendBudget, BudgetExceeded
from backend.magic_pen import MagicPenService

PAID = {'name': 'paid', 'model': 'reasoning-model', 'protocol': 'anthropic', 'billing_allowed': True,
        'usd_per_mtok_in': 3, 'usd_per_mtok_out': 15}


class SpendReservationTests(unittest.TestCase):
    def test_quote_caps_output_before_dispatch_and_actual_usage_settles_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = SpendBudget(Path(tmp)/'budget.json');budget.configure(limit_usd=.02)
            with budget.reserve_generation(PAID, request_id='r1', input_tokens_upper=100, max_output_tokens=4096) as quote:
                self.assertLess(quote['max_tokens'], 4096)
                self.assertLessEqual(budget.summary()['reserved_usd'], .02)
                other = SpendBudget(budget.path)
                with self.assertRaises(BudgetExceeded):
                    with other.reserve_generation(PAID, request_id='r2', input_tokens_upper=100, max_output_tokens=4096):
                        self.fail('Concurrent request must not spend the same balance.')
                quote['dispatched'] = True
                budget.record(PAID, {'input_tokens': 100, 'output_tokens': 100}, 'test', request_id='r1')
            self.assertEqual(budget.summary()['reserved_usd'], 0)
            self.assertEqual(budget.summary()['calls'], 1)
            self.assertAlmostEqual(budget.spent(), .0018)

    def test_unknown_outcome_survives_restart_and_only_owner_reset_releases_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'budget.json';budget = SpendBudget(path);budget.configure(limit_usd=.02)
            with budget.reserve_generation(PAID, request_id='r1', input_tokens_upper=100, max_output_tokens=1024) as quote:
                quote.update(dispatched=True, upstream_attempted=True)
            restarted = SpendBudget(path)
            self.assertGreater(restarted.summary()['reserved_usd'], 0)
            with self.assertRaises(BudgetExceeded):
                with restarted.reserve_generation(PAID, request_id='r2', input_tokens_upper=100, max_output_tokens=1024):
                    self.fail('Unknown billable result must remain reserved.')
            restarted.configure(reset=True)
            self.assertEqual(restarted.summary()['reserved_usd'], 0)

    def test_no_dispatch_releases_quote_without_inventing_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            budget = SpendBudget(Path(tmp)/'budget.json')
            with budget.reserve_generation(PAID, request_id='r', input_tokens_upper=100, max_output_tokens=1024):
                pass
            self.assertEqual(budget.summary()['reserved_usd'], 0)
            self.assertEqual(budget.summary()['calls'], 0)

    def test_insufficient_balance_never_calls_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter = SimpleNamespace(config={'providers': [PAID]}, route=Mock())
            service = MagicPenService(tmp, adapter)
            try:
                service.budget.configure(limit_usd=.001)
                request = {'request_id': 'bounded', 'generation': {'max_tokens': 8192},
                           'messages': [{'role': 'system', 'content': 'x'*1000}, {'role': 'user', 'content': 'task'}]}
                with self.assertRaises(BudgetExceeded):
                    service._call({'cancel': threading.Event()}, PAID, request, True, 'test')
                adapter.route.assert_not_called()
                self.assertEqual(service.budget.summary()['limit_usd'], .001)
            finally:
                service.close()


if __name__ == '__main__':
    unittest.main()
