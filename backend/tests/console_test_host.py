"""Loopback host for the page tests: the real console routes and real shells, nothing else of AXX. Stops when stdin closes."""
import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

from backend.agents.console import ConsoleService
from backend.agents.http_api import EvolutionHTTP


def main(space_folder):
    runtime = SimpleNamespace(inference_adapter=None, inference_provider=None, sentinel=SimpleNamespace(),
                              consoles=ConsoleService(), spaces=SimpleNamespace(folder=lambda _sid: space_folder))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send_json(self, status, value):
            data = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('content-type', 'application/json')
            self.send_header('content-length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _route(self, call):
            try:
                call()
            except ValueError as exc:
                self._send_json(400, {'error': str(exc)})

        def do_GET(self):
            self._route(lambda: EvolutionHTTP(self).get(urllib.parse.urlsplit(self.path).path))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('content-length') or 0)) or b'{}')
            self._route(lambda: EvolutionHTTP(self).post(self.path, body))

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.evolution_runtime = runtime
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(server.server_port, flush=True)
    sys.stdin.read()
    server.shutdown()
    runtime.consoles.close()


if __name__ == '__main__':
    main(sys.argv[1])
