# Registro de causas raíz — PROJECT RESTORE

Cada entrada: síntoma reproducido, causa, corrección, prueba y estado. Una corrección sin prueba en el
host queda en `PASS_FIXTURE` o `PARTIAL`, nunca en `PASS_REAL`.

## RC-001 · AX Connect queda en «disconnected» sin decir por qué

- **Síntoma (reproducido):** con `codex.exe` ausente, con una versión no admitida o con `model/list`
  vacío, la tarjeta mostraba solo `Motor: disconnected · Ejecutor: disponible`. El botón «Probar
  respuesta» seguía activo sin modelos.
- **Causa:** `axx-connect.js` no mostraba `engine.error` ni `engine.diagnostic`; el backend, en la ruta
  de excepción, no devolvía `catalog_state` ni un diagnóstico accionable.
- **Corrección:** `CodexProvider.status()` siempre devuelve `catalog_state` y `diagnostic` con el
  siguiente paso (`_runtime_diagnostic`, `_connected_diagnostic`). La tarjeta muestra diagnóstico y
  versión de Codex, y desactiva la prueba sin catálogo.
- **Prueba:** `CatalogDiagnosticTests` (5) y `scripts/restore/test-axx-connect-diagnostics.cjs`, que falla
  con la tarjeta anterior (`actual: 'Motor: disconnected · Ejecutor: disponible'`) y pasa ahora.
- **Estado:** `PASS_FIXTURE`. Falta verlo en la app instalada.

## RC-002 · Una actualización de Codex deja AX Connect inservible

- **Síntoma (reproducido en Linux):** con Codex 0.179.0 (estable desde 2026-12-17) la admisión exacta
  devuelve `VERSION_MISMATCH`, catálogo vacío y estado desconectado. La build instalada (`7462e926`)
  solo admite 0.160.0, así que cualquier `npm install -g @openai/codex@latest` la rompe.
- **Causa:** lista blanca exacta `VERIFIED_CODEX_VERSIONS`, que es intencional (solo runtimes probados
  con llamadas reales), combinada con RC-001, que ocultaba el motivo.
- **Corrección:** el diagnóstico de `VERSION_MISMATCH` indica las versiones admitidas y el comando exacto
  para instalar una. No se amplió la lista: 0.179.0 pasa contrato y transporte sin sesión, pero falta
  la verificación autenticada que exige la política del proyecto.
- **Prueba:** `evidence/restore/g1/transport-linux-0.179.0.json`, `contract-linux-0.179.0.json`.
- **Estado:** `PARTIAL`. El host debe confirmar qué versión tiene instalada (`run-g1-windows.ps1`).

## RC-003 · `default_model` inventado cuando no hay catálogo

- **Síntoma:** con catálogo vacío o runtime caído, `status()` declaraba `default_model: gpt-6.1-sol`.
- **Causa:** valor fijo de reserva en `_catalog_view` y en las rutas de error.
- **Corrección:** `default_model` es el que el runtime marca `isDefault`, o `null`.
- **Prueba:** `test_no_default_in_catalog_reports_none_instead_of_an_invented_model`.
- **Estado:** `PASS_FIXTURE`.

## RC-004 · El worker de proyecto saltaba la admisión de versión

- **Síntoma:** `codex_project.run` lanzaba el primer `codex.exe` encontrado, sin comprobar su versión.
- **Causa:** usaba `discover_codex()` en vez de `select_codex()`.
- **Corrección:** misma admisión que el proveedor principal.
- **Prueba:** `ProjectRuntimeAdmissionTests.test_project_worker_refuses_an_unverified_runtime`.
- **Estado:** `PASS_FIXTURE`.

## RC-005 · El descubrimiento de conectores se cae sin pywin32

- **Síntoma:** `importlib.util.find_spec('win32com.client')` lanza `ModuleNotFoundError` cuando falta
  `win32com`, y abortaba la construcción del catálogo de conectores (y la colección de `test_http`).
- **Corrección:** `_module_available()` devuelve `False` en ese caso.
- **Estado:** `PASS_FIXTURE`.

## RC-006 · Respuesta vacía cuando un modelo de razonamiento agota un objetivo adaptativo

- **Síntoma:** en rutas automáticas sin `max_tokens` explícito, los objetivos por tarea de `27f95cd`
  (visión 512, herramientas 256, clasificación 96, chat 1024) pueden consumirse en razonamiento. El
  proveedor devuelve texto vacío con `finish_reason=length`, el router lo descarta sin ampliar el
  presupuesto y termina en «All eligible providers exhausted».
- **Corrección:** un reintento en el mismo proveedor con `max(4×objetivo, 4096)`, sin superar ningún
  techo configurado (8192 en Ollama Cloud si no hay techo). Es un intento admitido y contado aparte.
  Un `max_tokens` explícito del llamador nunca se amplía.
- **Alcance real (corrige el mensaje del commit `3f375ce`):** solo cubre las rutas automáticas sin límite propio.
  Magic Pen fija su presupuesto y ya tenía su propio escalado. LIVE unificado fija 384–512 tokens
  (`backend/live/unified.py`), así que no le aplica: queda como hipótesis para G3 si R2 usa un modelo de razonamiento.
- **Prueba:** `test_reasoning_model_that_spends_the_target_thinking_gets_one_roomier_retry` falla sin el
  cambio; `test_explicit_budget_is_not_expanded_after_a_length_stop`; `test_reasoning_headroom_*`.
- **Estado:** `PASS_FIXTURE`.

## Fixtures obsoletos corregidos (no son defectos del producto)

- `test_hardened_features_are_requested_at_spawn_start_and_resume`: desde `bbe0595`, `select_codex`
  exige que el ejecutable exista; el fixture ahora lo crea.
- `test_image_context_budget_and_declared_tasks_are_required`: esperaba 1024 en visión desde antes de `27f95cd`; ahora espera el objetivo adaptativo (512).
- `test_act_inference_has_its_own_response_contract_and_no_tools`: desde `94d8b48` la inferencia de Acts
  exige una lectura de plan completa por encima de la reserva del 30 %; el fixture la aporta.

## Fallos de entorno conocidos en Linux (no son regresiones)

`test_http` ×2 (DPAPI de Windows), `test_service` ×3 (comandos con ejecución solo en Windows),
`test_mcp` ×1 (Codex en PATH), `test_act_computer` (playwright), `test_omega3_generalization` (cadquery).
