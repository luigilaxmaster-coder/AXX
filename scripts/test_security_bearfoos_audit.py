"""Collection errors must remain explicit with no real PowerShell execution."""
import subprocess
import unittest
from unittest.mock import patch

import security_bearfoos_audit as audit


class SecurityAuditCollectionTests(unittest.TestCase):
    def test_failed_command_is_recorded_even_when_stdout_contains_json(self):
        response = subprocess.CompletedProcess([], 5, b'{"partial":true}', b'access denied')
        with patch.object(audit.subprocess, 'run', return_value=response):
            result = audit.ps_json('Get-MpComputerStatus')
        self.assertEqual(result.get('exit_code'), 5)
        self.assertIn('access denied', result.get('error', ''))

    def test_no_output_is_unknown_instead_of_an_empty_success(self):
        response = subprocess.CompletedProcess([], 0, b'', b'')
        with patch.object(audit.subprocess, 'run', return_value=response):
            result = audit.ps_json('Get-MpThreat')
        self.assertIn('error', result)

    def test_valid_json_remains_compatible(self):
        response = subprocess.CompletedProcess([], 0, b'{"AntivirusEnabled":true}', b'')
        with patch.object(audit.subprocess, 'run', return_value=response):
            self.assertEqual(audit.ps_json('Get-MpComputerStatus'), {'AntivirusEnabled': True})


if __name__ == '__main__':
    unittest.main()
