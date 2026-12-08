"""Verification suite for Competitive & Cognitive Capabilities (Step 3 / NX-COMPETITIVE-CAPABILITIES)."""
from __future__ import annotations

import os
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


class CompetitiveCapabilitiesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.rt = EvolutionHttpRuntime(self.work / 'comp.db', storage_dir=self.work / 'evo')
        self.comp = self.rt.nexus.competitive
        self.comp.allowed_roots = [self.work, self.rt.base_dir]

    def tearDown(self) -> None:
        self.rt.close()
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

        quotes = self.comp.compare_quotes([
            {'vendor': 'Alpha', 'total_price': 1200, 'currency': 'USD', 'delivery_days': 5},
            {'vendor': 'Beta', 'total_price': 980, 'currency': 'USD', 'delivery_days': 7},
        ])
        self.assertEqual(quotes['lowest_price_vendor'], 'Beta')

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
