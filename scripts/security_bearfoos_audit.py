"""Read-only Bearfoos.A!ml audit: provenance, packaging, persistence, signatures.
Never modifies Defender, never adds exclusions, never uploads samples.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def ps_json(script, timeout=90):
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script],
                             capture_output=True, timeout=timeout)
        stderr = out.stderr.decode('utf-8', 'replace').strip()
        if out.returncode or stderr:
            return {'error': stderr[:500] or 'PowerShell observation failed', 'exit_code': out.returncode}
        text = out.stdout.decode('utf-8', 'replace').strip()
        if not text:
            return {'error': 'PowerShell returned no observation', 'exit_code': out.returncode}
        return json.loads(text)
    except Exception as exc:
        return {'error': str(exc)[:200]}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    build_dir = ROOT / 'build/release-0.36.0-7'
    build = json.loads((build_dir / 'build-result.json').read_text(encoding='utf-8-sig'))
    receipt = {
        'kind': 'BEARFOOS_SECURITY_AUDIT',
        'generated_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'scope': 'Read-only audit. No Defender setting, exclusion or sample was modified or uploaded.',
        'build': {
            'directory': str(build_dir.relative_to(ROOT)),
            'source_commit': build.get('source_commit'),
            'source_tree_clean': build.get('source_tree_clean'),
            'artifacts': [{'file': Path(a['path']).name, 'sha256': a.get('sha256'), 'bytes': a.get('bytes')}
                          for a in build.get('artifacts', [])],
        },
    }
    try:
        receipt['current_head'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        receipt['commits_since_build'] = subprocess.check_output(
            ['git', 'log', '--oneline', f"{build.get('source_commit')}..HEAD"], cwd=ROOT, text=True).strip().splitlines()
    except Exception as exc:
        receipt['git_error'] = str(exc)[:160]
    # Verify readable build artifacts on disk against the receipt.
    disk = []
    for a in build.get('artifacts', []):
        p = Path(a['path'])
        row = {'file': p.name, 'expected': a.get('sha256')}
        try:
            row['actual'] = sha(p)
            row['match'] = row['actual'].lower() == str(a.get('sha256', '')).lower()
        except Exception as exc:
            row['error'] = str(exc)[:140]
        disk.append(row)
    receipt['artifact_integrity'] = disk
    # Backend bundle verification using the official verifier.
    try:
        proc = subprocess.run([sys.executable, '-I', str(ROOT / 'scripts/backend_bundle.py'), 'verify',
                               str(ROOT / 'dist/axx-backend'), str(build_dir / 'backend-bundle.json')],
                              capture_output=True, text=True, timeout=120, cwd=ROOT)
        receipt['backend_bundle_verify'] = {'exit_code': proc.returncode, 'stdout': proc.stdout.strip()[-300:],
                                            'stderr': proc.stderr.strip()[-200:]}
    except Exception as exc:
        receipt['backend_bundle_verify'] = {'error': str(exc)[:160]}
    # Defender state and telemetry (read-only).
    receipt['defender'] = {
        'status': ps_json("Get-MpComputerStatus | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureVersion,AntivirusSignatureLastUpdated,AMServiceEnabled | ConvertTo-Json"),
        'exclusions': ps_json("Get-MpPreference | Select-Object ExclusionPath,ExclusionExtension,ExclusionProcess | ConvertTo-Json -Depth 3"),
        'detections': ps_json("Get-MpThreatDetection | Sort-Object InitialDetectionTime | Select-Object InitialDetectionTime,ThreatID,ThreatStatusID,@{n='ActionSuccess';e={$_.ActionSuccess}} | ConvertTo-Json -Depth 3"),
        'recent_events': ps_json(r"""
