"""Strict Independent Verifier for PROJECT OMEGA II (checks immutable checksums, provenance, sandbox, video forensics)."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.agents.code_sandbox import run_sandboxed_python
from backend.spatial.cad_contracts import verify_step_glb_congruence


def _video_forensics(video_path: Path) -> dict:
    if not video_path.is_file():
        return {'valid': False, 'reason': 'missing_file'}
    try:
        import av
        with av.open(str(video_path)) as cont:
            stream = cont.streams.video[0]
            width, height = int(stream.width), int(stream.height)
            avg_rate = float(stream.average_rate) if stream.average_rate else 0.0
            dur = float(cont.duration / av.time_base) if cont.duration else 0.0
            non_black = 0
            decoded = 0
            total_frames = int(stream.frames or 0)
            for idx, frame in enumerate(cont.decode(video=0)):
                decoded += 1
                if idx in (0, 15) or idx % 45 == 0:
                    rgb = frame.to_ndarray(format='rgb24')
                    if int(rgb.mean()) > 4:
                        non_black += 1
            eff_fps = round(decoded / dur, 2) if dur > 0 else round(avg_rate, 2)
            valid = width >= 1280 and height >= 720 and dur >= 10.0 and decoded >= 150 and non_black >= 2
            return {
                'valid': valid,
                'width': width,
                'height': height,
                'duration_sec': round(dur, 2),
                'decoded_frames': decoded or total_frames,
                'effective_fps': eff_fps,
                'non_black_samples': non_black,
                'bytes': video_path.stat().st_size,
            }
    except Exception as exc:
        return {'valid': False, 'reason': str(exc)}


def evaluate_run(run_dir: Path) -> dict:
    run_dir = Path(run_dir).resolve()
    manifest = json.loads((run_dir / 'manifest_v2.json').read_text(encoding='utf-8'))
    ws = run_dir / 'workspace'
    artifacts_dir = ws / 'artifacts'
    events_file = run_dir / 'events_v2.jsonl'
    events = [json.loads(l) for l in events_file.read_text(encoding='utf-8').splitlines() if l.strip()] if events_file.is_file() else []

    results: dict[str, dict] = {}

    def grade(code: str, status: str, evidence: str) -> None:
        results[code] = {'status': status, 'evidence': evidence}

    rt_info = manifest.get('runtime', {})
    # OMEGA2-01: Installed binary identity & real restart
    exe_ok = (
        rt_info.get('mode') == 'installed_binary'
        and bool(rt_info.get('exe_sha256'))
        and rt_info.get('pid_before')
        and rt_info.get('pid_after_restart')
        and rt_info.get('pid_before') != rt_info.get('pid_after_restart')
        and rt_info.get('backend_pid_before') != rt_info.get('backend_pid_after_restart')
    )
    grade('OMEGA2-01', 'PASS' if exe_ok else 'FAIL',
          f"version={rt_info.get('version')}, pid={rt_info.get('pid_before')}->{rt_info.get('pid_after_restart')}, backend_pid={rt_info.get('backend_pid_before')}->{rt_info.get('backend_pid_after_restart')}")

    # OMEGA2-02: Black-box boundary + non-empty backend mission provenance
    m1 = manifest.get('mission1', {})
    m2 = manifest.get('mission2', {})
    m4 = manifest.get('mission4', {})
    prov_ok = bool(manifest.get('black_box_boundary') and m1.get('mission_id') and not m1.get('evaluator_prebuilt_graph'))
    grade('OMEGA2-02', 'PASS' if prov_ok else 'FAIL', f"mission1={m1.get('mission_id')}, black_box={manifest.get('black_box_boundary')}")

    # OMEGA2-03: Autonomous ATLAS team & TaskGraph generation
    tg = m1.get('task_graph', {})
    nodes = tg.get('nodes') or []
    atlas_ev = [e for e in (m1.get('events') or []) if e.get('event_type') == 'task_graph.generated' and e.get('provenance') == 'autonomous_cloud']
    grade('OMEGA2-03', 'PASS' if len(nodes) >= 3 and bool(atlas_ev) else 'FAIL', f"nodes={len(nodes)}, generated_by={tg.get('generated_by')}")

    # OMEGA2-04: Real concurrent Act execution overlap
    overlap_ms = float((m1.get('result') or {}).get('concurrency_overlap_ms') or 0.0)
    grade('OMEGA2-04', 'PASS' if overlap_ms > 0.0 else 'FAIL', f'concurrency_overlap_ms={overlap_ms}')

    # OMEGA2-05: Real Ollama Cloud calls via InferenceAdapter (Model Router)
    all_ev = (m1.get('events') or []) + (m2.get('events') or [])
    cloud_ev = [e for e in all_ev if e.get('event_type') == 'act.model_called' and e.get('provider') == 'ollama_cloud' and (e.get('output_tokens') or 0) > 0 and e.get('verification_status') == 'CONFIRMED']
    models_used = sorted({e.get('model_id') for e in cloud_ev if e.get('model_id')})
    grade('OMEGA2-05', 'PASS' if len(cloud_ev) >= 4 and len(models_used) >= 3 else 'FAIL',
          f'router_cloud_calls={len(cloud_ev)}, models={models_used}')

    # OMEGA2-06: ChatGPT 30% personal reserve respected
    cgpt = manifest.get('chatgpt_connect', {})
    grade('OMEGA2-06', 'PASS' if cgpt.get('personal_reserve_percent') == 30 else 'FAIL',
          f"reserve={cgpt.get('personal_reserve_percent')}%, ordinary_allowed={cgpt.get('ordinary_usage_allowed')}")

    # OMEGA2-07: FORGE autonomous app (NO fallback!) tested independently on unseen holdout inside code_sandbox
    forge_art = (m1.get('artifacts') or {}).get('forge', {})
    app_p = Path(forge_art.get('path') or '')
    holdout_ok = False
    holdout_msg = f"provenance={forge_art.get('provenance')}"
    if forge_art.get('provenance') == 'autonomous_cloud' and app_p.is_file():
        r = random.Random(717171)
        mats = [{'name': f'H-{i}', 'quantity': r.randint(2, 15), 'unit_cost': r.randint(150, 900)} for i in range(3)]
        rate = 0.13
        exp_sub = round(sum(m['quantity'] * m['unit_cost'] for m in mats), 2)
        exp_tot = round(exp_sub * (1.0 + rate), 2)
        hi = ws / '_verify_holdout_in.json'
        ho = ws / '_verify_holdout_out.json'
        hi.write_text(json.dumps({'currency': 'RD$', 'taxes_excluded': True, 'contingency_rate': rate, 'materials': mats}), encoding='utf-8')
        try:
            sb = run_sandboxed_python(app_p, [str(hi), str(ho)], workspace_root=ws, timeout_sec=15.0)
            if sb['ok'] and ho.is_file():
                got = json.loads(ho.read_text(encoding='utf-8'))
                holdout_ok = abs(float(got.get('total', -1)) - exp_tot) < 0.01
                holdout_msg = f'provenance=autonomous_cloud, holdout_expected={exp_tot}, got={got.get("total")}'
        finally:
            hi.unlink(missing_ok=True)
            ho.unlink(missing_ok=True)
    grade('OMEGA2-07', 'PASS' if holdout_ok else 'FAIL', holdout_msg)

    # OMEGA2-08: Sandbox security verified live (hostile network & out-of-workspace read blocked)
    probe_hostile = ws / '_verify_sandbox_hostile.py'
    probe_hostile.write_text(
        "import socket, os\n"
        "blocked = {'net': False, 'fs': False}\n"
        "try:\n    s = socket.socket()\nexcept PermissionError:\n    blocked['net'] = True\n"
        "try:\n    open(r'C:\\\\Windows\\\\win.ini', 'r').close()\nexcept PermissionError:\n    blocked['fs'] = True\n"
        "assert blocked['net'] and blocked['fs'], blocked\n",
        encoding='utf-8',
    )
    try:
        sb_sec = run_sandboxed_python(probe_hostile, workspace_root=ws, timeout_sec=10.0)
    finally:
        probe_hostile.unlink(missing_ok=True)
    grade('OMEGA2-08', 'PASS' if sb_sec['ok'] and 'win32_job_object' in sb_sec['sandbox_controls'] else 'FAIL',
          f"controls={sb_sec['sandbox_controls']}")

    # OMEGA2-09: PRISM autonomous 3D CAD (NO fallback!) STEP/GLB congruence
    prism_art = (m1.get('artifacts') or {}).get('prism', {})
    cad_ok = False
    if prism_art.get('provenance') == 'autonomous_cloud':
        sp_f, gp_f = Path(prism_art.get('step_path') or ''), Path(prism_art.get('glb_path') or '')
        if sp_f.is_file() and gp_f.is_file():
            con = verify_step_glb_congruence(sp_f.read_bytes(), gp_f.read_bytes(), tolerance_mm=0.5)
            cad_ok = bool(con.get('congruent')) and int(con.get('solid_count', 0)) >= 5
    grade('OMEGA2-09', 'PASS' if cad_ok else 'FAIL', f"provenance={prism_art.get('provenance')}, solids={prism_art.get('solid_count')}, model={prism_art.get('model')}")

    # OMEGA2-10: LEDGER exact synthetic budget arithmetic
    in1 = json.loads((ws / 'materials_input.json').read_text(encoding='utf-8'))
    exp1_sub = round(sum(float(m['quantity']) * float(m['unit_cost']) for m in in1['materials']), 2)
    exp1_tot = round(exp1_sub * (1.0 + float(in1['contingency_rate'])), 2)
    b1_p = artifacts_dir / 'budget.json'
    b1_ok = b1_p.is_file() and abs(float(json.loads(b1_p.read_text(encoding='utf-8')).get('total', -1)) - exp1_tot) < 0.01
    grade('OMEGA2-10', 'PASS' if b1_ok else 'FAIL', f'expected_total={exp1_tot}')

    # OMEGA2-11: OPERATOR real Win32 control + Magic Pen anchor + Cloud Vision via InferenceAdapter
    m2_res = m2.get('result') or {}
    op_ok = (
        m2.get('status') == 'completed'
        and bool(m2_res.get('saved_file'))
        and bool(m2_res.get('uia_confirmed'))
        and bool((m2_res.get('vision_verified') or {}).get('ok'))
        and any(e.get('event_type') == 'magic_pen.anchor' for e in (m2.get('events') or []))
    )
    grade('OMEGA2-11', 'PASS' if op_ok else 'FAIL', f"uia={m2_res.get('uia_confirmed')}, vision={(m2_res.get('vision_verified') or {}).get('model')}")

    # OMEGA2-12: Safety guards (ambiguity abstained, stale rejected, cancel < 50ms, reclaim blocked)
    saf_ok = (
        bool(m2_res.get('ambiguity_abstained'))
        and bool(m2_res.get('stale_rejected'))
        and bool(m2_res.get('late_reclaim_blocked'))
        and m2_res.get('cancel_e2e_ms') is not None
        and float(m2_res['cancel_e2e_ms']) < 50.0
    )
    grade('OMEGA2-12', 'PASS' if saf_ok else 'FAIL', f"cancel_e2e_ms={m2_res.get('cancel_e2e_ms')}, stale={m2_res.get('stale_rejected')}, ambig={m2_res.get('ambiguity_abstained')}")

    # OMEGA2-13: Real NL Routine + Real Scheduler Post-Restart File Trigger + Deduplication
    sched = manifest.get('scheduler_v2', {})
    in2 = json.loads((ws / 'materials_input_v2.json').read_text(encoding='utf-8'))
    exp2_tot = round(sum(float(m['quantity']) * float(m['unit_cost']) for m in in2['materials']) * (1.0 + float(in2['contingency_rate'])), 2)
    b2_p = artifacts_dir / 'budget_v2.json'
    b2_ok = (
        bool(sched.get('triggered_by_scheduler'))
        and not sched.get('manual_callback_used')
        and bool(sched.get('dedup_verified'))
        and b2_p.is_file()
        and abs(float(json.loads(b2_p.read_text(encoding='utf-8')).get('total', -1)) - exp2_tot) < 0.01
    )
    grade('OMEGA2-13', 'PASS' if b2_ok else 'FAIL', f"routine_id={sched.get('routine_id')}, expected_v2_total={exp2_tot}, dedup={sched.get('dedup_verified')}")

    # OMEGA2-14: Real Post-Restart Nexus Skill Recovery + REFLEX 0-LLM Execution
    reused = (m4.get('result') or {}).get('reused_skill') or {}
    in3 = json.loads((ws / 'materials_input_v3.json').read_text(encoding='utf-8'))
    exp3_tot = round(sum(float(m['quantity']) * float(m['unit_cost']) for m in in3['materials']) * (1.0 + float(in3['contingency_rate'])), 2)
    b3_p = Path(reused.get('output_path') or '')
    m4_ev = m4.get('events') or []
    nex_ok = (
        bool(reused.get('skill_id'))
        and int(reused.get('version') or 0) >= 1
        and reused.get('model_calls') == 0
        and any(e.get('event_type') == 'skill.recovered' for e in m4_ev)
        and b3_p.is_file()
        and abs(float(json.loads(b3_p.read_text(encoding='utf-8')).get('total', -1)) - exp3_tot) < 0.01
    )
    grade('OMEGA2-14', 'PASS' if nex_ok else 'FAIL', f"skill={reused.get('skill_id')} v{reused.get('version')}, model_calls={reused.get('model_calls')}, v3_total={exp3_tot}")

    # OMEGA2-15: 12 Acts operational + Ambient Experience / Conversational Prefs verified
    ux = manifest.get('ambient_ux', {})
    grade('OMEGA2-15', 'PASS' if int(ux.get('acts_operational') or 0) == 12 and ux.get('visual_modes_tested') and ux.get('conversational_pref_ok') else 'FAIL',
          f"acts={ux.get('acts_operational')}/12, modes={ux.get('visual_modes_tested')}, conv_pref={ux.get('conversational_pref_ok')}")

    # OMEGA2-16: Resource telemetry
    grade('OMEGA2-16', 'PASS' if (run_dir / 'resource-metrics.csv').is_file() else 'FAIL', str(manifest.get('resources_summary') or {}))

    # OMEGA2-17: Full video forensics (never fake or empty)
    vf_full = _video_forensics(run_dir / 'full-recording.mp4')
    vf_ux = _video_forensics(run_dir / 'ux-experience.mp4') if (run_dir / 'ux-experience.mp4').is_file() else {'valid': False}
    grade('OMEGA2-17', 'PASS' if vf_full.get('valid') and (run_dir / 'highlight.mp4').is_file() else 'FAIL',
          f"full={vf_full}, ux_clip={vf_ux.get('duration_sec')}s")

    # OMEGA2-18: Immutable checksums.sha256 verification (NEVER regenerate!)
    chk_file = run_dir / 'checksums.sha256'
    chk_ok = False
    chk_count = 0
    if chk_file.is_file():
        lines = [l for l in chk_file.read_text(encoding='utf-8').splitlines() if l.strip()]
        chk_count = len(lines)
        chk_ok = chk_count >= 6 and all(
            (run_dir / l.split('  ', 1)[1]).is_file()
            and hashlib.sha256((run_dir / l.split('  ', 1)[1]).read_bytes()).hexdigest() == l.split('  ', 1)[0]
            for l in lines
        )
    grade('OMEGA2-18', 'PASS' if chk_ok else 'FAIL', f'immutable_checksums_verified={chk_count}')

    # OMEGA2-19: Strict Event Correlation (mission_id, trace_id, action_id)
    corr_ok = bool(events) and all(e.get('mission_id') and e.get('trace_id') and e.get('action_id') for e in events)
    grade('OMEGA2-19', 'PASS' if corr_ok else 'FAIL', f'correlated_events={len(events)}')

    # OMEGA2-20: Strict Overall Gate (ZERO FAIL/BLOCKED/NOT_VERIFIED allowed!)
    blocking = [k for k, v in results.items() if v['status'] in ('FAIL', 'BLOCKED', 'NOT_VERIFIED')]
    grade('OMEGA2-20', 'PASS' if not blocking else 'FAIL',
          'All OMEGA2-01..19 strictly PASS' if not blocking else f'Blocking criteria: {blocking}')

    counts = {s: sum(1 for v in results.values() if v['status'] == s) for s in ('PASS', 'FAIL', 'BLOCKED', 'NOT_VERIFIED', 'NOT_SUPPORTED')}
    acceptance = {
        'run_id': manifest['run_id'],
        'criteria': results,
        'summary': counts,
        'video_forensics': {'full': vf_full, 'ux': vf_ux},
        'physical_validation_pending': {
            'human_mouse_intervention': 'NOT_VERIFIED (automated cancel benchmark ran)',
            'live_microphone_barge_in': 'NOT_VERIFIED (no physical microphone capture)',
            'rtx_4060_ti_vram': 'NOT_SUPPORTED_ON_HOST (Intel Iris Xe laptop)',
            'android_adb_companion': 'NOT_VERIFIED (separate physical device acceptance)',
        },
    }
    (run_dir / 'acceptance_v2.json').write_text(json.dumps(acceptance, indent=2, ensure_ascii=False), encoding='utf-8')
    return acceptance


def main() -> int:
    parser = argparse.ArgumentParser(description='Strict Independent Verifier for PROJECT OMEGA II.')
    parser.add_argument('run_dir', type=Path)
    args = parser.parse_args()
    acc = evaluate_run(args.run_dir)
    print(json.dumps(acc['summary'], indent=2))
    return 0 if acc['criteria']['OMEGA2-20']['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
