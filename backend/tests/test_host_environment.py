"""Host identity compatibility and request paths must not depend on Windows WMI."""
from contextlib import ExitStack
from dataclasses import FrozenInstanceError
import hashlib
import platform
import sys
import unittest
from unittest.mock import patch

from backend import host_environment as host
from backend.actions.tools import SystemTelemetryTool
from backend.live.one_touch import hardware_snapshot
from backend.memory.procedural_memory import get_current_env_fingerprint


class WindowsVersion:
    def __init__(self, numbers=(10, 0, 22631), product_type=1):
        self.platform_version = numbers
        self.product_type = product_type
        self.service_pack_major = 0

    def __getitem__(self, key):
        return self.platform_version[key]


class HostEnvironmentTests(unittest.TestCase):
    def setUp(self):
        host.host_environment.cache_clear()
        self.addCleanup(host.host_environment.cache_clear)

    def windows(self, version=None, machine='AMD64'):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(sys, 'platform', 'win32'))
        version = version or WindowsVersion()
        version_call = stack.enter_context(patch.object(host, '_native_windows_version',
            return_value=(version.platform_version, version.product_type, 0, 0)))
        stack.enter_context(patch.object(sys, 'getwindowsversion',
            side_effect=AssertionError('Manifest/base-DLL version fallback'), create=True))
        arch_call = stack.enter_context(patch.object(host, '_native_windows_machine', return_value=machine))
        for name in ('uname', 'system', 'release', 'version', 'machine', 'processor', 'platform', '_wmi_query'):
            stack.enter_context(patch.object(platform, name, side_effect=AssertionError('WMI-dependent platform call: ' + name), create=True))
        return version_call, arch_call

    def test_windows_identity_and_recipe_hash_retain_existing_format_without_wmi(self):
        self.windows()
        with patch.object(platform, 'python_version', return_value='3.12.10'):
            expected = hashlib.sha256(b'Windows-11-AMD64-py3.12.10').hexdigest()[:16]
            self.assertEqual(get_current_env_fingerprint(), expected)
        actual = host.host_environment()
        self.assertEqual((actual.system, actual.release, actual.version, actual.machine),
                         ('Windows', '11', '10.0.22631', 'AMD64'))
        self.assertEqual(actual.description, 'Windows-11-10.0.22631-SP0')

    def test_live_readiness_and_system_telemetry_do_not_query_wmi(self):
        self.windows()
        snapshot = hardware_snapshot()
        self.assertEqual((snapshot['platform'], snapshot['machine']), ('Windows', 'AMD64'))
        result = SystemTelemetryTool().execute({})
        self.assertTrue(result.success, result.error)
        self.assertEqual(result.output['os'], 'Windows')
        self.assertEqual(result.output['architecture'], 'AMD64')
        self.assertGreater(result.output['disk_total_gb'], 0)

    def test_snapshot_is_immutable_and_native_reads_are_cached(self):
        version_call, arch_call = self.windows()
        first = host.host_environment()
        for _ in range(20):
            self.assertIs(host.host_environment(), first)
        version_call.assert_called_once_with()
        arch_call.assert_called_once_with()
        with self.assertRaises(FrozenInstanceError):
            first.machine = 'different'

    def test_client_and_server_release_names_preserve_legacy_labels(self):
        cases = [((10, 0, 19045), 1, '10'), ((10, 0, 22631), 1, '11'),
                 ((10, 0, 20348), 3, '2022Server'), ((10, 0, 26100), 3, '2025Server')]
        for numbers, product_type, expected in cases:
            with self.subTest(numbers=numbers, product_type=product_type), \
                 patch.object(sys, 'platform', 'win32'), \
                 patch.object(host, '_native_windows_version', return_value=(numbers, product_type, 0, 0)), \
                 patch.object(host, '_native_windows_machine', return_value='AMD64'):
                host.host_environment.cache_clear()
                self.assertEqual(host.host_environment().release, expected)

    def test_running_os_build_does_not_use_the_base_dll_build(self):
        self.windows(WindowsVersion((10, 0, 26300)))
        self.assertEqual(host.host_environment().version, '10.0.26300')

    def test_native_architecture_failure_uses_wow64_metadata_without_wmi(self):
        with patch.object(host, '_native_windows_machine', side_effect=OSError('unavailable')), \
             patch.dict(host.os.environ, {'PROCESSOR_ARCHITEW6432': 'ARM64', 'PROCESSOR_ARCHITECTURE': 'x86'}), \
             patch.object(platform, 'machine', side_effect=AssertionError('WMI')):
            self.assertEqual(host._windows_machine(), 'ARM64')
        with patch.object(host, '_native_windows_machine', return_value=''), \
             patch.dict(host.os.environ, {'PROCESSOR_ARCHITEW6432': '', 'PROCESSOR_ARCHITECTURE': 'unexpected'}):
            self.assertEqual(host._windows_machine(), '')

    def test_invalid_native_version_remains_unknown(self):
        self.windows(WindowsVersion((10,)))
        actual = host.host_environment()
        self.assertEqual(actual.release, '')
        self.assertEqual(actual.version, '')
        self.assertEqual(actual.system, 'Windows')

    def test_non_windows_platform_fields_remain_unchanged(self):
        with patch.object(sys, 'platform', 'linux'), ExitStack() as stack:
            expected = {'system': 'Linux', 'release': '6.1', 'version': 'example',
                        'machine': 'aarch64', 'processor': 'cpu', 'platform': 'Linux-example'}
            for name, value in expected.items():
                stack.enter_context(patch.object(platform, name, return_value=value))
            result = host.host_environment()
        self.assertEqual((result.system, result.release, result.version, result.machine, result.processor, result.description),
                         tuple(expected.values()))


if __name__ == '__main__':
    unittest.main()
