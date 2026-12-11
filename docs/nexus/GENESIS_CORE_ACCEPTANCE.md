# AXX Core · Documento de Aceptación y Entrega Operativa (`codex/axx-nexus-core-convergence`)

**Vigencia.** Este documento describe la entrega histórica de `9231e17`. El [informe GPT-6.2](../nexus-audit/GENESIS_GPT62_INDEPENDENT_AUDIT.md) registra las correcciones posteriores y las brechas que impiden extrapolar esa aceptación al candidato actual.

> Separación normativa de aceptación: este documento formaliza la entrega y calificación operativa de **AXX Core** sin exigir cuentas cloud, hardware adicional ni aplicaciones comerciales opcionales, manteniendo íntegra e independiente la matriz normativa completa de 256 requisitos de Project Genesis.

---

## 1. Qué puedes usar inmediatamente hoy con AXX Core (sin cuentas externas ni hardware extra)

Dentro de **AXX Core** (`140` requisitos asignados a la superficie núcleo; **`128 VERIFIED_INTEGRATION`** y `0` bloqueos por cuentas cloud), el usuario dispone de forma inmediata desde la aplicación de escritorio, Chat, Voz/Dictado, Notch y Estudios:

- **Asistente Cognitivo y Conversación Verificada (`NexusCognitiveRuntime`, `/axx-api/chat`, `chat_tools`)**: Planificación DAG con revisión en vuelo (`revise_plan`), pausa de seguridad ante entidades ambiguas o acciones sensibles, verificación automática de afirmaciones (`axx_auto_verification`) e inferencia local sin costo con **Ollama** (`llama3.2:1b`, `qwen2.5:7b-instruct`).
- **Memoria Semántica Local y Trazabilidad (`KnowledgeFabricIndex`, `Chronos`)**: Indexación híbrida SQLite WAL (`FTS5` + vectores `np.float32` + grafo de entidades/relaciones), cuarentena anti-inyección para fuentes externas y recobro temporal tras reinicio.
- **Document Studio (`CompetitiveSystemsManager.create_and_verify_document`)**: Generación atómica y lectura independiente con verificación SHA-256 para `.md`, `.html`, `.csv`, `.pdf`, `.docx`, `.xlsx` y `.pptx`.
- **Code Studio & Extensión VS Code**: Repositorios y worktrees Git reales, sugerencias inline FIM, revisión por hunks con bloqueo CAS, puerta de confirmación explícita, reversión verificada y compatibilidad CLI con VS Code (`code.cmd`).
- **Magic Pen 3D, Diagram Studio y Solvers Científicos**: Síntesis paramétrica 3D (`backend/spatial/geometric_skill_registry.py`), hélice circular real y corte de sección `DoubleSide` en `1.AXX/scripts/spatial-scene.js`, exportación/validación GLB, Mermaid -> SVG seguro, y solvers 2D FEM estructural (`scipy.linalg.solve`) y CFD Navier-Stokes laminar.
- **Creative Studio Local y Blender 4.5.5**: Mapas PBR, edición PIL, storyboards y vídeo MP4 procedural sin pago ni clave cloud; exportación GLB real con Blender 4.5.5 LTS.
- **Observación UIA, LiveGuide y Computer Use**: Inspección de controles reales Win32/WPF (`windows_automation.py`), respuestas locales sin llamadas al modelo (`reflex.answer`, `SentinelService`), guía por pasos verificada por postcondiciones (`LiveGuide`) y capturas autorizadas no negras con readback tipado.
- **Taller de Capacidades y Portapapeles Opt-In**: Creación, pruebas puras (`python_transform`), validación real (`workflow`) y revocación en `CapabilityWorkshop`; escucha Win32 de portapapeles desactivada por defecto (`opt_in=False`) con filtrado de secretos/gestores y purga completa.
- **Centro Unificado de Activación y Gestor de Modelos (`ActivationCenterService`)**: Onboarding progresivo con degradación limpia en `#view-settings` / `#view-ai` y acceso rápido desde el Notch (`activation center`).

