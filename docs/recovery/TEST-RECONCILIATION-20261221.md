# Conciliación de pruebas — PROJECT RESTORE, sección 9 (2026-12-21)

Fuente de datos: `docs/recovery/test-reconcile-20261221.json` (una fila por archivo, con su evidencia).
Herramienta: `scripts/restore/reconcile_tests.py`. Causas leídas a mano: `docs/recovery/test-reconcile-overrides.json`.
Medido en Linux (contenedor en la nube, Python 3.13), commit `4929a9a` (el mismo árbol de pruebas que `1ad98c0` tras rebasar sobre `1264077`, que solo añade el script de suites de Windows). **Ninguna prueba se modificó para aprobar.**

## 1. Las cifras anteriores

El barrido de `restore-sweep-20261221.json` contaba 326 archivos fuera del CI:

| Grupo | Archivos |
|---|---|
| Aprobaron en la primera pasada | 227 |
| Aprobaron al reintentar con dependencias | 14 |
| No aprobaron | 71 |
| Sin casos de pytest (los "14 sin clasificar") | 14 |
| **Total** | **326** |

227 + 14 + 71 + 14 = 326: no faltaba ningún archivo en la suma; faltaba la causa. Ese barrido guardó solo los nombres de los 71 y de los 2 que agotaron el tiempo. La lista exacta de los 326, los nombres de los aprobados y los de los 14 no se guardaron, y no se puede reconstruir a partir de las referencias del CI (salen 354 archivos con el mismo criterio). Por eso esta conciliación mide **todos** los archivos de prueba del repositorio y da a cada uno un estado y su evidencia.

## 2. Medición nueva: 475 archivos, 0 sin clasificar

Alcance: todo `test_*.py` y `test-*.py` versionado, salvo `evidence/`, `vendor/` y la carpeta archivada `2.analisis e integracion profunda/`. 120 de ellos los nombra el CI; 355 no.

| Estado | Total | Nombrados en CI | Fuera de CI |
|---|---|---|---|
| Aprueba | 210 | 45 | 165 |
| Aprueba con algunas omitidas | 21 | 5 | 16 |
| Omitida por completo (se salta sola) | 15 | 3 | 12 |
| Dependencia ausente en este host | 164 | 37 | 127 |
| Límite del entorno (Windows, versión, servicio) | 60 | 30 | 30 |
| Arnés que necesita argumentos de una ejecución nativa | 4 | 0 | 4 |
| Obsoleta | 1 | 0 | 1 |
| Timeout | 0 | 0 | 0 |
| Fallo real pendiente | 0 | 0 | 0 |
| **Total** | **475** | **120** | **355** |

El archivo 475 es la prueba de la propia herramienta (`scripts/restore/test_reconcile_tests.py`).

Dos pasadas completas en paralelo (3 procesos) dieron los mismos fallos salvo uno: `test_omnis_sentinel.py`, que resultó ser un fallo real intermitente (sección 4).

## 3. Los 71 que no aprobaban

| Causa hoy | Archivos |
|---|---|
| Dependencia ausente en este host | 42 |
| Límite del entorno | 28 |
| Obsoleta | 1 |
| Fallo real | 0 |

Importante: "dependencia ausente" significa que **aquí** se detienen en un import antes de llegar a su lógica. El barrido anterior instaló algunas dependencias y aun así no aprobaron; su veredicto final lo da la pasada en Windows (sección 6), donde el entorno de compilación bloqueado tiene las versiones fijadas. El propietario eligió no instalar dependencias en la máquina en la nube.

Los dos que agotaban el tiempo (`test_acts_ui.py`, `test_guidance_ui.py`) ahora terminan enseguida: se detienen por falta de Playwright.

