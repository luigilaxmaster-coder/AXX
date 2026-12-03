"""AXX Magic Pen V5 — Component Generation Workers & Versioned Canonical Document.

Executes independent per-component / per-subsystem generation jobs with:
- Compact, scoped worker contracts (never dumps the whole scene or 5.5 KB monolith),
- Bounded concurrency + dependency-ordered waves,
- Optimistic versioned patching (rejects conflicting writes on stale revisions),
- Disk checkpoints & recovery of interrupted jobs,
- Failure isolation (a single component failure never invalidates the rest of the assembly).
"""
from __future__ import annotations

import copy
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from backend.presentation_plan import PlanError, parse_json, validate_plan
from backend.spatial.geometry_intelligence import CONTEXTUAL_FEATURES, FEATURE_SIGNATURES, MATERIAL_LIBRARY
from backend.spatial.recursive_blueprint import BOMItem, ObjectBlueprint

# Compact worker contract (~1.7 KB) with exact Presentation 1.1 object schema so 90%+ of output tokens go to real geometry.
WORKER_CONTRACT = '''Eres un ingeniero CAD especialista en un ÚNICO componente/subsistema 3D de Magic Pen.
Devuelve SOLO JSON válido con esta estructura EXACTA:
{"objects":[{"id":"o1","label":"nombre pieza","shape":"procedural","size":[1.2,0.8,0.4],"position":[0,0,0],"rotation":[0,0,0],"color":"#9aa6b4","material":"metal_brushed","geometry":{"op":"extrude","profile":[[-0.5,-0.4],[0.5,-0.4],[0.5,0.4],[-0.5,0.4]],"depth":0.4,"corner_radius":0.06,"bevel":0.02,"bevel_segments":3}},{"id":"o2","label":"engranaje","position":[0.5,0,0],"feature":{"name":"spur_gear","params":{"radius":0.35,"thickness":0.12,"teeth":14,"bore":0.08,"material_key":"brass_turned"}}}],"simulation_channels":[]}

REGLAS ESTRICTAS DE ESQUEMA:
- Campos obligatorios por objeto (sin "feature"): id, label (NUNCA "name"), shape ("procedural" o primitiva: box,cylinder,cone,sphere,torus,tube,gear,flange,heatsink,piston,connecting_rod,crankshaft,engine_cylinder), size [w,h,d], position [x,y,z], color "#rrggbb", material.
- Si usas "feature":{"name":"...","params":{...}}, solo necesitas id, label, position, rotation opcional y feature.
- NUNCA uses "children" ni objetos anidados: todos los subcomponentes van en la lista plana "objects".
- Materiales permitidos: metal_brushed, metal_polished, metal_anodized, plastic, rubber, glass, ceramic, wood, fabric, stone, paint, emissive (o claves de material_key: aluminum_brushed, aluminum_anodized_dark, steel_machined, brass_turned, copper_polished, pcb_fr4_black, glass_tempered, plastic_abs_matte, rubber_matte, emissive_led).
- Operadores válidos en geometry.op: extrude, revolve, loft, sweep, helix, blade, bezier, nurbs, shell, pattern, section, csg.
- SISTEMA DE COORDENADAS: +Y ARRIBA, +X DERECHA, +Z FRENTE (hacia cámara). Coordenadas en geometry son LOCALES; position/rotation son GLOBALES.
- revolve gira sobre Y (horizontal en X -> rotation:[0,0,-90]; en Z -> rotation:[90,0,0]; si angle<360 deja el perfil hueco y añade "fit":"none").
- Construye 4..9 subpiezas procedurales reales que muestren la anatomía interna (NO un solo cubo/cilindro). CERO piezas flotando.
'''


class RevisionConflictError(RuntimeError):
    """Raised when a worker attempts to commit a patch against a stale canonical revision."""


