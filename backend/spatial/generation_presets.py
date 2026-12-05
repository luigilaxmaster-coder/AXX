"""Versioned methodology candidates, separate from object geometry and assets.

No candidate is activated here. Eligibility requires measured evidence and an
explicit human visual decision; valid JSON or a compiler pass cannot promote it.
"""
from __future__ import annotations
import copy
import hashlib
import json
from backend.spatial.visual_intelligence import VERSION, GENERATION_CONTRACT, OPS, PROFILES

BENCHMARK_WEIGHTS = {'reference_fidelity': 20, 'geometry': 20, 'assembly': 15,
    'materials': 15, 'microdetail': 10, 'explanation_interaction': 10,
    'multiview': 5, 'laptop_performance': 5}
REQUIRED_CHECKS = ('no_invalid_collisions_or_floating_parts', 'connections_verified',
    'actual_axx_model_generation', 'generalization_passed', 'user_visual_approval')
VARIANTS = {
    'mechanical': 'Perfiles, paredes, cavidades, puntos de montaje, tolerancias declaradas y cinemática ideal. Prioriza silueta y contactos antes de tornillería.',
    'electronic': 'PCB por capas, encapsulados, conectores y contactos, disipación y cableado anclado. Emisión únicamente en superficies luminosas; comprueba también con emisión apagada.',
    'architectural': 'Capas constructivas, espesores, perfiles, encuentros, huecos e instalaciones. Distingue medidas suministradas y dimensiones aproximadas.',
    'organic': 'Silueta continua, secciones progresivas, superficies curvas y estructuras internas justificadas. Evita facetas artificiales; identifica anatomía aproximada y límites.',
    'product': 'Proporciones, curvas de contorno, uniones, espesores y materiales por pieza. Microdetalle según tamaño proyectado; estudio neutro antes de efectos.',
    'scientific': 'Relaciones y magnitudes explícitas, unidades y dominio de validez. Combina 2D/3D cuando aclara; nunca llama medición a partículas o campos ilustrativos.',
}


def evaluate_benchmark(scores=None, checks=None):
    scores, checks = scores or {}, checks or {}
    if set(scores)-set(BENCHMARK_WEIGHTS) or set(checks)-set(REQUIRED_CHECKS):
        raise ValueError('Criterio desconocido en benchmark 01.')
    values = {}
    for key in BENCHMARK_WEIGHTS:
        value = scores.get(key)
        if value is not None and (type(value) not in (int, float) or not 0 <= value <= 10):
            raise ValueError('Cada nota requiere 0..10 o null sin evidencia.')
        values[key] = value
    mandatory = {}
    for key in REQUIRED_CHECKS:
        value = checks.get(key)
        if value is not None and type(value) is not bool:
            raise ValueError('Cada requisito requiere booleano o null.')
        mandatory[key] = value
    total = round(sum(values[k]*w/10 for k, w in BENCHMARK_WEIGHTS.items()), 2) if all(v is not None for v in values.values()) else None
    passed = total is not None and total >= 90 and all(v >= 8 for v in values.values()) and all(v is True for v in mandatory.values())
    return {'id': 'magic-pen-quality-benchmark-01', 'score': total, 'scores': values,
        'weights': dict(BENCHMARK_WEIGHTS), 'required': mandatory, 'threshold': 90,
        'minimum_per_criterion': 8, 'status': 'eligible_for_promotion' if passed else 'pending_refinement',
        'eligible': passed, 'rubric_calibration': 'initial_user_proposal'}