---

## 2. Pruebas ejecutadas realmente sobre el entorno candidato

Todas las verificaciones siguientes se ejecutaron en el host Windows actual sobre el código fuente convergente (sin ensayos artificiales de 2h/8h ni acceso a segunda PC física conforme a [GENESIS_OBJECTIVE_AMENDMENT_01.md](./GENESIS_OBJECTIVE_AMENDMENT_01.md) y `ADR-019`):

| Suite / Evidencia | Cobertura | Resultado observado |
| --- | --- | --- |
| `python -m unittest backend.tests.test_axx_core_isolated_e2e -v` | Flujo AXX Core E2E aislado con cuentas cloud revocadas + `ollama serve` vivo (`llama3.2:1b`), Knowledge RAG, Document Studio DOCX/PDF, Code Studio Git CAS/rollback, Magic Pen V12 GLB + FEM, Diagram SVG, Clipboard opt-in + cuarentena secreta, y recuperación SQLite WAL | **1/1 OK** (`7.361s`) |
| `python -m unittest backend.tests.test_ui_core_closures_real -v` | Ventanas reales WPF Win32 compiladas (`AXX_WPF_ALPHA` / `BETA` / `CUA`), UIA nativo, `SentinelService` + `reflex.answer`, `LiveGuide`, guardia de minimizado/DPI, `ComputerUse` observe + readback y `CapabilityWorkshop` 2 dominios + cuarentena | **4/4 OK** (`16.125s`) |
| `python -m unittest backend.tests.test_activation_center_and_local_apis -v` | Consolidación de 79 requisitos cloud, loopback n8n y Home Assistant, gestor GGUF con cancelación en vuelo + borrado `.part`, recuperación ante fallo y no bloqueo de AXX Core | **4/4 OK** (`12.702s`) |
| `python -m unittest backend.tests.test_magic_pen_omni_v12_acceptance -v` | 4 ensamblajes V12 inéditos multi-ángulo (`v12_gearbox`, `v12_optics`, `v12_thermal_pump`, `v12_canopy_spring`), invalidación de recibo tras `apply_patch`, GLB e inactividad estricta de OMNI (`default=False`) | **2/2 OK** (`20.203s` / `21.529s`) |
| `node 1.AXX/scripts/test-magic-pen-multidomain.cjs` | 7 dominios WebGL SwiftShader + roundtrip GLB | **7/7 PASS** |
| `node 1.AXX/scripts/phase7-ui-harness.cjs test` y `contrast` | Ajustes, IA, Centro de Activación, Apariencia, Voz, Personalizar y contraste WCAG en 18 vistas claro/oscuro | **PASS · 0 defectos contraste** |
| Suites UI / Frontend / Notch Playwright Chromium | `test-desktop-frontend.cjs` (`42/42`), `test-code-studio-ui-e2e.cjs` (`PASS`), `test-graphics-perf.cjs` (`4/4 PASSED`), `test-nexus-ui-closures.cjs` (`PASS`), y `7/7` suites `1.AXX/scripts/notch/test-notch-*.cjs` (incluidas 11 capturas reales en `build/notch-evidence/screenshots/`) | **PASS · 0 errores** |
| Monorepo Android vs Renderer Desktop | Cotejo SHA-256 `mobile/www` vs `mobile/android/app/src/main/assets/public` | **0 diferencias en activos AXX** (`only_android: cordova.js, cordova_plugins.js`); `app-debug.apk` vigente |

---

## 3. Limitaciones reales actuales dentro de AXX Core (`12 PARTIAL` en Core)

Manteniendo rigor absoluto sin falsos positivos, los siguientes `12` requisitos clasificados dentro de `AXX Core` conservan estado `PARTIAL` con brecha técnica documentada:

- **`F-062`, `D-001`, `S-009` (`OWNER_APPROVAL_REQUIRED`: 3)**: `MAGIC PEN — OMNI PROFESSIONAL` (`version=12`) permanece deliberadamente **inactivo** (`state='candidate'`, `default=False`) hasta revisión visual del propietario sobre [OMNI-V12-ACTIVATION-PROPOSAL.md](../magic-pen-vie/OMNI-V12-ACTIVATION-PROPOSAL.md) y `build/magic-pen-omni-v12/*.png`.
- **`K-015`**: El motor predictivo local opera sobre artefactos/rutinas locales verificadas sin inferencia predictiva sobre correo/calendario cloud externo (`SOURCE_PLANNING_READY=False`).
- **`F-064`, `S-031`**: Aprendizaje y promoción de capacidades verificado en Windows sobre 2 dominios (`python_transform` + `workflow`), pendiente de revalidación cruzada en otros sistemas operativos.
- **`D-005`, `D-006`**: Guía de dibujo usa descomposición heurística PIL sin coaching anatómico/perspectiva ni integración en lienzos externos; Educación aplica procedencia por pasos sin currículo persistente ni exámenes interactivos.
- **`B-004`, `B-011`, `B-020`, `B-021`**: Faltan popups/atajos globales OS-wide para reescribir texto seleccionado arbitrario dentro de aplicaciones externas de terceros, historial global siempre activo o mosaico de ventanas (`Window Tiling`); en AXX el historial de portapapeles es estrictamente opt-in por seguridad y `set_window_value` exige ventana/control UIA explícito.

---

## 4. Capacidades opcionales (`AXX Connect`: 86 · `AXX Devices`: 30) sin bloqueo del núcleo

1. **AXX Connect (`86 PARTIAL` — `0` bloqueos sobre AXX Core)**:
   - **`EXTERNAL_AUTH_REQUIRED` (`79`)**: Consolidadas en **10 grupos de cuenta** dentro del Centro de Activación (destacando **Google Workspace**, **Microsoft 365**, **GitHub**, **Slack** y **Notion**) más APIs cloud de diseño/gestión, mensajería (`Telegram` sin subida de ficheros aún), social/media y generación IA cloud pagada.
   - **`LOCAL_APPLICATION_REQUIRED` (`5`)**: `AutoCAD` (`C-037`), `SketchUp` (`C-038`), `Revit` (`C-040`/`D-007`) y `Docker Desktop` (`C-042`) — no instalados en este equipo.
   - **`CONFIGURATION_REQUIRED` (`2`)**: Instancias loopback de **n8n** (`C-046`) y **Home Assistant** (`C-047`) a la espera de la URL y token locales del usuario.
2. **AXX Devices (`27 PARTIAL` + `3 UNSUPPORTED` Apple macOS/iOS)**:
   - Teléfono Android físico vía USB/LAN para `app-debug.apk` (`9` requisitos), cámara física (`2`), micrófono físico WASAPI + pesos `.gguf` opt-in (`9`), modelos VLM (`3`), sesión gráfica interactiva / entrada física OS-foreground / doble DPI / captura GDI+ `CopyFromScreen` de Notch (`S-005`, `S-022`, `D-004`, `S-037`: `4`), e integraciones exclusivas Apple (`C-018`..`C-020`: `3 UNSUPPORTED`).

---

## 5. Defectos y riesgos conocidos bajo seguimiento

- **`test_guide_native.py` con Edge externo (`AXX_REAL_GUIDE=1`)**: El arranque aislado de `msedge.exe --app` devolvió `TARGET_NOT_FOUND` en el primer frame previo a la inicialización del árbol de accesibilidad Chromium, mientras que la prueba UIA nativa compilada sobre WPF (`test_ui_core_closures_real.py`) completó `WAITING_USER -> STEP_VERIFIED -> VERIFIED` de extremo a extremo.
- **Fixtures en `mobile/js/magic-pen.js`**: El módulo móvil de Magic Pen conserva datos de ejemplo (`Cava_Vino_Final.png`, `extractedTable`) y no está enlazado en vivo con `/axx-api/pen/*` (`S-037`).
- **Servicios en nube vs privacidad**: Si el usuario no habilita `allow_paid=True` ni conecta cuentas externas, cualquier intento de uso cloud/pago falla cerrado (`PAYMENT_APPROVAL_REQUIRED` / `CONNECT_ACCOUNT`) manteniendo operativo el núcleo local.