class CanonicalAssemblyDocument:
    """Thread-safe, versioned canonical document supporting atomic component patches & checkpoints."""

    def __init__(self, blueprint: ObjectBlueprint, *, checkpoint_path: Path | None = None) -> None:
        self.blueprint = blueprint
        self.checkpoint_path = checkpoint_path
        self._lock = threading.Lock()
        self.revision = 0
        self.component_objects: dict[str, list[dict[str, Any]]] = {}
        self.component_channels: dict[str, list[dict[str, Any]]] = {}
        self.patch_history: list[dict[str, Any]] = []
        self.steps: list[dict[str, Any]] = []
        self.title = blueprint.identity[:120]
        self.summary = f'Ensamblaje recursivo V5 de {blueprint.identity}'[:240]
        if checkpoint_path and checkpoint_path.exists():
            self._load_checkpoint(checkpoint_path)

    def _load_checkpoint(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding='utf-8'))
        self.revision = int(data.get('revision', 0))
        self.component_objects = data.get('component_objects', {})
        self.component_channels = data.get('component_channels', {})
        self.patch_history = data.get('patch_history', [])
        self.steps = data.get('steps', [])
        if data.get('blueprint'):
            self.blueprint = ObjectBlueprint.from_dict(data['blueprint'])

    def save_checkpoint(self) -> None:
        if not self.checkpoint_path:
            return
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            'revision': self.revision,
            'blueprint': self.blueprint.to_dict(),
            'component_objects': self.component_objects,
            'component_channels': self.component_channels,
            'patch_history': self.patch_history[-100:],
            'steps': self.steps,
        }
        tmp = self.checkpoint_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
        tmp.replace(self.checkpoint_path)

    def apply_component_patch(self, item_id: str, objects: list[dict[str, Any]], *,
                              channels: list[dict[str, Any]] | None = None,
                              expected_revision: int | None = None,
                              state: str = 'compiled',
                              meta: dict[str, Any] | None = None) -> int:
        with self._lock:
            if expected_revision is not None and expected_revision != self.revision:
                raise RevisionConflictError(
                    f'Patch for {item_id} targeted revision {expected_revision}, current is {self.revision}'
                )
            self.component_objects[item_id] = copy.deepcopy(objects)
            if channels is not None:
                self.component_channels[item_id] = copy.deepcopy(channels)
            oids = [o['id'] for o in objects]
            self.blueprint.transition(item_id, state, object_ids=oids)
            self.revision += 1
            self.patch_history.append({
                'revision': self.revision, 'item_id': item_id, 'state': state,
                'object_count': len(objects), 'object_ids': oids,
                'timestamp': round(time.time(), 2), **(meta or {}),
            })
            self.save_checkpoint()
            return self.revision

    def mark_failed(self, item_id: str, error: str) -> int:
        with self._lock:
            self.blueprint.transition(item_id, 'failed', error=error[:400])
            self.revision += 1
            self.save_checkpoint()
            return self.revision

    def assemble_presentation(self, *, profile: str = 'professional', style: str = 'studio') -> dict[str, Any]:
        """Compile all committed component patches into a single validated Presentation 1.1 plan."""
        with self._lock:
            all_objects: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            all_channels: list[dict[str, Any]] = []
            for item in self.blueprint.leaf_work_items():
                objs = self.component_objects.get(item.id, [])
                for o in objs:
                    if o['id'] in seen_ids:
                        continue
                    seen_ids.add(o['id'])
                    all_objects.append(copy.deepcopy(o))
                for ch in self.component_channels.get(item.id, []):
                    if ch.get('object_id') in seen_ids:
                        all_channels.append(copy.deepcopy(ch))

            steps = list(self.steps)
            if len(steps) < 2:
                # Build meaningful steps from L1 subsystems
                steps = []
                for idx, it in enumerate(self.blueprint.leaf_work_items()[:12], 1):
                    oids = [oid for oid in it.object_ids if oid in seen_ids][:12]
                    steps.append({
                        'id': f's{idx}',
                        'title': it.name[:80],
                        'body': (it.function or f'Subsistema {it.name} integrado en {self.blueprint.identity}.')[:700],
                        'narration': f'Inspeccionamos {it.name}: {it.function or "detalle constructivo"}.'[:400],
                        'basis': it.basis if it.basis in ('observed', 'assumed', 'inferred', 'documented') else 'assumed',
                        'focus': oids,
                    })
                if len(steps) < 2:
                    steps.append({
                        'id': 's2', 'title': 'Integración general',
                        'body': f'Vista integrada del ensamblaje {self.blueprint.identity}.',
                        'narration': 'Vista general del conjunto.', 'basis': 'assumed', 'focus': [],
                    })

            effective_profile = 'maximum' if len(all_objects) > 240 else profile
            scene: dict[str, Any] = {
                'fidelity': 'conceptual',
                'profile': effective_profile,
                'style': style,
                'objects': all_objects,
            }
            if all_channels:
                # Deduplicate conflicting channels on same (object_id, kind_group, axis)
                dedup, seen_ch = [], set()
                for ch in all_channels:
                    kind = ch.get('kind', 'rotate')
                    axis = ch.get('axis', 'y')
                    kg = 'rotation' if kind in ('rotate', 'gear') else kind if kind in ('thermal', 'signal') else 'position'
                    key = (ch.get('object_id'), kg, 'all' if kind == 'flow' else axis)
                    if key not in seen_ch:
                        seen_ch.add(key)
                        dedup.append(ch)
                if dedup:
                    scene['simulation'] = {
                        'label': 'Cinemática ideal ilustrativa; no CFD ni validación de ingeniería',
                        'duration': 10,
                        'channels': dedup[:128],
                    }

            raw_plan = {
                'schema_version': '1.1',
                'kind': 'presentation',
                'title': self.title,
                'summary': self.summary,
                'fidelity': 'conceptual',
                'steps': steps[:32],
                'scene': scene,
            }
            return validate_plan(raw_plan)


