"""Streaming tool-fragment guard regressions (ordered dedupe/restart/divergence)."""
from __future__ import annotations

import tempfile
import unittest

from backend.live import protocol as proto
from backend.tests.test_freefall_live import FakeASR, create_attached, make_service


class ToolStreamGuardTests(unittest.TestCase):
    def test_offset_fragments_assemble_once_and_ignore_duplicates(self):
        buf = proto.ToolCallBuffer()
        full = '{"application": "chrome"}'
        parts = [full[:14], full[14:24], full[24:]]
        offsets = [0, 14, 24]
        for offset, part in zip(offsets, parts):
            result = buf.accept({'call_id': 'c1', 'tool': 'open_app', 'arguments_fragment': part,
                                 'fragment_offset': offset})
            self.assertEqual(result['state'], 'buffering')
        duplicate = buf.accept({'call_id': 'c1', 'tool': 'open_app', 'arguments_fragment': parts[1],
                                'fragment_offset': offsets[1]})
        self.assertEqual(duplicate['state'], 'duplicate')
        self.assertEqual(buf.stream_repeats, 1)
        ready = buf.accept({'call_id': 'c1', 'tool': 'open_app', 'arguments_fragment': '',
                            'fragment_offset': len(full), 'arguments_complete': True})
        self.assertEqual(ready['state'], 'ready')
        self.assertEqual(ready['call']['tool'], 'open_app')
        self.assertEqual(ready['call']['arguments'], {'application': 'chrome'})
        self.assertEqual(len(buf.completed), 1)

    def test_out_of_order_fragments_are_reordered_and_never_double_append(self):
        buf = proto.ToolCallBuffer()
        full = '{"application": "chrome"}'
        parts = [(0, full[:14]), (14, full[14:])]
        later = buf.accept({'call_id': 'c2', 'tool': 'open_app', 'arguments_fragment': parts[1][1],
                            'fragment_offset': parts[1][0]})
        self.assertEqual(later['state'], 'buffering')
        self.assertEqual(buf.stream_reordered, 1)
        first = buf.accept({'call_id': 'c2', 'tool': 'open_app', 'arguments_fragment': parts[0][1],
                            'fragment_offset': 0, 'arguments_complete': True})
        self.assertEqual(first['state'], 'ready')
        self.assertEqual(first['call']['arguments'], {'application': 'chrome'})

    def test_divergent_duplicate_or_restart_is_rejected(self):
        buf = proto.ToolCallBuffer()
        buf.accept({'call_id': 'c3', 'tool': 'open_app', 'arguments_fragment': '{"application":"chrome"}',
                    'fragment_offset': 0, 'fragment_attempt': 0})
        conflict = buf.accept({'call_id': 'c3', 'tool': 'open_app', 'arguments_fragment': '{"application":"edge"}',
                               'fragment_offset': 0, 'fragment_attempt': 0})
        self.assertEqual(conflict['state'], 'rejected')
        self.assertEqual(conflict['reason'], 'stream_diverged')
        # A retried attempt that starts with the same already-seen text only adds the suffix.
        buf2 = proto.ToolCallBuffer()
        buf2.accept({'call_id': 'c4', 'tool': 'open_app', 'arguments_fragment': '{"appli',
                     'fragment_offset': 0, 'fragment_attempt': 0})
        retry = buf2.accept({'call_id': 'c4', 'tool': 'open_app', 'arguments_fragment': '{"application":"chrome"}',
                             'fragment_offset': 0, 'fragment_attempt': 1, 'arguments_complete': True})
        self.assertEqual(retry['state'], 'ready')
        self.assertEqual(retry['call']['arguments'], {'application': 'chrome'})
        self.assertEqual(buf2.stream_restarts, 1)
        # A retry that disagrees with the already committed prefix is rejected.
        buf3 = proto.ToolCallBuffer()
        buf3.accept({'call_id': 'c5', 'tool': 'open_app', 'arguments_fragment': '{"application"',
                     'fragment_offset': 0, 'fragment_attempt': 0})
        diverged = buf3.accept({'call_id': 'c5', 'tool': 'open_app', 'arguments_fragment': '{"tool":"x"}',
                                'fragment_offset': 0, 'fragment_attempt': 1, 'arguments_complete': True})
        self.assertEqual(diverged['state'], 'rejected')
        self.assertEqual(diverged['reason'], 'stream_diverged')

    def test_irreversible_and_schema_rules_still_apply_to_streamed_calls(self):
        buf = proto.ToolCallBuffer()
        irreversible = buf.accept({'call_id': 'c6', 'tool': 'delete', 'arguments_fragment': '{}',
                                   'fragment_offset': 0, 'fragment_attempt': 0, 'arguments_complete': True})
        self.assertEqual(irreversible['state'], 'rejected')
        invalid = buf.accept({'call_id': 'c7', 'tool': 'click_point',
                              'arguments_fragment': '{"x":1,"y":2}',
                              'fragment_offset': 0, 'arguments_complete': True})
        self.assertEqual(invalid['state'], 'rejected')
        self.assertEqual(invalid['reason'], 'schema_validation')
        bad_offset = buf.accept({'call_id': 'c8', 'tool': 'open_app', 'arguments_fragment': '{}',
                                 'fragment_offset': -1})
        self.assertEqual(bad_offset['state'], 'rejected')
        self.assertEqual(bad_offset['reason'], 'invalid_stream_offset')


class ServiceToolFragmentTests(unittest.TestCase):
    def test_service_accepts_offset_fields_and_refuses_to_execute_until_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final=''))
            try:
                sid = create_attached(svc, events)
                first = svc.handle_control(sid, {'type': 'tool.fragment', 'call_id': 'svc1', 'tool': 'open_app',
                                                 'arguments_fragment': '{"application":',
                                                 'fragment_offset': 0, 'fragment_attempt': 0})
                self.assertEqual(first['state'], 'buffering')
                self.assertEqual(actions, [])
                second = svc.handle_control(sid, {'type': 'tool.fragment', 'call_id': 'svc1', 'tool': 'open_app',
                                                  'arguments_fragment': ' "chrome"}', 'fragment_offset': 15,
                                                  'fragment_attempt': 0, 'arguments_complete': True})
                self.assertIn(second['state'], ('ready', 'verified', 'succeeded'))
                self.assertTrue(any(e['type'] == 'tool_call_ready' for e in events))
                self.assertEqual(len(actions), 1)
                self.assertEqual(actions[0]['action']['action'], 'open_app')
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
