"""An answer is readable while the model writes it, through the same worker, limits and cancellation."""
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from backend.inference.adapter import InferenceAdapter


class PartialAnswerTests(unittest.TestCase):
    def setUp(self):
        self.go, self.bodies, self.whole, self.broken = threading.Event(), [], False, None
        test = self

        class Upstream(BaseHTTPRequestHandler):
            def log_message(self, *args): pass

            def do_POST(self):
                test.bodies.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                if test.whole:  # A server that ignores `stream`.
                    reply = json.dumps({'model': 'm', 'choices': [{'message': {'role': 'assistant', 'content': 'Entera.'}, 'finish_reason': 'stop'}]}).encode()
                    self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(reply)))
                    self.end_headers(); self.wfile.write(reply); return
                self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
                def say(text, reason=None):
                    self.wfile.write(b'data: ' + json.dumps({'choices': [{'delta': {'content': text}, 'finish_reason': reason}]}).encode() + b'\n\n')
                    self.wfile.flush()
                try:
                    say('<think>secreto</think>'); say('Son las tres. ')
                    if test.broken == 'cut': return
                    if test.broken == 'error': self.wfile.write(b'data: {"error": {"message": "overloaded"}}\n\n'); return
                    test.go.wait(20)
                    say('Queda una hora.', 'stop'); self.wfile.write(b'data: [DONE]\n\n')
                except OSError:
                    pass

        self.server = HTTPServer(('127.0.0.1', 0), Upstream)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.env = patch.dict(os.environ, {'PARTIAL_FIXTURE_KEY': 'fixture'}); self.env.start()
        self.adapter = InferenceAdapter({'allow_paid': False, 'providers': [
            {'name': 'Cloud', 'base_url': f'http://127.0.0.1:{self.server.server_port}/v1', 'model': 'm', 'enabled': True,
             'api_key_env': 'PARTIAL_FIXTURE_KEY', 'free_confirmed': True, 'billing_allowed': False, 'daily_attempt_limit': 2, 'privacy': 'public', 'capabilities': ['chat']}]},
            Path(self.tmp.name) / 'state.db')

    def tearDown(self):
        self.go.set(); self.adapter.close(); self.server.shutdown(); self.server.server_close(); self.env.stop(); self.tmp.cleanup()

    def ask(self, request_id, **extra):
        out = []
        worker = threading.Thread(target=lambda: out.append(self.adapter.route({
            'request_id': request_id, 'provider_name': 'Cloud', 'model': 'm', 'selection_mode': 'manual',
            'messages': [{'role': 'user', 'content': 'hora'}], **extra})))
        worker.start()
        return worker, out

    def test_a_server_that_answers_whole_is_still_heard(self):
        self.whole = True
        worker, out = self.ask('whole-1', partials=True)
        worker.join(60)
        self.assertEqual(out[0]['message']['content'], 'Entera.')

    def test_a_cut_answer_is_a_failure_not_an_answer(self):
        for self.broken in ('cut', 'error'):
            with self.subTest(self.broken):
                worker, out = self.ask(self.broken, partials=True)
                worker.join(60)
                self.assertFalse(out[0]['ok'], out)

    def first_words(self, request_id):
        until = time.monotonic() + 30
        while time.monotonic() < until:
            seen = self.adapter.partial(request_id)
            if seen['text']:
                return seen
        self.fail('no partial text arrived')

    def test_text_arrives_before_the_answer_ends_and_counts_once(self):
        worker, out = self.ask('voice-1', partials=True)
        self.assertEqual(self.first_words('voice-1'), {'active': True, 'text': 'Son las tres. '})
        self.assertEqual(out, [])
        self.go.set(); worker.join(20)
        self.assertTrue(out[0]['ok'], out)
        self.assertEqual(out[0]['message']['content'], 'Son las tres. Queda una hora.')
        self.assertTrue(self.bodies[0]['stream'])
        self.assertEqual(self.adapter.router.db.execute('SELECT attempts FROM usage').fetchone()[0], 1)
        self.assertEqual(self.adapter.partial('voice-1', wait=0), {'active': False, 'text': ''})

    def test_cancelling_stops_a_half_written_answer(self):
        worker, out = self.ask('voice-2', partials=True)
        self.first_words('voice-2')
        self.assertTrue(self.adapter.cancel('voice-2'))
        worker.join(10)
        self.assertEqual(out[0]['error']['code'], 'CANCELLED')

    def test_daily_limit_also_stops_live_answers(self):
        self.go.set()
        for n in range(2):
            worker, out = self.ask(f'n{n}', partials=True); worker.join(30); self.assertTrue(out[0]['ok'], out)
        worker, out = self.ask('n3', partials=True); worker.join(30)
        self.assertFalse(out[0]['ok']); self.assertEqual(len(self.bodies), 2)


if __name__ == '__main__':
    unittest.main()
