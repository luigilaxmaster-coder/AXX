# AXX Nexus — Visual Evolution & Optical Glass Audit Report

**Commit Scope**: `codex/axx-nexus-core-convergence` (non-protected stylesheets only; latest code commit `e08cc3f`)
**Protected Baseline**: All 10 hashes in `mobile/design-baseline.json` (`1.AXX/Axx.html#inline-styles`, `mobile/client.html#home`, `mobile/css/live-client.css`, `mobile/css/remote-control.css`, `mobile/js/display.js`, `mobile/js/avatar-renderer.js`, `mobile/android/app/src/main/res/values/styles.xml`, `1.AXX/scripts/chat-workspace.css`, `1.AXX/scripts/interface-theme.css`, `1.AXX/scripts/transfer.css`) remain **100% untouched**. Proposals for future protected-baseline changes are isolated in [protected-baseline-proposals.md](./protected-baseline-proposals.md).
**Avatar & Modes Preserved**: All 24 avatar shapes, 9 palettes, tentacles, Obsidian finish, Optical Glass, and radial menu mechanics remain untouched.

## Visual Inspection Evidence (Real Playwright Captures)

- **Prior Evolution Captures**: `build/nexus-integration/visual-before/` vs `build/nexus-integration/visual-after/` (light/dark fold and full captures).
- **M5 Experience Engineering Captures**: `build/nexus-integration/visual-m5/` (`before-*` and `after-*` across all views in light/dark themes, plus `after-dpi2-reduced-420.png` verifying `deviceScaleFactor: 2`, `reducedMotion: 'reduce'`, and `420px` narrow viewport fit).
- **3D SwiftShader Scene Renders**: `build/nexus-integration/magic-pen-renders/unseen-gearbox.png` and `unseen-electronic-pcb.png`.

### Visual Changes Applied (M5 + Prior Evolution)

1. **`1.AXX/scripts/notch/notch.css`** (Non-protected layer):
   - Added runtime-reactive attention rim halos (`data-attention="completed"`, `approval`, `error`), hover clarity on expanded `.notch-surface-block` cards, complete `@media(prefers-reduced-motion:reduce)` and `[data-motion="reduced"]` suppression, and `@media(max-width:520px)` narrow-width clamps preventing horizontal overflow.
2. **`1.AXX/scripts/phase7-ui.css`** (Non-protected layer):
   - Added Spatial Liquid Obsidian design tokens (`--nx-spring`, `--nx-card-bg`, `--nx-card-border`, `--nx-card-top`, `--nx-card-shadow`), crisp `.p7-group:hover` border clarity, accessible 2px `:focus-visible` outlines, and responsive `.p7-nav` flex-wrapping below `540px` without touching `chat`.
3. **`1.AXX/scripts/magic-pen.css` & `1.AXX/scripts/sentinel.css` & `1.AXX/scripts/agents/acts-studio.css` & `1.AXX/scripts/code-studio/code-ui.css`**:
   - Refined spatial viewport optical rim (`#mp-spatial-stage .mp-scene-host`), active press compression (`0.98`), `#slc-inspector` backdrop glass, and observing-state indicator pulse (`#sentinel-panel[data-state=OBSERVING]`), all cleanly disabled under `prefers-reduced-motion: reduce`.

### Verification Status

