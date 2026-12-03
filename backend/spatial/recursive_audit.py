"""AXX Magic Pen V5 — 3-Level Recursive Visual Audit (Level A Global, Level B Subsystem, Level C Macro).

Evaluates real rendered PNGs at object, subsystem, and macro component levels using
an independent vision evaluator whenever available in the live Ollama Cloud catalog,
and maps findings back to specific BOM item IDs for localized reconstruction.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from backend.presentation_plan import parse_json
from backend.prompts import compose
from backend.spatial.recursive_blueprint import ObjectBlueprint
from backend.spatial.visual_intelligence import QUALITY_CONTRACT, quality_manifest, validate_quality_review

MACRO_AUDIT_CONTRACT = '''Eres un inspector visual CAD/industrial independiente de Magic Pen V5.
Evalúas una captura MACRO de un componente o subsistema específico (Nivel B/C).
Sé estrictamente honesto: si el componente es un cubo/cilindro genérico o le faltan
detalles funcionales esenciales, reprúebalo.
Devuelve SOLO JSON:
{"component_id":"...","level":"B|C","score":0..100,"passed":true|false,
"anatomy_score":0..100,"detail_score":0..100,"material_score":0..100,
"critical":[...],"findings":[...],"rebuild_instructions":"instrucción concreta de reconstrucción si failed"}
'''


def _encode_png(path: Path) -> str:
    return 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def run_level_a_audit(router, plan: dict[str, Any], sheet_png: Path, *,
                      question: str, generator_model: str) -> dict[str, Any]:
    """Level A: Complete object 6-angle audit, preferring an independent vision evaluator."""
    auditor_model, independent = router.select_independent_auditor(generator_model)
    sys_aud = compose('spatial', role='audit', contract=QUALITY_CONTRACT)['text']
    prompt = (
        f'Petición original: {question}\nManifest del documento:\n'
        + json.dumps(quality_manifest(plan), ensure_ascii=False, separators=(',', ':'))
        + '\nEvalúa honestamente las 6 vistas reales adjuntas. Incluye todas las claves en scores '
          '(identity, geometry, technical, materials, explanation, interaction, performance).'
    )
    res = router.call(
        'visual_audit', sys_aud,
        [{'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': _encode_png(sheet_png)}}],
        model_override=auditor_model, max_tokens=2048, task='vision', purpose='v5-audit-level-a',
        auto_continue_on_truncation=False,
    )
    # Fallback to generator model only if independent model failed (and explicitly label self_evaluation!)
    if not res['ok'] and independent:
        auditor_model, independent = generator_model, False
        res = router.call(
            'visual_audit', sys_aud,
            [{'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': _encode_png(sheet_png)}}],
            model_override=auditor_model, max_tokens=2048, task='vision', purpose='v5-audit-level-a-fallback',
            auto_continue_on_truncation=False,
        )
    review: dict[str, Any]
    if res['ok']:
        try:
            raw = parse_json(res['text'])
            # Ensure all required score keys exist (null if unassessed) before strict validation
            if isinstance(raw, dict) and isinstance(raw.get('scores'), dict):
                for k in ('identity', 'geometry', 'technical', 'materials', 'explanation', 'interaction', 'performance'):
                    raw['scores'].setdefault(k, None)
            review = validate_quality_review(raw)
        except Exception as exc:
            review = {'parse_error': str(exc)[:220], 'raw': res['text'][:300], 'core_passed': False}
    else:
        review = {'error': res['error'], 'core_passed': False}

    return {
        'level': 'A',
        'evaluator_model': auditor_model,
        'generator_model': generator_model,
        'independent_evaluation': independent,
        'evaluation_mode': 'independent_evaluator' if independent else 'self_evaluation_fallback',
        'seconds': res['seconds'],
        'estimated_usd': res['estimated_usd'],
        'review': review,
    }


def run_macro_component_audit(router, blueprint: ObjectBlueprint, item_id: str,
                              macro_png: Path, *, generator_model: str,
                              level: str = 'C') -> dict[str, Any]:
    """Level B/C: Audit an isolated subsystem or macro component close-up render."""
    item = blueprint.items[item_id]
    auditor_model, independent = router.select_independent_auditor(generator_model)
    prompt = (
        f'Objeto padre: {blueprint.identity}\n'
        f'Componente (Nivel {level}): {item.name} (id={item.id})\n'
        f'Función esperada: {item.function}\n'
        f'Restricciones: {json.dumps(item.constraints, ensure_ascii=False)}\n'
        'Evalúa la captura macro adjunta. Si faltan subcomponentes o parece una primitiva simple, marca passed=false.'
    )
    res = router.call(
        'visual_audit', MACRO_AUDIT_CONTRACT,
        [{'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': _encode_png(macro_png)}}],
        model_override=auditor_model, max_tokens=1024, task='vision', purpose=f'v5-audit-level-{level.lower()}-{item_id}',
        auto_continue_on_truncation=False,
    )
    if not res['ok'] and independent:
        auditor_model, independent = generator_model, False
        res = router.call(
            'visual_audit', MACRO_AUDIT_CONTRACT,
            [{'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': _encode_png(macro_png)}}],
            model_override=auditor_model, max_tokens=1024, task='vision', purpose=f'v5-audit-level-{level.lower()}-fb-{item_id}',
            auto_continue_on_truncation=False,
        )
    parsed: dict[str, Any]
    if res['ok']:
        try:
            parsed = parse_json(res['text'])
        except Exception as exc:
            parsed = {'component_id': item_id, 'level': level, 'passed': False, 'score': 0, 'parse_error': str(exc)[:200]}
    else:
        parsed = {'component_id': item_id, 'level': level, 'passed': False, 'score': 0, 'error': res['error']}

    return {
        'level': level,
        'bom_item_id': item_id,
        'component_name': item.name,
        'evaluator_model': auditor_model,
        'independent_evaluation': independent,
        'seconds': res['seconds'],
        'estimated_usd': res['estimated_usd'],
        'result': parsed,
    }
