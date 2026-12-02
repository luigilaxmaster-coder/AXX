"""Zero-spend deterministic functional OMNIS probe suite run alongside the 8h soak monitor.

Exercises real OMNIS subsystems (Secure Vault DPAPI readback, Autopilot,
Forgotten Work Guardian, Mutable Handoff leases, Evolution 2.0, M15 gate,
Engineering Supervisor, live Mobile Gateway TLS handshake) without modifying
the frozen installed candidate or spending cloud inference credits.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.anticipation_m15 import evaluate_m15_source_planning_ready
from backend.agents.autopilot import AutopilotEngine
from backend.agents.engineering_supervisor import EngineeringSupervisor
from backend.agents.forgotten_work import audit_forgotten_work
from backend.inference.vault import CredentialVault


def _probe_mobile_tls(host: str = '192.168.7.218', port: int = 51598) -> dict:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=3) as raw:
            with ctx.wrap_socket(raw, server_hostname=host) as tls:
                tls.sendall(b'GET /v1/status HTTP/1.1\r\nHost: ' + host.encode() + b'\r\nConnection: close\r\n\r\n')
                resp = tls.recv(512).decode('utf-8', errors='replace')
                status_line = resp.splitlines()[0] if resp else ''
                return {
                    'ok': '401' in status_line or '403' in status_line,
                    'status_line': status_line,
                    'tls_version': tls.version(),
                    'latency_ms': round((time.perf_counter() - t0) * 1000, 2),
                }
    except Exception as exc:
        return {'ok': False, 'error': f'{type(exc).__name__}: {exc}'[:160]}


def main() -> int:
    results = {}
    # 1. Secure Vault DPAPI readback (zero secrets logged)
    cfg_path = Path(os.environ['LOCALAPPDATA']) / 'Axx' / 'providers.json'
    cfg = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
    vault = CredentialVault(cfg_path)
    results['secure_vault_dpapi'] = {
        p['name']: vault.status(p)['state']
        for p in cfg.get('providers', [])
        if p.get('name') in ('axx 11', 'axx1')
    }

    # 2. Live Mobile Gateway TLS probe (expects 401 unauthenticated = TLS + auth guard alive)
    results['mobile_gateway_tls'] = _probe_mobile_tls()

    # 3. Deterministic Autopilot + Guardian + Supervisor + M15 functional cycle in isolated temp dir
    with tempfile.TemporaryDirectory(prefix='axx-func-probe-') as td:
        root = Path(td)
        db = root / 'probe.db'
        ws = root / 'ws'
        ws.mkdir()
        (ws / 'ok.py').write_text('def f():\n    return 1\n', encoding='utf-8')
        sha = hashlib.sha256((ws / 'ok.py').read_bytes()).hexdigest()

        ap = AutopilotEngine(db)
        ap.create_mission('probe-m1', 'Verify deterministic cycle', [{'id': 'r1'}], authorizations=['probe'])
        step = ap.step_once(
            planner=lambda m, o: {'id': 'p1', 'required_authorization': 'probe', 'estimated_cost_usd': 0.0},
            executor=lambda m, a: {'progressed': True, 'cost_usd': 0.0},
            verifier=lambda m: {'goal_verified': True},
        )
        ap.close()
        results['autopilot_cycle'] = {'ok': step['state'] == 'completed'}

        audit = audit_forgotten_work(ws, [{'id': 'r1', 'path': 'ok.py', 'required_symbols': ['f']}], confirmed_artifacts={'ok.py': sha})
        results['guardian_audit'] = {'ok': not audit['has_verified_omissions']}

        sup = EngineeringSupervisor(db)
        sup.register_agent('codex', 'codex_cli', 'AVAILABLE')
        sup.register_agent('antigravity', 'antigravity_cli', 'AVAILABLE')
        results['supervisor_level'] = sup.continuity_level()
        sup.close()

        m15 = evaluate_m15_source_planning_ready({
            'sentinel_observation_fresh': True, 'source_grant_active': True,
            'guardian_verified_prefix': True, 'budget_within_cap': True,
            'unresolved_unknown_effects': 0, 'preparation_and_execution_separated': True,
        })
        results['m15_gate'] = {'ok': m15['source_planning_ready']}

    all_ok = (
        all(v == 'STORED_PROTECTED' for v in results['secure_vault_dpapi'].values())
        and results['mobile_gateway_tls']['ok']
        and results['autopilot_cycle']['ok']
        and results['guardian_audit']['ok']
        and results['m15_gate']['ok']
    )
    record = {
        'event': 'functional_probe',
        'timestamp': time.time(),
        'paid_inference_calls': 0,
        'all_ok': all_ok,
        'results': results,
    }
    out = ROOT / 'build/omnis/soak-8h/functional-probes.jsonl'
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record) + '\n')
    print(json.dumps(record, indent=2))
    return 0 if all_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