---

## 6. Acciones opcionales del propietario

- Detalle completo por servicio externo y hardware en [GENESIS_OWNER_ACTIONS.md](./GENESIS_OWNER_ACTIONS.md).
- Guía paso a paso en [GENESIS_ACTIVATION_GUIDE.md](./GENESIS_ACTIVATION_GUIDE.md).
- Evaluación visual y criterios para activar o mantener inactivo `MAGIC PEN — OMNI PROFESSIONAL` en [OMNI-V12-ACTIVATION-PROPOSAL.md](../magic-pen-vie/OMNI-V12-ACTIVATION-PROPOSAL.md).

---

## 7. Procedimiento de instalación y actualización segura en Windows

1. Desde un árbol Git limpio y tras validar versión con `python scripts/release.py check`:
   - Compilar candidato completo desde entorno VS 2022 (`VsDevCmd.bat` x64):
     `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build-windows.ps1 -CargoTargetDirectory build\tauri-target -WorkerTargetDirectory C:\axx-wt -EvidenceDirectory build\release-current`
2. Cerrar únicamente instancias activas de `Axx.exe` antes de actualizar `%LOCALAPPDATA%\Programs\Axx`.
3. Ejecutar el instalador verificado (preserva `%LOCALAPPDATA%\Axx` con credenciales, conversaciones y preferencias del usuario):
   - `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-verified-windows.ps1 -BuildResult build\release-current\build-result.json -EvidenceDirectory build\release-current`
4. Comprobar en `build\release-current\installed-files.json` que `result == "PASS"` y la ejecución autenticada en `127.0.0.1`.

---

## 8. Procedimiento de respaldo antes de cambios mayores

1. **Respaldo de estado local y memoria SQLite**: Copiar en caliente mediante `sqlite3` `.backup` (o archivo seguro con `Axx.exe` cerrado) los ficheros bajo `%LOCALAPPDATA%\Axx\` (`state.db`, `*.db`, `config/`, sin publicar muestras de voz ni credenciales externas).
2. **Respaldo del paquete móvil**: Ejecutar `python scripts/backup-mobile-upgrade.py` antes de modificar identidad o firmas Android.

---

## 9. Procedimiento de reversión

- **Código fuente**: `git checkout <commit_previo>` o `git revert <commit>` sobre `codex/axx-nexus-core-convergence` sin alterar `GENESIS_OBJECTIVE.md` ni `mobile/design-baseline.json`.
- **Aplicación instalada en Windows**: Ejecutar el desinstalador de `%LOCALAPPDATA%\Programs\Axx` (o reinstalar el instalador verificado previo `v0.23.10` / copia anterior) sin borrar `%LOCALAPPDATA%\Axx` salvo petición explícita del propietario.

---

## 10. Decisión formal de aceptación separada

- **Estado de AXX Core (`140` requisitos: `128 VERIFIED_INTEGRATION`, `12 PARTIAL` acotados y sin bloqueos cloud/hardware, `0 MISSING`)**: **OPERACIONALMENTE LISTO PARA USO LOCAL Y ENTREGA CORE**, con binario Windows `v0.23.19` compilado (`9231e17`), verificado por UIA (`windowFound=true`, `backendReady=true`, `consoleWindowCount=0`) e instalado y arrancado en `%LOCALAPPDATA%\Programs\Axx` (`2,724` archivos onedir verificados, HTTP `401` autenticado en `127.0.0.1`).
- **Estado normativo global Project Genesis (`256/256` requisitos en `docs/nexus-audit/handoff.json`)**: Permanece **`BLOCKED`** exclusivamente por los **`125 PARTIAL`** dependientes de cuentas OAuth/cloud/pago (`86 AXX Connect`), hardware físico/modelos/sesión interactiva (`27 AXX Devices`), aprobación visual humana OMNI (`3`) o capacidades de ecosistema Apple (`3 UNSUPPORTED`).
