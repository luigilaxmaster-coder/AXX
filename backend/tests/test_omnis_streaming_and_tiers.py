"""Unit tests for real SSE streaming, tool-call buffering, cancellation, and multi-provider tiers."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.inference.router import Router, RouterError, UpstreamError, http_stream_transport
from backend.inference.tier_router import IntelligenceTierRouter


class StreamingAndTierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / 'state.db'

    def _start_server(self, handler):
        srv = HTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()

        def stop_server():
            # Closing the socket before shutdown races the Windows selector.
            # One cleanup keeps the order explicit despite unittest's LIFO stack.
            srv.shutdown()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive(), 'SSE fixture server did not stop')
            srv.server_close()

        self.addCleanup(stop_server)
        return srv

    def test_openai_sse_streaming_and_complete_tool_calls(self):
        events = [
            b'data: {"model":"gemma4:31b","choices":[{"delta":{"content":"Hola "}}]}\n\n',
            b'data: {"model":"gemma4:31b","choices":[{"delta":{"content":"OMNIS"}}]}\n\n',
            b'data: {"model":"gemma4:31b","choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"get_status","arguments":"{\\"scope\\":"}}]}}]}\n\n',
            b'data: {"model":"gemma4:31b","choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\\"ok\\"}"}}]},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":12,"completion_tokens":8}}\n\n',
            b'data: [DONE]\n\n',
        ]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                for chunk in events:
                    self.wfile.write(chunk)
                    self.wfile.flush()

        srv = self._start_server(Handler)

        deltas = []
        os.environ['TEST_STREAM_KEY'] = 'synthetic-only'
        provider = {
            'name': 'ollama-fixture',
            'kind': 'ollama_cloud',
            'base_url': f'http://127.0.0.1:{srv.server_port}/v1',
            'protocol': 'openai',
            'model': 'gemma4:31b',
            'api_key_env': 'TEST_STREAM_KEY',
            'enabled': True,
            'free_confirmed': True,
            'daily_attempt_limit': 10,
            'capabilities': ['text', 'tools'],
        }
        router = Router({'allow_paid': False, 'providers': [provider]}, state=self.state)
        self.addCleanup(router.close)

        res = router.chat_stream(
            {'provider_name': 'ollama-fixture', 'messages': [{'role': 'user', 'content': 'hi'}]},
            on_chunk=deltas.append,
        )
        msg = res['choices'][0]['message']
        self.assertEqual(msg['content'], 'Hola OMNIS')
        self.assertEqual(msg['tool_calls'][0]['function']['name'], 'get_status')
        self.assertEqual(json.loads(msg['tool_calls'][0]['function']['arguments']), {'scope': 'ok'})
        self.assertGreaterEqual(len([d for d in deltas if d['type'] == 'text_delta']), 2)
        self.assertTrue(res['stream_metrics']['streamed'])
        # A model of this PC is still loaded before its clock starts.
        with patch('backend.inference.router._warm_load_ollama_model', return_value={'warmed': True, 'model_load_ms': 1.0, 'model_swap_detected': False}) as warm:
            router.chat_stream({'provider_name': 'ollama-fixture', 'messages': [{'role': 'user', 'content': 'hi'}]})
        self.assertTrue(warm.called)

    def test_incomplete_tool_json_in_stream_is_rejected(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"bad","arguments":"{\\"cut\\":"}}]}}]}\n\n')
                self.wfile.write(b'data: [DONE]\n\n')

        srv = self._start_server(Handler)

        provider = {
            'base_url': f'http://127.0.0.1:{srv.server_port}/v1',
            'protocol': 'openai',
            'model': 'test',
            'api_key_env': 'TEST_STREAM_KEY',
        }
        with self.assertRaises(UpstreamError):
            http_stream_transport(provider, {'model': 'test', 'messages': [{'role': 'user', 'content': 'hi'}]}, 5)

    def test_anthropic_sse_streaming_and_cancellation(self):
        events = [
            b'event: message_start\ndata: {"type":"message_start","message":{"model":"claude-sonnet-5-5","usage":{"input_tokens":10}}}\n\n',
            b'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Claude "}}\n\n',
            b'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"live"}}\n\n',
            b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":5}}\n\n',
            b'event: message_stop\ndata: {"type":"message_stop"}\n\n',
        ]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                _ = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                for chunk in events:
                    self.wfile.write(chunk)
                    self.wfile.flush()

        srv = self._start_server(Handler)

        provider = {
            'base_url': f'http://127.0.0.1:{srv.server_port}/v1',
            'protocol': 'anthropic',
            'model': 'claude-sonnet-5-5',
            'api_key_env': 'TEST_STREAM_KEY',
        }
        res = http_stream_transport(provider, {'model': 'claude-sonnet-5-5', 'messages': [{'role': 'user', 'content': 'hi'}]}, 5)
        self.assertEqual(res['choices'][0]['message']['content'], 'Claude live')
        self.assertEqual(res['usage']['input_tokens'], 10)
        self.assertEqual(res['usage']['output_tokens'], 5)

        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(RouterError) as ctx:
            http_stream_transport(
                provider,
                {'model': 'claude-sonnet-5-5', 'messages': [{'role': 'user', 'content': 'hi'}]},
                5,
                cancel_event=cancel,
            )
        self.assertEqual(ctx.exception.code, 'CANCELLED')

    def test_tier_router_bindings_and_no_silent_fallback(self):
        tiers = IntelligenceTierRouter(self.state)
        self.addCleanup(tiers.close)
        cfg = {
            'providers': [
                {'name': 'axx 11', 'kind': 'ollama_cloud', 'model': 'gemma4:31b', 'enabled': True, 'billing_allowed': True, 'capabilities': ['text', 'tools']},
                {'name': 'axx1', 'kind': 'anthropic', 'model': 'claude-sonnet-5-5', 'enabled': True, 'billing_allowed': True, 'capabilities': ['text', 'tools', 'vision']},
            ]
        }
        tiers.bind_tier('OPERATOR', 'axx 11', 'gemma4:31b')
        tiers.bind_tier('ARCHITECT', 'axx1', 'claude-sonnet-5-5')
        self.assertEqual(tiers.resolve('sentinel', cfg)['tier'], 'REFLEX')
        self.assertFalse(tiers.resolve('sentinel', cfg)['remote_inference'])
        self.assertEqual(tiers.resolve('autopilot', cfg)['provider_name'], 'axx 11')
        self.assertEqual(tiers.resolve('guardian', cfg)['provider_name'], 'axx1')
        with self.assertRaises(ValueError):
            tiers.resolve('autopilot', cfg, required_capabilities=('vision',))
        with self.assertRaises(ValueError):
            tiers.bind_tier('REFLEX', 'axx 11')


if __name__ == '__main__':
    unittest.main()