$ErrorActionPreference='SilentlyContinue'
Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Windows Defender/Operational'; Id=1116,1117; StartTime=(Get-Date '2026-12-18 00:00:00')} |
  Sort-Object TimeCreated | ForEach-Object {
    $x=[xml]$_.ToXml(); $d=@{}; $x.Event.EventData.Data | ForEach-Object { $d[$_.Name]=$_.'#text' }
    [pscustomobject]@{time=$_.TimeCreated.ToString('HH:mm:ss'); id=$_.Id; threat=$d['Threat Name']; threat_id=$d['Threat ID']; path=$d['Path']; process=$d['Process Name']}
  } | ConvertTo-Json -Depth 3
"""),
    }
    # Persistence surface.
    receipt['persistence'] = {
        'hkcu_run': ps_json(r"(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -ErrorAction SilentlyContinue | Get-Member -MemberType NoteProperty | Where-Object Name -notmatch '^PS' | Select-Object -ExpandProperty Name) -join ' | ' | ConvertTo-Json"),
        'hkcu_run_values_matching_axx': ps_json(r"$p=Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -ErrorAction SilentlyContinue; $out=@(); if($p){$p.PSObject.Properties | Where-Object {$_.Name -match 'axx' -or [string]$_.Value -match 'axx'} | ForEach-Object {$out += ($_.Name+'='+$_.Value)}}; $out | ConvertTo-Json"),
        'startup_files': ps_json(r"$dirs=@([Environment]::GetFolderPath('Startup'), [Environment]::GetFolderPath('CommonStartup')); $out=@(); foreach($d in $dirs){ if(Test-Path $d){ $out += (Get-ChildItem $d -File -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name) } }; $out | ConvertTo-Json"),
        'scheduled_tasks_matching_axx': ps_json(r"(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {$_.TaskName -match 'axx|AXX'} | Select-Object TaskName,State,TaskPath | ConvertTo-Json -Depth 3)"),
        'services_matching_axx': ps_json(r"(Get-CimInstance Win32_Service -ErrorAction SilentlyContinue | Where-Object {$_.Name -match 'axx' -or $_.PathName -match 'axx'} | Select-Object Name,State,StartMode,PathName | ConvertTo-Json -Depth 3)"),
        'uninstall_entries_matching_axx': ps_json(r"$keys=@('HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*','HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'); Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object {$_.DisplayName -match 'axx'} | Select-Object DisplayName,DisplayVersion,InstallLocation,UninstallString | ConvertTo-Json -Depth 3"),
        'shortcuts': ps_json(r"""$ws=New-Object -ComObject WScript.Shell; $out=@()
          foreach($p in @((Join-Path $env:USERPROFILE 'Desktop\Axx.lnk'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Axx.lnk'))){ if(Test-Path $p){ $s=$ws.CreateShortcut($p); $out += [pscustomobject]@{path=$p; target=$s.TargetPath; target_exists=(Test-Path $s.TargetPath)} } }
          $out | ConvertTo-Json -Depth 3"""),
    }
    # Signatures of readable build artifacts (PowerShell returns NotSigned for unsigned).
    sigs = []
    for rel in ('src-tauri/target/release/bundle/nsis/Axx_0.36.0_x64-setup.exe',
                'dist/axx-backend/axx-backend.exe',
                'workers/dictation-asr/target/release/axx-dictation-asr.exe',
                'src-tauri/target/release/Axx.exe'):
        p = ROOT / rel
        if not p.is_file():
            sigs.append({'path': rel, 'error': 'missing'})
            continue
        row = {'path': rel}
        try:
            row['sha256'] = sha(p)
        except Exception as exc:
            row['read_error'] = str(exc)[:120]
        # Get-AuthenticodeSignature only if readable; quote path safely.
        result = ps_json(f"try{{$s=Get-AuthenticodeSignature -LiteralPath '{str(p).replace(chr(39), chr(39)*2)}' -ErrorAction Stop; [pscustomobject]@{{Status=[string]$s.Status;StatusMessage=$s.StatusMessage;Signer=if($s.SignerCertificate){{$s.SignerCertificate.Subject}}else{{$null}}}} | ConvertTo-Json}}catch{{[pscustomobject]@{{error=$_.Exception.Message}} | ConvertTo-Json}}")
        row['signature'] = result
        sigs.append(row)
    receipt['signatures'] = sigs
    receipt['code_signing_certificates'] = ps_json(r"""$cu=@(Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert -ErrorAction SilentlyContinue); $lm=@(Get-ChildItem Cert:\LocalMachine\My -CodeSigningCert -ErrorAction SilentlyContinue); [pscustomobject]@{current_user=@($cu | ForEach-Object {[pscustomobject]@{subject=$_.Subject;thumbprint=$_.Thumbprint;not_after=$_.NotAfter.ToString('s')}}); local_machine=@($lm | ForEach-Object {[pscustomobject]@{subject=$_.Subject;thumbprint=$_.Thumbprint;not_after=$_.NotAfter.ToString('s')}})} | ConvertTo-Json -Depth 4""")
    receipt['signtool_on_path'] = bool(subprocess.run(['where', 'signtool'], capture_output=True).returncode == 0) if os.name == 'nt' else False
    # PE metadata for readable backend executable (packaging/provenance evidence).
    try:
        import pefile
        backend = ROOT / 'dist/axx-backend/axx-backend.exe'
        pe = pefile.PE(str(backend), fast_load=True)
        entry = {'file': 'dist/axx-backend/axx-backend.exe', 'machine': hex(pe.FILE_HEADER.Machine),
                 'timestamp': pe.FILE_HEADER.TimeDateStamp, 'subsystem': pe.OPTIONAL_HEADER.Subsystem,
                 'sections': [s.Name.rstrip(b'\x00').decode('ascii', 'replace') for s in pe.sections][:12],
                 'size_of_image': pe.OPTIONAL_HEADER.SizeOfImage}
        pe.close()
        receipt['pe_metadata'] = entry
    except Exception as exc:
        receipt['pe_metadata'] = {'error': str(exc)[:160]}
    # High-signal source behavior inventory (not a malware verdict).
    patterns = {
        'global_hooks': ['SetWindowsHookEx', 'WH_KEYBOARD_LL', 'WH_MOUSE_LL'],
        'powerShell_encoded': ['-EncodedCommand', 'powershell.exe'],
        'shell_startfile': ['os.startfile'],
        'network_literal_http': ['http://127.0.0.1', 'ws://127.0.0.1'],
    }
    inventory = {}
    for name, needles in patterns.items():
        hits = []
        for base in ('backend', 'src-tauri/src'):
            for path in (ROOT / base).rglob('*'):
                if path.suffix not in ('.py', '.rs') or 'tests' in path.parts:
                    continue
                try:
                    text = path.read_text(encoding='utf-8', errors='ignore')
                except OSError:
                    continue
                count = sum(text.count(n) for n in needles)
                if count:
                    hits.append({'file': str(path.relative_to(ROOT)).replace('\\', '/'), 'hits': count})
        inventory[name] = {'files': len(hits), 'top': sorted(hits, key=lambda h: -h['hits'])[:6]}
    receipt['source_behavior_inventory'] = inventory
    out = ROOT / 'build/security-0.36.0/BEARFOOS_AUDIT.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    summary = {
        'build_commit': receipt['build']['source_commit'],
        'artifact_integrity': [{k: d.get(k) for k in ('file', 'match', 'error')} for d in receipt['artifact_integrity']],
        'bundle_verify': receipt['backend_bundle_verify'].get('exit_code'),
        'defender_exclusions': receipt['defender']['exclusions'],
        'persistence_axx_run': receipt['persistence']['hkcu_run_values_matching_axx'],
        'persistence_services': receipt['persistence']['services_matching_axx'],
        'code_signing_certs': receipt['code_signing_certificates'],
        'signtool': receipt['signtool_on_path'],
        'signatures': [{k: (s.get(k) if k != 'signature' else s.get('signature')) for k in ('path', 'signature', 'error', 'read_error')} for s in sigs],
    }
    print(json.dumps(summary, ensure_ascii=False)[:3000])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
