"""Paired pure holdout and verified incidents on real journals and Workshop."""
import copy
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.action_learning import ActionLearning
from backend.capability_workshop import CapabilityWorkshop
from backend.tests.test_generated_commands import transform


class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.executor = ActionExecutor(root / 'state.db', root / 'files'); self.addCleanup(self.executor.close)
        self.commands = CommandService(self.executor); self.addCleanup(self.commands.close)
        self.learning = ActionLearning(self.commands, SimpleNamespace(config={})); self.addCleanup(self.learning.close)
        self.commands.learning = self.learning
        self.workshop = CapabilityWorkshop(self.learning); self.addCleanup(self.workshop.close)
        self.good = transform(); self.good['tests'][0]['inputs']['text'] = ' AXX FUNCIONA '
        self.bad = copy.deepcopy(self.good); self.bad['source'] = 'def run(inputs):\n    return inputs["text"].strip().lower()'
        self.baseline = self.workshop.create(self.bad)
        self.candidate = self.workshop.create(self.good)
        self.holdout = [{'inputs': {'text': text}, 'expected': expected} for text, expected in (
            (' A   B ', 'a b'), ('UNO Dos', 'uno dos'), (' MÁS  ', 'más'))]

    @staticmethod
    def ref(item): return item['id'], item['revision'], item['digest']

    def compare(self, **changes):
        args = dict(champion={k: self.baseline[k] for k in ('id', 'revision', 'digest')}, holdout=self.holdout)
        args.update(changes)
        return self.workshop.compare(*self.ref(self.candidate), **args)

    def test_independent_holdout_detects_improvement_without_activation_or_effects(self):
        result = self.compare()
        self.assertEqual(result['results']['champion']['passed'], 2)
        self.assertEqual(result['results']['challenger']['passed'], 3)
        self.assertEqual(result['recommendation'], 'insufficient_evidence')
        self.assertEqual(result['statistical_review']['candidate_only'], 1)
        self.assertEqual(result['statistical_review']['p_value'], .5)
        self.assertFalse(result['automatically_activated'])
        self.assertEqual(self.commands.operations(), [])
        current = self.workshop.get(self.candidate['id'])
        self.assertEqual(current['evaluation'], result)
        self.assertEqual(current['state'], 'draft')
        self.assertIsNone(current['active_revision'])

    def test_paired_comparison_flags_repeated_improvements_for_review(self):
        holdout = [{'inputs': {'text': f' A   B {i} '}, 'expected': f'a b {i}'} for i in range(20)]
        result = self.compare(holdout=holdout)
        self.assertEqual(result['recommendation'], 'review_challenger')
        self.assertEqual(result['statistical_review']['candidate_only'], 20)
        self.assertLess(result['statistical_review']['p_value'], .05)
        self.assertFalse(result['statistical_review']['independence_verified'])
        self.assertFalse(result['automatically_activated'])

    def test_leaked_holdout_changed_task_and_stale_digest_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'absent'): self.compare(holdout=self.holdout[:2] + self.good['tests'][:1])
        changed = self.workshop.revise(*self.ref(self.candidate), dict(self.good, objective='Change the oracle'))
        with self.assertRaises(ValueError): self.compare()
        with self.assertRaisesRegex(ValueError, 'contract'):
            self.workshop.compare(*self.ref(changed), {k: self.baseline[k] for k in ('id', 'revision', 'digest')}, self.holdout)

    def test_regression_retains_champion_and_rollback_requires_fresh_review(self):
        self.baseline, self.candidate = self.candidate, self.baseline
        self.assertEqual(self.compare()['recommendation'], 'retain_champion')
        old = self.candidate
        revised = self.workshop.revise(*self.ref(old), self.good)
        reverted = self.workshop.rollback(*self.ref(revised), target_revision=1)
        self.assertEqual(reverted['definition']['source'], self.bad['source'])
        self.assertEqual(reverted['revision'], 3)
        self.assertIsNone(reverted['approval'])
        with self.assertRaises(ValueError): self.workshop.activate(*self.ref(reverted))

    def test_actual_failed_and_corrected_command_yields_one_unapproved_candidate(self):
        # Pure transform is reviewed only inside this owned acceptance fixture.
        definition = transform('def run(inputs):\n    return 10 / inputs["text"].count("x")')
        definition['output_schema'] = {'type': 'number'}
        definition['tests'] = [{'inputs': {'text': 'xx'}, 'expected': 5}]
        item = self.workshop.create(definition)
        self.workshop.validate(*self.ref(item))
        self.workshop.approve(*self.ref(item), confirmed=True)
        active = self.workshop.activate(*self.ref(item))
        command = active['generated_command_id']
        for op, text, expected in (('failure', '', 'failed'), ('correction', 'xx', 'succeeded')):
            self.commands.prepare(command, {'text': text}, operation_id=op)
            self.assertEqual(self.commands.execute(op, approved=True)['state'], expected)
        lesson = {'operation_id': 'failure', 'verification_operation_id': 'correction',
                  'hypothesis': 'Zero matching characters may produce division by zero', 'allow_provider': False}
        result = self.workshop.learn_incident(lesson, self.good)
        self.assertFalse(result['lesson']['cause_confirmed'])
        self.assertEqual(result['lesson']['verification']['status'], 'verified_test')
        self.assertEqual(result['candidate']['state'], 'draft')
        self.assertIsNone(result['candidate']['approval'])
        replay = self.workshop.learn_incident(lesson, self.good)
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['candidate']['id'], result['candidate']['id'])


if __name__ == '__main__': unittest.main()
