"""Consolidated regression tests for Global Recovery + OMNIS 0.23.18 integration."""
from __future__ import annotations

import json
import unittest

from backend.connect.registry import UI_CAPABILITIES, validate_ui
from backend.inference.router import _prepare_http_request


class ConsolidatedRecoveryTests(unittest.TestCase):
    def test_anthropic_protocol_translates_tool_use_and_coalesced_tool_results(self):
        provider = {'protocol': 'anthropic', 'base_url': 'https://api.anthropic.com/v1', 'model': 'claude-sonnet-4-5'}
        body = {
            'model': 'claude-sonnet-4-5',
            'messages': [
                {'role': 'system', 'content': 'System instructions'},
                {'role': 'user', 'content': 'Consulta estado OMNIS y misiones'},
                {
                    'role': 'assistant',
                    'content': '',
                    'tool_calls': [
                        {'id': 'toolu_1', 'type': 'function', 'function': {'name': 'axx_omnis_status', 'arguments': '{}'}},
                        {'id': 'toolu_2', 'type': 'function', 'function': {'name': 'axx_missions_status', 'arguments': '{}'}},
                    ],
                },
                {'role': 'tool', 'tool_call_id': 'toolu_1', 'content': '{"state":"succeeded","output":{"version":"0.23.18"}}'},
                {'role': 'tool', 'tool_call_id': 'toolu_2', 'content': '{"state":"succeeded","output":{"missions":[]}}'},
            ],
        }
        anthropic, url, _headers, raw_bytes = _prepare_http_request(provider, body)
        self.assertTrue(anthropic)
        self.assertTrue(url.endswith('/messages'))
        payload = json.loads(raw_bytes.decode('utf-8'))
        self.assertEqual(len(payload['messages']), 3)
        self.assertEqual(payload['messages'][1]['role'], 'assistant')
        self.assertEqual([b['type'] for b in payload['messages'][1]['content']], ['tool_use', 'tool_use'])
        self.assertEqual(payload['messages'][2]['role'], 'user')
        self.assertEqual([b['type'] for b in payload['messages'][2]['content']], ['tool_result', 'tool_result'])
        self.assertEqual([b['tool_use_id'] for b in payload['messages'][2]['content']], ['toolu_1', 'toolu_2'])

    def test_magic_pen_ui_capability_registered_and_validated(self):
        self.assertIn('axx.ui.magic_pen', UI_CAPABILITIES)
        for action in ('open', 'close', 'status', 'explain', 'diagram', 'scene_3d', 'guide'):
            validate_ui('axx.ui.magic_pen', {'action': action, 'question': 'Explica esto'})
        with self.assertRaises(ValueError):
            validate_ui('axx.ui.magic_pen', {'action': 'unsupported'})


if __name__ == '__main__':
    unittest.main()