| Archivo | Estado | Evidencia |
|---|---|---|
| `1.AXX/scripts/test-converter-ui.py` | Dependencia ausente | falta playwright |
| `backend/actions/tests/test_action_executor.py` | Límite del entorno | código solo de Windows; escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/actions/tests/test_application_flows.py` | Límite del entorno | escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/actions/tests/test_executor_guards.py` | Límite del entorno | escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/actions/tests/test_windows_automation.py` | Límite del entorno | código solo de Windows; escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/connect/tests/test_http.py` | Dependencia ausente | falta psutil |
| `backend/connect/tests/test_mcp.py` | Límite del entorno | installed mcp is 2.3.0 |
| `backend/connect/tests/test_service.py` | Límite del entorno | código solo de Windows |
| `backend/memory/tests/test_procedural_memory.py` | Límite del entorno | escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/tests/test_action_language.py` | Límite del entorno | escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/tests/test_acts_complete_handoff.py` | Dependencia ausente | falta playwright |
| `backend/tests/test_acts_http_admission.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_acts_ui.py` | Dependencia ausente | falta playwright |
| `backend/tests/test_ambient_experience.py` | Límite del entorno | OmegaOverlayProcess enables the diagnostic HUD only when os.name == 'nt' (backend/omega/overlay_and_fixture.py:200). |
| `backend/tests/test_anticipation_compensation.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_anticipation_grants.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_anticipation_microphone.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_anticipation_resources.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_anticipation_sources.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_artifact_compensation.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_axx_core_isolated_e2e.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_browser_ext_and_clipboard.py` | Dependencia ausente | falta playwright |
| `backend/tests/test_cli_anything.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_clipboard_origin.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_code_lsp_live.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_competitive_capabilities.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_computer_tasks.py` | Límite del entorno | código solo de Windows; escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/tests/test_cross_domain_workflows_ag.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_deep_capability_proofs.py` | Dependencia ausente | falta playwright |
| `backend/tests/test_delivery_contract.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_dictation_models.py` | Dependencia ausente | SpeechError: the local transcription model or its engine is not installed here (Whisper runtime, requirements-speech.txt, plus a model file). |
| `backend/tests/test_evolution3_full_functional_audit.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_g3_cross_system_unseen.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_g4_memory_and_perception.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_guidance_ui.py` | Dependencia ausente | falta playwright |
| `backend/tests/test_hyperdrive_g2_opensky.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_hyperdrive_g4_deskdive.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_ifc_inventory.py` | Dependencia ausente | falta ifcopenshell |
| `backend/tests/test_internal_closure_step5.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_live_rescue.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_local_reminder_workflow.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_magic_pen_http.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_magic_pen_omni_v12_acceptance.py` | Límite del entorno | 1.AXX/scripts/eval-magic-pen-omni-v12.cjs:14 loads Playwright from %USERPROFILE%/.cache/codex-runtimes/... |
| `backend/tests/test_native_gateway.py` | Límite del entorno | installed mcp is 2.3.0 |
| `backend/tests/test_native_mcp.py` | Límite del entorno | installed mcp is 2.3.0 |
| `backend/tests/test_nexus_artifact_consumer.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_nexus_cognitive_runtime.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_nexus_data_consumer.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_nexus_guidance_workflow.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_nexus_holdout_generalization.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_nexus_trace_workflow.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_omega2_autonomy.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_omega3_generalization.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_omega_pipeline.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_omnis_chat_integration.py` | Límite del entorno | escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/tests/test_parallel_reads.py` | Límite del entorno | código solo de Windows; escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/tests/test_presence_chrome.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_project_simplicity.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_resource_transfer_blocks.py` | Límite del entorno | código solo de Windows |
| `backend/tests/test_screen_http.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_screen_recording.py` | Límite del entorno | código solo de Windows; escribe artefactos o usa el escritorio, solo en Windows (sonda del host) |
| `backend/tests/test_server_smoke.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_telegram_call_probe.py` | Límite del entorno | test patches backend.telegram.call_probe.subprocess.run, which is the process-wide subprocess.run |
| `backend/tests/test_telegram_desktop.py` | Dependencia ausente | falta tkinter |
| `backend/tests/test_telegram_desktop_http.py` | Dependencia ausente | falta psutil |
| `backend/tests/test_telegram_setup.py` | Dependencia ausente | falta tkinter |
| `backend/tests/test_unified_execution.py` | Límite del entorno | código solo de Windows |
| `scripts/test-spaces-portal.py` | Dependencia ausente | falta playwright |
| `scripts/test_runtime_guarantees.py` | Obsoleta | imports ProcessJobManager from backend.inference.process_manager |
| `scripts/test_sanitizer.py` | Dependencia ausente | falta playwright |
| `scripts/test_sentinel_dependencies.py` | Límite del entorno | versión instalada distinta de la fijada |

## 4. Los 14 "sin clasificar"

Son archivos que pytest no recoge: arneses `test-*.py` (con guion no son módulos importables) y scripts que solo corren como programa. Hoy hay 19 en el alcance. Dos (`test-converter-ui.py`, `test-spaces-portal.py`) ya estaban entre los 71 con exit 5; los 14 salen de los 17 restantes, sin poder decir cuáles 3 sobran porque la lista de 326 no se guardó. La herramienta ahora los ejecuta como script en lugar de pedírselos a pytest.

| Archivo | ¿Estaba entre los 71? | Estado | Evidencia |
|---|---|---|---|
| `1.AXX/scripts/test-converter-ui.py` | sí | Dependencia ausente | falta playwright |
| `1.AXX/scripts/test-sentinel-ui.py` | no | Dependencia ausente | falta playwright |
| `1.AXX/scripts/test-transfer-ui.py` | no | Dependencia ausente | falta playwright |
| `backend/code_studio/test_runner.py` | no | Aprueba | el script termina con código 0 |
| `scripts/test-apex-catalog.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-freefall-live-ui.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-live-client-lifecycle.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-live-connect-routing.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-live-manual-control-ui.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-one-touch-live-ui.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-renderer-csp.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-simplicity-ui.py` | no | Dependencia ausente | falta playwright |
| `scripts/test-spaces-cua-native.py` | no | Arnés: necesita argumentos | necesita --config/--driver/--output de una ejecución nativa |
| `scripts/test-spaces-desktop-mission-native.py` | no | Arnés: necesita argumentos | necesita --config/--driver/--output de una ejecución nativa |
| `scripts/test-spaces-desktop-native.py` | no | Arnés: necesita argumentos | necesita --config/--driver/--output de una ejecución nativa |
| `scripts/test-spaces-portal.py` | sí | Dependencia ausente | falta playwright |
| `scripts/test-spaces-remote-loopback.py` | no | Arnés: necesita argumentos | necesita --config/--driver/--output de una ejecución nativa |
| `scripts/test-spaces-studio-ui.py` | no | Dependencia ausente | falta playwright |
| `scripts/test_memory_and_actions_e2e.py` | no | Límite del entorno | standalone script that needs a live ai-memory server ('ai-memory adapter should detect live server'). |

## 5. Qué se corrigió y qué queda

**Fallo real corregido (no necesita Windows).** `backend/sentinel.py`: al terminar una captura, el finalizador ponía `source_dirty = False` y volvía a consultar el observador de eventos. Si el hilo del planificador ya había leído ese evento durante la captura, el reinicio lo borraba y `scene(fresh=True)` publicaba una escena tomada mientras la ventana cambiaba. Ahora se comparan revisiones. `test_event_during_capture_does_not_publish_a_fresh_scene` fallaba 14 de 30 veces; después, 40 de 40 y el archivo completo 6 de 6. Esta prueba la nombra el CI de Windows, así que también podía fallar allí de forma intermitente.

**Obsoleta.** `scripts/test_runtime_guarantees.py` importa `ProcessJobManager`, clase que no existe en ningún commit (`git log -S`). Ya lo señalaba `evidence/axx-connect/inventory-baseline.md`. Necesita reescribirse contra `spawn_managed_process`/`terminate_process_tree`; no se tocó.

**Defectos de portabilidad de pruebas (el producto está bien; no se tocaron):**
- `test_telegram_call_probe.py`: el mock sustituye `subprocess.run` de todo el proceso; en Linux/macOS `platform.processor()` lo usa. En Windows no.
- `test_magic_pen_omni_v12_acceptance.py`: `eval-magic-pen-omni-v12.cjs` carga Playwright desde `%USERPROFILE%\.cache\codex-runtimes\...`; solo funciona en un PC con ese runtime de Codex, ni siquiera en el runner Windows del CI.

**Límites del entorno más frecuentes (por diseño, no son defectos):**
- Escritura de artefactos: `axx.artifact.write` y `axx.document.create` se desactivan fuera de Windows porque requieren una raíz protegida por handles NTFS (`commands.py:478`, `artifact_compensation.py:79`). La sonda del host lo confirma: `ARTIFACT_CREATION_UNAVAILABLE`. Arrastra misiones, aprendizaje, anticipación, memoria de tareas y catálogo de chat (25 herramientas en lugar de 26).
- Escritorio, captura, UIA, DPAPI y telemetría de memoria: código que comprueba `os.name == 'nt'`.
- Versiones: `mcp` 2.3.0 instalado frente a 1.30.0 fijado (FastMCP ya no existe en 2.x); Pillow `13.0.0.post1` frente a 13.0.0.

**Dependencias ausentes aquí (archivos afectados):** psutil 104 (incluye `backend.server`, así que todo lo que arranca el servidor o el worker de inferencia), playwright 38, qrcode 3, cadquery 3, tkinter 3 (paquete del sistema, no de pip), av 2, cv2 1, ifcopenshell 1, websockets 1.

**Del hilo principal (inferencia/proveedores), solo informado:** las pruebas de `backend/inference/tests` que fallan aquí lo hacen porque el worker (`python -m backend.server --router-worker`) no importa sin psutil; no se observó ningún defecto de inferencia.

## 6. Lo que necesita Windows (OpenCode)

Desde el árbol limpio que fija `scripts/restore/opencode-private-update.ps1 -Mode Check`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore\run-test-reconcile-windows.ps1
```

