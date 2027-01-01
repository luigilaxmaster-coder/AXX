import json
import unittest
from unittest.mock import Mock, patch

from scripts import bench_windows_latency as bench


class PercentileTests(unittest.TestCase):
    def test_nearest_rank_percentiles_disclose_small_tail_samples(self):
        result = bench._percentiles([5.0, 1.0, 4.0, 2.0, 3.0])
        self.assertEqual(result['samples'], 5)
        self.assertEqual(result['p50_ms'], 3.0)
        self.assertEqual(result['p95_ms'], 5.0)
        self.assertEqual(result['p99_ms'], 5.0)
        self.assertEqual(result['p99_resolution'], 'tail_diagnostic_only_under_100_samples')

    def test_empty_series_has_unknown_percentiles(self):
        result = bench._percentiles([])
        self.assertIsNone(result['p50_ms'])
        self.assertIsNone(result['p95_ms'])
        self.assertIsNone(result['p99_ms'])


class WindowsLatencyProbeTests(unittest.TestCase):
    def test_non_windows_is_not_reported_as_a_pass(self):
        with patch.object(bench.os, 'name', 'posix'):
            result = bench.run_probe(runs=3, refresh_runs=3)
        self.assertEqual(result['classification'], 'UNSUPPORTED_NON_WINDOWS')
        self.assertEqual(result['stages'], [])

    def test_stages_are_separated_and_ui_inspection_requires_explicit_target(self):
        with patch.object(bench.os, 'name', 'nt'), \
             patch.object(bench.windows_apps, 'installed_apps', return_value=[{'name': 'private'}]) as inventory, \
             patch.object(bench, '_refresh_startapps_inventory') as refresh, \
             patch.object(bench, '_fixed_powershell_start') as powershell:
            result = bench.run_probe(runs=3, refresh_runs=3)
        stages = {stage['stage']: stage for stage in result['stages']}
        self.assertEqual(set(stages), {
            'installed_apps_cache_hit', 'installed_apps_refresh_get_startapps',
            'fresh_powershell_fixed_noop_process', 'resident_uia_inspect',
        })
        self.assertEqual(stages['installed_apps_cache_hit']['samples'], 3)
        self.assertEqual(stages['installed_apps_refresh_get_startapps']['samples'], 3)
        self.assertEqual(stages['fresh_powershell_fixed_noop_process']['samples'], 3)
        self.assertEqual(stages['resident_uia_inspect']['status'], 'NOT_RUN_REQUIRES_EXPLICIT_WINDOW_AND_PID')
        self.assertEqual(inventory.call_count, 4)  # one prime and three cache hits
        self.assertEqual(inventory.call_args_list[0].kwargs, {'refresh': True})
        self.assertEqual(refresh.call_count, 3)
        self.assertEqual(powershell.call_count, 3)

    def test_get_startapps_probe_uses_fixed_command_and_discards_inventory(self):
        process = Mock(returncode=0, stdout=b'[]')
        with patch.object(bench.Path, 'is_file', return_value=True), \
             patch.object(bench.subprocess, 'run', return_value=process) as run:
            bench._refresh_startapps_inventory()
        args, kwargs = run.call_args
        self.assertIn('Get-StartApps', args[0][-1])
        self.assertNotIn('private user text', args[0][-1])
        self.assertEqual(kwargs['timeout'], 12)
        self.assertNotIn('LOCALAPPDATA', kwargs['env'])

    def test_uia_target_is_read_only_and_identity_is_not_written_to_report(self):
        window_sentinel, pid_sentinel = 9_731_542_861, 8_462_917_305
        reader = Mock()
        reader.execute.return_value = {'success': True, 'controls': [{'name': 'PRIVATE CONTROL'}]}
        with patch.object(bench.os, 'name', 'nt'), \
             patch.object(bench.windows_apps, 'installed_apps', return_value=[{'name': 'private'}]), \
             patch.object(bench, '_fixed_powershell_start'), \
             patch.object(bench.uia_resident_pool, 'ResidentUIAPool', return_value=reader):
            result = bench.run_probe(runs=3, refresh_runs=3,
                                     window_id=window_sentinel, pid=pid_sentinel)
        uia_stage = next(stage for stage in result['stages'] if stage['stage'] == 'resident_uia_inspect_warm')
        self.assertEqual(uia_stage['samples'], 3)
        self.assertFalse(uia_stage['window_identity_written_to_report'])
        self.assertEqual(reader.execute.call_count, 4)  # one warmup and three timed reads
        self.assertTrue(all(call.kwargs['timeout_s'] == 10 for call in reader.execute.call_args_list))
        serialized = json.dumps(result, sort_keys=True)
        self.assertNotIn(str(window_sentinel), serialized)
        self.assertNotIn(str(pid_sentinel), serialized)
        report = json.loads(serialized)

        def keys(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    yield key
                    yield from keys(nested)
            elif isinstance(value, list):
                for nested in value:
                    yield from keys(nested)

        report_keys = set(keys(report))
        self.assertNotIn('window_id', report_keys)
        self.assertNotIn('pid', report_keys)
        self.assertNotIn('PRIVATE CONTROL', serialized)
        reader.shutdown.assert_called_once()

    def test_invalid_counts_and_partial_target_are_rejected(self):
        with patch.object(bench.os, 'name', 'nt'):
            with self.assertRaises(ValueError):
                bench.run_probe(runs=2, refresh_runs=3)
            with self.assertRaises(ValueError):
                bench.run_probe(runs=3, refresh_runs=3, window_id=123)


if __name__ == '__main__':
    unittest.main()
