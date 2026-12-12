"""Verification suite for Competitive & Cognitive Capabilities (Step 3 / NX-COMPETITIVE-CAPABILITIES)."""
from __future__ import annotations

import os
import hashlib
from pathlib import Path
import sys
import tempfile
import time
import unittest

os.environ.setdefault('NO_PROXY', '127.0.0.1,localhost')
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService


class CompetitiveCapabilitiesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.executor = ActionExecutor(self.work / 'comp.db', workspace_root=self.work / 'artifacts')
        self.commands = CommandService(self.executor)
        self.rt = EvolutionHttpRuntime(self.work / 'comp.db', storage_dir=self.work / 'evo',
                                       action_executor=self.executor, command_service=self.commands)
        self.comp = self.rt.nexus.competitive
        self.comp.allowed_roots = [self.work, self.rt.base_dir]

    def tearDown(self) -> None:
        self.rt.close()
        self.commands.close()
        self.executor.close()
        self.tmp.cleanup()

    def test_chronos_absence_recovery_and_forget_isolation(self) -> None:
        t0 = time.time() - 10
        self.comp.record_chronos(
            kind='decision',
            title='Approved Gate 4 plan',
            source_ref='docs/plan.md',
            conversation_id='conv-secret',
        )
        self.comp.record_chronos(
            kind='file_edit',
            title='Updated runtime router',
            source_ref='backend/router.py',
            conversation_id=None,
        )
        self.comp.record_chronos(
            kind='file_edit',
            title='Other secret project',
            source_ref='backend/other.py',
            conversation_id='conv-public',
        )
        rec_secret = self.comp.absence_recovery(since_ts=t0, conversation_id='conv-secret')
        self.assertEqual(rec_secret['events_count'], 2)
        self.comp.forget_conversation('conv-secret')
        rec_after = self.comp.absence_recovery(since_ts=t0, conversation_id='conv-secret')
        self.assertEqual([e['title'] for e in rec_after['events']], ['Updated runtime router'])

    def test_chronos_http_pages_recent_events_without_losing_equal_timestamps(self):
        from backend.tests.test_evolution3_full_functional_audit import (
            _HttpTestClient, _start_bound_server, _stop_bound_server,
        )
        services = _start_bound_server(self.work / 'http.db', self.work / 'http')
        try:
            server = services[0]
            comp = server.evolution_runtime.nexus.competitive
            client = _HttpTestClient(server.server_port, server.host_token)
            entries = [comp.record_chronos(kind='decision', title=f'Decision {n}', source_ref=f'fixture:{n}',
                                          conversation_id='timeline-chat', occurred_at=1000)
                       for n in range(205)]
            latest = comp.record_chronos(kind='decision', title='Newest decision', source_ref='fixture:latest',
                                        conversation_id='timeline-chat', occurred_at=1001)
            comp.record_chronos(kind='decision', title='Other conversation', source_ref='fixture:other',
                                conversation_id='private-chat', occurred_at=1002)
            body = {'since_ts':0, 'conversation_id':'timeline-chat'}
            code, first = client.request('POST', '/axx-api/agents/v1/competitive/chronos', body)
            self.assertEqual(code, 200, first)
            self.assertEqual(first['events_count'], 200)
            self.assertEqual(first['events'][-1]['entry_id'], latest['entry_id'])
            self.assertTrue(first['has_older'])
            code, second = client.request('POST', '/axx-api/agents/v1/competitive/chronos',
                                         body | {'before':first['next_before']})
            self.assertEqual(code, 200, second)
            self.assertFalse(second['has_older'])
            self.assertIsNone(second['next_before'])
            ids = [e['entry_id'] for e in first['events'] + second['events']]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(set(ids), {e['entry_id'] for e in entries + [latest]})
            code, _ = client.request('POST', '/axx-api/agents/v1/competitive/chronos',
                                     body | {'before':{'occurred_at':'invalid','entry_id':'bad'}})
            self.assertEqual(code, 400)
        finally:
            _stop_bound_server(*services)

    def test_universal_search_knowledge_fabric_and_scope(self) -> None:
        notes = self.work / 'architecture-decisions.md'
        notes.write_text('Decision ADR-99: Use SQLite outbox with strict SHA-256 receipts.\n', encoding='utf-8')
        self.comp.upsert_entity(entity_id='proj-axx', kind='project', canonical_name='AXX Nexus', source_ref='repo:axx')
        self.comp.upsert_entity(entity_id='dec-99', kind='decision', canonical_name='ADR-99 Outbox', source_ref=str(notes))
        self.comp.link_entities(from_entity='proj-axx', relation='decided_in', to_entity='dec-99', evidence_ref=str(notes))

        found = self.comp.universal_search('ADR-99 outbox', roots=[self.work])
        self.assertGreaterEqual(found['count'], 2)
        refs = {c['source_ref'] for c in found['citations']}
        self.assertIn(str(notes.resolve()), refs)
        fabric = self.comp.query_fabric('ADR-99')
        self.assertEqual(len(fabric['entities']), 1)

    def test_meeting_intelligence_consent_and_honest_unknowns(self) -> None:
        with self.assertRaises(PermissionError):
            self.comp.structure_transcript(transcript_text='Secret talk', consent_recorded=False)

        structured = self.comp.structure_transcript(
            transcript_text=(
                'Ana: Acordamos congelar la API v1 antes del despliegue.\n'
                'Luis: Acción: revisar la matriz de conectores para el viernes.\n'
                'Preparar pruebas de carga sin fecha definida.\n'
            ),
            consent_recorded=True,
            meeting_id='mtg-sync-01',
            participants=['Ana', 'Luis'],
        )
        self.assertEqual(len(structured['decisions']), 1)
        self.assertEqual(len(structured['action_items']), 2)
        self.assertEqual(structured['action_items'][0]['owner'], 'Luis')
        self.assertEqual(structured['action_items'][0]['due'], 'viernes')
        self.assertEqual(structured['action_items'][1]['owner'], 'undetermined')
        self.assertEqual(structured['action_items'][1]['due'], 'undetermined')
        self.assertTrue(structured['follow_up_draft']['requires_approval_to_send'])

    def test_nexus_transcript_requires_boolean_consent_and_binds_sources(self):
        text = 'Ana: Acordamos revisar el contrato.\nLuis: Acción: enviar borrador el lunes.'
        for consent in (False, None, 'false', 'true', 1, ['approved']):
            with self.subTest(consent=consent), self.assertRaises(PermissionError):
                self.rt.nexus.execute(instruction='Procesa transcripcion de reunion', mode='query',
                    context_refs={'meeting.intel': {'transcript_text': text, 'consent_recorded': consent}})
        result = self.rt.nexus.execute(instruction='Procesa transcripcion de reunion', mode='query',
            context_refs={'meeting.intel': {'transcript_text': text, 'consent_recorded': True}})
        data = next(x['data'] for x in result['step_results'].values() if x['family'] == 'meeting.intel')
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(data['source_type'], 'supplied_transcript')
        for record in data['decisions'] + data['action_items']:
            self.assertEqual(record['source_ref'], f"meeting:{data['meeting_id']}#L{record['line']}")
        self.assertEqual(data['transcript_sha256'], hashlib.sha256(text.encode()).hexdigest())
        self.assertTrue(any(x['owner'] == 'Luis' and 'enviar borrador' in x['task'] for x in data['action_items']))
        self.assertTrue(data['follow_up_draft']['requires_approval_to_send'])

    def test_document_studio_generates_and_verifies_all_formats(self) -> None:
        for kind, kwargs in (
            ('md', {'sections': ['Section one', 'Section two']}),
            ('html', {'sections': ['HTML paragraph']}),
            ('csv', {'rows': [['item', 'amount'], ['Server', '100']]}),
            ('pdf', {'sections': ['PDF Report Body Line 1', 'Line 2']}),
            ('docx', {'sections': ['DOCX verified body paragraph']}),
            ('xlsx', {'rows': [['Metric', 'Value'], ['LatencyMs', 12.5]]}),
            ('pptx', {'slides': [{'title': 'Slide One', 'bullets': ['Point A', 'Point B']}]}),
        ):
            out = self.work / f'out.{kind}'
            receipt = self.comp.create_and_verify_document(output_path=out, kind=kind, title='Audit Report', **kwargs)
            self.assertTrue(receipt['postconditions_passed'])
            self.assertTrue(out.exists())
            self.assertGreater(receipt['bytes'], 20)

    def test_data_intelligence_reconcile_and_quotes(self) -> None:
        csv_path = self.work / 'spend.csv'
        csv_path.write_text('item,amount,currency\nA,40,USD\nB,15,EUR\n', encoding='utf-8')
        rec = self.comp.reconcile_csv_and_expenses(csv_path=csv_path, expected_total=55.0, currency='USD')
        self.assertFalse(rec['reconciled'])
        self.assertEqual(len(rec['anomalies']), 1)
        self.assertEqual(rec['computed_total'], 40.0)
        self.assertEqual(rec['discrepancy'], -15.0)

        quotes = self.comp.compare_quotes([
            {'vendor': 'Alpha', 'total_price': 1200, 'currency': 'USD', 'delivery_days': 5},
            {'vendor': 'Beta', 'total_price': 980, 'currency': 'USD', 'delivery_days': 7},
        ])
        self.assertEqual(quotes['lowest_price_vendor'], 'Beta')
        self.assertTrue(quotes['comparison_complete'])

    def test_nexus_quote_comparison_excludes_incomplete_and_separates_currencies(self) -> None:
        run = self.rt.nexus.execute(
            instruction='Compara las cotizaciones de proveedores',
            conversation_id='quotes-mixed',
            mode='command',
            context_refs={'data.reconcile': {'quotes': [
                {'vendor': 'USD High', 'total_price': '1200.15', 'currency': ' usd ', 'delivery_days': 2},
                {'vendor': 'USD Low', 'total_price': '900.10', 'currency': 'USD', 'delivery_days': '7'},
                {'vendor': 'EUR', 'total_price': '40', 'currency': 'EUR', 'delivery_days': 1},
                {'vendor': 'Missing currency', 'total_price': 2, 'delivery_days': 1},
                {'vendor': 'Missing term', 'total_price': 1, 'currency': 'USD'},
                {'vendor': 'Invalid price', 'total_price': 'Infinity', 'currency': 'USD', 'delivery_days': 3},
                {'vendor': 'Invalid term', 'total_price': 5, 'currency': 'USD', 'delivery_days': 1.5},
            ]}},
        )
        self.assertEqual(run['status'], 'completed')
        data = next(step['data'] for step in run['step_results'].values() if step['family'] == 'data.reconcile')
        self.assertTrue(data['mixed_currency_warning'])
        self.assertFalse(data['comparison_complete'])
        self.assertIsNone(data['lowest_price_vendor'])
        self.assertEqual(data['lowest_complete_quote_by_currency'], {'EUR': 'EUR', 'USD': 'USD Low'})
        by_vendor = {quote['vendor']: quote for quote in data['quotes']}
        self.assertEqual(by_vendor['Missing currency']['missing_fields'], ['currency'])
        self.assertEqual(by_vendor['Missing term']['missing_fields'], ['delivery_days'])
        self.assertEqual(by_vendor['Invalid price']['invalid_fields'], ['total_price'])
        self.assertEqual(by_vendor['Invalid term']['invalid_fields'], ['delivery_days'])

    def test_nexus_reconciliation_keeps_duplicates_and_missing_values_visible(self) -> None:
        csv_path = self.executor.workspace_root / 'receipts.csv'
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        csv_path.write_text('item,amount,currency,receipt_id\n'
                            'Consulting,20,USD,ref-a\nConsulting,20,USD,ref-a\n'
                            'Consulting,20,USD,ref-b\nSoftware,15,EUR,ref-c\n'
                            'Paper,1.25,USD,\nPaper,1.25,USD,\n'
                            'License,,USD,\nSupport,3,,\nInvoice,NaN,USD,\n', encoding='utf-8')
        run = self.rt.nexus.execute(
            instruction='Concilia gastos CSV contra el presupuesto',
            conversation_id='ledger-mixed',
            mode='command',
            confirm_sensitive=True,
            context_refs={'data.reconcile': {
                'csv_path': str(csv_path), 'currency': 'USD', 'expected_total': 62.5,
            }},
        )
        self.assertEqual(run['status'], 'completed')
        data = next(step['data'] for step in run['step_results'].values() if step['family'] == 'data.reconcile')
        self.assertEqual(data['row_count'], 9)
        self.assertEqual(data['computed_total'], 62.5)
        self.assertEqual(data['totals_by_currency'], {'EUR': 15.0, 'USD': 62.5})
        self.assertEqual(data['discrepancy'], 0.0)
        self.assertFalse(data['reconciled'])
        self.assertEqual(data['potential_duplicates'], [
            {'row': 2, 'first_row': 1, 'basis': 'reference'},
            {'row': 6, 'first_row': 5, 'basis': 'values'},
        ])
        self.assertIn('Row 7: missing amount', data['anomalies'])
        self.assertIn('Row 8: missing currency', data['anomalies'])
        self.assertIn('Row 9: invalid amount', data['anomalies'])
        self.assertIsNone(data['rows'][6]['amount'])
        self.assertIsNone(data['rows'][7]['currency'])
        self.assertIsNone(data['rows'][8]['amount'])

    def test_executive_skill_forge_time_machine_and_collab(self) -> None:
        self.comp.upsert_goal(goal_id='g-1', title='Low', priority=20)
        self.comp.upsert_goal(goal_id='g-2', title='High', priority=85)
        goals = self.comp.list_goals()['goals']
        self.assertEqual(goals[0]['goal_id'], 'g-2')
        self.comp.set_goal_priority('g-1', 99)
        self.assertEqual(self.comp.list_goals()['goals'][0]['goal_id'], 'g-1')

        sk = self.comp.forge_skill(
            name='csv_audit',
            parameters_schema={'type': 'object', 'required': ['csv_path']},
            steps=[{'op': 'reconcile'}],
            source_ref='demo:1',
            holdout_inputs=[{'csv_path': 'a.csv'}, {'csv_path': 'b.csv'}, {}],
        )
        self.assertEqual(sk['stage'], 'candidate')
        self.assertFalse(sk['auto_promoted'])
        self.assertEqual(sk['holdout_cases'], 3)
        self.assertAlmostEqual(sk['holdout_score'], 0.667, places=3)

        study = self.comp.generate_study_package(
            topic='SQLite WAL',
            notes_text='- Write-Ahead Logging enables concurrent readers with atomic checkpointing.\n- fsync protects committed frames against crash loss.',
        )
        self.assertEqual(len(study['flashcards']), 2)
        self.assertEqual(len(study['quiz']), 2)

        target = self.work / 'config.txt'
        target.write_text('v1', encoding='utf-8')
        snap = self.comp.create_snapshot(target_path=target, label='before-edit')
        target.write_text('v2', encoding='utf-8')
        # Wrong expected hash -> CAS conflict
        with self.assertRaises(RuntimeError):
            self.comp.restore_snapshot(snapshot_id=snap['snapshot_id'], expected_current_sha256='0' * 64)
        import hashlib
        v2_sha = hashlib.sha256(b'v2').hexdigest()
        restored = self.comp.restore_snapshot(snapshot_id=snap['snapshot_id'], expected_current_sha256=v2_sha)
        self.assertTrue(restored['restored'])
        self.assertEqual(target.read_text(encoding='utf-8'), 'v1')

        collab = self.comp.set_collaboration_mode('run-1', 'review')
        self.assertFalse(collab['permissions_escalated'])


if __name__ == '__main__':
    unittest.main()
