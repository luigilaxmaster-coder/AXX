"""Exercise installation admission with inert cmdlet substitutes in a child shell."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHELL = shutil.which('powershell.exe')


@unittest.skipUnless(SHELL, 'Windows PowerShell required for the isolated cmdlet fixture')
class SecurityPreflightTests(unittest.TestCase):
    def run_guard(self, *, enabled=True, threats=(), detections=(), unavailable=False):
        fixture = json.dumps({'enabled': enabled, 'threats': threats, 'detections': detections})
        script_path = str(ROOT / 'scripts/windows-security-preflight.ps1').replace("'", "''")
        script = """
$ErrorActionPreference = 'Stop'
$fixture = '%s' | ConvertFrom-Json
function Get-MpComputerStatus {
    [CmdletBinding()]param()
    [pscustomobject]@{AMServiceEnabled=$fixture.enabled; AntivirusEnabled=$fixture.enabled;
                     RealTimeProtectionEnabled=$fixture.enabled; AntivirusSignatureVersion='fixture'}
}
function Get-MpThreat { [CmdletBinding()]param(); $fixture.threats }
function Get-MpThreatDetection { [CmdletBinding()]param(); %s; $fixture.detections }
. '%s'
try { Assert-AxxDefenderInstallationReady | ConvertTo-Json -Depth 4 }
catch { Write-Output $_.Exception.Message; exit 21 }
""" % (fixture.replace("'", "''"), "throw 'fixture access denied'" if unavailable else "$null", script_path)
        return subprocess.run([SHELL, '-NoProfile', '-NonInteractive', '-Command', script],
                              capture_output=True, text=True, timeout=20)

    def test_active_protection_and_no_threats_return_observation_only(self):
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report['protection_active'])
        self.assertEqual(report['active_axx_threats'], 0)
        self.assertEqual(report['microsoft_review'], 'NOT_VERIFIED')

    def test_inactive_protection_and_unavailable_observation_block(self):
        for config in ({'enabled': False}, {'unavailable': True}):
            with self.subTest(config=config):
                self.assertEqual(self.run_guard(**config).returncode, 21)

    def test_active_bearfoos_blocks_even_without_resource_paths(self):
        result = self.run_guard(threats=[{'ThreatID': 2147731250, 'IsActive': True}])
        self.assertEqual(result.returncode, 21)
        self.assertIn('active AXX or Bearfoos', result.stdout)

    def test_current_threat_is_correlated_with_historical_resource_id(self):
        result = self.run_guard(threats=[{'ThreatID': 123, 'IsActive': True}],
                                detections=[{'ThreatID': 123, 'Resources': ['file:_C:\\Programs\\Axx\\Axx.exe']}])
        self.assertEqual(result.returncode, 21)

    def test_remediated_history_is_retained_without_claiming_review(self):
        result = self.run_guard(threats=[{'ThreatID': 2147731250, 'IsActive': False}],
                                detections=[{'ThreatID': 2147731250}])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['historical_axx_detections'], 1)
        self.assertEqual(report['microsoft_review'], 'NOT_VERIFIED')

    def test_unrelated_active_threat_does_not_masquerade_as_axx(self):
        result = self.run_guard(threats=[{'ThreatID': 123, 'IsActive': True}])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
