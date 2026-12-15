import json
import unittest

from backend.inference.router import (
    RequestError, UpstreamError, _prepare_http_request, _validate_local_choice, local_choice_schema,
)


class LocalChoiceTests(unittest.TestCase):
    def test_only_explicit_local_ollama_receives_choice_schema(self):
        provider = dict(kind='ollama', name='ollama-loopback', base_url='http://127.0.0.1:11434/v1')
        request = dict(model='local', messages=[], output_schema=local_choice_schema(['A', 'B']))
        payload = json.loads(_prepare_http_request(provider, request)[3])
        self.assertNotIn('output_schema', payload)
        self.assertEqual(payload['response_format']['json_schema']['schema'], request['output_schema'])
        for endpoint in (dict(provider, kind='ollama_cloud'), dict(provider, base_url='https://example.org/v1')):
            with self.assertRaises(RequestError):
                _prepare_http_request(endpoint, request)
        for change in (dict(stream=True), dict(tools=[{}]), dict(output_schema={'type':'object'})):
            with self.assertRaises(RequestError):
                _prepare_http_request(provider, request | change)

    def test_abstain_on_duplicate_unknown_or_unbounded_labels(self):
        for labels in ([], ['A'], ['A', ' a '], ['A',''], ['a','b\n'], ['a',None], ['a','b'*129]):
            with self.assertRaises(RequestError):
                local_choice_schema(labels)
        options = ['A', 'B']
        _validate_local_choice({'content':'{"choice":"B"}'}, options)
        for content in ('A', '{}', '{"choice":"C"}', '{"choice":"A","choice":"B"}', '{"choice":"A","x":1}'):
            with self.assertRaises(UpstreamError):
                _validate_local_choice({'content':content}, options)
        with self.assertRaises(UpstreamError):
            _validate_local_choice({'content':'{"choice":"B"}','tool_calls':[{}]}, options)
