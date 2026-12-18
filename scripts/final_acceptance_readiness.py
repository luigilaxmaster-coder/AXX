"""Read-only readiness gate for the definitive PROJECT PRESENCE acceptance.

Never installs, launches Axx, changes Defender, adds exclusions, uploads samples,
buys credits, accepts profiles or writes user data. It reports whether the owner
and the integrated candidate have removed the external blockers so the procedure
in docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md can proceed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'scripts') not in sys.path:
    sys.path.insert(0, str(ROOT / 'scripts'))


def run(args: list[str], timeout: int = 90) -> dict:
    try:
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return {'exit_code': proc.returncode, 'stdout': proc.stdout.strip()[-1200:], 'stderr': proc.stderr.strip()[-600:]}
    except Exception as exc:
        return {'exit_code': None, 'error': str(exc)[:240]}


def ps_json(script: str, timeout: int = 90):
    try:
        out = subprocess.run([
            'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script
        ], cwd=ROOT, capture_output=True, timeout=timeout)
        text = out.stdout.decode('utf-8', 'replace').strip()
        return json.loads(text) if text else None
    except Exception as exc:
        return {'error': str(exc)[:240]}


def git_state() -> dict:
    head = run(['git', 'rev-parse', 'HEAD'], 30)
    status = run(['git', 'status', '--porcelain'], 30)
    branch = run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], 30)
    return {
        'commit': head.get('stdout') or None,
        'branch': branch.get('stdout') or None,
        'tree_clean': status.get('exit_code') == 0 and status.get('stdout', '') == '',
        'status_lines': len([x for x in (status.get('stdout') or '').splitlines() if x.strip()]),
    }


def read_real_profile() -> dict:
    path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'state.db'
    result = {'state_db': str(path), 'exists': path.is_file()}
    if not path.is_file():
        return result
    try:
        con = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        cols = {r[1] for r in con.execute('PRAGMA table_info(axx_authorization_profiles)')}
        if not {'profile_id', 'status'}.issubset(cols):
            result['error'] = 'authorization profiles table missing expected columns'
            con.close()
            return result
        select = ['profile_id', 'name', 'status', 'accepted_at', 'acceptance_ref']
        select += [c for c in ('limits_json', 'rules_json', 'revision') if c in cols]
        row = con.execute('SELECT ' + ','.join(select) + " FROM axx_authorization_profiles WHERE profile_id='personal'").fetchone()
        if row:
            record = dict(zip(select, row))
            limits = {}
            try:
                limits = json.loads(record.get('limits_json') or '{}')
            except Exception:
                pass
            result.update({
                'profile_id': 'personal', 'name': record.get('name'), 'status': record.get('status'),
                'accepted_at': record.get('accepted_at'), 'acceptance_ref': record.get('acceptance_ref'),
                'revision': record.get('revision'),
                'status_saved': record.get('status') == 'SAVED',
                'pending_owner_acceptance': record.get('accepted_at') is None and record.get('acceptance_ref') is None,
                'ax_connect_reserve_percent': limits.get('ax_connect_reserve_percent'),
                'reserve_30_present': limits.get('ax_connect_reserve_percent') == 30,
                'auto_purchase_credits': limits.get('auto_purchase_credits'),
                'auto_purchase_false': limits.get('auto_purchase_credits') is False,
            })
        con.close()
    except Exception as exc:
        result['error'] = str(exc)[:240]
    return result


def defender_state() -> dict:
    status = ps_json("Get-MpComputerStatus | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureVersion,AntivirusSignatureLastUpdated,AMServiceEnabled | ConvertTo-Json")
    detections = ps_json("Get-MpThreatDetection | Sort-Object InitialDetectionTime | Select-Object InitialDetectionTime,ThreatID,ThreatStatusID,ActionSuccess,Resources | ConvertTo-Json -Depth 4")
    threats = ps_json("Get-MpThreat | Select-Object ThreatID,ThreatName,IsActive,DidThreatExecute | ConvertTo-Json -Depth 3")
    def as_list(x):
        if isinstance(x, list):
            return x
        return [x] if isinstance(x, dict) else []
    det = [d for d in as_list(detections) if d.get('ThreatID') == 2147731250 or 'axx' in json.dumps(d.get('Resources', '')).lower() or 'bearfoos' in json.dumps(d).lower()]
    active = [t for t in as_list(threats) if (t.get('ThreatID') == 2147731250 or 'bearfoos' in str(t.get('ThreatName', '')).lower() or 'axx' in json.dumps(t).lower()) and t.get('IsActive') is not False]
    protection = bool(isinstance(status, dict) and status.get('AMServiceEnabled') is True and status.get('AntivirusEnabled') is True and status.get('RealTimeProtectionEnabled') is True)
    return {
        'status': status, 'protection_active': protection,
        'active_axx_or_bearfoos_threats': len(active),
        'historical_axx_or_bearfoos_detections': len(det),
        'microsoft_review': 'NOT_VERIFIED',
        'limitation': 'Read-only current state. Clear current state does not resolve historical detections or establish sample safety.',
    }


def authenticode(path: str | None) -> dict:
    if not path:
        return {'provided': False, 'status': 'NOT_PROVIDED', 'valid': False}
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.is_file():
        return {'provided': True, 'path': str(p), 'valid': False, 'error': 'file missing'}
    escaped = str(p).replace("'", "''")
    sig = ps_json(f"try{{$s=Get-AuthenticodeSignature -LiteralPath '{escaped}' -ErrorAction Stop; [pscustomobject]@{{Status=[string]$s.Status;Signer=if($s.SignerCertificate){{$s.SignerCertificate.Subject}}else{{$null}}}} | ConvertTo-Json}}catch{{[pscustomobject]@{{error=$_.Exception.Message}} | ConvertTo-Json}}")
    valid = isinstance(sig, dict) and sig.get('Status') == 'Valid'
    return {'provided': True, 'path': str(p), 'signature': sig, 'valid': valid}


def companion_gate() -> dict:
    receipt = ROOT / 'build' / 'companion-validation.json'
    if not receipt.is_file():
        return {'result': 'MISSING', 'receipt': str(receipt)}
    try:
        from companion_contract import validate_receipt
        data = validate_receipt(ROOT, receipt)
        return {'result': data.get('result'), 'versions': data.get('versions'), 'receipt': str(receipt)}
    except Exception as exc:
        return {'result': 'STALE_OR_INVALID', 'error': str(exc)[:300], 'receipt': str(receipt)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='build/presence-0.36.0-final-readiness.json')
    parser.add_argument('--installer', help='Signed installer path to inspect with Get-AuthenticodeSignature (read-only).')
    parser.add_argument('--owner-resolution-evidence', help='Owner-provided JSON describing the legitimate Defender/Microsoft/signing resolution.')
    parser.add_argument('--require-ready', action='store_true', help='Exit 1 when any install-acceptance gate is not READY.')
    args = parser.parse_args()

    report: dict = {
        'kind': 'FINAL_ACCEPTANCE_READINESS', 'version': '0.36.0',
        'generated_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'scope': 'Read-only preflight. No installation, launch, Defender change, exclusion, purchase, profile acceptance or publish.',
        'procedure_document': 'docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md',
    }
    git = git_state()
    report['source'] = git
    report['companion'] = companion_gate()
    report['real_profile'] = read_real_profile()
    report['defender'] = defender_state()
    report['installer'] = authenticode(args.installer)
    owner_evidence = None
    if args.owner_resolution_evidence:
        p = Path(args.owner_resolution_evidence)
        if p.is_file():
            try:
                owner_evidence = json.loads(p.read_text(encoding='utf-8-sig'))
                owner_evidence = {'provided': True, 'path': str(p), **owner_evidence}
            except Exception as exc:
                owner_evidence = {'provided': True, 'path': str(p), 'error': str(exc)[:200]}
        else:
            owner_evidence = {'provided': True, 'path': str(p), 'error': 'file missing'}
    report['owner_resolution_evidence'] = owner_evidence or {'provided': False}

    release_check = run([sys.executable, '-X', 'utf8', 'scripts/release.py', 'check'], 120)
    report['release_check'] = {'exit_code': release_check.get('exit_code'), 'stdout': release_check.get('stdout'), 'stderr': release_check.get('stderr')}

    glm_files = ['scripts/windows-security-preflight.ps1', 'scripts/install-verified-windows.ps1']
    report['glm_supply_chain_gate'] = {
        'expected_files': glm_files,
        'present': {name: (ROOT / name).is_file() for name in glm_files},
        'status': 'READY' if all((ROOT / name).is_file() for name in glm_files) else 'PENDING_GLM_MERGE',
    }

    profile = report['real_profile']
    gates = {
        'source_clean': 'READY' if git['tree_clean'] else 'BLOCKED_DIRTY_TREE',
        'companion_contract': 'READY' if report['companion'].get('result') == 'PASS' else 'BLOCKED_STALE_COMPANION',
        'release_check': 'READY' if release_check.get('exit_code') == 0 else 'BLOCKED_RELEASE_CHECK',
        'glm_supply_chain_gate': report['glm_supply_chain_gate']['status'],
        'defender_protection_active': 'READY' if report['defender']['protection_active'] else 'BLOCKED_DEFENDER_QUERY',
        'no_active_axx_threat': 'READY' if report['defender']['active_axx_or_bearfoos_threats'] == 0 else 'BLOCKED_ACTIVE_THREAT',
        'microsoft_or_owner_resolution': 'READY' if (owner_evidence and owner_evidence.get('provided') and not owner_evidence.get('error')) else 'WAITING_OWNER_EVIDENCE',
        'installer_authenticode_valid': 'READY' if report['installer'].get('valid') else 'WAITING_SIGNED_INSTALLER',
        'personal_profile_preserved_saved': 'READY' if profile.get('status_saved') and profile.get('pending_owner_acceptance') and profile.get('reserve_30_present') and profile.get('auto_purchase_false') else 'BLOCKED_PROFILE_STATE',
    }
    report['gates'] = gates
    pending = [name for name, state in gates.items() if state != 'READY']
    report['ready_for_install_acceptance'] = not pending
    report['blocked_by'] = pending
    report['next_action'] = ('Execute docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md on an interactive Windows session.'
                             if not pending else
                             'Resolve the listed gates legitimately (Defender/Microsoft verdict or owner-managed resolution, '
                             'GLM supply-chain merge, signed installer, clean committed source and fresh Companion receipt), then rerun this preflight.')
    out = Path(args.output)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': 'READY' if report['ready_for_install_acceptance'] else 'BLOCKED',
                      'ready_for_install_acceptance': report['ready_for_install_acceptance'],
                      'blocked_by': pending, 'output': str(out)}, ensure_ascii=False))
    return 1 if args.require_ready and pending else 0


if __name__ == '__main__':
    raise SystemExit(main())
