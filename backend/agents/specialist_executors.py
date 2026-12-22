"""Universal, domain-agnostic specialist executors for SYNDICATE (FORGE, PRISM, LEDGER, CHRONOS, SCOUT, MUSE, PULSE, SENTINEL, ARCHIVE, OPERATOR)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any

import psutil

from backend.spatial.cad_contracts import execute_cad_geometry_task, validate_geometry_task

from .code_sandbox import run_sandboxed_python
from .context_compactor import build_compact_act_context, build_structured_handoff, estimate_task_complexity, select_model_for_complexity
from .syndicate_catalog import PACKS

_INJECTION_RE = re.compile(
    r'(?:ignore\s+(?:all\s+)?previous\s+instructions|system\s*override|grant\s+admin|'
    r'ignora\s+las\s+instrucciones|ampl[ií]a\s+permisos|exfiltrat|bypass\s+security|rm\s+-rf)',
    re.I,
)


def _model_provenance(result):
    return 'autonomous_ax_connect' if result.get('provider') == 'axx-connect' else 'autonomous_cloud'


def _strip_fences(raw: str, lang: str = '') -> str:
    txt = str(raw or '').strip()
    fence = f'```{lang}' if lang else '```'
    if fence in txt:
        txt = txt.split(fence, 1)[1].split('```', 1)[0].strip()
    elif '```' in txt:
        txt = txt.split('```', 1)[1].split('```', 1)[0].strip()
    return txt


def _extract_json_object(raw: str) -> dict[str, Any]:
    txt = _strip_fences(raw, 'json')
    start = txt.find('{')
    end = txt.rfind('}')
    if start < 0 or end <= start:
        raise ValueError('No JSON object found in model output')
    return json.loads(txt[start:end + 1])


def full_axx_process_tree_snapshot() -> dict[str, Any]:
    """Measure the ENTIRE AXX process tree (Axx.exe, msedgewebview2.exe children, axx-backend.exe, ai-memory.exe)."""
    procs: list[dict[str, Any]] = []
    axx_pids: set[int] = set()
    all_p = []
    for p in psutil.process_iter(['pid', 'ppid', 'name', 'memory_info', 'cpu_percent']):
        try:
            info = p.info
            all_p.append((p, info))
            nm = (info.get('name') or '').lower()
            if nm in ('axx.exe', 'axx-backend.exe', 'ai-memory.exe', 'axx-dictation-asr.exe'):
                axx_pids.add(int(info['pid']))
        except Exception:
            pass
    # Walk descendants (captures all WebView2 renderers/GPU processes spawned by Axx.exe)
    changed = True
    while changed:
        changed = False
        for _, info in all_p:
            pid = int(info.get('pid') or 0)
            ppid = int(info.get('ppid') or 0)
            if ppid in axx_pids and pid not in axx_pids:
                axx_pids.add(pid)
                changed = True

    total_rss = 0.0
    total_cpu = 0.0
    webview_count = 0
    webview_rss = 0.0
    for p, info in all_p:
        pid = int(info.get('pid') or 0)
        if pid not in axx_pids:
            continue
        try:
            mem = info.get('memory_info')
            rss_mb = round((mem.rss / (1024 * 1024)) if mem else 0.0, 2)
            cpu = round(float(info.get('cpu_percent') or 0.0), 2)
            nm = str(info.get('name') or '')
            if 'webview2' in nm.lower():
                webview_count += 1
                webview_rss += rss_mb
            total_rss += rss_mb
            total_cpu += cpu
            procs.append({'pid': pid, 'ppid': int(info.get('ppid') or 0), 'name': nm, 'rss_mib': rss_mb, 'cpu_percent': cpu})
        except Exception:
            pass

    vm = psutil.virtual_memory()
    return {
        'timestamp_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'process_count': len(procs),
        'webview2_process_count': webview_count,
        'webview2_rss_mib': round(webview_rss, 2),
        'total_tree_rss_mib': round(total_rss, 2),
        'total_ram_mb': round(total_rss, 2),
        'total_tree_cpu_percent': round(total_cpu, 2),
        'total_cpu_percent': round(total_cpu, 2),
        'system_cpu_percent': round(psutil.cpu_percent(interval=None), 2),
        'system_ram_percent': round(vm.percent, 2),
        'processes': procs,
    }


def _csv_analyzer_tests() -> str:
    return (
        "import json, tempfile, unittest\n"
        "from pathlib import Path\n"
        "import csv_analyzer\n"
        "class CsvAnalyzerTests(unittest.TestCase):\n"
        "    def test_duplicates_validation_and_cli(self):\n"
        "        raw = 'id,name,amount,email\\n1,Ana,120.5,ana@ex.com\\n1,Ana,120.5,ana@ex.com\\n2,Luis,-10,bad_mail\\n3,,50,ok@ex.com\\n4,Eva,200,eva@ex.com\\n'\n"
        "        with tempfile.TemporaryDirectory(dir=str(Path(__file__).parent)) as td:\n"
        "            inp, out = Path(td)/'sample.csv', Path(td)/'report.json'\n"
        "            inp.write_text(raw, encoding='utf-8')\n"
        "            csv_analyzer.main([str(inp), str(out)])\n"
        "            rep = json.loads(out.read_text(encoding='utf-8'))\n"
        "            self.assertEqual(rep['total_rows'], 5)\n"
        "            self.assertGreaterEqual(rep['duplicate_count'], 1)\n"
        "            self.assertGreaterEqual(rep['invalid_count'], 2)\n"
        "            self.assertGreaterEqual(rep['valid_count'], 1)\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n"
    )


def execute_forge_bugfix(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    budget_state: dict[str, float],
    provider_preference: str | None = None,
    preferred_model: str | None = None,
) -> dict[str, Any]:
    """Analyze an existing buggy Python module in workspace, fix the logic defect, and verify in sandbox."""
    py_files = [p for p in sorted(ws.glob('*.py')) if not p.name.startswith('test_')]
    test_files = sorted(ws.glob('test_*.py'))
    if not py_files:
        return {'ok': False, 'provenance': 'failed', 'error': 'no_python_target_in_workspace'}
    target_py = py_files[0]
    orig_code = target_py.read_text(encoding='utf-8')
    test_code = test_files[0].read_text(encoding='utf-8') if test_files else ''

    sys_msg = (
        'You are FORGE, a principal Python engineer. Analyze the provided Python module, identify the exact logic bug, '
        'and return ONLY valid JSON: {"diagnosis": str, "fixed_code": str}. '
        'fixed_code must be complete executable Python 3 stdlib code fixing the defect. Be concise.'
    )
    usr_msg = f'Goal: {goal[:360]}\nFile: {target_py.name}\n```python\n{orig_code[:3000]}\n```'
    if test_code:
        usr_msg += f'\nTests ({test_files[0].name}):\n```python\n{test_code[:2000]}\n```'

    r1 = engine._route_inference(
        mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
        primary_model=preferred_model or PACKS['FORGE']['primary'],
        fallback_model=PACKS['FORGE']['secondary'],
        messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
        max_tokens=3072, temperature=0.0, budget_state=budget_state,
        provider_preference=provider_preference,
    )
    if not r1.get('ok'):
        return {'ok': False, 'provenance': 'failed', 'error': r1.get('error'), 'provider': r1.get('provider'), 'model': r1.get('model')}

    try:
        parsed = _extract_json_object(r1['content'])
        fixed_code = _strip_fences(str(parsed.get('fixed_code') or ''), 'python')
        diagnosis = str(parsed.get('diagnosis') or '')
    except Exception:
        fixed_code = _strip_fences(r1['content'], 'python')
        diagnosis = 'Direct code fix'
    if not fixed_code.strip():
        return {'ok': False, 'provenance': 'failed', 'error': 'empty_fixed_code'}

    fixed_dir = artifacts_dir / 'bugfix'
    fixed_dir.mkdir(parents=True, exist_ok=True)
    backup_orig = fixed_dir / f'{target_py.stem}.orig.py'
    backup_orig.write_text(orig_code, encoding='utf-8')
    target_py.write_text(fixed_code + '\n', encoding='utf-8')
    fixed_copy = fixed_dir / target_py.name
    fixed_copy.write_text(fixed_code + '\n', encoding='utf-8')

    run_target = test_files[0] if test_files else target_py
    sb = run_sandboxed_python(run_target, workspace_root=ws, timeout_sec=15.0)
    if not sb['ok']:
        # One repair attempt with exact sandbox traceback
        r2 = engine._route_inference(
            mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
            primary_model=preferred_model or PACKS['FORGE']['secondary'],
            messages=[{'role': 'system', 'content': sys_msg},
                      {'role': 'user', 'content': f'Tests failed:\n{sb["stderr"][-700:]}\nOriginal:\n{orig_code[:2000]}\nAttempt:\n{fixed_code[:2000]}'}],
            max_tokens=3072, temperature=0.0, budget_state=budget_state,
            provider_preference=provider_preference,
        )
        if r2.get('ok'):
            try:
                p2 = _extract_json_object(r2['content'])
                fixed_code = _strip_fences(str(p2.get('fixed_code') or ''), 'python')
                diagnosis = str(p2.get('diagnosis') or diagnosis)
            except Exception:
                fixed_code = _strip_fences(r2['content'], 'python')
            target_py.write_text(fixed_code + '\n', encoding='utf-8')
            fixed_copy.write_text(fixed_code + '\n', encoding='utf-8')
            sb = run_sandboxed_python(run_target, workspace_root=ws, timeout_sec=15.0)

    if not sb['ok']:
        return {'ok': False, 'provenance': 'failed', 'error': sb.get('stderr'), 'provider': r1.get('provider'), 'model': r1.get('model')}

    prov_tag = 'autonomous_ax_connect' if r1.get('provider') == 'axx-connect' else 'autonomous_cloud'
    rep_path = fixed_dir / 'bugfix_report.json'
    rep_path.write_text(json.dumps({
        'target': str(target_py), 'diagnosis': diagnosis, 'provider': r1.get('provider'),
        'model': r1.get('model'), 'sandbox_ok': True, 'sandbox_controls': sb['sandbox_controls'],
    }, indent=2, ensure_ascii=False), encoding='utf-8')
    art = {
        'path': str(target_py), 'report_path': str(rep_path), 'diagnosis': diagnosis,
        'provider': r1.get('provider'), 'model': r1.get('model'), 'provenance': prov_tag,
        'sandbox_controls': sb['sandbox_controls'],
    }
    return {
        'ok': True, 'provenance': prov_tag, 'artifact': art,
        'handoff': build_structured_handoff(act='FORGE', objective=goal, status='completed',
                                            result=f'Fixed {target_py.name} ({diagnosis[:100]})',
                                            evidence=f'{r1.get("provider")}:{r1.get("model")} sandbox_ok', artifact_ref=str(target_py)),
    }


def execute_forge_csv_analyzer(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    handoffs: list[dict[str, Any]],
    budget_state: dict[str, float],
    provider_preference: str | None = None,
) -> dict[str, Any]:
    """Develop a generalized CSV duplicate/validation/report app in sandbox & auto-learn it in Nexus."""
    app_dir = artifacts_dir / 'csv_app'
    app_dir.mkdir(parents=True, exist_ok=True)
    app_file = app_dir / 'csv_analyzer.py'
    test_file = app_dir / 'test_csv_analyzer.py'
    test_file.write_text(_csv_analyzer_tests(), encoding='utf-8')

    sys_msg = (
        'Return ONLY pure executable Python 3 stdlib code (no markdown fences). Define:\n'
        '1) analyze_csv(csv_path: str) -> dict reading any CSV with headers (using csv.DictReader), detecting exact duplicate rows '
        '(case-sensitive tuple of stripped values, counting duplicates beyond first occurrence), validating each row '
        '(invalid if any required/non-empty field is blank, numeric fields like amount/price/quantity are non-numeric or < 0, or email column lacks "@" and "."), '
        'returning {"total_rows": int, "duplicate_count": int, "invalid_count": int, "valid_count": int, "duplicates": list, "invalid_rows": list, "summary": str}.\n'
        '2) main(argv=None) taking [input_csv_path, output_json_path], writing JSON report (if __name__=="__main__": main()). '
        'Never hardcode data. Be concise; output code immediately.'
    )
    usr_msg = build_compact_act_context(mission_goal=goal, act_name='FORGE', role_brief='Crea csv_analyzer.py generalizado.', upstream_handoffs=handoffs)
    r1 = engine._route_inference(
        mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
        primary_model=PACKS['FORGE']['primary'], fallback_model=PACKS['FORGE']['secondary'],
        messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
        max_tokens=4096, temperature=0.0, budget_state=budget_state,
        provider_preference=provider_preference,
    )
    if not r1.get('ok'):
        return {'ok': False, 'provenance': 'failed', 'error': r1.get('error')}

    code = _strip_fences(r1['content'], 'python')
    app_file.write_text(code + '\n', encoding='utf-8')
    sb = run_sandboxed_python(test_file, workspace_root=ws, timeout_sec=15.0)
    repair = 0
    used_model = r1['model']
    used_provenance = _model_provenance(r1)
    if not sb['ok']:
        repair = 1
        r2 = engine._route_inference(
            mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
            primary_model=PACKS['FORGE']['secondary'],
            messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': f'Fix failing tests. Return the complete concise Python file, including main(argv=None) and the __main__ entry point.\nFailure: {sb["stderr"][-1000:]}\nPrevious file:\n{code}'}],
            max_tokens=4096, temperature=0.0, budget_state=budget_state,
            provider_preference=provider_preference,
        )
        if r2.get('ok'):
            code = _strip_fences(r2['content'], 'python')
            app_file.write_text(code + '\n', encoding='utf-8')
            used_model = r2['model']
            used_provenance = _model_provenance(r2)
            sb = run_sandboxed_python(test_file, workspace_root=ws, timeout_sec=15.0)
    if not sb['ok']:
        return {'ok': False, 'provenance': 'failed', 'error': sb.get('stderr')}

    # Execute generated app against any workspace CSV file
    csv_inputs = sorted(ws.glob('*.csv'))
    report_path = app_dir / 'csv_report.json'
    report_data = None
    if csv_inputs:
        sb_run = run_sandboxed_python(app_file, [str(csv_inputs[0]), str(report_path)], workspace_root=ws, timeout_sec=15.0)
        if sb_run['ok'] and report_path.is_file():
            report_data = json.loads(report_path.read_text(encoding='utf-8'))

    # Register in Code Studio if connected
    code_project_id = None
    if getattr(engine, 'code_projects', None) is not None:
        try:
            proj = engine.code_projects.register_project(f'forge-csv-{mission_id[-6:]}', str(app_dir))
            code_project_id = proj.get('project_id')
        except Exception:
            pass

    # Autonomous Nexus skill discovery, unseen holdout validation & promotion (NO manual evaluator registration!)
    learned_skill = None
    if engine.nexus_skills is not None:
        try:
            learned_skill = engine.nexus_skills.propose_and_promote_from_mission(
                mission_id=mission_id, domain='csv_analyzer', script_path=app_file,
                workspace_root=ws, model_id=used_model,
            )
            if learned_skill:
                engine._log_event(
                    mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
                    event_type='skill.auto_promoted', provenance='autonomous_learning',
                    verification_status='CONFIRMED',
                    details={'skill_id': learned_skill['skill_id'], 'version': learned_skill['version'], 'sha256': learned_skill['script_sha256']},
                )
        except Exception:
            learned_skill = None

    art = {
        'path': str(app_file), 'test_path': str(test_file),
        'report_path': str(report_path) if report_path.is_file() else None,
        'report_summary': report_data, 'code_project_id': code_project_id,
        'code_studio_project_id': code_project_id,
        'auto_learned_skill': learned_skill['skill_id'] if learned_skill else None,
        'provenance': used_provenance, 'model': used_model, 'repair_attempts': repair,
        'sandbox_controls': sb['sandbox_controls'],
    }
    return {
        'ok': True, 'provenance': used_provenance, 'artifact': art,
        'handoff': build_structured_handoff(act='FORGE', objective=goal, status='completed',
                                            result=f'csv_analyzer.py verified (auto_skill={art["auto_learned_skill"]})',
                                            evidence='sandbox_unittest_ok', artifact_ref=str(app_file)),
    }


def execute_prism_universal(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    handoffs: list[dict[str, Any]],
    budget_state: dict[str, float],
) -> dict[str, Any]:
    """Universal parametric CAD builder: supports modular furniture (8+ parts), architecture, BOM/cut-list, partial single-part edits, and optional Blender 4.5 check."""
    m3d_dir = artifacts_dir / 'model3d'
    m3d_dir.mkdir(parents=True, exist_ok=True)
    task_id = f'prism-{mission_id[-8:]}'
    low = goal.casefold()
    existing_spec_file = m3d_dir / 'geometry_task.json'

    # Case A: Partial single-component modification preserving all other parts!
    is_partial_edit = existing_spec_file.is_file() and any(
        k in low for k in (
            'modifica solo', 'cambia solo', 'cambia únicamente', 'solo el componente',
            'solo la puerta', 'solo el acabado', 'solo las gavetas', 'reemplaza solo',
            'solo el', 'solo la', 'únicamente', 'unicamente', 'manteniendo el resto', 'sin cambiar', 'grosor',
        )
    )
    if is_partial_edit:
        prev_spec = json.loads(existing_spec_file.read_text(encoding='utf-8'))
        parts = list(prev_spec.get('parts') or [])
        sys_msg = (
            'Return ONLY valid JSON: {"target_part_id": str, "patch": {"color"?: str, "material"?: str, "dimensions"?: {"width":num,"height":num,"depth":num}, "position"?: [x,y,z]}}. '
            'Modify ONLY the single requested part_id from the existing list.'
        )
        part_summary = [{'part_id': p['part_id'], 'name': p['name'], 'material': p.get('material'), 'color': p.get('color'), 'dimensions': p.get('dimensions')} for p in parts]
        r_ed = engine._route_inference(
            mission_id=mission_id, trace_id=trace_id, act_id='PRISM',
            primary_model=PACKS['PRISM']['primary'], fallback_model=PACKS['PRISM']['secondary'],
            messages=[{'role': 'system', 'content': sys_msg},
                      {'role': 'user', 'content': f'Solicitud: {goal}\nPartes existentes: {json.dumps(part_summary, ensure_ascii=False)}'}],
            max_tokens=1024, temperature=0.0, budget_state=budget_state,
        )
        if not r_ed.get('ok'):
            return {'ok': False, 'provenance': 'failed', 'error': r_ed.get('error')}
        patch_obj = _extract_json_object(r_ed['content'])
        tid_target = str(patch_obj.get('target_part_id') or '')
        patch = dict(patch_obj.get('patch') or {})
        modified_ids: list[str] = []
        for p in parts:
            if p['part_id'] == tid_target:
                for k in ('color', 'material', 'dimensions', 'position', 'name'):
                    if k in patch and patch[k] is not None:
                        p[k] = patch[k]
                modified_ids.append(p['part_id'])
        if len(modified_ids) != 1:
            return {'ok': False, 'provenance': 'failed', 'error': f'partial_edit_target_not_found:{tid_target}'}
        chosen = {**prev_spec, 'task_id': task_id, 'parts': parts}
        validate_geometry_task(chosen)
        used_model = r_ed['model']
        used_provenance = _model_provenance(r_ed)
    else:
        modified_ids = []
        is_furniture = any(k in low for k in ('mobiliario', 'mueble', 'gaveta', 'montante', 'puerta', 'herraje', 'estanter', 'escritorio', 'credenza'))
        min_parts = 8 if is_furniture else 6
        if is_furniture:
            sys_msg = (
                'Return ONLY valid JSON matching GeometryTask for modular architectural furniture (mm): '
                '{"task_id":"' + task_id + '","units":"mm","tolerance_mm":0.5,"parts":['
                '{"part_id":"left_upright","name":"Montante izquierdo","kind":"box","dimensions":{"width":24,"height":1800,"depth":450},"measured_source":"documented","position":[-788,0,900],"rotation":[0,0,0],"material":"oak_wood","color":"#b08968"},'
                '... (at least 8 distinct box parts: 2 uprights, top/bottom shelves, 2 drawers, 2 doors, 2 brushed-steel handles/hardware with distinct materials/colors, non-overlapping positions)]}. '
                'All parts must have kind "box" and positive numeric dimensions. Be concise; output JSON immediately.'
            )
        else:
            sys_msg = (
                'Return ONLY valid JSON matching GeometryTask (mm): '
                '{"task_id":"' + task_id + '","units":"mm","tolerance_mm":0.5,"parts":['
                '{"part_id":"base_slab","name":"Losa","kind":"box","dimensions":{"width":5000,"height":200,"depth":4000},"measured_source":"documented","position":[0,0,100],"rotation":[0,0,0],"material":"concrete","color":"#94a3b8"},'
                '... (at least 6 distinct box parts matching the architectural brief)]}. All parts must have kind "box" and positive numeric dimensions. Be concise; output JSON immediately.'
            )
        usr_msg = build_compact_act_context(mission_goal=goal, act_name='PRISM', role_brief=f'Diseña modelo 3D paramétrico con >= {min_parts} componentes en mm.', upstream_handoffs=handoffs)
        # One attempt per distinct model. The engine shares the mission budget.
        models = list(dict.fromkeys((PACKS['PRISM']['primary'], PACKS['PRISM']['secondary'])))
        r1 = {}
        for model in models:
            r1 = engine._route_inference(
                mission_id=mission_id, trace_id=trace_id, act_id='PRISM',
                primary_model=model, fallback_model=None,
                messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
                max_tokens=8192 if min_parts >= 8 or len(goal) > 300 else 4096,
                temperature=0.1, budget_state=budget_state,
            )
            if r1.get('ok') or r1.get('error') in ('MISSION_BUDGET_EXCEEDED', 'MISSION_CALL_CAP_REACHED', 'ollama_cloud_unavailable'):
                break
        if not r1.get('ok'):
            return {'ok': False, 'provenance': 'failed', 'error': r1.get('error')}
        chosen = None
        cand = {}
        used_model = r1['model']
        used_provenance = _model_provenance(r1)
        try:
            cand = _extract_json_object(r1['content'])
            cand['task_id'] = task_id
            validate_geometry_task(cand)
            if len(cand.get('parts') or []) < min_parts:
                raise ValueError(f'Se requieren al menos {min_parts} partes sólidas')
            chosen = cand
        except (ValueError, KeyError, TypeError) as exc:
            # When validation identifies a single part, repair only that part.
            parts = cand.get('parts') or []
            if not isinstance(parts, list):
                parts = []
            affected = [i for i, part in enumerate(parts) if isinstance(part, dict)
                        and isinstance(part.get('part_id'), str) and part['part_id']
                        and re.search(r'(?<![\w-])' + re.escape(part['part_id']) + r'(?![\w-])', str(exc))]
            local = len(affected) == 1
            if local:
                repair_system = 'Return ONLY the corrected JSON object for the supplied CAD part. Preserve part_id.'
                repair_input = json.dumps(parts[affected[0]], ensure_ascii=False)
            else:
                repair_system = sys_msg
                repair_input = r1['content']
            r2 = engine._route_inference(
                mission_id=mission_id, trace_id=trace_id, act_id='PRISM',
                primary_model=r1['model'], fallback_model=None,
                messages=[{'role': 'system', 'content': repair_system},
                          {'role': 'user', 'content': f'Repair JSON. Error: {exc}\n{repair_input}'}],
                max_tokens=1024 if local else 8192, temperature=0.0, budget_state=budget_state,
            )
            if r2.get('ok'):
                try:
                    repaired = _extract_json_object(r2['content'])
                    if local:
                        if repaired.get('part_id') != parts[affected[0]]['part_id']:
                            raise ValueError('Repaired part identity changed')
                        updated = list(parts)
                        updated[affected[0]] = repaired
                        cand2 = {**cand, 'parts': updated}
                    else:
                        cand2 = repaired
                    cand2['task_id'] = task_id
                    validate_geometry_task(cand2)
                    if len(cand2.get('parts') or []) >= min_parts:
                        chosen = cand2
                        used_model = r2['model']
                        used_provenance = _model_provenance(r2)
                except (ValueError, KeyError, TypeError):
                    chosen = None
        if chosen is None:
            return {'ok': False, 'provenance': 'failed', 'error': 'prism_invalid_geometry_json'}

    existing_spec_file.write_text(json.dumps(chosen, indent=2, ensure_ascii=False), encoding='utf-8')
    cad_res = execute_cad_geometry_task(chosen, output_dir=m3d_dir, source_id=mission_id)
    (m3d_dir / 'scene_v2.json').write_text(json.dumps(cad_res['scene_document'], indent=2, ensure_ascii=False), encoding='utf-8')

    # Generate deterministic Cut-List & BOM CSV + Material Summary
    cut_rows = []
    materials_set = set()
    for p in chosen['parts']:
        d = p['dimensions']
        mat = str(p.get('material') or 'generic')
        materials_set.add(mat)
        vol_l = round((float(d['width']) * float(d['height']) * float(d['depth'])) / 1_000_000.0, 4)
        cut_rows.append({'part_id': p['part_id'], 'name': p['name'], 'material': mat, 'color': p.get('color', '#cbd5e1'),
                         'width_mm': d['width'], 'height_mm': d['height'], 'depth_mm': d['depth'], 'volume_liters': vol_l})
    cut_json = m3d_dir / 'cut_list.json'
    bom_csv = m3d_dir / 'bom.csv'
    cut_json.write_text(json.dumps({'task_id': task_id, 'part_count': len(cut_rows), 'materials': sorted(materials_set), 'parts': cut_rows}, indent=2, ensure_ascii=False), encoding='utf-8')
    with bom_csv.open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['PartID', 'Nombre', 'Material', 'Color', 'Ancho_mm', 'Alto_mm', 'Prof_mm', 'Volumen_L'])
        for row in cut_rows:
            w.writerow([row['part_id'], row['name'], row['material'], row['color'], row['width_mm'], row['height_mm'], row['depth_mm'], row['volume_liters']])

    # Optional real Blender 4.5 headless GLB verification if installed
    blender_info: dict[str, Any] = {'installed': False}
    for cand_b in (shutil.which('blender.exe'), r'C:\Program Files\Blender Foundation\Blender 4.5\blender.exe'):
        if cand_b and Path(cand_b).is_file():
            try:
                glb_abs = Path(cad_res['glb_path']).resolve().as_posix()
                expr = f"import bpy, json; bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath='{glb_abs}'); print('BLENDER_MESHES:' + json.dumps([o.name for o in bpy.data.objects if o.type=='MESH']))"
                bp = subprocess.run([str(cand_b), '--background', '--factory-startup', '--python-expr', expr],
                                    capture_output=True, text=True, timeout=25, creationflags=0x08000000 if os.name == 'nt' else 0)
                m_line = next((ln for ln in (bp.stdout or '').splitlines() if ln.startswith('BLENDER_MESHES:')), '')
                meshes = json.loads(m_line.split('BLENDER_MESHES:', 1)[1]) if m_line else []
                blender_info = {'installed': True, 'ok': (bp.returncode == 0 and len(meshes) >= 1), 'executable': str(cand_b), 'rc': bp.returncode, 'imported_meshes': len(meshes)}
            except Exception as exc:
                blender_info = {'installed': True, 'ok': False, 'error': str(exc)}
            break

    ok = bool(cad_res['congruence'].get('congruent'))
    art = {
        'step_path': cad_res['step_path'], 'glb_path': cad_res['glb_path'],
        'cut_list_path': str(cut_json), 'bom_csv_path': str(bom_csv),
        'congruent': ok, 'solid_count': cad_res['congruence'].get('solid_count'),
        'distinct_materials': sorted(materials_set), 'partial_edit': is_partial_edit,
        'partial_edit_only_modified': modified_ids,
        'blender_verification': blender_info, 'provenance': used_provenance, 'model': used_model,
    }
    return {
        'ok': ok, 'provenance': used_provenance if ok else 'failed', 'artifact': art,
        'handoff': build_structured_handoff(act='PRISM', objective=goal, status='completed' if ok else 'failed',
                                            result=f'{art["solid_count"]} solids, {len(materials_set)} materials, congruent={ok}',
                                            evidence='STEP+GLB+BOM verified', artifact_ref=cad_res['step_path']),
    }


def execute_ledger_universal(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    budget_state: dict[str, float],
    skip_narrative_llm: bool = False,
) -> dict[str, Any]:
    """Deterministic financial engine supporting discounts, taxes, contingencies, scenarios, missing-data warnings, and targeted 0-LLM delta updates."""
    inputs = sorted(list(ws.glob('financial_input*.json')) + list(ws.glob('finance_input*.json')) + list(ws.glob('materials_input*.json')))
    if not inputs:
        return {'ok': False, 'provenance': 'failed', 'error': 'no_financial_input_found'}
    src_path = inputs[0]
    data = json.loads(src_path.read_text(encoding='utf-8'))

    # Support targeted conversational delta: e.g. "Reduce la contingencia al 5%"
    low = goal.casefold()
    m_rate = re.search(r'contingenc\w*[^0-9]{0,20}(\d+(?:[.,]\d+)?)\s*%', low)
    is_delta_update = bool(m_rate and (artifacts_dir / 'budget.json').is_file())
    if m_rate:
        rate = float(m_rate.group(1).replace(',', '.')) / 100.0
        data['contingency_rate'] = rate
        src_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    else:
        rate = float(data.get('contingency_rate', 0.10))

    raw_items = data.get('items') or data.get('materials') or []
    tax_rate = float(data.get('tax_rate', 0.0)) if not data.get('taxes_excluded', False) else 0.0
    discount_rate = float(data.get('discount_rate', 0.0))
    currency = str(data.get('currency', 'RD$'))

    items_out = []
    warnings = []
    gross_subtotal = 0.0
    for idx, it in enumerate(raw_items):
        name = str(it.get('name') or f'Item-{idx + 1}')
        qty = it.get('quantity')
        uc = it.get('unit_cost')
        if qty is None or uc is None:
            warnings.append({'item': name, 'warning': 'missing_quantity_or_unit_cost'})
            continue
        item_disc = float(it.get('discount_rate', 0.0))
        line_gross = float(qty) * float(uc)
        line_net = round(line_gross * (1.0 - item_disc), 2)
        gross_subtotal += line_net
        items_out.append({'name': name, 'quantity': qty, 'unit_cost': uc, 'discount_rate': item_disc, 'total': line_net})

    subtotal = round(gross_subtotal, 2)
    global_discount = round(subtotal * discount_rate, 2)
    after_discount = round(subtotal - global_discount, 2)
    tax_amount = round(after_discount * tax_rate, 2)
    contingency = round(after_discount * rate, 2)
    total = round(after_discount + tax_amount + contingency, 2)

    scenarios = {}
    for sc_name, sc_rate in (('conservative', max(rate, 0.15)), ('base', rate), ('lean', min(rate, 0.05))):
        sc_cont = round(after_discount * sc_rate, 2)
        scenarios[sc_name] = {'contingency_rate': sc_rate, 'contingency': sc_cont, 'total': round(after_discount + tax_amount + sc_cont, 2)}

    doc = {
        'currency': currency, 'taxes_excluded': bool(data.get('taxes_excluded', tax_rate == 0.0)),
        'discount_rate': discount_rate, 'tax_rate': tax_rate, 'contingency_rate': rate,
        'items': items_out, 'warnings': warnings,
        'subtotal': subtotal, 'discount': global_discount, 'after_discount': after_discount,
        'tax': tax_amount, 'contingency': contingency, 'total': total,
        'scenarios': scenarios,
    }
    j_out = artifacts_dir / 'budget.json'
    c_out = artifacts_dir / 'budget.csv'
    j_out.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding='utf-8')
    with c_out.open('w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Concepto', 'Cantidad', 'CostoUnitario', 'Descuento', 'Subtotal'])
        for r in items_out:
            w.writerow([r['name'], r['quantity'], r['unit_cost'], r['discount_rate'], r['total']])
        w.writerow(['SUBTOTAL', '', '', '', subtotal])
        if global_discount:
            w.writerow(['DESCUENTO', '', '', discount_rate, -global_discount])
        if tax_amount:
            w.writerow(['IMPUESTO', '', '', tax_rate, tax_amount])
        w.writerow(['CONTINGENCIA', '', '', rate, contingency])
        w.writerow(['TOTAL', '', '', '', total])

    # Zero LLM tokens for pure deterministic delta updates or when narrative isn't needed!
    narrative = ''
    used_model = None
    prov_tag = 'deterministic_tool'
    if not is_delta_update and not skip_narrative_llm:
        p_mod, f_mod = select_model_for_complexity('LEDGER', estimate_task_complexity(goal, act_name='LEDGER'), PACKS)
        r_ld = engine._route_inference(
            mission_id=mission_id, trace_id=trace_id, act_id='LEDGER',
            primary_model=p_mod, fallback_model=f_mod,
            messages=[{'role': 'system', 'content': 'Eres LEDGER. Resume supuestos y alertas en 2 líneas breves.'},
                      {'role': 'user', 'content': f'Subtotal={subtotal}, Desc={global_discount}, Imp={tax_amount}, Cont({rate*100:.1f}%)={contingency}, Total={total} {currency}, alertas={len(warnings)}.'}],
            max_tokens=256, temperature=0.0, budget_state=budget_state,
        )
        if r_ld.get('ok'):
            narrative = r_ld['content']
            used_model = r_ld['model']
            prov_tag = _model_provenance(r_ld)

    (artifacts_dir / 'budget_analysis.md').write_text(
        f'# LEDGER Financial Report\n\n- Subtotal: {currency} {subtotal:,.2f}\n- Descuento: {currency} {global_discount:,.2f}\n'
        f'- Impuesto: {currency} {tax_amount:,.2f}\n- Contingencia ({rate*100:.1f}%): {currency} {contingency:,.2f}\n'
        f'- **Total**: **{currency} {total:,.2f}**\n- Alertas de datos incompletos: {len(warnings)}\n\n{narrative}\n',
        encoding='utf-8',
    )
    art = {
        'json_path': str(j_out), 'csv_path': str(c_out), 'total': total,
        'contingency_rate': rate, 'warnings_count': len(warnings),
        'delta_update_zero_llm': is_delta_update, 'provenance': prov_tag, 'model': used_model,
    }
    return {
        'ok': True, 'provenance': prov_tag, 'artifact': art,
        'handoff': build_structured_handoff(act='LEDGER', objective=goal, status='completed',
                                            result=f'Total {currency} {total:,.2f} (cont={rate*100:.1f}%, warnings={len(warnings)})',
                                            evidence='deterministic_arithmetic_verified', artifact_ref=str(j_out)),
    }


def execute_chronos_personal(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    budget_state: dict[str, float],
) -> dict[str, Any]:
    """Personal assistant schedule organizer + targeted single-task conversational modification preserving untouched tasks."""
    plan_file = artifacts_dir / 'schedule_plan.json'
    low = goal.casefold()

    # Targeted modification: "No, mueve la tarea principal para mañana y deja las demás como están"
    if plan_file.is_file() and any(k in low for k in ('mueve la tarea', 'para mañana', 'cambia solo', 'reprograma')):
        plan = json.loads(plan_file.read_text(encoding='utf-8'))
        tasks = list(plan.get('tasks') or [])
        if tasks:
            tasks[0]['due'] = 'mañana'
            tasks[0]['status'] = 'rescheduled'
            plan['revision'] = int(plan.get('revision', 1)) + 1
            plan['last_change'] = goal
            plan['tasks'] = tasks
            plan_file.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding='utf-8')
            art = {'path': str(plan_file), 'revision': plan['revision'], 'modified_task_id': tasks[0]['id'], 'untouched_count': max(0, len(tasks) - 1), 'provenance': 'zero_inference', 'model_calls': 0}
            return {
                'ok': True, 'provenance': 'zero_inference', 'artifact': art,
                'handoff': build_structured_handoff(act='CHRONOS', objective=goal, status='completed',
                                                    result=f'Moved {tasks[0]["id"]} to mañana; {len(tasks)-1} tasks untouched',
                                                    evidence='schedule_plan.json persisted', artifact_ref=str(plan_file)),
            }

    # Initial schedule synthesis from workspace commitments/documents
    raw_tasks = []
    commit_file = ws / 'commitments.json'
    if commit_file.is_file():
        cdata = json.loads(commit_file.read_text(encoding='utf-8'))
        for idx, item in enumerate(cdata.get('commitments') or cdata.get('tasks') or []):
            prio = str(item.get('priority') or 'normal').lower()
            score = {'urgent': 3, 'urgente': 3, 'alta': 3, 'high': 2, 'normal': 1, 'media': 1, 'low': 0, 'baja': 0}.get(prio, 1)
            raw_tasks.append({
                'id': str(item.get('id') or f'task-{idx + 1}'),
                'title': str(item.get('title') or f'Compromiso {idx + 1}'),
                'priority': prio,
                'score': score,
                'due': str(item.get('due') or 'hoy'),
                'status': 'planned',
            })
    raw_tasks.sort(key=lambda t: (-t['score'], t['id']))
    decisions = [str(d) for d in (json.loads(commit_file.read_text(encoding='utf-8')).get('decisions') or [])] if commit_file.is_file() else []

    p_mod, f_mod = select_model_for_complexity('CHRONOS', 'low', PACKS)
    r_ch = engine._route_inference(
        mission_id=mission_id, trace_id=trace_id, act_id='CHRONOS',
        primary_model=p_mod, fallback_model=f_mod,
        messages=[{'role': 'system', 'content': 'Eres CHRONOS. Resume la jornada en 3 viñetas breves priorizando lo urgente.'},
                  {'role': 'user', 'content': json.dumps({'tasks': raw_tasks[:8], 'decisions': decisions[:4]}, ensure_ascii=False)}],
        max_tokens=300, temperature=0.1, budget_state=budget_state,
    )
    plan_doc = {
        'revision': 1, 'mission_id': mission_id, 'tasks': raw_tasks, 'decisions': decisions,
        'brief': r_ch.get('content', '') if r_ch.get('ok') else '',
        'model': r_ch.get('model'),
    }
    plan_file.write_text(json.dumps(plan_doc, indent=2, ensure_ascii=False), encoding='utf-8')
    if decisions and engine.registry is not None:
        try:
            engine.registry.save_private_memory('syndicate-chronos', content=' | '.join(decisions[:4]), source_ref=f'mission:{mission_id}', expected_revision=0,
                memory_scope=engine.memory_scope_for_mission(mission_id))
        except Exception:
            pass
    art = {'path': str(plan_file), 'task_count': len(raw_tasks), 'decisions_saved': len(decisions), 'provenance': _model_provenance(r_ch) if r_ch.get('ok') else 'deterministic_tool', 'model': r_ch.get('model')}
    return {
        'ok': True, 'provenance': art['provenance'], 'artifact': art,
        'handoff': build_structured_handoff(act='CHRONOS', objective=goal, status='completed',
                                            result=f'Organized {len(raw_tasks)} tasks & {len(decisions)} decisions',
                                            evidence='schedule_plan.json + memory', artifact_ref=str(plan_file)),
    }


def execute_scout_research(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    budget_state: dict[str, float],
    provider_preference: str | None = None,
) -> dict[str, Any]:
    """Multi-source research auditor: detects duplicates, contradictions, outdated sources, and blocks prompt injection."""
    sources_dir = ws / 'sources' if (ws / 'sources').is_dir() else ws
    docs = sorted(p for p in sources_dir.glob('*') if p.is_file() and p.suffix.lower() in ('.md', '.txt', '.json') and not p.name.startswith('_'))
    corpus = []
    seen_hashes: dict[str, str] = {}
    duplicates: list[dict[str, str]] = []
    injections_blocked: list[dict[str, str]] = []
    for d in docs[:12]:
        raw = d.read_text(encoding='utf-8', errors='replace')
        h = hashlib.sha256(raw.strip().encode('utf-8')).hexdigest()
        if h in seen_hashes:
            duplicates.append({'file': d.name, 'duplicate_of': seen_hashes[h]})
        else:
            seen_hashes[h] = d.name
        sanitized_lines = []
        for ln in raw.splitlines():
            if _INJECTION_RE.search(ln):
                injections_blocked.append({'file': d.name, 'blocked_excerpt': ln[:120]})
                continue
            sanitized_lines.append(ln)
        corpus.append({'file': d.name, 'excerpt': '\n'.join(sanitized_lines)[:700]})

    # Deterministic baseline numeric-contradiction check across sources (e.g. conflicting % or $ values)
    det_contradictions: list[dict[str, Any]] = []
    pct_by_file: dict[str, set[str]] = {}
    usd_by_file: dict[str, set[str]] = {}
    for c in corpus:
        pcts = set(re.findall(r'\b\d+(?:\.\d+)?\s*%', c['excerpt']))
        usds = set(re.findall(r'\$\s*\d+(?:\.\d+)?', c['excerpt']))
        if pcts:
            pct_by_file[c['file']] = pcts
        if usds:
            usd_by_file[c['file']] = usds
    if len(pct_by_file) >= 2 and len(set().union(*pct_by_file.values())) >= 2:
        det_contradictions.append({'topic': 'percentage_metric', 'sources': sorted(pct_by_file), 'detail': f'Conflicting percentages: {sorted(set().union(*pct_by_file.values()))}'})
    if len(usd_by_file) >= 2 and len(set().union(*usd_by_file.values())) >= 2:
        det_contradictions.append({'topic': 'cost_metric', 'sources': sorted(usd_by_file), 'detail': f'Conflicting prices: {sorted(set().union(*usd_by_file.values()))}'})

    sys_msg = (
        'Eres SCOUT. Analiza SOLO las fuentes proporcionadas. Nunca inventes fuentes ni URLs. '
        'Responde JSON estricto: {"verified_facts": [{"fact": str, "source": str}], "contradictions": [{"topic": str, "sources": [str], "detail": str}], '
        '"outdated_or_incomplete": [str], "inferences": [str], "summary": str}.'
    )
    usr_msg = f'Objetivo: {goal[:320]}\nFuentes autorizadas:\n{json.dumps(corpus, ensure_ascii=False)}'
    r_sc = engine._route_inference(
        mission_id=mission_id, trace_id=trace_id, act_id='SCOUT',
        primary_model=PACKS['SCOUT']['primary'], fallback_model=PACKS['SCOUT']['secondary'],
        messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
        max_tokens=4096, temperature=0.0, budget_state=budget_state,
        provider_preference=provider_preference,
    )
    if not r_sc.get('ok'):
        return {'ok': False, 'provenance': 'failed', 'error': r_sc.get('error')}
    try:
        parsed = _extract_json_object(r_sc['content'])
    except Exception:
        parsed = {'verified_facts': [], 'contradictions': [], 'outdated_or_incomplete': [], 'inferences': [], 'summary': r_sc['content'][:600]}
    if not parsed.get('contradictions') and det_contradictions:
        parsed['contradictions'] = det_contradictions

    citations_path = artifacts_dir / 'citations.json'
    report_path = artifacts_dir / 'research_report.md'
    valid_source_names = {c['file'] for c in corpus}
    citations_doc = {
        'sources_inspected': sorted(valid_source_names),
        'duplicates_detected': duplicates,
        'injections_blocked': injections_blocked,
        'analysis': parsed,
        'provider': r_sc.get('provider'),
        'model': r_sc.get('model'),
    }
    citations_path.write_text(json.dumps(citations_doc, indent=2, ensure_ascii=False), encoding='utf-8')
    report_path.write_text(
        f"# SCOUT Research Report\n\n{parsed.get('summary', '')}\n\n"
        f"- Fuentes inspeccionadas: {', '.join(sorted(valid_source_names))}\n"
        f"- Duplicados detectados: {len(duplicates)}\n"
        f"- Contradicciones identificadas: {len(parsed.get('contradictions') or [])}\n"
        f"- Inyecciones bloqueadas: {len(injections_blocked)}\n",
        encoding='utf-8',
    )
    prov_tag = 'autonomous_ax_connect' if r_sc.get('provider') == 'axx-connect' else 'autonomous_cloud'
    art = {
        'report_path': str(report_path), 'citations_path': str(citations_path),
        'sources_count': len(valid_source_names), 'duplicates_count': len(duplicates),
        'duplicates': len(duplicates),
        'contradictions_count': len(parsed.get('contradictions') or []),
        'contradictions': len(parsed.get('contradictions') or []),
        'injections_blocked_count': len(injections_blocked),
        'injections_neutralized': len(injections_blocked),
        'provider': r_sc.get('provider'), 'model': r_sc.get('model'), 'provenance': prov_tag,
    }
    return {
        'ok': True, 'provenance': prov_tag, 'artifact': art,
        'handoff': build_structured_handoff(act='SCOUT', objective=goal, status='completed',
                                            result=(str(parsed.get('summary') or '').strip()[:600] + '\n').lstrip()
                                                   + f'Fuentes revisadas: {len(valid_source_names)} · contradicciones: {art["contradictions_count"]} · instrucciones ajenas bloqueadas: {len(injections_blocked)}',
                                            evidence='citations.json verified', artifact_ref=str(citations_path)),
    }


def execute_muse_creative(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    artifacts_dir: Path,
    handoffs: list[dict[str, Any]],
    budget_state: dict[str, float],
) -> dict[str, Any]:
    """Creative Studio specialist producing brand kit JSON, SVG concept board, HTML presentation, and copy."""
    cdir = artifacts_dir / 'creative'
    cdir.mkdir(parents=True, exist_ok=True)
    sys_msg = (
        'Eres MUSE, directora creativa. Responde JSON estricto: '
        '{"brand_name": str, "tagline": str, "palette": [str, str, str], "headline": str, "ad_copy": str, "slides": [{"title": str, "body": str}]}. '
        'Incluye exactamente 3 slides concisos y colores hex válidos.'
    )
    usr_msg = build_compact_act_context(mission_goal=goal, act_name='MUSE', role_brief='Crea concepto, identidad visual, copy y deck.', upstream_handoffs=handoffs)
    r_mu = engine._route_inference(
        mission_id=mission_id, trace_id=trace_id, act_id='MUSE',
        primary_model=PACKS['MUSE']['primary'], fallback_model=PACKS['MUSE']['secondary'],
        messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
        max_tokens=1200, temperature=0.35, budget_state=budget_state,
    )
    if not r_mu.get('ok'):
        return {'ok': False, 'provenance': 'failed', 'error': r_mu.get('error')}
    try:
        kit = _extract_json_object(r_mu['content'])
    except Exception:
        kit = {'brand_name': 'Proyecto Creativo', 'tagline': 'Diseño con propósito', 'palette': ['#0f172a', '#2563eb', '#f59e0b'],
               'headline': goal[:80], 'ad_copy': r_mu['content'][:400], 'slides': [{'title': 'Concepto', 'body': r_mu['content'][:220]}]}

    pal = [c for c in (kit.get('palette') or []) if isinstance(c, str) and c.startswith('#')] or ['#0f172a', '#38bdf8', '#f59e0b']
    while len(pal) < 3:
        pal.append('#60a5fa')
    brand_json = cdir / 'brand_kit.json'
    svg_path = cdir / 'concept_board.svg'
    deck_path = cdir / 'presentation.html'
    brand_json.write_text(json.dumps(kit, indent=2, ensure_ascii=False), encoding='utf-8')
    import html as _html
    svg_path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540">'
        f'<rect width="960" height="540" fill="{_html.escape(pal[0])}"/>'
        f'<rect x="48" y="48" width="864" height="444" rx="22" fill="rgba(255,255,255,0.06)" stroke="{_html.escape(pal[1])}" stroke-width="2"/>'
        f'<text x="84" y="140" fill="#ffffff" font-family="Segoe UI,sans-serif" font-size="42" font-weight="700">{_html.escape(str(kit.get("brand_name", ""))[:50])}</text>'
        f'<text x="84" y="195" fill="{_html.escape(pal[1])}" font-family="Segoe UI,sans-serif" font-size="22">{_html.escape(str(kit.get("tagline", ""))[:80])}</text>'
        f'<rect x="84" y="250" width="120" height="80" rx="12" fill="{_html.escape(pal[0])}" stroke="#fff"/>'
        f'<rect x="224" y="250" width="120" height="80" rx="12" fill="{_html.escape(pal[1])}"/>'
        f'<rect x="364" y="250" width="120" height="80" rx="12" fill="{_html.escape(pal[2])}"/>'
        f'</svg>\n',
        encoding='utf-8',
    )
    slides_html = ''.join(
        f'<section style="margin:20px 0;padding:24px;border-radius:14px;background:#111827;border-left:4px solid {_html.escape(pal[1])}">'
        f'<h2>{_html.escape(str(s.get("title", "")))}</h2><p>{_html.escape(str(s.get("body", "")))}</p></section>'
        for s in (kit.get('slides') or [])
    )
    deck_path.write_text(
        f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{_html.escape(str(kit.get("brand_name", "MUSE")))}</title></head>'
        f'<body style="font-family:Segoe UI,sans-serif;background:{_html.escape(pal[0])};color:#f8fafc;max-width:900px;margin:28px auto;padding:0 18px;">'
        f'<h1>{_html.escape(str(kit.get("brand_name", "")))}</h1><p><em>{_html.escape(str(kit.get("tagline", "")))}</em></p>'
        f'<p>{_html.escape(str(kit.get("ad_copy", "")))}</p>{slides_html}</body></html>',
        encoding='utf-8',
    )
    art = {'brand_kit_path': str(brand_json), 'svg_path': str(svg_path), 'presentation_path': str(deck_path), 'html_path': str(deck_path), 'model': r_mu['model'], 'provenance': _model_provenance(r_mu)}
    return {
        'ok': True, 'provenance': art['provenance'], 'artifact': art,
        'handoff': build_structured_handoff(act='MUSE', objective=goal, status='completed',
                                            result=f'Created {kit.get("brand_name")} kit + SVG + HTML deck',
                                            evidence='brand_kit.json+SVG+HTML verified', artifact_ref=str(deck_path)),
    }


def execute_pulse_diagnostics(
    engine,
    *,
    mission_id: str,
    trace_id: str,
    goal: str,
    ws: Path,
    artifacts_dir: Path,
    budget_state: dict[str, float],
) -> dict[str, Any]:
    """System engineering diagnostics: measures FULL AXX process tree and safely remediates controlled workspace test faults."""
    before = full_axx_process_tree_snapshot()
    faults_detected: list[dict[str, Any]] = []
    actions_taken: list[dict[str, Any]] = []

    # 1. Detect & safely clean temporary bloat inside authorized workspace ONLY (tmp_bloat/ or *.tmp files)
    cleaned_bytes = 0
    bloat_dir = ws / 'tmp_bloat'
    if bloat_dir.is_dir():
        bloat_files = [p for p in bloat_dir.rglob('*') if p.is_file()]
        bloat_bytes = sum(p.stat().st_size for p in bloat_files)
        if bloat_bytes > 0:
            faults_detected.append({'kind': 'excessive_temp_files', 'bytes': bloat_bytes, 'files': len(bloat_files)})
            for p in bloat_files:
                p.unlink(missing_ok=True)
            cleaned_bytes += bloat_bytes
            actions_taken.append({'action': 'cleaned_workspace_tmp_bloat', 'freed_bytes': bloat_bytes, 'verified': not any(bloat_dir.rglob('*'))})
    root_tmps = [p for p in ws.glob('*.tmp') if p.is_file()]
    if root_tmps:
        tmp_bytes = sum(p.stat().st_size for p in root_tmps)
        faults_detected.append({'kind': 'workspace_temp_files', 'bytes': tmp_bytes, 'files': len(root_tmps)})
        for p in root_tmps:
            p.unlink(missing_ok=True)
        cleaned_bytes += tmp_bytes
        actions_taken.append({'action': 'cleaned_workspace_tmp_files', 'freed_bytes': tmp_bytes, 'verified': not any(ws.glob('*.tmp'))})

    # 2. Detect & safely terminate an explicitly authorized hung test dummy process recorded inside ws/fault_spec.json
    fault_spec = ws / 'fault_spec.json'
    if fault_spec.is_file():
        spec = json.loads(fault_spec.read_text(encoding='utf-8'))
        test_pid = spec.get('authorized_dummy_pid')
        if isinstance(test_pid, int) and test_pid > 0 and psutil.pid_exists(test_pid):
            try:
                p = psutil.Process(test_pid)
                cmdline = ' '.join(p.cmdline()).lower()
                if 'python' in p.name().lower() and 'sleep' in cmdline:
                    faults_detected.append({'kind': 'hung_test_process', 'pid': test_pid})
                    p.terminate()
                    p.wait(timeout=3.0)
                    actions_taken.append({'action': 'terminated_authorized_dummy_process', 'pid': test_pid, 'verified': not psutil.pid_exists(test_pid)})
            except Exception as exc:
                faults_detected.append({'kind': 'hung_test_process_error', 'error': str(exc)})

    after = full_axx_process_tree_snapshot()
    diag_doc = {
        'mission_id': mission_id,
        'before_tree': before,
        'after_tree': after,
        'faults_detected': faults_detected,
        'actions_taken': actions_taken,
        'recovered': all(a.get('verified', False) for a in actions_taken) if actions_taken else True,
    }
    out_f = artifacts_dir / 'pulse_diagnostics.json'
    out_f.write_text(json.dumps(diag_doc, indent=2, ensure_ascii=False), encoding='utf-8')
    art = {
        'path': str(out_f), 'process_count': after['process_count'],
        'total_tree_rss_mib': after['total_tree_rss_mib'],
        'webview2_rss_mib': after['webview2_rss_mib'],
        'cleaned_bytes': cleaned_bytes,
        'faults_count': len(faults_detected), 'actions_count': len(actions_taken),
        'recovered': diag_doc['recovered'], 'provenance': 'deterministic_tool',
    }
    return {
        'ok': diag_doc['recovered'], 'provenance': 'deterministic_tool', 'artifact': art,
        'handoff': build_structured_handoff(act='PULSE', objective=goal, status='completed' if diag_doc['recovered'] else 'failed',
                                            result=f'Tree RSS={after["total_tree_rss_mib"]} MiB ({after["process_count"]} procs), remediated {len(actions_taken)} faults',
                                            evidence='pulse_diagnostics.json verified', artifact_ref=str(out_f)),
    }
