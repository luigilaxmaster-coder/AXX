"""Unit & HTTP diagnostics tests for Router stage budgets, Ollama warm-load, and failure classification."""
from __future__ import annotations

import http.server
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from backend.agents.http_api import ActInferenceError
from backend.inference.router import (
    FAILURE_CATEGORIES,
    Router,
    UpstreamError,
    classify_failure,
)
from backend.tests.test_acts_inference import _EchoModel, _Server, act_spec, provider


class _OllamaMockHandler(http.server.BaseHTTPRequestHandler):
    mode = 'ok'  # ok | oom_load | slow_load | swap
    loaded: list[str] = []
    ps_calls = 0
    gen_calls = 0
    chat_calls = 0

    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == '/api/ps':
            type(self).ps_calls += 1
            data = json.dumps({'models': [{'name': m} for m in type(self).loaded]}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(length))
        if self.path == '/api/generate':
            type(self).gen_calls += 1
            if type(self).mode == 'oom_load':
                err = json.dumps({'error': 'model requires more system memory (4.8 GiB) than available'}).encode()
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return
            if type(self).mode == 'slow_load':
                time.sleep(2.5)
                err = json.dumps({'model': body['model'], 'done': True}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(err)
                return
            type(self).loaded = [body['model']]
            ok = json.dumps({'model': body['model'], 'done': True}).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(ok)))
            self.end_headers()
            self.wfile.write(ok)
            return
        if self.path == '/v1/chat/completions':
            type(self).chat_calls += 1
            reply = json.dumps({
                'id': 'cmpl-1',
                'model': body['model'],
                'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': 'VEREDICTO: APROBADO'}}],
            }).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)
            return
        self.send_error(404)


class _TimeoutModel(_EchoModel):
    delay_s = 2.0

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        time.sleep(type(self).delay_s)
        try:
            self.send_response(200)
            self.end_headers()
        except OSError:
            pass


