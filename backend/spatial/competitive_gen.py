"""AXX Magic Pen V6 — Competitive Geometry Generation & Blind Visual Critic Ensemble.

For difficult components (GPUs, multi-stage compressors, watch escapements, crankshafts,
custom housings), requests independent solutions from 2+ distinct model families
(e.g., glm-5.4 vs kimi-k3.1-pro), compiles & renders both under identical conditions,
and runs a BLIND Visual Critic Ensemble (excluding generator models) to pick the winner.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from backend.presentation_plan import parse_json, validate_plan
from backend.spatial.assembly_constraints import analyze_assembly
from backend.spatial.component_workers import WORKER_CONTRACT, build_worker_prompt, validate_worker_output
from backend.spatial.geometry_intelligence import detect_oversimplified_parts
from backend.spatial.model_adapters import call_ollama_cloud_adapted
from backend.spatial.recursive_blueprint import BOMItem, ObjectBlueprint

BLIND_CRITIC_CONTRACT = '''Eres un juez visual CAD/industrial independiente en una comparación CIEGA A vs B.
Se te muestran DOS renders reales (Imagen 1 = Candidato A, Imagen 2 = Candidato B) del mismo componente 3D.
No sabes qué modelo generó cada uno. Evalúa estrictamente: fidelidad de silueta, anatomía funcional,
definición de superficies/curvas, ausencia de intersecciones absurdas, materiales y legibilidad.
Devuelve SOLO JSON válido:
{"winner":"A|B","score_a":0..100,"score_b":0..100,"reason":"comparación técnica concreta <=220 chars",
"defects_winner":["defecto restante si existe"]}
'''

SINGLE_CRITIC_CONTRACT = '''Eres un inspector visual CAD/industrial independiente (NO el modelo generador).
Evalúa honestamente el render real adjunto de un objeto o componente 3D.
No inflar puntuaciones: si faltan piezas esenciales, hay cajas genéricas o desalineaciones graves, reprueba.
Devuelve SOLO JSON válido:
{"identity":0..100,"geometry":0..100,"technical":0..100,"materials":0..100,"microdetail":0..100,
"assembly":0..100,"explanation":0..100,"critical":[...],"findings":[...],"rebuild_targets":["nombre subsistema a reconstruir"]}
'''

VISION_CRITIC_POOL = ('kimi-k3.1-pro', 'kimi-k2.7-code', 'glm-5.4', 'mistral-large-4', 'gemma4:31b')


def select_blind_critics(exclude_models: set[str], *, count: int = 2) -> list[str]:
    """Select vision critics strictly distinct from the generator model(s)."""
    critics = [m for m in VISION_CRITIC_POOL if m not in exclude_models]
    return critics[:count] if critics else ['gemma4:31b']


def blind_compare_renders(
    *,
    base_provider: dict[str, Any],
    budget,
    component_name: str,
    function_desc: str,
    png_a: Path,
    png_b: Path,
    generator_models: set[str],
) -> dict[str, Any]:
    """Run blind A/B visual comparison using independent vision critics."""
    critics = select_blind_critics(generator_models, count=2)
    votes_a = votes_b = 0
    scores_a, scores_b, details = [], [], []
    prompt = (
        f'Componente: {component_name}\nFunción esperada: {function_desc}\n'
        'Imagen 1 = Candidato A. Imagen 2 = Candidato B. Elige el mejor diseño 3D.'
    )
    for cm in critics:
        res = call_ollama_cloud_adapted(
            base_provider=base_provider, budget=budget, model=cm,
            system_txt=BLIND_CRITIC_CONTRACT, user_text=prompt,
            image_paths=[png_a, png_b], role='blind-critic', max_tokens=1024, think=False, timeout=60.0,
        )
        rec = {'critic': cm, 'ok': res['ok'], 'seconds': res['seconds'], 'usd': res['estimated_usd']}
        if res['ok']:
            try:
                p = parse_json(res['text'])
                w = str(p.get('winner', '')).strip().upper()
                sa = float(p.get('score_a', 50))
                sb = float(p.get('score_b', 50))
                if w == 'A' or (w not in ('A', 'B') and sa >= sb):
                    votes_a += 1
                    w = 'A'
                else:
                    votes_b += 1
                    w = 'B'
                scores_a.append(sa)
                scores_b.append(sb)
                rec.update(winner=w, score_a=sa, score_b=sb, reason=str(p.get('reason', ''))[:220],
                           defects_winner=p.get('defects_winner', []))
            except Exception as exc:
                rec['parse_error'] = str(exc)[:160]
        details.append(rec)

    avg_a = round(sum(scores_a) / len(scores_a), 1) if scores_a else 0.0
    avg_b = round(sum(scores_b) / len(scores_b), 1) if scores_b else 0.0
    winner = 'A' if (votes_a > votes_b or (votes_a == votes_b and avg_a >= avg_b)) else 'B'
    return {
        'winner': winner,
        'votes': {'A': votes_a, 'B': votes_b},
        'avg_score_a': avg_a,
        'avg_score_b': avg_b,
        'critics': critics,
        'independent': all(c not in generator_models for c in critics),
        'details': details,
    }


def ensemble_visual_audit(
    *,
    base_provider: dict[str, Any],
    budget,
    object_title: str,
    question: str,
    sheet_png: Path,
    generator_models: set[str],
    critic_count: int = 2,
) -> dict[str, Any]:
    """Run an independent multi-model Visual Critic Ensemble on a 6-angle render sheet."""
    critics = select_blind_critics(generator_models, count=critic_count)
    prompt = f'Objeto: {object_title}\nPetición original: {question}\nEvalúa las 6 vistas reales adjuntas.'
    panels = []
    axes = ('identity', 'geometry', 'technical', 'materials', 'microdetail', 'assembly', 'explanation')
    agg = {k: [] for k in axes}
    all_critical: list[str] = []
    all_rebuild: list[str] = []

    for cm in critics:
        res = call_ollama_cloud_adapted(
            base_provider=base_provider, budget=budget, model=cm,
            system_txt=SINGLE_CRITIC_CONTRACT, user_text=prompt,
            image_paths=[sheet_png], role='visual-ensemble', max_tokens=1536, think=False, timeout=60.0,
        )
        entry = {'critic': cm, 'independent': cm not in generator_models, 'ok': res['ok'], 'seconds': res['seconds'], 'usd': res['estimated_usd']}
        if res['ok']:
            try:
                p = parse_json(res['text'])
                for k in axes:
                    if isinstance(p.get(k), (int, float)):
                        agg[k].append(float(p[k]))
                entry['scores'] = {k: p.get(k) for k in axes}
                entry['critical'] = list(p.get('critical') or [])
                entry['findings'] = list(p.get('findings') or [])[:8]
                entry['rebuild_targets'] = list(p.get('rebuild_targets') or [])
                all_critical.extend(entry['critical'])
                all_rebuild.extend(entry['rebuild_targets'])
            except Exception as exc:
                entry['parse_error'] = str(exc)[:180]
        panels.append(entry)

    consensus = {k: round(sum(v) / len(v), 1) if v else None for k, v in agg.items()}
    return {
        'critics': critics,
        'independent': all(c not in generator_models for c in critics),
        'consensus_scores': consensus,
        'critical_count': len(all_critical),
        'critical': all_critical[:10],
        'rebuild_targets': list(dict.fromkeys(all_rebuild))[:6],
        'panels': panels,
    }


def run_competitive_component(
    *,
    base_provider: dict[str, Any],
    budget,
    blueprint: ObjectBlueprint,
    item: BOMItem,
    candidates: tuple[str, str] = ('glm-5.4', 'kimi-k3.1-pro'),
    id_start: int = 1,
    id_end: int = 16,
    out_dir: Path | None = None,
    extra_guidance: str = '',
) -> dict[str, Any]:
    """Generate a difficult component with 2 competing models, render both, and pick via blind critics."""
    work_dir = out_dir or Path('build/magic-pen-vie/v6-competitive')
    work_dir.mkdir(parents=True, exist_ok=True)
    ctx = blueprint.extract_worker_context(item.id)
    prompt = build_worker_prompt(ctx, id_start=id_start, id_end=id_end, extra_guidance=extra_guidance)

    built = []
    for slot, model in zip(('A', 'B'), candidates):
        res = call_ollama_cloud_adapted(
            base_provider=base_provider, budget=budget, model=model,
            system_txt=WORKER_CONTRACT, user_text=prompt,
            role=f'compete-{item.id}-{slot}', max_tokens=6144, think=False, timeout=90.0,
        )
        c_rec: dict[str, Any] = {'slot': slot, 'model': model, 'ok': False, 'seconds': res['seconds'], 'usd': res['estimated_usd'], 'error': res['error']}
        if res['ok']:
            try:
                parsed = parse_json(res['text'])
                objs, ch = validate_worker_output(parsed, item, id_start=id_start, id_end=id_end)
                plan = validate_plan({
                    'schema_version': '1.1', 'kind': 'presentation',
                    'title': f'{item.name} ({slot})'[:120], 'summary': (item.function or item.name)[:240],
                    'fidelity': 'conceptual',
                    'steps': [
                        {'id': 's1', 'title': item.name[:80], 'body': (item.function or item.name)[:400], 'narration': item.name[:200], 'basis': 'assumed', 'focus': [o['id'] for o in objs[:8]]},
                        {'id': 's2', 'title': 'Detalle', 'body': 'Detalle constructivo.', 'narration': 'Detalle.', 'basis': 'assumed', 'focus': []},
                    ],
                    'scene': {'fidelity': 'conceptual', 'profile': 'professional', 'style': 'studio', 'objects': objs},
                })
                pfile = work_dir / f'{item.id}_{slot}.json'
                pfile.write_text(json.dumps({'model': model, 'plan': plan}, indent=2, ensure_ascii=False), encoding='utf-8')
                tag = f'v6c-{item.id}-{slot}'
                r_out = subprocess.check_output(['node', 'scripts/render-audit-benchmark.cjs', str(pfile), tag], text=True, timeout=120)
                rep = json.loads(r_out[r_out.index('{'):])
                asm = analyze_assembly(plan['scene'])
                c_rec.update(
                    ok=True, objects=objs, channels=ch,
                    parts=len(objs), procedural=sum(1 for o in objs if o.get('shape') == 'procedural'),
                    floating=len(asm.get('floating_parts', [])),
                    oversimplified=len(detect_oversimplified_parts(plan)),
                    triangles=rep['glb'].get('triangle_count', 0),
                    hero_png=str(Path(f'build/magic-pen-vie/{tag}-hero.png')),
                )
            except Exception as exc:
                c_rec['error'] = str(exc)[:220]
        built.append(c_rec)

    ok_list = [b for b in built if b['ok']]
    if not ok_list:
        return {'ok': False, 'item_id': item.id, 'candidates': built, 'winner': None}
    if len(ok_list) == 1:
        w = ok_list[0]
        return {'ok': True, 'item_id': item.id, 'winner_slot': w['slot'], 'winner_model': w['model'],
                'objects': w['objects'], 'channels': w['channels'], 'blind_comparison': None, 'candidates': built}

    blind = blind_compare_renders(
        base_provider=base_provider, budget=budget,
        component_name=item.name, function_desc=item.function,
        png_a=Path(built[0]['hero_png']), png_b=Path(built[1]['hero_png']),
        generator_models={built[0]['model'], built[1]['model']},
    )
    w = built[0] if blind['winner'] == 'A' else built[1]
    return {
        'ok': True, 'item_id': item.id, 'winner_slot': w['slot'], 'winner_model': w['model'],
        'objects': w['objects'], 'channels': w['channels'],
        'blind_comparison': blind,
        'candidates': [{k: v for k, v in b.items() if k not in ('objects', 'channels')} for b in built],
    }
