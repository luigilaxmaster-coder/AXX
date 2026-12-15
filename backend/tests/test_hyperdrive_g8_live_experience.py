import http.client
import json
import threading
import unittest

from backend.agents.hyperdrive_session import RUNTIME_STATE_LABELS_ES, RUNTIME_STATES
from backend.server import AxxBridgeHandler, ThreadedHTTPServer


class HyperdriveLiveExperienceTests(unittest.TestCase):
    def test_hyperdrive_http_status_correct_interrupt_and_labels(self):
        self.assertEqual(set(RUNTIME_STATE_LABELS_ES.keys()), set(RUNTIME_STATES))

        server = ThreadedHTTPServer(('127.0.0.1', 0), AxxBridgeHandler)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            headers = {
                'Host': f'127.0.0.1:{port}',
                'Authorization': f'Bearer {server.host_token}',
                'Content-Type': 'application/json',
            }

            def request(method, path, payload=None):
                body = json.dumps(payload).encode('utf-8') if payload is not None else None
                hdrs = dict(headers)
                if body is not None:
                    hdrs['Content-Length'] = str(len(body))
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                conn.request(method, path, body=body, headers=hdrs)
                resp = conn.getresponse()
                data = json.loads(resp.read().decode('utf-8'))
                conn.close()
                return resp.status, data

            # 1. Initial Hyperdrive status
            code, st = request('GET', '/axx-api/agents/v1/hyperdrive/status')
            self.assertEqual(code, 200)
            self.assertEqual(st['state'], 'idle')
            self.assertEqual(st['label_es'], 'En espera')
            self.assertIn(st['hardware_profile'], ('laptop_iris_xe', 'desktop_rtx_8gb'))

            # 2. Live barge-in correction transitions runtime to interpreting
            code, corr = request('POST', '/axx-api/agents/v1/hyperdrive/correct', {'instruction': 'Abre el presupuesto'})
            self.assertEqual(code, 200)
            self.assertEqual(corr['state'], 'interpreting')
            self.assertEqual(corr['label_es'], 'Interpretando')
            self.assertEqual(corr['corrections_count'], 1)
            self.assertEqual(corr['goal'], 'Abre el presupuesto')

            # 3. Live interrupt halts cleanly into paused
            code, halted = request('POST', '/axx-api/agents/v1/hyperdrive/interrupt', {'reason': 'escape'})
            self.assertEqual(code, 200)
            self.assertEqual(halted['state'], 'paused')
            self.assertEqual(halted['label_es'], 'Pausado')
            self.assertTrue(halted['receipt']['silences_audio'])

            # 4. OMNIS overview includes live hyperdrive status
            code, ov = request('GET', '/axx-api/agents/v1/omnis/overview')
            self.assertEqual(code, 200)
            self.assertIn('hyperdrive', ov)
            self.assertEqual(ov['hyperdrive']['state'], 'paused')
        finally:
            if getattr(server, 'evolution_runtime', None) is not None:
                server.evolution_runtime.close()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
