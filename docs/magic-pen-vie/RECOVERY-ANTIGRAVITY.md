# Informe Técnico — AXX Magic Pen Ultra Fidelity

Rama: `codex/magic-pen-vie` @ `10292f1` (sin instalación, publicación ni reemplazo de la versión estable).
Checkpoint previo a esta intervención: `refs/checkpoints/pre-antigravity-ultra-fidelity` = `3cebbefa667f6e4b59a62963ecd60e45eea84922`.
Rollback solo de mis cambios: `git diff refs/checkpoints/pre-antigravity-ultra-fidelity` lista el delta exacto.

## 1. Proveedores y presupuesto (verificados sin tocar credenciales)
- **Presupuesto compartido Magic Pen (5.00 USD):** `spent_usd = 5.1493`, `remaining_usd = 0.0`, `calls = 40`. No se reinició ni se excedió. Ninguna llamada pagada fue ejecutada.
- **Conexiones gratuitas comprobadas (`scripts/magic-pen-capability-probe.py`):**
  - `FreeLLMAPI - Qwen2.5-VL-72B` (`127.0.0.1:50062`) y `ollama-local` (`127.0.0.1:11434`): puertos cerrados / rechazados (`direct ip access is not allowed`).
  - `openrouter-free`: no elegible en el router.
  - `axx 11` (`ollama_cloud`, `gemma4:31b`): marcada como `metered: true` (bloqueada por presupuesto agotado; además el registro previo de Codex reportó falta de credencial).

## 2. Separación del contexto de inferencia (Gate 1)
- `backend/prompts.py`: el modo `spatial` ya no incluye `CORE` (el asistente de escritorio con vocabulario de abrir/buscar/enviar/recibos). Usa `SPATIAL_CORE` + 10 roles tipados (`understanding`, `research`, `planning`, `assembly`, `generation`, `materials`, `simulation`, `explanation`, `audit`, `repair`).
- `backend/magic_pen.py`: generación/reparación 3D usa `compose('spatial', role='generation'|'repair')`; aptitud usa `role='understanding'`. Preguntas 2D de texto mantienen `perception`.
- Verificado con `backend/tests/test_magic_pen_context_isolation.py` para protocolos `openai`, `anthropic` y `ollama`.

## 3. Núcleo geométrico verificado (Gate 2)
- `1.AXX/scripts/magic-pen/geometry-engine.js`, `geometry-worker.js`, `geometry-client.js` y `backend/spatial/visual_intelligence.py`:
  - Nuevos operadores y parámetros reales: `shell` (offset por mínimos cuadrados con `open` opcional), `pattern` (`linear`/`radial`), `section` (corte CSG con tapa), `extrude.hole_pattern` (`grid`/`radial`), `extrude.corner_radius` (fillet 2D), `extrude.bevel_segments` (chaflán=1 vs fillet≥3), `surface/bezier/nurbs.thickness`, `adaptiveSegments(radius, tolerance)` por error de cuerda, `crease` (normales por ángulo de arista), tapas automáticas en `sweep`/`helix`, `uvs` proyectados/paramétricos en todas las salidas y reindexado.
  - Correcciones numéricas: Bézier generalizado de `4×4` fijo a redes rectangulares `2..8 × 2..8`; eliminación de triángulos degenerados en polos de `LatheGeometry`; corrección del bug `sum[k]/l || own[k]` en `creaseNormals` y fallback seguro ante normales nulas en PCBs delgados.
- Pruebas: `scripts/test-magic-pen-geometry.mjs` **26/26 PASS** (volúmenes analíticos, 0 aristas abiertas/no-manifold/degeneradas, NURBS cuarto de cilindro exacto a `<1e-6`, determinismo byte-a-byte); `backend/tests/test_geometry_operators.py` **3/3 PASS**.

## 4. Ensamblajes y conexiones (Gate 3)
- `backend/spatial/connection_routing.py`: ampliado a `cable, tube, signal, hose, pipe, bus, hydraulic, pneumatic`; nuevo parámetro `bounds: [min3, max3]` para confinar rutas dentro de un chasis; ajuste seguro de `corner_radius` en tramos cortos; validación de escala uniforme con tolerancia `1e-6`.
- `backend/spatial/assembly_constraints.py`: nuevo `analyze_assembly(scene)` determinista (grafo de contactos + detección de piezas flotantes + SAT OBB 15 ejes distinguiendo contención y contactos declarados + verificación de extremos de conexiones), integrado en `structural_audit(plan)`.

## 5. Exportación GLB y ciclo ida-vuelta (Gate 4)
- `backend/spatial/mesh_export.py` + `1.AXX/scripts/spatial-scene.js`: exportación de `TEXCOORD_0` (`uvs_b64`), `label`/`group` en `extras`, y supresión de `emissiveFactor` cuando `emissive_intensity == 0`.
- `scripts/test-glb-roundtrip.cjs`: `SceneDocument -> compile -> Renderer -> GLB -> GLTFLoader` verificado en 4 mallas multimaterial (`bboxErr = 0`, `matErr = 0`, `hasUV = true`, `hasNormals = true`, 648 triángulos).