class RouterDiagnosticsTests(unittest.TestCase):
    def test_all_9_failure_categories_classified_cleanly(self):
        cases = [
            ('model_load_timeout', dict(message='timed out', status=504, stage='model_load')),
            ('inference_timeout', dict(message='Transport connection error: timed out', status=503, stage='inference')),
            ('memory_oom', dict(message='model requires more system memory than is available', status=500, stage='model_load')),
            ('cpu_saturation', dict(message='server busy cpu saturation', status=529, stage='inference')),
            ('model_swap', dict(message='timed out during swap', status=503, stage='inference', model_swap_detected=True)),
            ('provider_error', dict(message='Upstream HTTP 502 bad gateway', status=502, stage='inference')),
            ('cancelled', dict(message='Request cancelled', status=None, cancelled=True)),
            ('planning_error', dict(message='Invalid output_schema json', status=422, stage='inference')),
            ('adapter_defect', dict(message='Inference worker exited without a result', status=None, stage='inference')),
        ]
        seen = set()
        for expected, kw in cases:
            got = classify_failure(**kw)
            self.assertEqual(got, expected, kw)
            seen.add(got)
        self.assertEqual(seen, set(FAILURE_CATEGORIES))

    def test_ollama_warm_load_stage_and_swap_telemetry_and_oom_error(self):
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _OllamaMockHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = {
                'allow_paid': False,
                'timeout_seconds': 5,
                'global_deadline_seconds': 10,
                'max_attempts': 1,
                'providers': [{
                    'name': 'ollama-local',
                    'base_url': f'http://127.0.0.1:{srv.server_port}/v1',
                    'model': 'qwen2.5:7b-instruct',
                    'api_key_env': 'OLLAMA_UNUSED',
                    'enabled': True,
                    'free_confirmed': True,
                    'cost_evidence': 'direct_local',
                    'route_kind': 'direct',
                    'daily_attempt_limit': 50,
                    'capabilities': ['text'],
                }],
            }
            router = Router(cfg, state=Path(tmp) / 'r.db')
            try:
                _OllamaMockHandler.mode = 'ok'
                _OllamaMockHandler.loaded = ['llama3.2:1b']
                _OllamaMockHandler.ps_calls = _OllamaMockHandler.gen_calls = _OllamaMockHandler.chat_calls = 0
                res = router.chat({'messages': [{'role': 'user', 'content': 'hi'}], 'provider_name': 'ollama-local', 'model': 'qwen2.5:7b-instruct'})
                tel = res['axx_router']['stage_telemetry']
                self.assertEqual(_OllamaMockHandler.ps_calls, 1)
                self.assertEqual(_OllamaMockHandler.gen_calls, 1)
                self.assertEqual(_OllamaMockHandler.chat_calls, 1)
                self.assertTrue(tel['model_swap_detected'])
                self.assertFalse(tel['already_loaded'])
                self.assertIsNone(tel['failure_category'])

                # Next call finds qwen already loaded -> zero warm-load /api/generate call!
                res2 = router.chat({'messages': [{'role': 'user', 'content': 'hi2'}], 'provider_name': 'ollama-local', 'model': 'qwen2.5:7b-instruct'})
                self.assertEqual(_OllamaMockHandler.gen_calls, 1)
                self.assertTrue(res2['axx_router']['stage_telemetry']['already_loaded'])

                # Memory OOM in warm-load raises memory_oom without calling /v1/chat/completions
                _OllamaMockHandler.loaded = []
                _OllamaMockHandler.mode = 'oom_load'
                with self.assertRaises(UpstreamError) as ctx:
                    router.chat({'messages': [{'role': 'user', 'content': 'hi3'}], 'provider_name': 'ollama-local', 'model': 'qwen2.5:7b-instruct'})
                self.assertEqual(ctx.exception.failure_category, 'memory_oom')
                self.assertEqual(ctx.exception.stage_telemetry['stage_failed'], 'model_load')
                self.assertEqual(_OllamaMockHandler.chat_calls, 2)
            finally:
                router.close()
                srv.shutdown()
                srv.server_close()

    def test_team_run_timeout_is_never_mislabeled_model_mismatch(self):
        _TimeoutModel.seen = []
        _TimeoutModel.delay_s = 2.5
        srv_http = http.server.ThreadingHTTPServer(('127.0.0.1', 0), _TimeoutModel)
        threading.Thread(target=srv_http.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as tmp:
            p = provider('loop-slow', f'http://127.0.0.1:{srv_http.server_port}/v1', 'model-alpha')
            srv = _Server(Path(tmp), [p])
            srv.adapter.update_config({
                'allow_paid': False,
                'timeout_seconds': 0.5,
                'global_deadline_seconds': 1.0,
                'max_attempts': 1,
                'providers': [p],
            })
            try:
                srv.rt.flags.set_flag('agent_profiles_v1', True, reason='diag test')
                srv.api.request('POST', '/axx-api/agents/v1/profiles', act_spec('act-a', 'A', 'Core', 'loop-slow', 'model-alpha'))
                srv.api.request('POST', '/axx-api/agents/v1/profiles', act_spec('act-b', 'B', 'Helix', 'loop-slow', 'model-alpha', role='QA'))
                code, res = srv.api.request('POST', '/axx-api/agents/v1/teams/run', {
                    'conversation_id': 'conv-diag',
                    'run_id': 'run-timeout-1',
                    'prompt': 'A, haz una prueba rápida. B, verifica.',
                })
                self.assertEqual(code, 400)
                err = res['error']
                self.assertNotEqual(err['code'], 'MODEL_MISMATCH', res)
                self.assertIn(err['code'], ('UPSTREAM_TEMPORARY', 'DEADLINE_EXCEEDED'), res)
                self.assertEqual(err['failure_category'], 'inference_timeout', res)
                graph = srv.rt.task_graph.get_graph('run-timeout-1')
                statuses = [n.get('status') or n.get('state') for n in graph.get('nodes', graph.get('tasks', []))]
                self.assertIn('failed', statuses, graph)
            finally:
                srv.close()
                srv_http.shutdown()
                srv_http.server_close()


if __name__ == '__main__':
    unittest.main()