- Real `before-*`, `after-*`, and `after-dpi2-reduced-420.png` screenshots inspected directly.
- `node 1.AXX/scripts/phase7-ui-harness.cjs test`: **all checks passed** (zero page errors, zero unreachable controls, narrow viewport fit, intact dark/light focus rings).
- `node 1.AXX/scripts/phase7-ui-harness.cjs contrast`: **0 text / 0 edge contrast failures (`total below threshold: 0`)** across all 18 light/dark views (`settings`, `ai`, `appearance`, `agent`, `sound`, `lab`, `personalize`, `chat`, `voices`).
- `node 1.AXX/scripts/test-graphics-perf.cjs`: **4/4 PASSED** (`liveAfterDispose: 0`).
- `node 1.AXX/scripts/notch/test-notch-core.cjs` + `test-notch-obsidian.cjs`: **PASS**.
- **P5/P6 on `a255ce4`**: All **6 Notch suites** (`core`, `obsidian`, `phase2`, `lyrics`, `personalization`, `agent-widgets`) PASS (`0` overflow tabs, `heapDeltaKb: 0`); real SwiftShader multi-angle & exploded industrial turbine renders (`build/nexus-integration/magic-pen-renders/unseen-industrial-turbine-iso.png` and `unseen-industrial-turbine-exploded.png`, `5181` triangles, `liveResources: 0`) verified visually alongside `spatial-scene.js` defensive guards.
- Narrow + 2x DPI + `reducedMotion: 'reduce'` check: `prefersReduced: true`, `p7Transition: "none"`, `overflow1280: true`, `overflow420: true`.
- **Resolución `test-notch-ui.cjs` y Pulido 3D/UX (`2026-12-08`)**:
  - `1.AXX/scripts/notch/test-notch-ui.cjs` pasa end-to-end (**7/7 suites Notch PASS**).
  - `1.AXX/scripts/spatial-scene.js`: soporte seguro de `param` objeto en `gear`/`coil`/`spring`, deduplicación de prefijo numérico en `.mp-part-label`, y factor de encuadre explotado `1.18x` verificado visualmente en `build/p5-polish-check.png` (`["01","Casing Shroud"]`..`["04","Exhaust Nozzle"]`, `liveAfterDispose: 0`).
  - `1.AXX/scripts/magic-pen.css` y `1.AXX/scripts/notch/notch.css`: refinamiento de píldoras numéricas y tarjetas Obsidian con **`phase7-ui-harness` `31/31`** y **`0` defectos de contraste WCAG** en 18 vistas.
- **Remaining Native Acceptance**: Final interactive desktop WebView2 (`build/tauri-target/release/Axx.exe`) and Android physical device (`mobile/android/app/build/outputs/apk/debug/app-debug.apk`) visual acceptance remain `BLOCKED` pending physical GPU/handset runs and explicit human visual approval.
- **Multi-Domain 7-Scene Evaluation & Frustum Fix (`2026-12-08`, `28ccc5a`)**:
  - `1.AXX/scripts/spatial-scene.js`: `studioCapture` ahora ajusta distancia por proyección exacta de frustum (`tan(fov/2)` vertical y horizontal) evitando recortes en ensamblajes altos (`dna_double_helix`).
  - `1.AXX/scripts/test-magic-pen-multidomain.cjs` (`build/magic-pen-eval/`): 7 dominios renderizados vía SwiftShader (`pc_workstation`, `planetary_gearbox`, `pcb_embedded`, `architectural_pavilion` sección Y, `anatomical_heart`, `centrifugal_pump` explotado, `dna_double_helix`), cobertura `48.4%–51.1%`, `liveAfterDispose: 0`, más round-trip binario `GLB` con `GLTFLoader`.
  - Inspección real de capturas `build/ui-before/` (`phase7-ui-harness.cjs shots`), `phase7-ui` (`31/31`), contraste WCAG (`0` defectos en `18` vistas), `test-graphics-perf` (`4/4`) y `test-notch-ui` (`PASS`).
- **Inspección Visual Final, Corrección `planetary_gearbox` y Popover Slash UI (`2026-12-08`)**:
  - Inspección directa de renders en `build/magic-pen-eval/` detectó que los planetas de `planetary_gearbox` sobresalían por el anillo azul exterior en vista explotada (`planetary_gearbox-exploded.png`); corregido en `1.AXX/scripts/test-magic-pen-multidomain.cjs` ampliando `ring_housing` y separando axialmente `flange_cap`, `ring_housing`, `sun_gear`/`Carrier` y `input_shaft`, verificado visualmente sin interpenetración en `planetary_gearbox-hero.png` y `planetary_gearbox-exploded.png` (`2032` triángulos, `51.14%` cobertura).
  - `1.AXX/scripts/phase7-ui.js`: cableado no intrusivo `Axx.promptLibrary.attachSlashPopover` sobre `#chat-input` (`/axx-api/agents/v1/nexus/prompts`) sin alterar los 10 hashes protegidos de `mobile/design-baseline.json`, con **`phase7-ui-harness` PASS**, **`0` defectos WCAG en 18 vistas**, **`4/4` `test-graphics-perf`** y **`test-notch-core` + `test-notch-ui` PASS**.