ALLOWED_MATERIALS = {
    'metal_brushed', 'metal_polished', 'metal_anodized', 'plastic', 'rubber',
    'glass', 'ceramic', 'wood', 'fabric', 'stone', 'paint', 'emissive',
}


def _normalize_material(mat: Any) -> str:
    if not isinstance(mat, str):
        return 'metal_brushed'
    if mat in ALLOWED_MATERIALS or mat in MATERIAL_LIBRARY:
        return mat
    low = mat.lower()
    if any(k in low for k in ('glass', 'crystal', 'acrylic', 'sapphire', 'transparent')):
        return 'glass'
    if any(k in low for k in ('emiss', 'rgb', 'led', 'glow', 'neon', 'flame')):
        return 'emissive'
    if any(k in low for k in ('rubb', 'elast', 'gasket', 'tire', 'cable')):
        return 'rubber'
    if any(k in low for k in ('plast', 'pcb', 'abs', 'poly', 'nylon')):
        return 'plastic'
    if any(k in low for k in ('brass', 'gold', 'copper', 'bronze', 'chrome', 'polish')):
        return 'metal_polished'
    if any(k in low for k in ('anod', 'dark', 'black', 'matte_metal', 'titanium')):
        return 'metal_anodized'
    if any(k in low for k in ('ceramic', 'porcelain')):
        return 'ceramic'
    if any(k in low for k in ('paint', 'enamel', 'coat')):
        return 'paint'
    return 'metal_brushed'