VARIANT_KEYWORDS = {
    'electronic': ('pcb', 'placa', 'circuito', 'gpu', 'cpu', 'ordenador', 'computadora', 'pc', 'servidor', 'electrón', 'chip', 'sensor', 'batería', 'fuente', 'ram', 'ssd'),
    'mechanical': ('motor', 'turbina', 'turbofán', 'engranaje', 'reloj', 'bomba', 'hidráulic', 'pistón', 'brazo robót', 'válvula', 'compresor', 'eje', 'rodamiento', 'transmisión'),
    'architectural': ('edificio', 'puente', 'casa', 'fachada', 'estructura arquitect', 'planta', 'columna', 'techo', 'torre arquitect', 'estadio', 'nave'),
    'organic': ('corazón', 'órgano', 'anatom', 'planta', 'hoja', 'animal', 'cráneo', 'célula', 'orgánic', 'caracol', 'esqueleto', 'mariposa'),
    'scientific': ('microscopio', 'telescopio', 'espectr', 'molécula', 'átomo', 'láser', 'óptic', 'laboratorio', 'centrífuga', 'reactor'),
}


def select_variant(description: str) -> str:
    """Choose a methodology profile from the object description; falls back to 'product'."""
    text = (description or '').lower()
    for variant, words in VARIANT_KEYWORDS.items():
        if any(w in text for w in words):
            return variant
    return 'product'


