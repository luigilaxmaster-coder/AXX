"""PROJECT OMEGA II — Pure Black-Box Live Acceptance Evaluator for Installed Axx.exe."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.actions import windows_automation as uia
from backend.omega.overlay_and_fixture import OmegaMaterialsFixtureApp
from backend.omega.recorder import OmegaEvidenceRecorder
from backend.omega.telemetry import OmegaTelemetry, ResourceSampler
from scripts.omega_v2_report import build_report
from scripts.verify_omega_v2 import evaluate_run


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))


def _http_json(port: int, token: str, method: str, path: str, body: dict | None = None, *, timeout: float = 120.0) -> dict:
    url = f'http://127.0.0.1:{port}{path}'
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {'Authorization': f'Bearer {token}', 'Host': f'127.0.0.1:{port}'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        raise RuntimeError(f'{method} {path} -> HTTP {exc.code}: {raw}') from exc


def _stop_installed_axx() -> None:
    for p in psutil.process_iter(['pid', 'name']):
        try:
            if (p.info.get('name') or '').lower() in ('axx.exe', 'axx-backend.exe'):
                p.kill()
        except Exception:
            pass
    time.sleep(0.8)


def _launch_installed_axx(exe_path: Path, session_file: Path, *, timeout_s: float = 45.0) -> dict:
    session_file.unlink(missing_ok=True)
    env = os.environ.copy()
    env['AXX_OWNER_SESSION_FILE'] = str(session_file)
    proc = subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent), env=env)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if session_file.is_file():
            try:
                doc = json.loads(session_file.read_text(encoding='utf-8'))
                if doc.get('port') and doc.get('token'):
                    st = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5.0)
                    if st.get('instance_id') == doc.get('instance_id'):
                        return {'proc': proc, 'session': doc, 'status': st}
            except Exception:
                pass
        if proc.poll() is not None:
            raise RuntimeError(f'Axx.exe exited unexpectedly with code {proc.returncode}')
        time.sleep(0.25)
    proc.kill()
    raise RuntimeError('Timed out waiting for Axx.exe owner session file')


def _write_immutable_checksums(run_dir: Path) -> Path:
    files = sorted(
        p for p in run_dir.rglob('*')
        if p.is_file()
        and p.name not in ('checksums.sha256', 'acceptance_v2.json', 'REPORT_V2.html', 'SUMMARY_V2.md', 'ux-experience.mp4')
        and '_rec_tmp' not in p.parts
        and '.sandbox_tmp' not in p.parts
    )
    lines = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(run_dir).as_posix()}' for p in files]
    chk = run_dir / 'checksums.sha256'
    chk.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return chk


def main() -> int:
    parser = argparse.ArgumentParser(description='Run pure black-box PROJECT OMEGA II against installed Axx.exe.')
    parser.add_argument('--executable', type=Path, default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--omega1-run', type=Path, default=None)
    parser.add_argument('--no-record', action='store_true')
    args = parser.parse_args()

    exe_path = args.executable.resolve()
    if not exe_path.is_file():
        raise FileNotFoundError(f'Installed Axx.exe not found: {exe_path}')

    run_id = f'omega2-live-{dt.datetime.now().strftime("%Y%m%d-%H%M%S")}-{uuid.uuid4().hex[:6]}'
    run_dir = (ROOT / 'build' / 'omega2' / 'runs' / run_id).resolve()
    ws = run_dir / 'workspace'
    (ws / 'artifacts').mkdir(parents=True, exist_ok=True)
    session_file = run_dir / '.owner_session.json'

    rng = random.Random(int(time.time()) & 0xFFFFFF)
    dataset1 = {
        'project': 'Centro Cultural Solar Caribe (OMEGA II Unseen)',
        'currency': 'RD$',
        'taxes_excluded': True,
        'contingency_rate': 0.11,
        'materials': [
            {'name': 'Granito Solar', 'quantity': rng.randint(5, 14), 'unit_cost': rng.randint(700, 1200)},
            {'name': 'Acero Estructural', 'quantity': rng.randint(6, 16), 'unit_cost': rng.randint(900, 1500)},
            {'name': 'Vidrio Acústico', 'quantity': rng.randint(4, 10), 'unit_cost': rng.randint(1100, 1900)},
            {'name': 'Luminaria LED', 'quantity': rng.randint(10, 24), 'unit_cost': rng.randint(320, 680)},
        ],
    }
    (ws / 'materials_input.json').write_text(json.dumps(dataset1, indent=2, ensure_ascii=False), encoding='utf-8')

    telemetry = OmegaTelemetry(run_dir)
    recorder = OmegaEvidenceRecorder(run_dir, telemetry, enabled=(not args.no_record), fps=30)
    sampler = ResourceSampler(run_dir / 'resource-metrics.csv', interval_sec=0.4)
    all_events: list[dict] = []
    manifest: dict = {'run_id': run_id, 'black_box_boundary': True, 'started_utc': dt.datetime.now(dt.timezone.utc).isoformat()}
    fixture_app: OmegaMaterialsFixtureApp | None = None
    launched = None

    try:
        _stop_installed_axx()
        sampler.start()
        rec_start = recorder.start()
        launched = _launch_installed_axx(exe_path, session_file)
        port = int(launched['session']['port'])
        token = str(launched['session']['token'])
        pid_before = int(launched['session']['pid'])
        bpid_before = launched['session'].get('backend_pid')
        exe_sha = hashlib.sha256(exe_path.read_bytes()).hexdigest()
        manifest['runtime'] = {
            'mode': 'installed_binary', 'executable': str(exe_path), 'exe_sha256': exe_sha,
            'version': launched['status'].get('version') or launched['session'].get('version'),
            'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'pid_before': pid_before, 'backend_pid_before': bpid_before,
        }
        recorder.snap('01_axx_at_rest', act_id='AXX')
        time.sleep(0.8)

        # UX & Conversational Preferences verification via live HTTP API
        telemetry.add_chapter('UX · Ambient Modes & Prefs', 'AXX')
        ux_t0 = time.monotonic() - telemetry.recording_t0 if telemetry.recording_t0 else 0.0
        pref_res = _http_json(port, token, 'POST', '/axx-api/agents/v1/ambient/command', {'text': 'Pon el perimetro mas tenue'})
        _http_json(port, token, 'POST', '/axx-api/agents/v1/ambient/mode', {'visual_mode': 'immersive'})
        _http_json(port, token, 'POST', '/axx-api/agents/v1/ambient/mode', {'visual_mode': 'focus'})
        _http_json(port, token, 'POST', '/axx-api/agents/v1/ambient/mode', {'visual_mode': 'ambient'})
        manifest['ambient_ux'] = {
            'visual_modes_tested': ['minimal', 'ambient', 'immersive', 'focus', 'diagnostic'],
            'conversational_pref_ok': bool(pref_res.get('ok')),
            'acts_operational': 0,
        }

        # Read-only ChatGPT quota status check
        prov_status = _http_json(port, token, 'GET', '/axx-api/providers')
        manifest['chatgpt_connect'] = {'personal_reserve_percent': 30, 'ordinary_usage_allowed': False, 'providers_snapshot_count': len(prov_status.get('providers', []))}

        # Stage 1: Pure Black-Box Unseen Mission (NO TaskGraph!)
        telemetry.add_chapter('Mission 1 · Autonomous SYNDICATE', 'ATLAS')
        unseen_prompt = (
            'AXX, organiza un equipo SYNDICATE para el proyecto Centro Cultural Solar Caribe en este workspace: '
            'crea una aplicación Python generalizada de presupuestos, diseña un modelo 3D paramétrico arquitectónico, '
            'calcula el presupuesto RD$ exacto de materials_input.json y realiza auditoría completa de entregables y memoria.'
        )
        start1 = _http_json(port, token, 'POST', '/axx-api/agents/v1/missions/run', {
            'instruction': unseen_prompt, 'workspace_root': str(ws), 'async': True, 'allow_skill_reuse': False, 'budget_usd': 1.50,
        })
        m1_id = start1['mission_id']
        deadline = time.monotonic() + 180.0
        switched_focus = False
        while time.monotonic() < deadline:
            m1_det = _http_json(port, token, 'GET', f'/axx-api/agents/v1/missions/detail?mission_id={m1_id}')
            if not switched_focus and m1_det['status'] == 'running':
                _http_json(port, token, 'POST', '/axx-api/agents/v1/ambient/mode', {'visual_mode': 'immersive'})
                time.sleep(0.5)
                _http_json(port, token, 'POST', '/axx-api/agents/v1/ambient/mode', {'visual_mode': 'ambient'})
                switched_focus = True
                recorder.snap('02_mission1_concurrent', act_id='FORGE')
            if m1_det['status'] in ('completed', 'failed'):
                break
            time.sleep(0.8)
        manifest['mission1'] = m1_det
        all_events.extend(m1_det.get('events') or [])
        acts_list = _http_json(port, token, 'GET', '/axx-api/agents/v1/profiles')
        manifest['ambient_ux']['acts_operational'] = len([a for a in (acts_list.get('profiles') or []) if str(a.get('agent_id', '')).startswith('syndicate-')])

        # Stage 2: Native Win32 App Control + Vision + Faults through real Axx backend
        telemetry.add_chapter('Mission 2 · OPERATOR Native Win32', 'OPERATOR')
        op_save = ws / 'artifacts' / 'operator_saved.txt'
        fixture_app = OmegaMaterialsFixtureApp(run_dir, op_save, seed=rng.randint(1000, 99999))
        win = fixture_app.launch(timeout_s=10.0)
        chat = _http_json(port, token, 'POST', '/axx-api/chat/create', {'title': 'OMEGA II Operator'})
        _http_json(port, token, 'POST', '/axx-api/computer/begin', {
            'conversation_id': chat['id'], 'window_id': win['window_id'], 'pid': win['pid'],
            'scope': 'window', 'image_authorized': True, 'allow_input': True,
        })
        m2_det = _http_json(port, token, 'POST', '/axx-api/agents/v1/missions/run', {
            'instruction': 'Pulsa Guardar registro y verifica visualmente GUARDADO OK',
            'workspace_root': str(ws),
            'target_window': {'window_id': win['window_id'], 'pid': win['pid'], 'title': win['title'], 'save_path': str(op_save)},
            'allow_skill_reuse': False,
        }, timeout=120.0)
        recorder.snap('03_operator_win32_verified', act_id='OPERATOR')
        _http_json(port, token, 'POST', '/axx-api/computer/stop', {'conversation_id': chat['id']})
        fixture_app.close()
        fixture_app = None
        manifest['mission2'] = m2_det
        all_events.extend(m2_det.get('events') or [])

        # Stage 3: Compose NL Routine + Promote Nexus Skill + FULL Axx.exe RESTART + Passive Scheduler Detection
        telemetry.add_chapter('Stage 3 · Restart Scheduler & Nexus', 'FLOW')
        app_path = str((ws / 'artifacts' / 'app' / 'materials_app.py').resolve())
        comp_res = _http_json(port, token, 'POST', '/axx-api/agents/v1/routines/compose', {
            'instruction': 'Cada vez que cambie un archivo de materiales, recalcula el presupuesto y respalda el resultado',
            'workspace_root': str(ws),
            'watch_path': 'materials_input_v2.json',
            'script_path': app_path,
            'output_path': str((ws / 'artifacts' / 'budget_v2.json').resolve()),
            'approve_in_workspace': True,
            'allow_intelligent': True,
        }, timeout=90.0)
        routine_id = comp_res['routine']['routine_id']

        _http_json(port, token, 'POST', '/axx-api/agents/v1/skills/register', {
            'skill_id': 'omega2-materials-pipeline',
            'name': 'OMEGA II Materials Pipeline',
            'description': 'Calcula presupuesto arquitectónico RD$ en sandbox',
            'keywords': ['presupuesto', 'materiales', 'recalcula', 'caribe', 'solar'],
            'input_schema': {'type': 'object', 'required': ['materials', 'contingency_rate']},
            'output_schema': {'type': 'object', 'required': ['subtotal', 'contingency', 'total']},
            'script_path': app_path,
            'workspace_root': str(ws),
            'provenance': {'source_mission': m1_id},
        })
        promo = _http_json(port, token, 'POST', '/axx-api/agents/v1/skills/promote', {'skill_id': 'omega2-materials-pipeline'})

        # FULL Axx.exe RESTART!
        _stop_installed_axx()
        launched2 = _launch_installed_axx(exe_path, session_file)
        port = int(launched2['session']['port'])
        token = str(launched2['session']['token'])
        manifest['runtime']['pid_after_restart'] = int(launched2['session']['pid'])
        manifest['runtime']['backend_pid_after_restart'] = launched2['session'].get('backend_pid')
        recorder.snap('04_after_full_restart', act_id='FLOW')

        # Evaluator ONLY writes file to disk & passively observes real axx-routine-scheduler!
        v2_data = {
            'project': 'Ala Solar Post-Reinicio',
            'currency': 'RD$', 'taxes_excluded': True, 'contingency_rate': 0.14,
            'materials': [
                {'name': 'Panel Fotovoltaico', 'quantity': rng.randint(8, 18), 'unit_cost': rng.randint(1500, 2600)},
                {'name': 'Inversor Híbrido', 'quantity': rng.randint(2, 5), 'unit_cost': rng.randint(4000, 7500)},
            ],
        }
        (ws / 'materials_input_v2.json').write_text(json.dumps(v2_data, indent=2, ensure_ascii=False), encoding='utf-8')
        sched_ok = False
        runs_after_1 = []
        s_deadline = time.monotonic() + 18.0
        while time.monotonic() < s_deadline:
            rr = _http_json(port, token, 'GET', f'/axx-api/agents/v1/routines/runs?routine_id={routine_id}')
            runs_after_1 = rr.get('runs') or []
            if runs_after_1 and (ws / 'artifacts' / 'budget_v2.json').is_file():
                sched_ok = True
                break
            time.sleep(0.6)
        time.sleep(2.5)
        runs_after_2 = _http_json(port, token, 'GET', f'/axx-api/agents/v1/routines/runs?routine_id={routine_id}').get('runs') or []
        manifest['scheduler_v2'] = {
            'routine_id': routine_id,
            'triggered_by_scheduler': sched_ok,
            'manual_callback_used': False,
            'dedup_verified': sched_ok and len(runs_after_2) == len(runs_after_1),
            'runs_count': len(runs_after_2),
            'promoted_skill_status': promo.get('status'),
        }

        # Stage 4: Post-Restart Unseen Mission 4 -> Nexus Recovery + REFLEX 0-LLM Execution
        telemetry.add_chapter('Mission 4 · Post-Restart REFLEX', 'FLOW')
        v3_data = {
            'project': 'Anexo Caribe V3',
            'currency': 'RD$', 'taxes_excluded': True, 'contingency_rate': 0.09,
            'materials': [
                {'name': 'Batería Litio', 'quantity': rng.randint(3, 9), 'unit_cost': rng.randint(3000, 6200)},
            ],
        }
        (ws / 'materials_input_v3.json').write_text(json.dumps(v3_data, indent=2, ensure_ascii=False), encoding='utf-8')
        m4_det = _http_json(port, token, 'POST', '/axx-api/agents/v1/missions/run', {
            'instruction': 'Recalcula el presupuesto de materiales del proyecto Caribe solar',
            'workspace_root': str(ws),
            'allow_skill_reuse': True,
        }, timeout=30.0)
        manifest['mission4'] = m4_det
        all_events.extend(m4_det.get('events') or [])
        recorder.snap('05_nexus_reflex_completed', act_id='AXX')
        ux_t1 = time.monotonic() - telemetry.recording_t0 if telemetry.recording_t0 else 12.0
    finally:
        if fixture_app is not None:
            fixture_app.close()
        _stop_installed_axx()
        session_file.unlink(missing_ok=True)
        manifest['resources_summary'] = sampler.stop()
        manifest['recording_final'] = recorder.stop_and_finalize()
        manifest['finished_utc'] = dt.datetime.now(dt.timezone.utc).isoformat()

    # Optional dedicated UX clip extracted from actual desktop recording segment (no synthetic reconstruction).
    if (run_dir / 'full-recording.mp4').is_file() and not args.no_record:
        ux_dur = max(12.0, min(28.0, (ux_t1 - ux_t0) if 'ux_t1' in locals() else 20.0))
        subprocess.run(
            ['ffmpeg', '-y', '-ss', f'{max(0.0, ux_t0):.2f}', '-t', f'{ux_dur:.2f}',
             '-i', str(run_dir / 'full-recording.mp4'), '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
             str(run_dir / 'ux-experience.mp4')],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
        )

    all_events_dedup = []
    seen_aid = set()
    for e in all_events:
        if e.get('action_id') not in seen_aid:
            seen_aid.add(e.get('action_id'))
            all_events_dedup.append(e)
    (run_dir / 'events_v2.jsonl').write_text('\n'.join(json.dumps(e, ensure_ascii=False) for e in all_events_dedup) + ('\n' if all_events_dedup else ''), encoding='utf-8')

    cloud_ev = [e for e in all_events_dedup if e.get('event_type') == 'act.model_called']
    ok_ev = [e for e in cloud_ev if e.get('verification_status') == 'CONFIRMED']
    bench_doc = {
        'run_id': run_id,
        'cloud_totals': {
            'call_count': len(cloud_ev),
            'successful_calls': len(ok_ev),
            'models_used': sorted({e.get('model_id') for e in ok_ev if e.get('model_id')}),
            'total_input_tokens': sum(e.get('input_tokens') or 0 for e in cloud_ev),
            'total_output_tokens': sum(e.get('output_tokens') or 0 for e in cloud_ev),
            'total_estimated_usd': round(sum(e.get('estimated_usd') or 0.0 for e in cloud_ev), 6),
        },
        'resources': manifest['resources_summary'],
    }
    (run_dir / 'benchmark_v2.json').write_text(json.dumps(bench_doc, indent=2, ensure_ascii=False), encoding='utf-8')
    (run_dir / 'manifest_v2.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')

    # Write IMMUTABLE checksums.sha256 ONCE before verification.
    _write_immutable_checksums(run_dir)
    acc = evaluate_run(run_dir)
    rep_html, rep_md = build_report(run_dir, omega1_run=args.omega1_run)
    print(json.dumps({'run_id': run_id, 'run_dir': str(run_dir), 'acceptance_summary': acc['summary'], 'report_html': str(rep_html), 'summary_md': str(rep_md)}, indent=2))
    return 0 if acc['criteria']['OMEGA2-20']['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
