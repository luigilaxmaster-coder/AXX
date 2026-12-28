"""Unit tests for token-by-token Ollama API streaming (Cloud SSE + local NDJSON)."""
from __future__ import annotations

import io
import json
import os
import threading
import time
import unittest
from unittest.mock import patch

from backend.inference.ollama_stream import OllamaStreamError, OllamaStreamService, _ThinkTagFilter


class _FakeStreamResponse:
    def __init__(self, lines: list[bytes], delay: float = 0.0):
        self._lines = list(lines)
        self._delay = delay
        self.closed = False

    def readline(self, _limit: int = -1) -> bytes:
        if self.closed:
            return b''
        if not self._lines:
            return b''
        if self._delay:
            time.sleep(self._delay)
        return self._lines.pop(0)

    def close(self) -> None:
        self.closed = True


class _FakeOpener:
    def __init__(self, response, capture: dict):
        self._response = response
        self._capture = capture

    def open(self, req, timeout=60):
        self._capture['url'] = req.full_url
        self._capture['headers'] = dict(req.header_items())
        self._capture['body'] = json.loads(req.data.decode('utf-8'))
        self._capture['timeout'] = timeout
        return self._response


class OllamaStreamTests(unittest.TestCase):
    def test_think_tag_filter_strips_split_blocks_in_voice_mode(self):
        flt = _ThinkTagFilter(enabled=True)
        out = ''
        for chunk in ('Hola, ', '<thi', 'nk>razonamiento ', 'interno</th', 'ink>todo listo.'):
            out += flt.feed(chunk)
        out += flt.flush()
        self.assertEqual(out, 'Hola, todo listo.')

    def test_local_ollama_ndjson_streaming(self):
        capture = {}
        resp = _FakeStreamResponse([
            json.dumps({'message': {'content': 'Hola '}, 'done': False}).encode() + b'\n',
            json.dumps({'message': {'content': 'mundo.'}, 'done': False}).encode() + b'\n',
            json.dumps({'message': {'content': ''}, 'done': True, 'done_reason': 'stop'}).encode() + b'\n',
        ])
        svc = OllamaStreamService(local_tags_fetcher=lambda: {'llama3.2:1b'})
        self.addCleanup(svc.close)
        cfg = {'providers': [{'name': 'ollama-local', 'enabled': True, 'base_url': 'http://127.0.0.1:11434/v1', 'model': 'qwen2.5:3b'}]}
        with patch('backend.inference.ollama_stream.urllib.request.build_opener', return_value=_FakeOpener(resp, capture)):
            started = svc.start_stream(cfg, {
                'model': 'llama3.2:1b',
                'messages': [{'role': 'user', 'content': 'di hola'}],
                'request_id': 'req-local-1',
                'max_tokens': 128,
                'voice_turn': True,
            })
            text, cursor = '', 0
            while True:
                poll = svc.poll_stream({'stream_id': started['stream_id'], 'after': cursor})
                text += ''.join(poll['deltas'])
                cursor = poll['next']
                if poll['done']:
                    self.assertIsNone(poll['error'])
                    self.assertEqual(poll['reason'], 'stop')
                    break
        self.assertEqual(text, 'Hola mundo.')
        self.assertEqual(capture['url'], 'http://127.0.0.1:11434/api/chat')
        self.assertEqual(capture['body']['stream'], True)
        self.assertEqual(capture['body']['options']['num_predict'], 128)

    def test_ollama_cloud_sse_streaming_uses_key_without_leaking_it(self):
        capture = {}
        resp = _FakeStreamResponse([
            b'data: {"choices":[{"delta":{"content":"<think>secret</think>Claro, "}}]}\n',
            b'data: {"choices":[{"delta":{"content":"ya voy."},"finish_reason":"stop"}]}\n',
            b'data: [DONE]\n',
        ])
        svc = OllamaStreamService(local_tags_fetcher=set)
        self.addCleanup(svc.close)
        secret = 'test-ollama-cloud-secret-xyz'
        cfg = {'providers': [{
            'name': 'axxx3', 'enabled': True, 'kind': 'ollama_cloud',
            'base_url': 'https://ollama.com/v1', 'model': 'gemma4:31b', 'api_key_env': 'AXX_TEST_OLLAMA_KEY',
        }]}
        with patch.dict(os.environ, {'AXX_TEST_OLLAMA_KEY': secret}), \
                patch('backend.inference.ollama_stream.urllib.request.build_opener', return_value=_FakeOpener(resp, capture)):
            started = svc.start_stream(cfg, {
                'model': 'gemma4:31b',
                'provider_name': 'axxx3',
                'messages': [{'role': 'user', 'content': 'hola'}],
                'request_id': 'req-cloud-1',
                'voice_turn': True,
            })
            self.assertNotIn(secret, json.dumps(started))
            text, cursor = '', 0
            while True:
                poll = svc.poll_stream({'stream_id': started['stream_id'], 'after': cursor})
                self.assertNotIn(secret, json.dumps(poll))
                text += ''.join(poll['deltas'])
                cursor = poll['next']
                if poll['done']:
                    break
        self.assertEqual(text, 'Claro, ya voy.')
        self.assertEqual(capture['url'], 'https://ollama.com/v1/chat/completions')
        self.assertEqual(capture['headers'].get('Authorization'), 'Bearer ' + secret)

    def test_non_ollama_provider_returns_stream_unsupported(self):
        svc = OllamaStreamService(local_tags_fetcher=set)
        self.addCleanup(svc.close)
        cfg = {'providers': [{'name': 'openrouter-free', 'enabled': True, 'base_url': 'https://openrouter.ai/api/v1', 'model': 'openrouter/free'}]}
        with self.assertRaises(OllamaStreamError) as caught:
            svc.start_stream(cfg, {'model': 'openrouter/free', 'provider_name': 'openrouter-free', 'messages': [{'role': 'user', 'content': 'hi'}]})
        self.assertEqual(caught.exception.code, 'STREAM_UNSUPPORTED')

    def test_cancel_stops_active_stream_immediately(self):
        capture = {}
        resp = _FakeStreamResponse([
            json.dumps({'message': {'content': 'uno '}, 'done': False}).encode() + b'\n',
            json.dumps({'message': {'content': 'dos '}, 'done': False}).encode() + b'\n',
            json.dumps({'message': {'content': 'tres'}, 'done': True}).encode() + b'\n',
        ], delay=0.15)
        svc = OllamaStreamService(local_tags_fetcher=lambda: {'llama3.2:1b'})
        self.addCleanup(svc.close)
        cfg = {'providers': [{'name': 'ollama-local', 'enabled': True, 'base_url': 'http://127.0.0.1:11434/v1', 'model': 'llama3.2:1b'}]}
        with patch('backend.inference.ollama_stream.urllib.request.build_opener', return_value=_FakeOpener(resp, capture)):
            started = svc.start_stream(cfg, {
                'model': 'llama3.2:1b', 'messages': [{'role': 'user', 'content': 'cuenta'}], 'request_id': 'req-cancel-1',
            })
            poll = svc.poll_stream({'stream_id': started['stream_id'], 'after': 0})
            self.assertEqual(svc.cancel('req-cancel-1'), 1)
            deadline = time.monotonic() + 2
            while not poll['done'] and time.monotonic() < deadline:
                poll = svc.poll_stream({'stream_id': started['stream_id'], 'after': poll['next']})
            self.assertTrue(poll['done'])
            self.assertTrue(resp.closed)
            self.assertEqual(poll['error']['code'], 'CANCELLED')


if __name__ == '__main__':
    unittest.main()
