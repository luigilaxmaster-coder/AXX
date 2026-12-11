"""Credential-safe final formatting without discarding operational evidence."""
import io
import json
import logging
import sys
import unittest
import uuid

from backend.agents.platform_governance import SecretRedactionFilter, install_global_secret_redaction_filter


class LoggingBoundaryTests(unittest.TestCase):
    def setUp(self):
        install_global_secret_redaction_filter()
        self.secret = 'probe-' + uuid.uuid4().hex

    def test_chained_exception_two_handlers_preserve_original_and_trace(self):
        try:
            try:
                raise ValueError('password=' + self.secret)
            except ValueError as cause:
                raise RuntimeError('client_secret="' + self.secret + ' with spaces"') from cause
        except RuntimeError:
            exc_info = sys.exc_info()
        record = logging.LogRecord('axx.trace', logging.ERROR, 'fixture', 7, 'trace=%s plan=%s',
                                   ('trace-local', 'plan-local'), exc_info)
        record.api_key = self.secret
        record.payload = {'nested': {'authorization': self.secret}}
        original = dict(record.__dict__)
        for pattern in ('%(message)s %(api_key)s %(payload)s', '%(name)s %(message)s'):
            rendered = logging.Formatter(pattern).format(record)
            self.assertNotIn(self.secret, rendered)
            for expected in ('ValueError', 'RuntimeError', 'trace-local', 'plan-local', 'direct cause'):
                self.assertIn(expected, rendered)
        self.assertIs(record.exc_info, original['exc_info'])
        self.assertEqual(str(record.exc_info[1]), 'client_secret="' + self.secret + ' with spaces"')
        self.assertEqual(record.payload, original['payload'])

    def test_quoted_json_url_bearer_and_open_quotes(self):
        samples = ['password="' + self.secret + ' with spaces"',
                   "{'api_key': '" + self.secret + " with spaces'}",
                   'Bearer ' + self.secret, 'password="' + self.secret + ' unfinished',
                   'https://someone:' + self.secret + '@example.invalid/']
        for sample in samples:
            with self.subTest(sample_kind=sample.split('=')[0][:15]):
                self.assertNotIn(self.secret, SecretRedactionFilter.redact_text(sample))
        rendered = SecretRedactionFilter.redact_text(json.dumps({'password': self.secret + ' with spaces'}))
        self.assertEqual(json.loads(rendered), {'password': '[REDACTED]'})

    def test_structured_values_cycles_stack_and_numeric_metrics(self):
        cycle = {'secret': self.secret}
        cycle['self'] = cycle
        record = logging.LogRecord('axx.trace', logging.ERROR, 'fixture', 7, 'trace-local', (), None)
        record.payload = [cycle, {'ａｐｉ＿ｋｅｙ': self.secret}]
        record.input_tokens = 123
        record.fencing_token = 456
        record.stack_info = 'Stack marker\npassword=' + self.secret
        result = logging.Formatter('%(message)s %(payload)s %(input_tokens)d %(fencing_token)d').format(record)
        self.assertNotIn(self.secret, result)
        self.assertIn('123 456', result)
        self.assertIn('Stack marker', result)
        self.assertIn('[TRUNCATED]', result)

    def test_oversized_extra_cannot_survive_sanitized_copy_budget(self):
        record = logging.LogRecord('axx.trace', logging.ERROR, 'fixture', 7, 'trace-local', (), None)
        record.payload = [0] * 5000
        record.__dict__.update({f'field_{i}': 'safe' for i in range(5000)})
        record.late_secret = self.secret
        result = logging.Formatter('%(message)s %(late_secret)s').format(record)
        self.assertNotIn(self.secret, result)
        self.assertEqual(result, 'Log formatting failed; sensitive record withheld.')

    def test_real_logger_without_per_handler_filter_and_idempotent_install(self):
        sink = io.StringIO()
        handler = logging.StreamHandler(sink)
        handler.setFormatter(logging.Formatter('%(message)s %(access_token)s'))
        logger = logging.getLogger('axx.boundary.private.fixture')
        prior = logger.handlers[:], logger.propagate, logger.level
        try:
            logger.handlers = [handler]
            logger.propagate = False
            logger.setLevel(logging.ERROR)
            formatter = logging.Formatter.format
            install_global_secret_redaction_filter()
            self.assertIs(logging.Formatter.format, formatter)
            try:
                raise RuntimeError('api_key=' + self.secret)
            except RuntimeError:
                logger.exception('trace-real-consumer', extra={'access_token': self.secret})
            self.assertNotIn(self.secret, sink.getvalue())
            self.assertIn('trace-real-consumer', sink.getvalue())
            self.assertIn('RuntimeError', sink.getvalue())
        finally:
            logger.handlers, logger.propagate, logger.level = prior
            handler.close()


if __name__ == '__main__':
    unittest.main()