def methodology_candidate(category='product', *, version: int = 12):
    """The model chooses a known category; the methodology contains no PC layout.
    Supports version=2, 3 (rollback) and version=4 (current candidate). Never auto-activates."""
    if category not in VARIANTS:
        raise ValueError('Categoría de metodología desconocida.')
    if version not in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12):
        raise ValueError('Versión de preset candidata no soportada (usa 2..12).')
    from backend.spatial.geometry_intelligence import GENERATOR_CATALOG, MATERIAL_LIBRARY, DETAIL_STAGES
    preset_name = (
        'MAGIC PEN — OMNI PROFESSIONAL' if version == 12
        else
        'MAGIC PEN — UNIVERSAL PROFESSIONAL QUALITY' if version == 11
        else 'MAGIC PEN — MASTER FIDELITY ENGINE' if version == 10
        else 'MAGIC PEN — HYBRID PROFESSIONAL FIDELITY V9' if version == 9
        else 'MAGIC PEN — HYBRID PROFESSIONAL FIDELITY' if version == 8
        else 'MAGIC PEN — HYBRID ULTRA FIDELITY' if version == 7
        else f'MAGIC PEN — ULTRA FIDELITY UNIVERSAL V{version}'
    )
    body = {'id': 'magic-pen-ultra-fidelity-universal', 'version': version,
        'name': preset_name, 'state': 'candidate', 'default': False,
        'visual_review_pending': True,
        'compiler_version': VERSION, 'contract_sha256': hashlib.sha256(GENERATION_CONTRACT.encode()).hexdigest(),
        'category': category, 'variant_guidance': VARIANTS[category], 'operators': list(OPS),
        'profiles': copy.deepcopy(PROFILES), 'provider_policy': 'existing authorized selection; shared spend reservations with duplicate-call guard; no automatic paid fallback',
        'context_isolation': 'spatial mode (SPATIAL_CORE + 10 roles, isolated from desktop assistant CORE) + contextual_geometry_contract',
        'renderer_standard': 'Three.js r162, sRGB, ACESFilmic, PMREM studio softboxes, brushed micro-texture, selective MeshPhysicalMaterial/MeshStandardMaterial, 2048px shadows, tight 2.0x studio framing, 10 modes, shader warmup()',
        'export_standard': 'glTF 2.0 binary with POSITION, NORMAL, TEXCOORD_0, PBR + KHR_materials_transmission/clearcoat/ior/emissive_strength + node extras',
        'stages': ['reference_package', 'contextual_capability_discovery', 'silhouette_and_coordinates', 'semantic_assembly',
                   'subsystem_geometry_and_features', 'connections', 'functional_detail', 'surface_finish',
                   'actual_multiview_render', 'clay_and_technical_audit', 'multistage_and_bvh_collision_audit',
                   'independent_review', 'localized_patch', 'revalidation'],
        'master_policy': 'immutable authored recipes; separate display tessellation and content-addressed cache',
        'changelog': [
            {'version': 1, 'summary': 'Initial VIE 1.1 candidate with closed procedural recipes and candidate gating.'},
            {'version': 2, 'summary': 'Isolated spatial prompt context, shell/pattern/section/hole_pattern/fillet/general-bezier operators, OBB SAT assembly audit, connection bounds, TEXCOORD_0 GLB round-trip, clay inspection mode, structured defects.'},
            {'version': 3, 'summary': 'Multi-stage collision classification, Geometry Intelligence IR + D0..D6 detail synthesis + 11 parametric feature generators, variable-radius sweep, shell self-intersection diagnostics, Normals/Technical/Material modes, tight studio framing, duplicate-request budget guard.'},
            {'version': 4, 'summary': 'Native AI feature generator expansion in validate_presentation, contextual capability discovery in MagicPenService, semantic oversimplification validator, independent 3D BVH triangle collision auditor, selective Physical/Standard material split + warmup() (Intel Iris Xe sustained p95=15.0ms), equivalent Turbofan & V8 public-contract proofs.'},
            {'version': 5, 'summary': 'Recursive Geometric Intelligence (L0..L7 ObjectBlueprint & semantic BOM, FeatureGraph incremental rebuilds, bounded-concurrency ComponentWorkerPool with optimistic revision patches & disk checkpoints, MultiModelRouter with live Ollama Cloud catalog discovery + Pay As You Go + truncation continuation + independent visual auditor, Geometric Completeness Gate, 3-level Global/Subsystem/Macro visual audit, cutaway revolve fit=none preservation).'},
            {'version': 6, 'summary': 'Multi-Model Geometric Intelligence & Competitive Generation: per-model Ollama Cloud inference adapters (/api/chat think=false & /v1 reasoning_effort=low unlocking 11/11 families: glm-5.4, kimi-k3.1-pro, kimi-k2.7-code, nemotron-3-ultra, mistral-large-4, gpt-oss:120b, minimax-m3, deepseek-v4-pro, mimo-v2.6-pro, beam, gemma4:31b), domain-based multi-model orchestration (no Gemma-only default), blind A/B competitive generation on flagship components, independent 2-model Visual Critic Ensemble, model-switching localized refinement, deterministic spatial coordinator, and validated Parametric Recipe Registry.'},
            {'version': 7, 'summary': 'Hybrid Geometry Engine (Maximum Fidelity, Minimum Inference): AI acts as Chief Engineer outputting compact parametric engineering specs while local V7 Professional Feature Library synthesizes industrial-grade multi-part assemblies (fans with guaranteed bore clearance, heatpipe heatsinks, 360mm radiators with G1/4 fittings, triple-fan GPUs, ATX motherboards, panoramic showcase chassis, AIO coolers, routed cables) at 0 token cost; Deterministic Math Gate runs before any paid vision audit; Per-Job Technical Limits + Reconciled Ollama Cloud cost accounting ($1.64 actual panel calibration, >92% call reduction vs V6).'},
            {'version': 8, 'summary': 'Professional Industrial Modeling & Photorealistic Finishing Engine: preserves V7 Hybrid Geometry Engine & reconciled Pay As You Go accounting (2 paid calls per object) while upgrading to filleted industrial profiles (v8_primitives), 9 procedural PBR surface finishes (anodized, brushed, braided, pcb, abs_matte, abs_satin, painted, knurl, silicon), segmented full-spectrum RGB diffusers + setRgbEnabled(true/false), decoupled Studio Capture Mode (pixelRatio=2) vs Intel Iris Xe Runtime Mode (480k tris @ 14.5ms p50), high-density ATX SMD/VRM/GPU/AIO/PSU/Chassis/Cable library, and unseen-domain generalization proof (3U Class-A Rackmount Power Amplifier).'},
            {'version': 9, 'summary': 'Reference Fidelity, Advanced Surface Modeling & Photorealistic Rendering: immutable SHA-256 Reference Lock preventing silent reference substitution, true cambered/twisted aerodynamic airfoil blades (op=blade), double-curvature Bezier & multi-section loft surface modeling (v9_surface_modeling), continuous radial/linear RGB diffusion maps + selective Studio V9 emissive bloom, Optical Glass Engine (MeshPhysicalMaterial transmission/IOR/thickness), procedural pcb_silkscreen + wood/organic/ceramic PBR finishes, >27% draw-call reduction via lazy technical contours (445k tris @ 12.1ms p50 / 14.8ms p95 on Intel Iris Xe), and 2 non-electronics generalization proofs (Planetary Gearbox + Organic Bezier Architectural Pavilion).'},
            {'version': 10, 'summary': 'Master Fidelity Engine: root-cause ablation & CadQuery/OCP capability audit, 100% neutral Clay mode fix (clears/restores map & emissiveMap cleanly), tile-seamless radial/soft-blade RGB diffusion with physically separated smoked-glass infinity mirror fan hub, stepped sculpted GPU armor + 45-deg optical glass corner seams, real unseen generalization across heavy machinery (Hydraulic Excavator) and educational anatomy (Sectioned Human Heart) alongside Planetary Gearbox & Organic Bezier Pavilion, and animated mechanism capture.'},
            {'version': 11, 'summary': 'Universal Professional Quality Engine: converts V2-V10 engineering capabilities into permanent executable runtime infrastructure — GeometricSkillRegistry (17 bounded executable skills across mechanical/electronic/aerodynamic/organic/hard-surface/flexible domains), Persistent GeometricKnowledgeLibrary (approved/candidate/rejected recipe isolation + rollback), G0-G8 Revision-Bound Quality Floor & Quality Receipts (UNKNOWN != PASS, automatic invalidation on edits, anti-simplification detector), direct MagicPenService runtime integration, 9 Codex development skills in .agents/skills/, and V10 Golden Baseline regression lock.'},
            {'version': 12, 'summary': 'OMNI Professional candidate: routes PresentationPlan feature requests through the bounded Part Factory registry, persists validated skill recipes as candidates only, supplies a small human-approved recipe context, records checksummed plan-and-scene-revision quality receipts, adds exact blueprint binding and G0-G10 evidence gates; default activation remains false pending generalization, native acceptance, and human visual approval.'},
        ][:version],
        'rollback_to': 'version=10 (preset-master-fidelity-engine-v10.json) or version=9..3 (refs/checkpoints/v3-ultra-fidelity-baseline)',
        'benchmark': evaluate_benchmark(), 'activation': f'requires human visual approval of V{version} renders and native WebView2 shell acceptance'}
    if version >= 11:
        body['universal_quality_engine'] = {
            'executable_skill_registry': 'backend.spatial.geometric_skill_registry (17 bounded skills, structural requirement selection, IR + anchors + provenance)',
            'knowledge_library': 'backend.spatial.knowledge_library (persistent disk-backed approved/candidate/rejected recipe store with rollback)',
            'quality_floor_and_receipts': 'backend.spatial.quality_floor (G0..G10 evidence gates, exact blueprint bindings, anti-simplification checks, checksummed plan-hash + scene-revision receipts)',
            'runtime_integration': 'backend.magic_pen.MagicPenService (skill catalog, bounded feature compilation, candidate recipe persistence, receipt on completed V1.1 plans; edit/export/native-render evidence remains pending until measured)',
            'codex_dev_skills': '.agents/skills/magic-pen-{universal-quality,geometry-design,component-detail,reference-reconstruction,functional-mechanisms,material-rendering,quality-audit,recipe-learning,performance}/SKILL.md',
            'golden_baseline': 'docs/magic-pen-vie/V10-BASELINE-RECOVERY.md + build/magic-pen-vie/v10-gaming-pc-plan.json (regression benchmark, unresolved defects preserved)',
        }
    if version >= 12:
        body['omni_professional'] = {
            'part_factory': 'backend.spatial.part_factory (bounded skill compilation, deterministic recipe identity, candidate-only persistence)',
            'knowledge_reuse': 'approved recipes only; promotion requires bound evidence and explicit human visual approval',
            'quality_receipt': 'axx.quality_receipt.v2; full PresentationPlan hash, checksummed receipt, G0..G10 with unknown evidence left pending',
            'generalization_benchmarks': ['mechanical', 'industrial', 'organic', 'architectural'],
            'activation': 'candidate only; no default activation before unseen-domain and native visual acceptance',
        }
    if version >= 10:
        body['master_v10'] = {
            'root_cause_audit': 'build/magic-pen-vie/v10-root-cause-and-cad-audit.json (CadQuery + OCP verified present; blender not required)',
            'clay_mode_verified': '100% pure neutral Clay (clears and restores map/emissiveMap/bumpMap/roughnessMap/instanceColor)',
            'physical_fan_separation': 'dark smoked-glass infinity center cap + concentric seamless LED ring + frosted translucent pastel airfoil blades (blade_soft)',
            'unseen_generalization_domains': [
                'Planetary Epicyclic Gearbox (80/100, animated kinematics)',
                'Sculptural Organic Double-Curvature Bezier Pavilion (zero rectangular boxes)',
                'Tracked Hydraulic Excavator (48 instanced shoes, 3 chrome pistons, braided hoses, optical glass cab)',
                'Educational Sectioned Human Heart (non-clinical organic loft/sweep anatomy)',
            ],
        }
    if version >= 9:
        body['photoreal_v9'] = {
            'reference_lock': 'backend.spatial.reference_lock (SHA-256 primary image lock + assembly_state enforcement + no silent substitution)',
            'surface_modeling': 'backend.spatial.v9_surface_modeling (g_blade cambered twisted airfoils, g_loft multi-section, g_bezier double-curvature shells)',
            'continuous_rgb_and_glass': '1.AXX/scripts/spatial-scene.js (rainbow_radial/rainbow_linear/cyan_magenta_linear/cyan_blue_linear diffusion maps, selective Studio bloom, Optical Glass transmission/IOR/thickness, lazy technical contours)',
            'pbr_finishes_14': 'anodized, brushed, braided, pcb, pcb_silkscreen, abs_matte, abs_satin, painted, knurl, silicon, wood, organic, ceramic, translucent_diffuser',
            'optimization': 'draw_calls reduced 735 -> 533 (-27.5%), Gaming PC V9 445,678 tris @ p50=12.1ms / p95=14.8ms on Intel Iris Xe D3D11, live_after_dispose=0',
            'generalization_non_electronics': ['Planetary Epicyclic Gearbox with Articulated Linkage (31,850 tris, p50=2.0ms, GLB valid, critic 80/100)', 'Sculptural Organic Double-Curvature Bezier Pavilion (wood/ceramic/optical glass, zero rectangular boxes)'],
        }
    if version >= 8:
        body['industrial_v8'] = {
            'primitives': 'backend.spatial.v8_primitives (round_poly, rrect, slot, cross_hole, Frame 3x3 Euler, screw_field, smd_field, pin_header, rgb_ring, rgb_bar, braided_cable)',
            'components': 'backend.spatial.v8_industrial_components (fan, triple-fan GPU, high-density ATX motherboard, 360mm radiator, AIO pump+hoses, ribbed modular PSU, panoramic dual-chamber chassis, braided cable harness)',
            'renderer_finishes': '1.AXX/scripts/spatial-scene.js (createFinishTextures: anodized/brushed/braided/pcb/abs_matte/abs_satin/painted/knurl/silicon; setRgbEnabled; studioCapture)',
            'measured_pc_v8': '284 objects / 1,282 instances / 480,370 tris / 1,447 GLB meshes (12.2 MB valid GLB), runtime p50=14.5ms / p95=18.4ms on Intel Iris Xe D3D11, studio_capture=584ms, live_after_dispose=0, 2 paid calls',
            'unseen_generalization': '3U Dual-Channel Class-A Rackmount Power Amplifier (56 objects / 304 instances / 125,826 tris, p50=4.0ms, valid GLB, 2 paid calls)',
        }
    if version >= 7:
        body['hybrid_v7'] = {
            'paradigm': 'AI Chief Engineer (compact parametric spec) + Local Industrial Feature Library + Deterministic Math Gate + Selective Independent Audit',
            'feature_library': 'backend.spatial.v7_feature_library (fan_assembly, heatsink_assembly, radiator_assembly, gpu_assembly, motherboard_assembly, chassis_assembly, aio_cooler_assembly, cable_harness)',
            'deterministic_gate': 'backend.spatial.deterministic_gate (rotor bore clearance, enclosure bounds, glass coplanarity, required groups, 0 AI tokens)',
            'job_limits': 'backend.spatial.job_budget (max_paid_calls=8..12, max_repairs=1, revision-keyed cache, Pay As You Go preserved)',
            'cost_accounting': 'backend.spend_budget (reconciled_calibrated Ollama Cloud rates + provider_reported_usd + monthly projection simulator)',
            'measured_efficiency_vs_v6': '2 paid calls vs 28 calls in V6 (-92.9% calls), 111 semantic parts / 334 meshes / 151,486 tris, frame p50=12.1ms on Intel Iris Xe D3D11',
        }
    if version >= 6:
        body['multimodel_v6'] = {
            'adapters': 'backend.spatial.model_adapters (native /api/chat think=false + /v1 reasoning_effort=low)',
            'benchmark_winners': {
                'electronic_housing_gpu': 'glm-5.4',
                'aerodynamic_turbomachinery': ['kimi-k3.1-pro', 'nemotron-3-ultra'],
                'blueprint_architect': 'kimi-k3.1-pro',
                'blind_visual_critics': ['kimi-k2.7-code', 'mistral-large-4', 'kimi-k3.1-pro', 'glm-5.4', 'gemma4:31b'],
            },
            'competitive_generation': 'backend.spatial.competitive_gen (2 competing models -> render both -> blind critic ensemble excluding generators)',
            'recipe_registry': 'backend.spatial.recipe_registry (validated parametric recipes persisted across generations)',
            'gemma_mandatory': False,
        }
    if version >= 5:
        body['recursive_v5'] = {
            'levels': ['L0:object', 'L1:subsystem', 'L2:assembly', 'L3:component', 'L4:subcomponent', 'L5:feature', 'L6:manufacturing_detail', 'L7:microdetail'],
            'bom_states': ['planned', 'generating', 'compiled', 'assembled', 'audited', 'refined', 'accepted', 'failed'],
            'modules': [
                'backend.spatial.recursive_blueprint',
                'backend.spatial.feature_graph',
                'backend.spatial.component_workers',
                'backend.spatial.multi_model_router',
                'backend.spatial.completeness_gate',
                'backend.spatial.recursive_audit',
            ],
            'budget_modes': ['fixed_budget', 'pay_as_you_go', 'free_only', 'subscription'],
            'verified_component_models': ['gemma4:31b', 'beam'],
            'audit_levels': ['Level A (Global 6-angle)', 'Level B (Subsystem)', 'Level C (Macro Component)'],
            'master_vs_runtime': 'Immutable Master recipes for GLB/macro export; adaptive Runtime profile (balanced/light) for Intel Iris Xe 60 FPS interaction.',
        }
    if version >= 3:
        body['geometry_intelligence'] = {
            'detail_stages': list(DETAIL_STAGES),
            'parametric_generators': sorted(GENERATOR_CATALOG.keys()),
            'material_library': sorted(MATERIAL_LIBRARY.keys()),
            'learned_recipes': [
                {'id': 'lr-rotated-instanced-ring', 'pattern': 'Keep instance offsets in local unrotated frame or apply rotation per-instance rather than on parent InstancedMesh.', 'status': 'candidate_unpromoted'},
                {'id': 'lr-finned-heatsink-thickness', 'pattern': 'When instancing heatsink fins, size[axis] must be single-fin thickness, never total heatsink span.', 'status': 'candidate_unpromoted'},
                {'id': 'lr-bounded-enclosure-routing', 'pattern': 'Declare connection.bounds matching enclosure interior so routed cables/tubes cannot exit chassis.', 'status': 'candidate_unpromoted'},
            ],
        }
    body['sha256'] = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return body
