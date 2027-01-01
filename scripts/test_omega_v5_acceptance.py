"""Hermetic evidence-contract tests: no Axx, providers or production state."""
import csv
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('omega_v5_acceptance', Path(__file__).with_name('omega_v5_acceptance.py'))
omega = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(omega)
HEAD = 'a' * 40


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'scripts').mkdir()
        (self.root / 'scripts/omega_v5_acceptance.py').write_text('fixture aggregator', encoding='utf-8')
        (self.root / 'implementation.py').write_text('fixture implementation', encoding='utf-8')
        with (self.root / 'matrix.csv').open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=['requirement_id', 'status', 'evidence_ref'])
            writer.writeheader()
            for i in range(1, 90):
                writer.writerow({'requirement_id': f'R{i:02}', 'status': 'BLOCKED' if i == 1 else 'PARTIAL', 'evidence_ref': 'historical'})
        (self.root / 'ff.md').write_text('\n'.join(f'| FF{i:02} | Case {i} | fixture | physical pending |' for i in range(1, 31)), encoding='utf-8')
        self.manifest = {'kind': 'OMEGA_V_ACCEPTANCE_INPUT_V1', 'source_commit': HEAD,
                         'source_files_sha256': {name: omega.sha256(self.root / name) for name in
                                                ('scripts/omega_v5_acceptance.py', 'implementation.py', 'matrix.csv', 'ff.md')},
                         'matrix': self.record('matrix.csv'), 'freefall': self.record('ff.md'), 'receipts': []}
        (self.root / 'test.log').write_text('10 passed', encoding='utf-8')
        self.receipt = {'kind': 'OMEGA_V_SOURCE_TEST_RECEIPT_V1', 'id': 'live-tests',
                        'scope': 'SOURCE_FIXTURE', 'source_commit': HEAD,
                        'source_files_sha256': dict(self.manifest['source_files_sha256']),
                        'command': ['python', '-m', 'pytest', 'test_fixture.py'],
                        'status': 'PASS', 'exit_code': 0, 'tests_passed': 10, 'tests_failed': 0,
                        'artifacts': [self.record('test.log')]}

    def record(self, name):
        return {'path': name, 'sha256': omega.sha256(self.root / name)}

    def save_receipt(self):
        (self.root / 'receipt.json').write_text(json.dumps(self.receipt), encoding='utf-8')
        self.manifest['receipts'] = [{'id': 'live-tests', 'coverage': ['R01', 'FF01'], **self.record('receipt.json')}]

    def report(self):
        path = self.root / 'manifest.json'
        path.write_text(json.dumps(self.manifest), encoding='utf-8')
        with patch.object(omega, 'git_head', return_value=HEAD):
            return omega.aggregate(self.root, path)

    def test_pass_is_source_only_and_preserves_matrix_and_ff30(self):
        self.save_receipt()
        result = self.report()
        self.assertEqual(result['source_fixture_verdict'], 'PASS')
        self.assertEqual(result['overall_verdict'], 'BLOCKED')
        self.assertEqual(len(result['requirements']), 89)
        self.assertEqual(len(result['freefall']), 30)
        self.assertEqual(result['requirements'][0]['status'], 'BLOCKED')
        self.assertEqual(result['requirements'][0]['evidence_ref'], 'historical')
        self.assertEqual(result['requirements'][0]['source_fixture_status'], 'PASS')
        self.assertEqual(result['requirements'][1]['source_fixture_status'], 'NOT_VERIFIED')
        self.assertEqual(result['freefall'][-1]['status'], 'NOT_VERIFIED')
        self.assertEqual(result['gates']['release'], 'NOT_AUTHORIZED')

    def test_empty_receipts_unknown_never_passes(self):
        self.assertEqual(self.report()['source_fixture_verdict'], 'NOT_VERIFIED')

    def test_failed_subprocess_overrides_pass_text(self):
        self.receipt['exit_code'] = 1
        self.save_receipt()
        self.assertEqual(self.report()['source_fixture_verdict'], 'FAIL')

    def test_nonpassing_receipt_states_are_preserved(self):
        for status in ('PARTIAL', 'BLOCKED', 'NOT_VERIFIED', 'UNKNOWN', 'FAIL'):
            with self.subTest(status=status):
                self.receipt['status'] = status
                self.save_receipt()
                self.assertEqual(self.report()['source_fixture_verdict'], status)

    def test_receipt_identity_revision_scope_and_hash_validation(self):
        for field, value in [('id', 'other'), ('kind', 'arbitrary'), ('scope', 'INSTALLED'),
                             ('source_commit', 'b' * 40), ('source_files_sha256', {}),
                             ('exit_code', False), ('tests_passed', 0), ('tests_failed', 1),
                             ('artifacts', []), ('command', []), ('status', 'success')]:
            with self.subTest(field=field):
                old = self.receipt[field]
                self.receipt[field] = value
                self.save_receipt()
                self.assertEqual(self.report()['receipts'][0]['status'], 'FAIL')
                self.receipt[field] = old

    def test_tampered_receipt_and_logs_fail(self):
        self.save_receipt()
        (self.root / 'receipt.json').write_text('{}', encoding='utf-8')
        self.assertIn('SHA-256 mismatch', self.report()['receipts'][0]['error'])
        self.save_receipt()
        (self.root / 'test.log').write_text('different', encoding='utf-8')
        self.assertIn('SHA-256 mismatch', self.report()['receipts'][0]['error'])

    def test_missing_or_escaped_artifacts_fail(self):
        for name in ('../outside.log', '/absolute.log', 'C:/absolute.log', 'missing.log', 'scripts\\bad.log'):
            with self.subTest(name=name):
                self.receipt['artifacts'] = [{'path': name, 'sha256': 'a' * 64}]
                self.save_receipt()
                self.assertEqual(self.report()['receipts'][0]['status'], 'FAIL')

    def test_stale_manifest_or_changed_source_rejected(self):
        self.manifest['source_commit'] = 'b' * 40
        with self.assertRaisesRegex(ValueError, 'current full Git HEAD'):
            self.report()
        self.manifest['source_commit'] = HEAD
        (self.root / 'implementation.py').write_text('new revision', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            self.report()

    def test_matrix_and_freefall_cardinality_are_required(self):
        for name in ('matrix.csv', 'ff.md'):
            with self.subTest(name=name):
                original = (self.root / name).read_bytes()
                (self.root / name).write_text('', encoding='utf-8')
                key = 'matrix' if name == 'matrix.csv' else 'freefall'
                self.manifest[key] = self.record(name)
                self.manifest['source_files_sha256'][name] = omega.sha256(self.root / name)
                with self.assertRaises(ValueError):
                    self.report()
                (self.root / name).write_bytes(original)
                self.manifest[key] = self.record(name)
                self.manifest['source_files_sha256'][name] = omega.sha256(self.root / name)

    def test_duplicate_identity_invalid_coverage_and_missing_binding(self):
        self.save_receipt()
        self.manifest['receipts'] *= 2
        with self.assertRaisesRegex(ValueError, 'unique'):
            self.report()
        self.save_receipt()
        self.manifest['receipts'][0]['coverage'] = ['FF31']
        with self.assertRaisesRegex(ValueError, 'coverage'):
            self.report()
        self.save_receipt()
        del self.manifest['source_files_sha256']['scripts/omega_v5_acceptance.py']
        with self.assertRaisesRegex(ValueError, 'binding missing'):
            self.report()

    def test_cli_help_smoke(self):
        result = subprocess.run([sys.executable, str(Path(omega.__file__)), '--help'],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--require-complete', result.stdout)

    def test_cli_exit_policy_and_output_cannot_overwrite(self):
        self.save_receipt()
        self.report()  # Materialize the manifest fixture.
        output = self.root / 'report.json'
        args = ['omega_v5_acceptance.py', '--root', str(self.root), '--manifest', 'manifest.json',
                '--output', str(output), '--require-complete']
        with patch.object(sys, 'argv', args), patch.object(omega, 'git_head', return_value=HEAD):
            self.assertEqual(omega.main(), 1)
        original = output.read_bytes()
        with patch.object(sys, 'argv', args), patch.object(omega, 'git_head', return_value=HEAD), patch.object(sys, 'stderr', new_callable=io.StringIO):
            self.assertEqual(omega.main(), 2)
        self.assertEqual(output.read_bytes(), original)

    def test_malformed_receipt_spec_rejected(self):
        self.manifest['receipts'] = [None]
        with self.assertRaisesRegex(ValueError, 'receipts list required'):
            self.report()


if __name__ == '__main__':
    unittest.main()
