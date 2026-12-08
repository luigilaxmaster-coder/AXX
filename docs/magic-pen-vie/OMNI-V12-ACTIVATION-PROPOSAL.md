# Propuesta de Activación — MAGIC PEN — OMNI PROFESSIONAL (V12)

**Estado normativo actual:** `candidate` (`default: false`, `visual_review_pending: true` en `backend/spatial/generation_presets.py`, `version=12`).
**Regla de entrega:** Esta propuesta **no activa** `MAGIC PEN — OMNI PROFESSIONAL` automáticamente; permanece inactivo hasta aprobación visual explícita del propietario.

---

## 1. Comparativa histórica V10 vs. Candidato V12

| Dimensión | Línea base V10 (`V10-BASELINE-RECOVERY.md`) | Candidato OMNI V12 (estado actual verificado) |
| --- | --- | --- |
| Evaluación visual crítica | Gaming PC `70/100`, Excavator `54/100`, Heart `39/100` (defectos críticos, no aprobado) | Inspección píxel multi-ángulo (`hero`, `front`, `exploded`, `section`, `clay`) sobre 4 ensamblajes no vistos (`v12-render-report.json`) |
| Contratos y trazabilidad | Sin `FeatureGraph`, sin `constraints`/`connections` | `quality_floor` G0–G10 acoplado a `scene_revision` y hash de plan (`apply_patch` invalida recibo previo) |
| Admisión GLB offline | Gaming PC V10 excede presupuesto de accessors (`4,304 > 4,096` en `validate_offline_glb`) | `export_renderer_glb` + `validate_glb_bytes` válidos y por debajo del presupuesto |
| Primitivas y skills geométricas | Recetas monolíticas específicas por escena | Skills paramétricas reutilizables (`planetary_gear_train_assembly`, `optical_lens_barrel_assembly`, `bearing_assembly`, `aerodynamic_rotor_assembly`, `finned_heat_exchanger_assembly`, `curved_channel`, `loft_sections`, `coil_spring`, `braided_route`, `pcb_board`, `smd_field`, `fastener_field`) |
| Defectos de renderizador corregidos | Hélice/resorte plano por escala no uniforme; corte de sección mostraba cara trasera hueca/oscura | `HelixCurve` circular real en espacio mundo en `1.AXX/scripts/spatial-scene.js`; chaflán mecanizado en dientes de `gear`; `DoubleSide` + refuerzo hemisférico en `studioCapture` con restauración en `finally` |

---

## 2. Evidencia verificada en V12 (no vistos + regresión multi-dominio)

### 2.1 Suite multi-dominio existente (`node 1.AXX/scripts/test-magic-pen-multidomain.cjs`)
Resultado: **7/7 dominios PASS** con WebGL + exportación/reapertura GLB (`pc_workstation`, `planetary_gearbox`, `pcb_embedded`, `architectural_pavilion`, `anatomical_heart`, `centrifugal_pump`, `dna_double_helix`).

### 2.2 Ensamblajes no vistos V12 (`python -m unittest backend.tests.test_magic_pen_omni_v12_acceptance -v`)
Resultado: **2/2 tests PASS** (`21.529s`). Métricas de `build/magic-pen-omni-v12/v12-render-report.json`:

| Ensamblaje V12 | Dominio | Objetos | Triángulos | Cobertura Hero / Front / Exploded | Cinemática |
| --- | --- | ---: | ---: | --- | --- |
| `v12_gearbox` | Mecánico (reductor planetario + rodamiento axial + pernos) | 17 | 27,130 | `40.97%` / `39.23%` / `45.75%` | Sí (`simulationState`) |
| `v12_optics` | Óptico-electrónico (barril telecéntrico + lente biconvexa + PCB + SMD + arnés trenzado) | 9 | 10,482 | `39.08%` / `38.21%` / `45.17%` | Estático |
| `v12_thermal_pump` | Fluido-térmico (voluta + impulsor axial 7 álabes + intercambiador 22 aletas) | 17 | 9,370 | `44.94%` / `43.28%` / `47.18%` | Estático |
| `v12_canopy_spring` | Estructural-flexible (cúpula loft + amortiguador helicoidal + patch CAS localizado) | 2 | 1,322 | `48.27%` / `49.18%` / `48.29%` | Estático |

Vistas de inspección disponibles en `build/magic-pen-omni-v12/`:
- `v12_gearbox-{hero,front,exploded,section,clay}.png`
- `v12_optics-{hero,front,exploded,section,clay}.png`
- `v12_thermal_pump-{hero,front,exploded,section,clay}.png`
- `v12_canopy_spring-{hero,front,exploded,section,clay}.png`

---

## 3. Criterios para que el propietario autorice activación

Para promover `MAGIC PEN — OMNI PROFESSIONAL` (`version=12`) de `candidate` a `active`:
1. Confirmar visualmente las capturas multi-ángulo en `build/magic-pen-omni-v12/*.png` y `build/p5-polish-check.png` / `centrifugal_pump-section.png`.
2. Aprobar explícitamente el cambio de estado (`default=True`, `visual_review_pending=False`) en `backend/spatial/generation_presets.py` y `docs/magic-pen-vie/UNIVERSAL-QUALITY.md`.
