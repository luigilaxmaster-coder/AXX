"""Offline tests. Mock identity, catalog transport and synthetic completions."""
import base64
import io
import json
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import bench_dive_modalities as bench

PRIVATE = 'not-for-logs'
TOOL = {'type': 'function', 'function': {'name': 'open_app', 'arguments': json.dumps({'app': bench.APP})}}


class Modalities(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.reply = None
        self.catalog = list(bench.MODELS)
        self.configs = [(bench.arena.OFFICIAL_BASE, PRIVATE, PRIVATE)]
        def start(obj, key, **kwargs):
            mock = patch.object(obj, key, **kwargs)
            self.addCleanup(mock.stop)
            return mock.start()
        start(bench.arena, 'provider_configs', return_value=self.configs)
        self.verify = start(bench.arena, 'verify_auth', return_value={'auth_verified': True})
        self.opener = start(bench.urllib.request, 'build_opener')
        self.opener.return_value.open.side_effect = self.respond
        start(bench.urllib.request, 'urlopen', side_effect=AssertionError('live network disabled'))

    def respond(self, req, timeout):
        self.requests.append(req)
        if req.get_method() == 'GET':
            return io.BytesIO(json.dumps({'data': [{'id': m} for m in self.catalog]}).encode())
        if isinstance(self.reply, Exception):
            raise self.reply
        body = json.loads(req.data)
        if 'tools' in body:
            msg = {'tool_calls': [TOOL], 'content': PRIVATE}
        else:
            msg = {'content': json.dumps(bench.TARGET)}
        result = {'choices': [{'message': msg}], 'usage': {'total_tokens': 8}}
        return io.BytesIO(json.dumps(self.reply if self.reply is not None else result).encode())

    def test_bound_auth_privacy_and_image(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as sink:
            output = Path(tmp, 'receipt.json')
            self.assertEqual(bench.main(['--output', str(output)]), 0)
            text = output.read_text()
            for s in (PRIVATE, bench.APP, 'base64', 'tool_calls', 'content', 'messages'):
                self.assertNotIn(s, text + sink.getvalue())
            with self.assertRaises(FileExistsError):
                bench.main(['--output', str(output)])
        report = json.loads(text)
        self.assertEqual([report[k] for k in ('planned', 'attempted', 'evaluated', 'passed')], [4]*4)
        self.verify.assert_called_once()
        self.assertEqual(len(self.requests), 5)
        for args in self.opener.call_args_list:
            self.assertIsInstance(args.args[0], bench.NoRedirect)
        catalog = self.requests[0]
        self.assertEqual(catalog.full_url, 'https://ollama.com/v1/models')
        self.assertFalse(catalog.has_header('Authorization'))
        for req in self.requests[1:]:
            self.assertEqual(req.full_url, 'https://ollama.com/v1/chat/completions')
            self.assertTrue(req.has_header('Authorization'))
            self.assertNotIn('Authorization', req.headers)
        for r in report['results']:
            self.assertEqual(r['total_tokens'], 8)
            self.assertGreaterEqual(r['latency_ms'], 0)
        body = json.loads(self.requests[-1].data)
        self.assertNotIn('tools', body)
        parts = body['messages'][0]['content']
        self.assertNotRegex(parts[0]['text'], r'[2-9]')
        png = base64.b64decode(parts[1]['image_url']['url'].split(',')[1])
        im = Image.open(io.BytesIO(png))
        self.assertEqual(im.info, {})
        hits = [(row, col) for row in range(1,5) for col in range(1,5)
                if im.getpixel((col*96-48, row*96-48)) == (255, 113, 0)]
        self.assertEqual(hits, [(3, 2)])

    def test_abort(self):
        for code in (401,403,429):
            self.requests.clear()
            self.reply = urllib.error.HTTPError('url', code, PRIVATE, {}, None)
            result = bench.benchmark()
            self.assertEqual(len(self.requests), 2)
            self.assertEqual(result['error'], f'HTTP_{code}')
            self.assertEqual((result['status'], result['attempted'], result['evaluated']), ('BLOCKED', 1, 0))
            self.assertNotIn(PRIVATE, json.dumps(result))

    def test_invalid_auth_and_endpoint(self):
        self.verify.side_effect = ValueError('HTTP 429')
        self.assertEqual(bench.benchmark()['error'], 'HTTP_429')
        self.verify.side_effect = None
        self.configs[:] = [('https://incorrect.invalid/v1', PRIVATE, PRIVATE)]
        self.assertEqual(bench.benchmark()['error'], 'INVALID_ENDPOINT')
        self.opener.assert_not_called()

    def test_missing_model_mismatch_and_multiple_calls(self):
        self.catalog.pop()
        self.reply = {'choices': [{'message': {'tool_calls': [TOOL, TOOL], 'content': json.dumps(bench.TARGET)}}]}
        result = bench.benchmark()
        self.assertEqual(result['status'], 'PARTIAL')
        self.assertEqual((result['attempted'], result['passed']), (2, 0))
        self.assertFalse(bench.score('tools', {'content': json.dumps(TOOL)}))
        self.assertFalse(bench.score('tools', {'tool_calls': [{'type':'function','function':{
            'name':'open_app','arguments':json.dumps({'app':'Liravae Mesh'})}}]}))
        self.assertFalse(bench.score('vision', {'content': '{"row":3.0,"column":2}'}))

    def test_reject_duplicate_or_private_response(self):
        self.reply = {'choices': [{'message': {'content': '{"row":2,"row":3,"column":2}', 'secret': PRIVATE}}]}
        result = bench.benchmark()
        self.assertEqual(result['status'], 'FAIL')
        self.assertNotIn(PRIVATE, json.dumps(result))
        self.reply = {'error': PRIVATE}
        result = bench.benchmark()
        self.assertEqual(result['evaluated'], 0)
        self.assertNotIn(PRIVATE, json.dumps(result))


if __name__ == '__main__':
    unittest.main()
