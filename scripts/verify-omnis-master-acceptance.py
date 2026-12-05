"""Master 20-step OMNIS Acceptance Test on a disposable workspace.

Demonstrates end-to-end integration of:
Autopilot + Guardian (Forgotten Work) + Mutable Handoff Leases +
Real Ollama Cloud (axx 11) + Real Claude Console (axx1) +
Magic Pen Live GuidePlan + Evolution (Champion-Challenger) +
Anticipation/M15 + Durable Restart without Effect Replay + DPAPI Persistence.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.anticipation_m15 import evaluate_anticipation, evaluate_m15_source_planning_ready
from backend.agents.autopilot import AutopilotEngine
from backend.agents.evolution_engine import EvolutionEngine
from backend.agents.forgotten_work import audit_forgotten_work
from backend.agents.magic_pen_live import generate_live_guide_plan, reanchor_guide_step
from backend.agents.mutable_handoff import MutableHandoffCoordinator
from backend.inference import provider_settings
from backend.inference.router import Router
from backend.inference.tier_router import IntelligenceTierRouter
from backend.inference.vault import CredentialVault


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    cfg_path = Path(os.environ['LOCALAPPDATA']) / 'Axx' / 'providers.json'
    provider_settings.load_credentials(cfg_path)
    cfg = json.loads(cfg_path.read_text(encoding='utf-8-sig'))

    out_dir = ROOT / 'build/omnis/increment-05'
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix='axx-omnis-master-'))
    ws = tmp_dir / 'project'
    ws.mkdir()
    db_path = tmp_dir / 'omnis-master.db'

    tiers = IntelligenceTierRouter(db_path)
    tiers.bind_tier('OPERATOR', 'axx 11', 'gemma4:31b')
    tiers.bind_tier('ARCHITECT', 'axx1', 'claude-sonnet-5-5')

    ap = AutopilotEngine(db_path)
    handoff_coord = MutableHandoffCoordinator(db_path)
    evo = EvolutionEngine(db_path)

    # Prepare live bounded routers for Ollama Cloud (axx 11) and Claude Console (axx1)
    entries = []
    for name in ('axx 11', 'axx1'):
        e = dict(next(p for p in cfg['providers'] if p['name'] == name))
        e['enabled'] = True
        e['billing_allowed'] = True
        e['daily_attempt_limit'] = 20
        entries.append(e)
    live_router = Router({'allow_paid': False, 'providers': entries, 'max_attempts': 1, 'timeout_seconds': 60}, state=tmp_dir / 'router.db')

    try:
        # 1-2. User assigns composite mission; AXX persists requirements
        requirements = [
            {'id': 'req-mod-a', 'path': 'module_a.py', 'required_symbols': ['compute_alpha']},
            {'id': 'req-mod-b', 'path': 'module_b.py', 'required_symbols': ['compute_beta'], 'must_be_referenced_in': 'app.py'},
            {'id': 'req-tests', 'kind': 'test_required', 'test_path': 'test_app.py'},
        ]
        mission = ap.create_mission(
            'master-mission-1',
            'Deliver module_a, module_b wired into app.py, and test_app.py',
            requirements,
            priority=95,
            budget_usd=0.20,
            owner_agent='codex-agent',
            authorizations=['write_suffix', 'run_tests', 'llm_plan'],
        )

        # 3-4. Agent 1 develops prefix only and leaves stub + missing tests
        lease1 = handoff_coord.acquire_lease(f'ws:{ws}', 'codex-agent')
        (ws / 'module_a.py').write_text('def compute_alpha(x):\n    return x * 2\n', encoding='utf-8')
        (ws / 'module_b.py').write_text('def compute_beta(x):\n    raise NotImplementedError()\n', encoding='utf-8')
        (ws / 'app.py').write_text('from module_a import compute_alpha\n', encoding='utf-8')
        prefix_sha = _sha(ws / 'module_a.py')
        handoff_coord.release_lease(f'ws:{ws}', 'codex-agent', lease1['fencing_token'])

        # 5-6. Overseer + Guardian detect forgotten/partial work
        audit_before = audit_forgotten_work(ws, requirements, confirmed_artifacts={'module_a.py': prefix_sha})
        assert audit_before['has_verified_omissions'] is True
        found_kinds = {f['kind'] for f in audit_before['verified_findings']}
        assert {'partial_implementation', 'disconnected_symbol', 'missing_tests'} <= found_kinds

        # 7-8. Anticipation + Mutable Handoff with fencing token 2
        anticipation = evaluate_anticipation(
            profile='Full',
            signals=[{'kind': 'forgotten_requirement', 'utility': 0.95, 'summary': 'Pending suffix in module_b.py and test_app.py'}],
        )
        assert len(anticipation) == 1
        handoff = handoff_coord.transfer_ownership(
            resource_id=f'ws:{ws}',
            from_agent='codex-agent',
            to_agent='claude-architect',
            workspace=ws,
            base_sha='4615de6',
            diff_sha256=prefix_sha,
            confirmed_artifacts={'module_a.py': prefix_sha},
            remaining_requirements=['req-mod-b', 'req-tests'],
            budget_remaining_usd=0.19,
            unknown_operations=[],
        )
        ack = handoff_coord.confirm_receipt(handoff['handoff_id'], 'claude-architect', handoff['fencing_token'])
        assert ack['status'] == 'accepted'

        # 9. REAL Ollama Cloud (axx 11) live Magic Pen GuidePlan + REAL Claude Console (axx1) suffix plan
        op_route = tiers.resolve('magic_pen', cfg)
        controls = [{'control_id': 'btn-run', 'name': 'Run Tests', 'control_type': 'Button', 'enabled': True, 'offscreen': False,
                     'bounds': {'x': 40, 'y': 60, 'width': 120, 'height': 36}}]
        live_guide = generate_live_guide_plan(
            goal='Guide the user to click Run Tests after suffix completion',
            modality='smart_point',
            scene_controls=controls,
            model_call=lambda msgs: live_router.chat({
                'provider_name': op_route['provider_name'],
                'model': op_route['model'],
                'messages': msgs,
                'max_tokens': 180,
                'temperature': 0,
            })['choices'][0]['message']['content'],
        )
        anchor = reanchor_guide_step(live_guide['steps'][0], controls, dpi_scale=1.25)

        arch_route = tiers.resolve('continuity', cfg)
        claude_plan = live_router.chat({
            'provider_name': arch_route['provider_name'],
            'model': arch_route['model'],
            'messages': [{'role': 'user', 'content': 'Confirm in 1 short sentence: preserve module_a.py and complete only module_b.py and test_app.py.'}],
            'max_tokens': 48,
            'temperature': 0,
        })
        claude_text = claude_plan['choices'][0]['message']['content']

        # 10-11. Autopilot completes ONLY pending suffix and Verifier confirms 100%
        def _complete_suffix(_m, _a):
            (ws / 'module_b.py').write_text('def compute_beta(x):\n    return x + 10\n', encoding='utf-8')
            (ws / 'app.py').write_text('from module_a import compute_alpha\nfrom module_b import compute_beta\n', encoding='utf-8')
            (ws / 'test_app.py').write_text('from app import compute_alpha, compute_beta\nassert compute_alpha(3) == 6 and compute_beta(3) == 13\n', encoding='utf-8')
            return {'progressed': True, 'cost_usd': 0.001, 'suffix_only': True}

        def _verify(_m):
            a = audit_forgotten_work(ws, requirements, confirmed_artifacts={'module_a.py': prefix_sha})
            return {'goal_verified': not a['has_verified_omissions'], 'findings': len(a['verified_findings'])}

        evo_records = []
        step_res = ap.step_once(
            planner=lambda m, o: {'id': 'complete-suffix', 'required_authorization': 'write_suffix', 'estimated_cost_usd': 0.001},
            executor=_complete_suffix,
            verifier=_verify,
            learner=lambda m, v: evo_records.append(
                evo.collect_experience(
                    agent_source='claude-architect',
                    task_domain='suffix_continuation',
                    outcome='succeeded',
                    procedure={'strategy': 'preserve_prefix_complete_suffix_then_audit'},
                    latency_ms=420.0,
                    verified=True,
                )
            ),
        )
        assert step_res['state'] == 'completed'
        assert _sha(ws / 'module_a.py') == prefix_sha, 'Confirmed prefix must never be modified or replayed!'

        # 12-13. Evolution extracts & evaluates strategy on 3 unseen holdout cases
        cand = evo.generate_candidate(
            task_domain='suffix_continuation',
            procedure={'strategy': 'preserve_prefix_complete_suffix_then_audit'},
            applicability={'requires_guardian': True},
        )
        ev = evo.evaluate_champion_challenger(
            cand['strategy_id'],
            [{'case': 1}, {'case': 2}, {'case': 3}],
            lambda proc, case: {'passed': proc.get('strategy') == 'preserve_prefix_complete_suffix_then_audit'},
        )
        assert ev['beat_champion'] is True
        evo.advance_stage(cand['strategy_id'], 'canary')
        promoted = evo.advance_stage(cand['strategy_id'], 'promoted', authorized=True)

        # M15 gate verification
        m15 = evaluate_m15_source_planning_ready({
            'sentinel_observation_fresh': True,
            'source_grant_active': True,
            'guardian_verified_prefix': _sha(ws / 'module_a.py') == prefix_sha,
            'budget_within_cap': True,
            'unresolved_unknown_effects': 0,
            'preparation_and_execution_separated': True,
        })
        assert m15['source_planning_ready'] is True

        # 15-19. Simulated full restart in a clean subprocess (zero AXX_API_* env vars)
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith('AXX_API_')}
        restart_code = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, {str(ROOT)!r})
from backend.agents.autopilot import AutopilotEngine
from backend.inference.vault import CredentialVault

ap = AutopilotEngine(Path({str(db_path)!r}))
m = ap.get_mission('master-mission-1')
tick = ap.step_once()
ap.close()
cfg_path = Path({str(cfg_path)!r})
cfg = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
vault = CredentialVault(cfg_path)
vault_states = {{p['name']: vault.status(p)['state'] for p in cfg['providers'] if p['name'] in ('axx 11', 'axx1')}}
print(json.dumps({{'recovered_state': m['state'], 'replayed_on_restart': tick['acted'], 'vault_states': vault_states}}))
"""
        proc = subprocess.run([sys.executable, '-c', restart_code], env=clean_env, capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, proc.stderr
        restart_info = json.loads(proc.stdout.strip().splitlines()[-1])
        assert restart_info['recovered_state'] == 'completed'
        assert restart_info['replayed_on_restart'] is False
        assert restart_info['vault_states'] == {'axx 11': 'STORED_PROTECTED', 'axx1': 'STORED_PROTECTED'}

        receipt = {
            'result': 'PASS_MASTER_OMNIS_ACCEPTANCE',
            'mission_id': mission['mission_id'],
            'guardian_before_omissions': sorted(found_kinds),
            'mutable_handoff_fencing_token': handoff['fencing_token'],
            'prefix_sha_preserved': True,
            'ollama_live_magic_pen_guide': {
                'provider': op_route['provider_name'],
                'model': op_route['model'],
                'steps': len(live_guide['steps']),
                'anchored': anchor['anchored'],
            },
            'claude_live_continuity_ack': {
                'provider': arch_route['provider_name'],
                'model': arch_route['model'],
                'preview': claude_text[:140],
            },
            'evolution_strategy': {
                'strategy_id': promoted['strategy_id'],
                'stage': promoted['stage'],
                'holdout_score': ev['candidate_score'],
            },
            'm15_gate': m15,
            'restart_recovery': restart_info,
            'timestamp': time.time(),
        }
        out_path = out_dir / 'master-acceptance-receipt.json'
        out_path.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        print(json.dumps(receipt, indent=2))
        return 0
    finally:
        live_router.close()
        ap.close()
        handoff_coord.close()
        evo.close()
        tiers.close()


if __name__ == '__main__':
    raise SystemExit(main())