Usa `build\python-locked-build` si existe (las dependencias fijadas) o Python 3.12. Corre los 475 archivos, repite uno a uno los que no aprueben y escribe `build\restore\test-reconcile\summary.json` y `summary-retry-serial.json`. No instala nada, no toca la app instalada ni Defender, SENTINEL o Guardian, y no gasta cuota de inferencia. Las causas leídas en Linux no se aplican en Windows: allí manda el resultado medido. Compartir solo esos dos resúmenes; los `run*.json` contienen trazas con rutas locales.

Relación con `opencode-private-update.ps1 -WithSuites`: esas suites (Acts, Spaces, LIVE, AX Connect, inferencia) son un subconjunto rápido; este script cubre los 475 archivos con la misma clasificación. Pueden correr uno detrás del otro en el mismo árbol.

Qué mirar en el resultado: todo archivo que siga "unclassified" o falle con dependencias instaladas es un candidato a fallo real; los 60 "límite del entorno" de este informe deberían aprobar allí o caer en una causa nueva.

## 7. Reproducir

```bash
python scripts/restore/reconcile_tests.py run --jobs 3 --output build/test-reconcile.json
python scripts/restore/reconcile_tests.py summarize build/test-reconcile.json --overrides docs/recovery/test-reconcile-overrides.json --output build/test-reconcile-summary.json
```