## Final Closure UI, Code Studio & Apple-Craft Polish (`ADR-020`)

- **Code Studio FIM / Hunk / CAS / Rollback UI (`1.AXX/scripts/code-studio/code-diff.js`, `code-ui.js`, `code-ui.css`)**:
  - Ghost-text FIM en línea (`Alt+\`, `Tab`/aceptar) conectado a `/axx-api/code/v1/fim-suggest`.
  - Tarjetas colapsables multarchivo con badges CAS (`packet_sha256`, `expected_base_sha256`), aceptación/rechazo granular por hunk (`/hunk-preview`), veredicto Developer vs QA (`approved` / `changes` / `pending`), compuerta explícita de confirmación sin auto-aplicación, y rollback exacto.
- **Pulido Apple-Craft en Capas No Protegidas (`code-ui.css`, `magic-pen.css`, `notch.css`)**:
  - Bordes hairline translúcidos 1px, jerarquía tipográfica clara, curvas spring `cubic-bezier(0.16, 1, 0.3, 1)` con `prefers-reduced-motion`, protección contra desbordamiento horizontal y preservación íntegra de los 10 hashes de `mobile/design-baseline.json`.
- **Evidencia Verificada en Chromium Real**:
  - `node 1.AXX/scripts/test-code-studio-ui-e2e.cjs`: **6/6 PASS** (`0` pageerrors, `0` horizontal overflow claro/oscuro).
  - `node 1.AXX/scripts/phase7-ui-harness.cjs test`: **31/31 PASS**; `phase7-ui-harness.cjs contrast`: **0 fallos WCAG en 18 vistas claro/oscuro**.
  - `node 1.AXX/scripts/notch/test-notch-ui.cjs`: **PASS**; `node 1.AXX/scripts/test-graphics-perf.cjs`: **4/4 PASSED**.
  - `python scripts/validate_companion.py`: **PASS** (`design-baseline.json` intacto al 100%).

## 6. UI del Centro de Activación, Gestor de Modelos e Inspección Visual Real (`2026-12-08`)

- **Cambios no protegidos (`1.AXX/scripts/phase7-ui.js`, `phase7-ui.css`)**: Añadidos `#nx-activation-center` dentro de `#p7-connections` y `#nx-model-fold` dentro de `#view-ai` empleando únicamente tokens contrastados del tema (`--ink`, `--secondary`, `--surface`, `--surface-subtle`, `--line`, `--p7-button-line`, `--p7-field-line`) sin tocar `1.AXX/Axx.html` ni ninguno de los 10 hashes protegidos de `mobile/design-baseline.json`.
- **Verificación automatizada e inspección visual directa**:
  - `phase7-ui-harness.cjs test`: **`32/32`** (`activation-center` verificado en vivo).
  - `phase7-ui-harness.cjs contrast`: **`0`** defectos WCAG en las **18 vistas** (`light`/`dark` × 9 paneles).
  - `test-code-studio-ui-e2e.cjs`: **`6/6`**, `test-desktop-frontend.cjs`: **`42/42`**, `test-graphics-perf.cjs`: **`4/4`**, `test-magic-pen-multidomain.cjs`: **7/7 dominios WebGL + GLB PASS**.
  - Capturas inspeccionadas directamente mediante `read_file`: `build/phase7-shots/activation-settings-light-full.png`, `activation-settings-dark-fold.png`, `activation-ai-light-full.png`, `activation-appearance-dark-fold.png` y render 3D `build/p5-polish-check.png` (confirmando orden visual limpio en claro/oscuro y justificando mantener `MAGIC PEN — OMNI PROFESSIONAL` estrictamente como `candidate` `default=False` hasta refinamiento visual completo y aprobación del propietario).