def validate_worker_output(raw: dict[str, Any], item: BOMItem, *,
                           id_start: int, id_end: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate and normalize one component worker's JSON payload in isolation."""
    if not isinstance(raw, dict) or not isinstance(raw.get('objects'), list) or not raw['objects']:
        raise PlanError(f'Worker {item.id}: se requiere lista no vacía "objects".')

    # Flatten accidental nested `children` arrays while normalizing minor LLM key aliases
    flat_raw: list[dict[str, Any]] = []
    for entry in raw['objects']:
        if not isinstance(entry, dict):
            continue
        kids = entry.get('children') if isinstance(entry.get('children'), list) else []
        parent_clean = {k: v for k, v in entry.items() if k != 'children'}
        if any(k in parent_clean for k in ('geometry', 'geometry_id', 'feature', 'shape')):
            flat_raw.append(parent_clean)
        for ch in kids:
            if isinstance(ch, dict):
                flat_raw.append(ch)

    # Re-index IDs cleanly into [id_start..id_end] while preserving internal simulation references
    id_map: dict[str, str] = {}
    objects = []
    for idx, orig in enumerate(flat_raw):
        new_id = f'o{id_start + idx}'
        if id_start + idx > id_end:
            break
        old_id = str(orig.get('id', f'tmp{idx}'))
        id_map[old_id] = new_id
        obj = copy.deepcopy(orig)
        obj['id'] = new_id
        if 'name' in obj and 'label' not in obj:
            obj['label'] = str(obj.pop('name'))[:80]
        else:
            obj.pop('name', None)
        obj.setdefault('label', f'{item.name} #{idx + 1}'[:80])
        obj['group'] = item.name[:80]
        obj.setdefault('basis', item.basis)
        obj.setdefault('position', list(item.bounds_center))
        if 'material' in obj:
            obj['material'] = _normalize_material(obj['material'])
        if 'feature' not in obj:
            if ('geometry' in obj or 'geometry_id' in obj) and 'shape' not in obj:
                obj['shape'] = 'procedural'
            obj.setdefault('shape', 'box')
            obj.setdefault('size', [max(0.05, round(v * 0.4, 4)) for v in item.bounds_size])
            obj.setdefault('color', '#9aa6b4')
        objects.append(obj)

    if not objects:
        raise PlanError(f'Worker {item.id}: sin objetos válidos.')

    channels = []
    for ch in (raw.get('simulation_channels') or raw.get('channels') or []):
        if isinstance(ch, dict) and str(ch.get('object_id', '')) in id_map:
            c2 = copy.deepcopy(ch)
            c2['object_id'] = id_map[str(ch['object_id'])]
            channels.append(c2)

    # Validate through full Presentation 1.1 validator (expands feature generators & MATERIAL_LIBRARY!)
    scene: dict[str, Any] = {'fidelity': 'conceptual', 'profile': 'professional', 'style': 'studio', 'objects': objects}
    if isinstance(raw.get('geometry_library'), dict) and raw['geometry_library']:
        scene['geometry_library'] = copy.deepcopy(raw['geometry_library'])
    if channels:
        scene['simulation'] = {'label': 'worker-sim', 'duration': 10, 'channels': channels}

    mini_plan = {
        'schema_version': '1.1', 'kind': 'presentation',
        'title': item.name[:120], 'summary': (item.function or item.name)[:240],
        'fidelity': 'conceptual',
        'steps': [
            {'id': 's1', 'title': item.name[:80], 'body': 'Subcomponente.', 'narration': 'Subcomponente.', 'basis': 'assumed', 'focus': []},
            {'id': 's2', 'title': 'Detalle', 'body': 'Detalle.', 'narration': 'Detalle.', 'basis': 'assumed', 'focus': []},
        ],
        'scene': scene,
    }
    validated = validate_plan(mini_plan)
    clean_objs = validated['scene']['objects']
    clean_ch = validated['scene'].get('simulation', {}).get('channels', [])
    return clean_objs, clean_ch


def build_worker_prompt(ctx: dict[str, Any], *, id_start: int, id_end: int,
                        extra_guidance: str = '') -> str:
    comp = ctx['component']
    feats = CONTEXTUAL_FEATURES.get(ctx['category'], CONTEXTUAL_FEATURES['product'])
    feat_lines = ', '.join(f'{f}({FEATURE_SIGNATURES[f]})' for f in feats)
    prompt = (
        f"Objeto principal: {ctx['object_identity']} (categoría: {ctx['category']})\n"
        f"COMPONENTE ASIGNADO: {comp['name']} (nivel L{comp['level']}={comp['level_name']}, profundidad objetivo L{comp['depth_target']})\n"
        f"Función: {comp['function']}\n"
        f"Volumen asignado (GLOBAL): centro={comp['bounds_center']}, tamaño={comp['bounds_size']}\n"
        f"Material sugerido: {comp['material_hint']}\n"
        f"Anclajes: {json.dumps(comp['anchors'], ensure_ascii=False)}\n"
        f"Restricciones: {json.dumps(comp['constraints'], ensure_ascii=False)}\n"
        f"Vecinos inmediatos: {json.dumps(ctx['neighbors'], ensure_ascii=False)}\n"
        f"Rango de IDs asignado: o{id_start}..o{id_end}\n"
        f"Generadores paramétricos disponibles: {feat_lines}\n"
    )
    if extra_guidance:
        prompt += f'Instrucciones específicas:\n{extra_guidance}\n'
    prompt += 'Devuelve SOLO el JSON {"objects":[...],"geometry_library":{...},"simulation_channels":[...]} con 3..10 subpiezas detalladas.'
    return prompt


class ComponentWorkerPool:
    """Runs independent component workers in dependency-ordered waves with bounded concurrency."""

    def __init__(self, doc: CanonicalAssemblyDocument, router, *, max_workers: int = 3,
                 id_stride: int = 20) -> None:
        self.doc = doc
        self.router = router
        self.max_workers = max(1, min(6, max_workers))
        self.id_stride = id_stride

    def run_component(self, item: BOMItem, slot_index: int, *,
                      extra_guidance: str = '', max_retries: int = 1,
                      skip_completed: bool = True) -> dict[str, Any]:
        if skip_completed and item.state in ('compiled', 'assembled', 'audited', 'refined', 'accepted') and item.object_ids:
            return {'item_id': item.id, 'status': 'skipped_cached', 'object_count': len(item.object_ids)}

        id_start = slot_index * self.id_stride + 1
        id_end = id_start + self.id_stride - 1
        ctx = self.doc.blueprint.extract_worker_context(item.id)
        prompt = build_worker_prompt(ctx, id_start=id_start, id_end=id_end, extra_guidance=extra_guidance)

        with self.doc._lock:
            self.doc.blueprint.transition(item.id, 'generating')

        last_err = ''
        for attempt in range(max_retries + 1):
            cur_prompt = prompt if attempt == 0 else (
                f'Tu JSON anterior para "{item.name}" falló con: {last_err}\n'
                'Corrige el error y devuelve SOLO el JSON válido {"objects":[...]}.\n' + prompt
            )
            res = self.router.call(
                'component_worker' if attempt == 0 else 'repair',
                WORKER_CONTRACT,
                [{'type': 'text', 'text': cur_prompt}],
                max_tokens=6144,
                purpose=f'v5-worker-{item.id}',
            )
            if not res['ok']:
                last_err = res['error'] or 'provider_error'
                continue
            try:
                parsed = parse_json(res['text'])
                objs, channels = validate_worker_output(parsed, item, id_start=id_start, id_end=id_end)
                rev = self.doc.apply_component_patch(
                    item.id, objs, channels=channels, state='compiled',
                    meta={'model': res['model'], 'seconds': res['seconds'], 'estimated_usd': res['estimated_usd']},
                )
                return {
                    'item_id': item.id, 'status': 'compiled', 'revision': rev,
                    'object_count': len(objs), 'model': res['model'],
                    'seconds': res['seconds'], 'estimated_usd': res['estimated_usd'],
                }
            except Exception as exc:
                last_err = str(exc)[:300]

        self.doc.mark_failed(item.id, last_err)
        return {'item_id': item.id, 'status': 'failed', 'error': last_err}

    def run_all(self, *, guidance_by_item: dict[str, str] | None = None,
                skip_completed: bool = True,
                on_progress: Callable[[dict[str, Any]], None] | None = None) -> list[dict[str, Any]]:
        """Execute all leaf BOM items in dependency waves with bounded concurrency."""
        leaves = self.doc.blueprint.leaf_work_items()
        slot_map = {it.id: idx for idx, it in enumerate(leaves)}
        remaining = {it.id: it for it in leaves}
        completed: set[str] = set()
        results: list[dict[str, Any]] = []
        guidance = guidance_by_item or {}

        while remaining:
            # Select ready items whose dependencies are already completed (or not in remaining)
            ready = [
                it for it in remaining.values()
                if all(dep not in remaining for dep in it.depends_on)
            ]
            if not ready:
                # Break any soft dependency cycle by taking the first remaining item
                ready = [next(iter(remaining.values()))]

            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                futs = {
                    pool.submit(
                        self.run_component, it, slot_map[it.id],
                        extra_guidance=guidance.get(it.id, ''),
                        skip_completed=skip_completed,
                    ): it
                    for it in ready
                }
                for fut in as_completed(futs):
                    it = futs[fut]
                    r = fut.result()
                    results.append(r)
                    completed.add(it.id)
                    remaining.pop(it.id, None)
                    if on_progress:
                        on_progress(r)
        return results
