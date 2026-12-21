"""Checks for the Microsoft submission pack script.

The static checks run everywhere. The functional check needs Windows PowerShell
and replaces the Defender cmdlets with inert substitutes, so it never reads or
changes the real Defender state.
"""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/security/prepare-microsoft-submission.ps1'
SHELL = shutil.which('powershell.exe')

# Anything that changes protection, removes a download mark, restores quarantine
# or sends data away has no place in a read-only evidence script.
FORBIDDEN = [
    r'Set-MpPreference', r'Add-MpPreference', r'Remove-MpPreference', r'Remove-MpThreat',
    r'MpCmdRun', r'-Restore\b', r'Exclusion(Path|Extension|Process|IpAddress)', r'DisableRealtime', r'Unblock-File',
    r'Remove-Item\b[^\n]*Zone\.Identifier', r'Set-ItemProperty', r'New-ItemProperty',
    r'\breg(\.exe)?\s+(add|delete)', r'Invoke-WebRequest', r'Invoke-RestMethod',
    r'Start-BitsTransfer', r'Net\.WebClient', r'curl\b', r'Start-Process', r'Set-ExecutionPolicy',
]


class StaticTests(unittest.TestCase):
    def setUp(self):
        self.raw = SCRIPT.read_bytes()
        self.text = self.raw.decode('utf-8-sig')

    def test_windows_powershell_reads_accents(self):
        # Windows PowerShell 5.1 reads a file without BOM as ANSI.
        self.assertTrue(self.raw.startswith(b'\xef\xbb\xbf'))

    def test_script_only_observes(self):
        code = '\n'.join(line for line in self.text.splitlines() if not line.lstrip().startswith('#'))
        code = re.sub(r'<#.*?#>', '', code, flags=re.S)
        for pattern in FORBIDDEN:
            with self.subTest(pattern=pattern):
                self.assertIsNone(re.search(pattern, code, re.I), pattern)

    def test_samples_respect_portal_limit_and_skip_installer(self):
        self.assertIn('[long]$PortalLimitBytes = 52428800', self.text)
        self.assertIn("$row.role -ne 'installer' -and $row.fits_portal_limit", self.text)

    def test_owner_identity_is_redacted(self):
        for token in ('$env:USERNAME', '$env:COMPUTERNAME', '$env:USERPROFILE', '$env:LOCALAPPDATA'):
            self.assertIn(token, self.text)
        self.assertNotIn('luigi', self.text.lower().replace('luigilaxmaster-coder', ''))


@unittest.skipUnless(SHELL, 'Windows PowerShell required for the functional fixture')
class FunctionalTests(unittest.TestCase):
    def run_pack(self, detections, threats, drop=()):
        tmp = Path(tempfile.mkdtemp(prefix='axx-pack-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        files = {}
        for name, size in (('Axx_9.9.9_x64-setup.exe', 64), ('Axx.exe', 48), ('axx-backend.exe', 32),
                           ('axx-dictation-asr.exe', 2048)):
            path = tmp / 'art' / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(bytes(range(256)) * (size // 16 + 1))
            files[name] = path
        artifacts = [{'path': str(p), 'bytes': p.stat().st_size, 'version': '9.9.9',
                      'sha256': hashlib.sha256(p.read_bytes()).hexdigest().upper()} for p in files.values()]
        for name in drop:
            files[name].unlink()  # as if Defender had removed it after the build
        receipt = tmp / 'build-result.json'
        receipt.write_text(json.dumps({'source_commit': 'a' * 40, 'source_tree_clean': True,
                                       'analysis_only': False, 'artifacts': artifacts}), encoding='utf-8')
        out = tmp / 'out'
        fixture = json.dumps({'detections': detections, 'threats': threats}).replace("'", "''")
        script = f"""
$ErrorActionPreference = 'Stop'
$fixture = '{fixture}' | ConvertFrom-Json
function Get-MpComputerStatus {{ [CmdletBinding()]param()
  [pscustomobject]@{{AntivirusEnabled=$true; RealTimeProtectionEnabled=$true; AMEngineVersion='1.1.0.0';
    AMProductVersion='4.18.0.0'; AntivirusSignatureVersion='1.467.57.0'; AntivirusSignatureLastUpdated='fixture'}} }}
function Get-MpThreat {{ [CmdletBinding()]param(); $fixture.threats }}
function Get-MpThreatDetection {{ [CmdletBinding()]param(); $fixture.detections }}
& '{str(SCRIPT).replace("'", "''")}' -BuildResult '{receipt}' -OutputDirectory '{out}' -PortalLimitBytes 1024
exit $LASTEXITCODE
"""
        result = subprocess.run([SHELL, '-NoProfile', '-NonInteractive', '-Command', script],
                                capture_output=True, text=True, timeout=60)
        return result, out, files

    def test_pack_copies_verified_samples_and_records_detection(self):
        detections = [{'ThreatID': 2147731250, 'InitialDetectionTime': '2026-12-18T16:18:13',
                       'Resources': ['file:_' + os.environ.get('LOCALAPPDATA', 'C:\\L') + '\\Programs\\Axx\\Axx.exe']}]
        threats = [{'ThreatID': 2147731250, 'ThreatName': 'Trojan:Win32/Bearfoos.A!ml'}]
        result, out, files = self.run_pack(detections, threats)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        manifest = json.loads((out / 'MANIFEST.json').read_text(encoding='utf-8-sig'))
        self.assertEqual(manifest['microsoft_review'], 'NOT_SUBMITTED')
        self.assertEqual(manifest['verdict'], 'PASS')
        roles = {row['role']: row for row in manifest['artifacts']}
        self.assertIsNone(roles['installer']['sample'])
        self.assertTrue(roles['host']['sample']['verified'])
        self.assertFalse(roles['dictation-worker']['fits_portal_limit'])  # hash only, not a failure
        self.assertIsNone(roles['dictation-worker']['sample'])
        detection = manifest['axx_detections'][0]
        self.assertEqual(detection['threat_name'], 'Trojan:Win32/Bearfoos.A!ml')
        self.assertIn('%LOCALAPPDATA%\\Programs\\Axx\\Axx.exe', detection['resources'][0])
        sums = (out / 'SHA256SUMS.txt').read_text(encoding='ascii').split()
        host_hash = hashlib.sha256(files['Axx.exe'].read_bytes()).hexdigest().upper()
        self.assertIn(host_hash, sums)
        self.assertIn('Bearfoos.A!ml', (out / 'SUBMISSION-TEXT-en.txt').read_text(encoding='utf-8-sig'))
        self.assertTrue((out / 'repo-evidence' / 'MANIFEST.json').exists())
        self.assertFalse(list((out / 'repo-evidence').glob('*.exe')))

    def test_missing_host_is_partial_not_pass(self):
        result, out, _ = self.run_pack([], [], drop=('Axx.exe',))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        manifest = json.loads((out / 'MANIFEST.json').read_text(encoding='utf-8-sig'))
        roles = {row['role']: row for row in manifest['artifacts']}
        self.assertEqual(roles['host']['status'], 'MISSING')
        self.assertEqual(manifest['verdict'], 'PARTIAL')
        self.assertIn('No Defender detection', (out / 'SUBMISSION-TEXT-en.txt').read_text(encoding='utf-8-sig'))


if __name__ == '__main__':
    unittest.main()
