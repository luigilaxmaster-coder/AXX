import subprocess
import unittest
from unittest.mock import patch

from backend.actions import windows_apps


def _normalize(value):
    return value.casefold()


class WindowsAppRefreshTests(unittest.TestCase):
    def test_stale_cache_miss_returns_without_waiting_for_powershell(self):
        observed = [{'name': 'Notepad', 'app_id': 'notepad.exe'}]
        with patch.object(windows_apps.os, 'name', 'nt'), \
             patch.object(windows_apps, '_cache', observed), \
             patch.object(windows_apps, '_updated', 0), \
             patch.object(windows_apps, 'warm') as warm, \
             patch.object(windows_apps.subprocess, 'run') as run:
            self.assertEqual(windows_apps.find_app('newly installed app', _normalize), [])
        warm.assert_called_once_with()
        run.assert_not_called()

    def test_stale_cache_match_remains_available_while_refresh_is_scheduled(self):
        observed = [{'name': 'Notepad', 'app_id': 'notepad.exe'}]
        with patch.object(windows_apps.os, 'name', 'nt'), \
             patch.object(windows_apps, '_cache', observed), \
             patch.object(windows_apps, '_updated', 0), \
             patch.object(windows_apps, 'warm') as warm:
            self.assertEqual(windows_apps.find_app('notepad', _normalize), observed)
        warm.assert_called_once_with()

    def test_background_refresh_is_deduplicated_and_released_after_timeout(self):
        workers = []

        class DeferredThread:
            def __init__(self, *, target, name, daemon):
                self.target = target
                self.name = name
                self.daemon = daemon

            def start(self):
                workers.append(self)

        with patch.object(windows_apps.threading, 'Thread', DeferredThread), \
             patch.object(windows_apps, '_read_inventory', side_effect=subprocess.TimeoutExpired('Get-StartApps', 12)) as read:
            windows_apps.warm()
            windows_apps.warm()
            self.assertEqual(len(workers), 1)
            workers[0].target()
            self.assertEqual(read.call_count, 1)

            # The failed refresh releases the in-flight guard, so a later
            # stale-cache request can schedule another attempt.
            windows_apps.warm()
            self.assertEqual(len(workers), 2)
            workers[1].target()
            self.assertEqual(read.call_count, 2)

    def test_explicit_refresh_remains_synchronous(self):
        observed = [{'name': 'Notepad', 'app_id': 'notepad.exe'}]
        with patch.object(windows_apps.os, 'name', 'nt'), \
             patch.object(windows_apps, '_cache', []), \
             patch.object(windows_apps, '_updated', 0), \
             patch.object(windows_apps, '_read_inventory', return_value=observed) as read, \
             patch.object(windows_apps, 'warm') as warm:
            self.assertEqual(windows_apps.installed_apps(refresh=True), observed)
        read.assert_called_once_with(True)
        warm.assert_not_called()


if __name__ == '__main__':
    unittest.main()
