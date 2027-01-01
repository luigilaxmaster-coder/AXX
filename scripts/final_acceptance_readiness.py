"""Read-only readiness gate for the definitive PROJECT PRESENCE acceptance.

Never installs, launches Axx, changes Defender, adds exclusions, uploads samples,
buys credits, accepts profiles or writes user data. It reports whether the owner
and the integrated candidate have removed the external blockers so the procedure
in docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md can proceed.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'scripts') not in sys.path:
    sys.path.insert(0, str(ROOT / 'scripts'))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import authorization as authz


def validate_profile_policy(record: dict, now: float) -> dict:
    """Use pure broker policy parsing, never construct a store or issue grants.

    This checks the persisted policy, not a human audit or a conversation grant.
    The broker binds conversation grants to this revision and preset separately.
    """
    if record['profile_id'] != 'personal' or record['principal_id'] != 'owner':
        raise ValueError('PERSONAL must identify profile_id personal and principal_id owner')
    if type(record['revision']) is not int or record['revision'] < 1:
        raise ValueError('profile revision must be a positive integer')
    raw_scope = json.loads(record['scope_json'])
    if not isinstance(raw_scope, dict):
        raise ValueError('profile scope must be a JSON object')
    profile = authz.profile_from_row(record)
    scope = profile['scope']
    # Preserve baseline password/credential-manager exclusions. Only standalone
    # app exclusions cover the baseline: app+path would narrow that protection.
    excluded_apps = {app.casefold() for entry in scope.get('exclusions', [])
                     if isinstance(entry, dict) and set(entry) == {'app'}
                     for app in entry['app']}
    required_apps = {app.casefold() for entry in authz.DEFAULT_PROFILE_EXCLUSIONS
                     for app in entry.get('app', [])}
    if not required_apps.issubset(excluded_apps):
        raise ValueError('PERSONAL credential-manager baseline exclusions missing or narrowed')
    # Match UnifiedPermissionBroker._profile_deadline: absent scope.minutes
    # means until revoked; limits.duration is descriptive, not a numeric lease.
    minutes = (scope.get('duration') or {}).get('minutes')
    accepted_at = record['accepted_at']
    deadline = None
    if minutes is not None and type(accepted_at) in (int, float) and math.isfinite(accepted_at):
        deadline = float(accepted_at) + float(minutes) * 60.0
    expired = minutes is not None and (deadline is None or now >= deadline)
    policy_hash = hashlib.sha256(json.dumps({
        key: profile[key] for key in ('profile_id', 'principal_id', 'preset', 'initiative',
                                     'revision', 'scope', 'rules', 'limits')
    }, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()
    return {
        'policy_valid': True, 'principal_id': profile['principal_id'],
        'preset': profile['preset'], 'initiative': profile['initiative'],
        'scope_valid': True, 'rules_valid': True,
        'credential_exclusions_preserved': True, 'revision_valid': True,
        'scope_dimensions': sorted(scope), 'scope_all_apps': scope.get('all_apps', False),
        'scope_exclusion_count': len(scope.get('exclusions', [])),
        'rules_count': len(profile['rules']), 'persisted_policy_sha256': policy_hash,
        'scope_deadline_at': deadline, 'scope_expired': expired,
        'validity_basis': 'broker scope.duration.minutes; absent means until revoked',
        'grant_validity': 'NOT_VERIFIED: conversation grants, revision binding, leases and target identity require runtime broker admission',
        'consent_audit': 'NOT_INDEPENDENTLY_VERIFIED: acceptance timestamp/ref are persisted metadata only',
    }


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
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as con:
            # One read snapshot; no broker construction (which seeds/writes tables).
            con.execute('BEGIN')
            cols = {r[1] for r in con.execute('PRAGMA table_info(axx_authorization_profiles)')}
            required = {'profile_id', 'principal_id', 'name', 'preset', 'initiative', 'status',
                        'scope_json', 'rules_json', 'limits_json', 'revision', 'created_at',
                        'updated_at', 'accepted_at', 'acceptance_ref', 'source'}
            if not required.issubset(cols):
                result['error'] = 'authorization profiles table missing expected columns'
                return result
            select = sorted(required)
            row = con.execute('SELECT ' + ','.join(select) + " FROM axx_authorization_profiles WHERE profile_id='personal'").fetchone()
        if row:
            record = dict(zip(select, row))
            limits = json.loads(record.get('limits_json') or '{}')
            if not isinstance(limits, dict):
                raise ValueError('authorization profile limits must be a JSON object')
            now = time.time()
            policy = validate_profile_policy(record, now)
            accepted_at = record['accepted_at']
            acceptance_ref = record['acceptance_ref']
            # activate_profile writes time.time() and a sanitized, bounded ref
            # only after owner_confirmed is True. These are persisted metadata,
            # not independent proof of consent and never a grant to execute.
            timestamp_valid = (type(accepted_at) in (int, float)
                               and math.isfinite(accepted_at) and 0 < accepted_at <= now)
            ref_valid = (isinstance(acceptance_ref, str)
                         and re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', acceptance_ref) is not None)
            pending = accepted_at is None and acceptance_ref is None
            status = record['status']
            acceptance_valid = timestamp_valid and ref_valid
            if status == 'SAVED' and pending:
                state = 'SAVED_PENDING_OWNER_ACCEPTANCE'
            elif status == 'ACTIVE' and acceptance_valid:
                state = 'ACTIVE_ACCEPTED_METADATA'
            elif status == 'PAUSED' and timestamp_valid and (ref_valid or acceptance_ref is None):
                # pause_active_profile/revoke_all clear the ref deliberately.
                # Retained timestamp is history only; resume requires owner action.
                state = 'PAUSED_ACCEPTANCE_HISTORY'
            else:
                state = 'AMBIGUOUS_OR_UNSUPPORTED'
            result.update({
                'profile_id': 'personal', 'name': record.get('name'), 'status': record.get('status'),
                'accepted_at': accepted_at, 'acceptance_ref': acceptance_ref,
                'revision': record.get('revision'),
                'status_saved': record.get('status') == 'SAVED',
                'pending_owner_acceptance': pending,
                'preservation_state': state,
                'preservable_state': state != 'AMBIGUOUS_OR_UNSUPPORTED',
                'acceptance_metadata_valid': acceptance_valid,
                'acceptance_provenance': 'persisted_broker_metadata_only',
                'requires_owner_resume': status == 'PAUSED',
                'execution_authorized_by_preflight': False,
                'profile_eligible_for_broker_admission': status == 'ACTIVE' and acceptance_valid and not policy['scope_expired'],
                **policy,
                'ax_connect_reserve_percent': limits.get('ax_connect_reserve_percent'),
                'reserve_30_present': type(limits.get('ax_connect_reserve_percent')) in (int, float) and limits.get('ax_connect_reserve_percent') == 30,
                'auto_purchase_credits': limits.get('auto_purchase_credits'),
                'auto_purchase_false': limits.get('auto_purchase_credits') is False,
            })
        else:
            result['error'] = 'personal authorization profile missing'
    except Exception as exc:
        result['error'] = str(exc)[:240]
    return result


def profile_preservation_gate(profile: dict) -> str:
    """Preserve valid state, never activate or infer an execution grant."""
    return ('READY' if not profile.get('error') and profile.get('preservable_state')
            and profile.get('policy_valid')
            and (profile.get('status') != 'ACTIVE' or not profile.get('scope_expired'))
            and profile.get('reserve_30_present') and profile.get('auto_purchase_false')
            else 'BLOCKED_PROFILE_STATE')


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
        # Legacy key retained for report consumers. READY now means preserve a
        # supported existing state, not force an accepted profile back to SAVED.
        'personal_profile_preserved_saved': profile_preservation_gate(profile),
    }
    report['profile_gate_semantics'] = {
        'legacy_gate': 'personal_profile_preserved_saved',
        'meaning': 'Preserve validated owner PERSONAL policy: SAVED pending, ACTIVE with acceptance metadata and unexpired profile scope, or PAUSED with acceptance history; reserve 30 and no auto purchase required.',
        'limitation': 'Metadata consistency is not independent consent verification or execution authority. PAUSED requires explicit owner resume through the broker.',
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