## 6. Renderer profesional (Gate 4)
- `1.AXX/scripts/spatial-scene.js` (mismo Three.js r162): `SRGBColorSpace`, `ACESFilmicToneMapping`, entorno PMREM mejorado (key cálido, fill frío, tira cenital especular, rim y rebote de suelo), textura procedural de metal cepillado (128×128, liberada en `dispose()`), sombras 2048px escaladas al volumen, `setInspectionMode('normal'|'clay'|'neutral'|'wireframe')` (desactiva RGB/emisión y `instanceColor`, mantiene vidrio translúcido en clay), `inspectionClay()`, `setCameraPreset(...)`.

## 7. Auditoría de defectos estructurada (Gate 5)
- `backend/spatial/visual_intelligence.py` + `backend/spatial/local_refinement.py`: esquema de 10 campos (`defect_id`, `object_id`, `category`, `severity`, `observed_evidence`, `expected_result`, `proposed_repair`, `verification_method`, `status`, `revision`), `deterministic_defects(plan)`, bloqueo de aprobación (`ultra_fidelity_passed`) ante cualquier defecto crítico abierto o criterio < 80/100.

## 8. Reconstrucción de la PC, Microscopio y Comparativa Upstream (Gates 5–7)
- **PC Gaming (`gaming-tower-codex-reviewed-v4.json` -> `gaming-tower-ultra-repaired.json`):**
  - Causa raíz de las placas magenta: `o410` (anillos RGB laterales) tenía `rotation=[0,0,90]` con instancias en Y, proyectándolas horizontalmente fuera del cristal.
  - Causa raíz de bloques grises sobresaliendo: `o202` (13 aletas de GPU) tenía `size.x=4.0` por aleta en lugar de `0.06`.
  - Causa raíz de cables/tornillos/racores flotantes: `o601..o610` y `o310/o320` sin `connections`; `o415` y `o311` con `rotZ=90` desplazando instancias fuera del chasis.
  - Resultado verificado: 9 conexiones físicas enrutadas dentro de `CASE_BOUNDS`, 0 objetos flotando fuera del chasis, defectos deterministas `43 -> 27`, colisiones `37 -> 24`, **GLB válido** (`3.67 MB`, 345 mallas, 71,092 triángulos; antes fallaba con `Zero renderer normal`). Capturas: `build/magic-pen-vie/pc-ultra-repaired-v2-ultra-hero.png` y `pc-ultra-repaired-v2-ultra-clay.png`.
- **Microscopio de 80 piezas (`microscope-codex-reviewed.json`):** reconocible y detallado en Hero y Clay (`build/magic-pen-vie/microscope-codex-ultra-hero.png`, `microscope-codex-ultra-clay.png`), GLB válido (`1.89 MB`, 110 mallas, 44,362 triángulos, `compile_ms = 165.3 ms`, `live_after_dispose = 0`).
- **Comparativa honesta frente a Visualize (Turbofán) y Teardown (V8):**
  - *Ventaja de Magic Pen:* genera y edita declarativamente cualquier objeto por subsistemas con árbol de piezas, modo Clay, exportación GLB verificada y enrutamiento de conexiones.
  - *Donde Visualize y Teardown (hechos a mano) siguen por delante:* densidad de microdetalle mecánico continuo (engranajes engranados, flujo volumétrico estilizado en turbofán) y cero colisiones OBB internas (la PC y el microscopio aún tienen solapamientos internos sin `attach` declarados).
- **Generalización a objetos inéditos (V8, turbofán, reloj, cámara, brazo robótico, bomba, arquitectura, orgánico):** bloqueada para generación por IA nueva mientras el presupuesto de 5 USD esté agotado y no haya proveedor gratuito local activo.

## 9. Preset candidato y regresión (Gates 8–9)
- `backend/spatial/generation_presets.py`: actualizado a `version: 2`, `select_variant(description)`, changelog y `rollback_to`, guardado como candidato (`state='candidate'`, `default=False`) en `build/magic-pen-vie/preset-ultra-fidelity-universal-v2.json`.
- **Regresiones:** 123/123 pruebas backend (`unittest`), 26/26 pruebas geométricas (`node`), WebGL VIE (`test-magic-pen-vie.cjs`), GLB ida-vuelta (`test-glb-roundtrip.cjs`). Pendientes fuera de alcance sin presupuesto/entorno nativo: generación de nuevos objetos inéditos por IA, pruebas nativas WebView2 / Intel Iris Xe, y aprobación visual del usuario (Gate 10).
