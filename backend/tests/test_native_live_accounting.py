"""Durable Native budget accounting. All transports are offline fixtures."""
from __future__ import annotations

import concurrent.futures
from contextlib import closing
import tempfile
import threading
import unittest
from unittest.mock import patch
import sqlite3
import subprocess
import sys
from pathlib import Path

from backend.live import native_live as nl
from backend.tests.test_native_live_protocol import FakeTransport, make_bridge, profile


class FaultConnection:
    """Actual SQLite authority with deterministic write/ack faults."""
    def __init__(self, db, *, fail_usage=False, fail_latch=False, uncertain_ack=False):
        self.db = db
        self.fail_usage = fail_usage
        self.fail_latch = fail_latch
        self.uncertain_ack = uncertain_ack
        self.wrote_usage = False

    def __getattr__(self, key):
        return getattr(self.db, key)

    def execute(self, sql, *args):
        if 'INSERT INTO axx_native_live_usage' in sql:
            if self.fail_usage:
                raise sqlite3.OperationalError('fixture disk full')
            self.wrote_usage = True
        if self.fail_latch and 'SET failed=1' in sql:
            raise sqlite3.OperationalError('fixture read only')
        return self.db.execute(sql, *args)

    def commit(self):
        self.db.commit()
        if self.uncertain_ack and self.wrote_usage:
            self.uncertain_ack = False
            raise sqlite3.OperationalError('fixture lost commit acknowledgement')


class DurableNativeAccountingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'accounting.db')
        self.now = 1700000000.0
        self.meters = []

    def tearDown(self):
        for meter in self.meters:
            meter.close()
        self.temp.cleanup()

    def meter(self):
        meter = nl.NativeLiveMeter(self.path, clock=lambda: self.now)
        self.meters.append(meter)
        return meter

    def reserve(self, meter, identity, amount=.7, cap=1):
        return meter.reserve(reservation_id=identity, live_session_id='live-1',
                             reserve_usd=amount, daily_cap_usd=cap)

    def test_competing_connections_atomically_reserve_without_usage(self):
        meters = [self.meter(), self.meter()]
        barrier = threading.Barrier(2)

        def attempt(index):
            barrier.wait(timeout=5)
            return self.reserve(meters[index], str(index))

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertEqual(sum(result['allowed'] for result in results), 1)
        self.assertEqual({result['reason'] for result in results},
                         {'RESERVED', 'DAILY_BUDGET_EXCEEDED'})
        self.assertEqual(meters[0].daily_usage()['budget_committed_usd'], .7)
        self.assertEqual(meters[0].daily_usage()['events'], 0)

    def test_concurrent_old_schema_open_migrates_atomically_and_preserves_dedup(self):
        with closing(sqlite3.connect(self.path)) as legacy, legacy:
            legacy.execute('''CREATE TABLE axx_native_live_reservations (
                reservation_id TEXT PRIMARY KEY, live_session_id TEXT NOT NULL,
                at REAL NOT NULL, reserved_usd REAL NOT NULL, consumed_usd REAL NOT NULL DEFAULT 0,
                state TEXT NOT NULL DEFAULT 'held')''')
            legacy.execute("INSERT INTO axx_native_live_reservations VALUES('legacy','old-session',?,.3,0,'released')",
                           (self.now,))
        barrier = threading.Barrier(4)

        def open_meter(_):
            barrier.wait(timeout=5)
            return nl.NativeLiveMeter(self.path, clock=lambda: self.now)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            meters = list(pool.map(open_meter, range(4)))
        self.meters.extend(meters)
        meter = meters[0]
        columns = [row[1] for row in meter._db.execute('PRAGMA table_info(axx_native_live_reservations)')]
        for column in ('owner_token', 'owner_identity', 'usage_checkpoint'):
            self.assertEqual(columns.count(column), 1)
        self.assertEqual(meter._db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        old = meter._db.execute("SELECT live_session_id,reserved_usd,state FROM axx_native_live_reservations WHERE reservation_id='legacy'").fetchone()
        self.assertEqual(tuple(old), ('old-session', .3, 'released'))
        self.assertTrue(self.reserve(meter, 'after-migration')['allowed'])
        receipt = dict(live_session_id='live-1', interaction_id=None, model='gemini-live-1',
                       event='usage', reservation_id='after-migration',
                       cumulative_usage={'estimated_cost_usd': .1, 'audio_seconds': 10})
        self.assertTrue(meter.record(**receipt)['recorded'])
        self.assertTrue(meters[1].record(**receipt)['duplicate'])
        self.assertEqual(meter.session_usage('live-1')['events'], 1)
        self.assertEqual(meter.session_usage('live-1')['estimated_cost_usd'], .1)

    def test_failed_schema_transaction_rolls_back_and_closes_owned_connection(self):
        db = sqlite3.connect(self.path)
        class SchemaFailure(FaultConnection):
            def execute(self, sql, *args):
                if 'CREATE TABLE IF NOT EXISTS axx_native_live_accounting' in sql:
                    raise sqlite3.OperationalError('fixture schema failure')
                return super().execute(sql, *args)
        with patch('sqlite3.connect', return_value=SchemaFailure(db)):
            with self.assertRaisesRegex(sqlite3.OperationalError, 'schema failure'):
                nl.NativeLiveMeter(self.path)
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute('SELECT 1')
        with closing(sqlite3.connect(self.path)) as reopened:
            self.assertEqual(reopened.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0], 0)
            self.assertEqual(reopened.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_crash_reopen_retains_hold_across_midnight_without_fabricating_usage(self):
        meter = self.meter()
        self.assertTrue(self.reserve(meter, 'crashed')['allowed'])
        meter.record(live_session_id='live-1', interaction_id=None, model='gemini-live-1',
                     event='usage', estimated_cost_usd=.1, reservation_id='crashed')
        meter.close()  # Deliberately no bridge lifecycle settlement.
        self.now += 86400
        reopened = self.meter()
        daily = reopened.daily_usage()
        self.assertEqual(daily['estimated_cost_usd'], 0)
        self.assertEqual(daily['reserved_usd'], .6)
        self.assertEqual(daily['unresolved_reservations'], 1)
        self.assertEqual(reopened.session_usage('live-1')['estimated_cost_usd'], .1)
        self.assertFalse(self.reserve(reopened, 'next', amount=.5)['allowed'])
        self.assertFalse(reopened.available)
        self.assertEqual(reopened.daily_usage()['unknown_owner_reservations'], 1)

    def test_original_write_and_failure_latch_write_fail_then_restart_still_blocks(self):
        meter = self.meter()
        self.reserve(meter, 'uncertain', amount=.5, cap=2)
        meter._db = FaultConnection(meter._db, fail_usage=True, fail_latch=True)
        with self.assertRaises(sqlite3.Error):
            meter.record(live_session_id='live-1', interaction_id=None, model='gemini-live-1',
                         event='usage', estimated_cost_usd=.1, reservation_id='uncertain')
        meter.close()
        reopened = self.meter()
        self.assertEqual(reopened._db.execute('SELECT failed FROM axx_native_live_accounting').fetchone()[0], 0)
        self.assertFalse(reopened.available)
        self.assertEqual(self.reserve(reopened, 'new', amount=.5, cap=2)['reason'], 'METER_UNAVAILABLE')
        admission = nl.evaluate_admission(profile(), credential_resolver=lambda: 'fixture', meter=reopened)
        self.assertEqual(admission['reason'], 'METER_UNAVAILABLE')
        self.assertEqual(reopened.daily_usage()['events'], 0)

    def test_committed_but_ack_uncertain_replay_is_deduplicated_durably(self):
        meter = self.meter()
        self.reserve(meter, 'ack', amount=.5, cap=2)
        meter._db = FaultConnection(meter._db, fail_latch=True, uncertain_ack=True)
        receipt = {'estimated_cost_usd': .1, 'audio_seconds': 10}
        arguments = dict(live_session_id='live-1', interaction_id=None, model='gemini-live-1',
                         event='usage', estimated_cost_usd=.1, estimate={'audio_seconds': 10},
                         reservation_id='ack', cumulative_usage=receipt)
        with self.assertRaises(sqlite3.Error):
            meter.record(**arguments)
        meter.close()
        reopened = self.meter()
        # Replay checks persistent cumulative receipt, even after instance loss.
        result = reopened.record(**arguments)
        self.assertTrue(result['duplicate'])
        self.assertEqual(reopened.session_usage('live-1')['events'], 1)
        self.assertEqual(reopened.session_usage('live-1')['audio_seconds'], 10)
        self.assertEqual(reopened.session_usage('live-1')['estimated_cost_usd'], .1)
        self.assertEqual(reopened.daily_usage()['reserved_usd'], .4)
        self.assertFalse(self.reserve(reopened, 'still-blocked', amount=.5, cap=2)['allowed'])

    def test_owner_identity_fallback_and_dead_foreign_owner_fail_closed(self):
        meter = self.meter()
        self.reserve(meter, 'foreign', amount=.5, cap=2)
        meter._db.execute('''UPDATE axx_native_live_reservations SET owner_identity=? WHERE reservation_id='foreign' ''',
                          ('{"pid":99999999,"create_time":1.0}',))
        meter._db.commit()
        other = nl.NativeLiveMeter(self.path, identity_probe=lambda pid=None: {'pid': pid, 'create_time': None})
        self.meters.append(other)
        self.assertFalse(other.available)
        self.assertEqual(self.reserve(other, 'probe-unknown', amount=.5, cap=2)['reason'], 'METER_UNAVAILABLE')

    def test_actual_process_restart_does_not_recover_an_unknown_hold(self):
        child = subprocess.run([sys.executable, '-c',
            "import os,sys; from backend.live.native_live import NativeLiveMeter; "
            "m=NativeLiveMeter(sys.argv[1]); "
            "r=m.reserve(reservation_id='child',live_session_id='live-1',reserve_usd=.5,daily_cap_usd=2); "
            "os._exit(0 if r['allowed'] else 1)", self.path],
            capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, 0, child.stderr)
        reopened = self.meter()
        self.assertEqual(reopened.daily_usage()['estimated_cost_usd'], 0)
        self.assertEqual(reopened.daily_usage()['reserved_usd'], .5)
        self.assertFalse(reopened.available)
        self.assertEqual(self.reserve(reopened, 'new-process', amount=.5, cap=2)['reason'], 'METER_UNAVAILABLE')

    def test_owner_can_book_an_unresolved_hold_as_spent_and_use_native_again(self):
        meter = self.meter()
        self.reserve(meter, 'lost', amount=.5, cap=2)
        meter._db.execute("""UPDATE axx_native_live_reservations SET owner_identity=? WHERE reservation_id='lost' """,
                          ('{"pid":99999999,"create_time":1.0}',))
        meter._db.commit()
        reopened = self.meter()
        self.assertFalse(reopened.available)
        self.assertEqual(reopened.charge_unresolved(), {'ok': True, 'charged': 1, 'charged_usd': .5, 'available': True})
        self.assertEqual(reopened.daily_usage()['estimated_cost_usd'], .5)
        self.assertEqual(reopened.daily_usage()['reserved_usd'], 0)
        self.assertEqual(self.reserve(reopened, 'next', amount=.5, cap=.9)['reason'], 'DAILY_BUDGET_EXCEEDED')
        self.assertTrue(self.reserve(reopened, 'next', amount=.5, cap=2)['allowed'])
        # The running session keeps its own hold: nothing left to charge.
        self.assertEqual(reopened.charge_unresolved()['charged'], 0)
        self.assertEqual(reopened.daily_usage()['reserved_usd'], .5)

    def test_settlement_releases_only_hold_and_is_idempotent(self):
        meter = self.meter()
        self.reserve(meter, 'one')
        meter.record(live_session_id='live-1', interaction_id=None, model='gemini-live-1',
                     event='usage', estimated_cost_usd=.1, reservation_id='one')
        self.assertEqual(meter.daily_usage()['budget_committed_usd'], .7)
        meter.release('one')  # Consumed reservations cannot be released as unused.
        self.assertEqual(meter.daily_usage()['reserved_usd'], .6)
        meter.settle('one')
        meter.settle('one')
        self.assertEqual(meter.daily_usage()['budget_committed_usd'], .1)
        self.assertEqual(meter.daily_usage()['events'], 1)
        self.assertFalse(self.reserve(meter, 'one')['allowed'])

    def test_known_unused_release_leaves_no_charge(self):
        meter = self.meter()
        self.reserve(meter, 'unused')
        meter.release('unused')
        self.assertEqual(meter.daily_usage()['budget_committed_usd'], 0)
        self.assertEqual(meter.daily_usage()['events'], 0)
        self.assertTrue(self.reserve(meter, 'replacement')['allowed'])

    def test_failure_latch_survives_reopen_and_is_visible_to_competing_meter(self):
        meter, other = self.meter(), self.meter()
        self.reserve(meter, 'unknown')
        meter.mark_unavailable()
        self.assertFalse(other.available)
        meter.close()
        reopened = self.meter()
        self.assertFalse(reopened.available)
        self.assertEqual(self.reserve(reopened, 'new')['reason'], 'METER_UNAVAILABLE')
        self.assertEqual(reopened.daily_usage()['reserved_usd'], .7)

    def test_admission_is_read_only_and_compares_full_cap_and_holds(self):
        meter = self.meter()
        self.reserve(meter, 'existing', amount=1.6, cap=2)
        changes = meter._db.total_changes
        result = nl.evaluate_admission(profile(), credential_resolver=lambda: 'fixture', meter=meter)
        self.assertEqual(result['reason'], 'DAILY_BUDGET_EXCEEDED')
        self.assertEqual(meter._db.total_changes, changes)
        self.assertEqual(meter.daily_usage()['unresolved_reservations'], 1)

    def test_bridge_reserves_before_send_and_reuses_service_reservation(self):
        meter = self.meter()
        self.reserve(meter, 'from-service', amount=.5, cap=2)

        class CheckingTransport(FakeTransport):
            def send_json(inner, payload):
                self.assertEqual(meter.daily_usage()['reserved_usd'], .5)
                super().send_json(payload)

        bridge, *_ = make_bridge(meter=meter, transport=CheckingTransport(),
                                  reservation_id='from-service')
        bridge.start()
        bridge.start()
        self.assertEqual(meter.daily_usage()['unresolved_reservations'], 1)
        self.assertEqual(len(bridge.transport.sent), 1)

    def test_denied_bridge_never_sends_create_and_reports_budget_callback(self):
        meter = self.meter()
        self.reserve(meter, 'other', amount=1.6, cap=2)
        bridge, transport, _, _, _, _, _, notices, _ = make_bridge(meter=meter)
        bridge.start()
        self.assertEqual(bridge.last_error, 'DAILY_BUDGET_EXCEEDED')
        self.assertEqual(transport.sent, [])
        self.assertTrue(transport.closed)
        self.assertEqual(notices[0][0], 'DAILY_BUDGET_EXCEEDED')

    def test_clean_close_and_cancel_settle_without_counting_cumulative_usage_twice(self):
        for method in ('close', 'cancel'):
            meter = self.meter()
            bridge, *_ = make_bridge(meter=meter)
            bridge.start()
            for seconds in (10, 20, 20):
                bridge.handle_event({'event_type': 'usage_update', 'usage': {'total_audio_seconds': seconds}})
            getattr(bridge, method)()
            bridge.close()
            self.assertEqual(meter.daily_usage()['reserved_usd'], 0)
            # Same LIVE session across independent Native connections still aggregates.
            self.assertEqual(meter.session_usage('live-1')['audio_seconds'], 20 if method == 'close' else 40)
            self.assertEqual(meter.session_usage('live-1')['events'], 2 if method == 'close' else 4)

    def test_transport_failure_keeps_unknown_hold(self):
        meter = self.meter()
        bridge, transport, *_ = make_bridge(meter=meter)
        bridge.start()
        transport.fail_send = True
        bridge.close()
        self.assertEqual(meter.daily_usage()['reserved_usd'], .5)
        self.assertEqual(meter.daily_usage()['events'], 0)

    def test_failed_cancel_hold_is_not_cleared_by_subsequent_close(self):
        meter = self.meter()
        bridge, transport, *_ = make_bridge(meter=meter)
        bridge.start()
        transport.fail_send = True
        bridge.cancel()
        transport.fail_send = False
        bridge.close()
        self.assertEqual(meter.daily_usage()['reserved_usd'], .5)

    def test_clean_close_keeps_previous_token_observations_in_local_estimate(self):
        meter = self.meter()
        bridge, *_ = make_bridge(meter=meter)
        bridge.start()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'offline'})
        bridge.handle_event({'event_type': 'usage_update',
                             'usage': {'total_audio_seconds': 10, 'total_output_tokens': 100}})
        self.assertTrue(bridge.send_audio(bytes(32000))['sent'])
        bridge.close()
        expected = nl.estimate_cost_usd('gemini-live-1', audio_input_seconds=11, text_output_tokens=100)
        self.assertEqual(meter.session_usage('live-1')['estimated_cost_usd'], expected)
        self.assertEqual(meter.daily_usage()['reserved_usd'], 0)

    def test_free_tier_does_not_reserve_paid_budget(self):
        meter = self.meter()
        bridge, *_ = make_bridge(meter=meter, config_overrides={
            'budget': {'billing_plan': 'free_tier', 'free_tier_verified': True,
                       'max_session_usd': 0, 'max_daily_usd': 0}})
        self.assertEqual(bridge.start()['state'], 'connecting')
        self.assertEqual(meter.daily_usage()['unresolved_reservations'], 0)
        bridge.close()

    def test_invalid_caps_do_not_mutate_ledger(self):
        meter = self.meter()
        for amount, cap in ((0, 1), (-1, 1), (float('nan'), 1), (.5, 0), (.5, float('inf'))):
            self.assertFalse(self.reserve(meter, 'invalid', amount, cap)['allowed'])
        self.assertEqual(meter.daily_usage()['unresolved_reservations'], 0)


if __name__ == '__main__':
    unittest.main()
