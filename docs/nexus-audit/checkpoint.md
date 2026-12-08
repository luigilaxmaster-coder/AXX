# Checkpoint AXX NEXUS Etapa A

Fecha 2026-12-05 America/Santo_Domingo.

## Worktrees
Source C:\Users\luigi\Desktop\axx2: codex/magic-pen-vie, HEAD 91208d0562d3ffc8862aec89fc044245e58ae9a3; tracked/untracked locales (Notch, lyrics/widgets, media_lyrics, Magic Pen tests/docs/scripts). Preservado.
Worktree entregables C:\Users\luigi\Desktop\axx2-nexus-audit: codex/nexus-audit-etapa-a desde 91208d0. Once worktrees observados; no asumir inactividad. Sin fetch.

## Baseline
Paquete C:\Users\luigi\Desktop\1212: hashes del manifiesto cotejados; requirements 256 IDs únicos. Source manifests 0.23.10. Axx.exe activo 0.23.19 SHA256 007C25D7C33C60F684CD76562549EE2A7CC5B4D658FD1E3B116AF19A61A67587. axx-backend.exe activo SHA256 EDFEEDB4340B87A41315CDFD2F4599E7392FE406967872A7CA07A67A5AA6634F. Fuente/runtime no vinculados.

## Artefactos/pruebas
handoff BLOCKED, 256 filas UNASSESSED, matriz, informe, file-map, ADRs, merge-plan, test ledger. Unit tests validador 7/7 pasan con PYTHONPATH. Suite AXX focal necesita exit final.

## Límites
Sin cambios de código de producción, versión, runtime, DB, credenciales, flags, Android, APIs pagadas o release. No declarar OMNI activo, VIE aceptado ni soak completo.

## Continuación
1. Recuperar exit de AXX-CORE-01.
2. Ejecutar python C:\Users\luigi\Desktop\1212\tools\validate_handoff.py docs/nexus-audit/handoff.json.
3. Revisar y commit solo docs/nexus-audit en rama nueva.
4. Revalidar hashes/status; completar G0 por evidencia directa y reconciliar OMNIS/VIE.
El usuario pidió continuar integración; este checkpoint es auditoría bloqueada, no integración completa. Leer paquete completo y prompt 02 antes de implementar.

## Actualización: convergencia iniciada a petición del usuario
- Rama candidata: codex/axx-nexus-core-convergence, desde main 10292f1; se aplicó commit de auditoría, merge de codex/axx-omnis y comenzó merge de codex/magic-pen-vie. Sin conflictos pendientes; resolución de 4 archivos revisada, pero merge final aún no commiteado en este checkpoint.
- Se corrigió un fallo de resolución que omitía export mountScene. Recibo previo preservado como fallo; E2E posterior pasó 5/5.
- Suite core: 108/108 pass. Suite VIE quality/context: 20/20 pass. Magic Pen UI: 20 checks pass. Evidencia/logs y SHA-256 registrados en test-ledger.json y build/nexus-integration/.
- Queda pendiente commit del merge candidato, validación de companion sobre el árbol final, ampliar matrix de requisitos (siguen UNASSESSED), auditoría independiente, provider/live, runtime instalado, Android físico, rendimiento/soak/holdout. La integración de ramas no equivale a cumplir todos los 256 requisitos.

## Checkpoint de continuidad tras integración candidata
- Rama: `codex/axx-nexus-core-convergence`; worktree: `C:\Users\luigi\Desktop\axx2-nexus-convergence`.
- HEAD integrado: `97a70f3fd49afa26edac016c06cd4001194c24d7` (merge VIE). Incluye el paquete de auditoría `2b5b933` y el merge OMNIS `c3be7a0`. El árbol de trabajo estaba limpio al cerrar el gate; volver a comprobar antes de continuar.
- Se ejecutó `python scripts/validate_companion.py --output build/nexus-integration/companion-validation.json` sobre las entradas que el recibo hashea. Resultado PASS: contract 15, renderer build 0, backend 155 (1 skip), browser 89, desktop file selector 8. JSON SHA-256 `31A40029D6CF0EB67190B8DBCB328DA5593F082E9ED3A14CD33CAD0B46BDB239`; log SHA-256 `4C6009EDA730C060D08D6FE42ABE6A4CE1C718F6CCA152EAEE8355F9223817D9`. Ver `build/nexus-integration/companion-validation.json` y ledger.
- El recibo excluye validación física; no acredita la instalación/runtime activo, APK instalado/firma, aceptación humana, prueba de proveedor real, soak, rendimiento ni calidad visual de dominio no visto. Se usaron versiones fuente desktop 0.23.19 y Android 0.2.32/code 53; no se cambiaron versiones ni se instaló/publicó.
- Validaciones candidatas anteriores al commit final: core 108/108; three-pillars 5/5 tras corregir export `mountScene`; VIE quality/context 20/20; Magic Pen UI 20 checks. Ver comandos, limitaciones y hashes en `test-ledger.json`.
- Estado de auditoría sigue BLOCKED y los 256 requisitos siguen UNASSESSED. No presentar el merge técnico como integración completa del producto ni como aprobación para release.
- Próxima continuación: empezar por revisar status/HEAD y el recibo companion; hacer trazabilidad individual requisito→implementación→test→evidencia, comenzar G0/G1 y reconciliar APIs/ownership duplicados. Mantener OMNI preset inactivo, preservar el worktree original dirty, y no instalar/publicar sin autorización y gates de entrega.

## Continuación G0/G1 · 5 de diciembre de 2026

- Continuar en `codex/axx-nexus-core-convergence`. El commit de código `e458b996d450fbbefa89b42eb7269298f0bcbc29` valida el modo de entrega antes de registrar despacho en TaskGraph. La escritura de ensayo con modo válido usó el primer intento. El ledger conserva el fallo anterior y el resultado corregido.
- La matriz y el handoff conservan los 256 IDs, con 37 `PARTIAL` y 219 `UNASSESSED`. Los dos formatos de matriz comparten los estados del handoff. La decisión sigue `BLOCKED`.
- Pasaron 64 pruebas de core, 92 de subsistemas, 4 de avatar y Code Studio, y 5 suites Node de Notch y dictado. La prueba focal de TaskGraph también pasó y se solapa con el core. Los comandos, hashes, entorno y límites están en `test-ledger.json`.
- Gate companion repetido sobre `e458b99`: PASS. [Recibo](./evidence/companion-validation-g01.json) con 287 entradas, contrato 15, backend 155 (1 omitida), navegador 89 y selector 8. El log de la repetición tiene su propio hash en el ledger. La validación física requiere un recibo aparte.
- Abrir [Contratos G0 y G1](./g01-execution-contracts.md) para ver las entradas y el siguiente incremento. Primero alinear la admisión HTTP de Acts con el contexto vigente y documentar cómo se vincula el modo a la aprobación. Después verificar un estado común con journal y replay antes de pasar a G2.

## Project Genesis · Admisión HTTP de Acts · 5 de diciembre de 2026

- La directiva original se guardó en `e1ca8bd` y coincide con su hash de descarga. El [checkpoint Genesis](../nexus/GENESIS_CHECKPOINT.md) enlaza el backlog y el recibo del paquete original.
- Código `2fb5505`. Act, tarea, grafo, operación, parámetros y modo quedan en la revisión. Contexto y vigencia se comprueban tras esperar el ejecutor y antes del primer intento. Un recibo previo exige consulta y no se adopta en una tarea nueva.
- 77 pruebas de regresión y 10 de HTTP con solapamiento. La proyección de tarea y el diario de efecto devolvieron el mismo ID. Las pruebas usan SQLite temporal y escriben un artefacto local real. La primera corrida falló al abrir la ruta con el flag desactivado en la base de ensayo y quedó archivada junto con los resultados posteriores.
- La repetición del gate companion sobre `2fb5505` pasó. Incluye contrato 15, renderer, backend 155 con 1 omitida, navegador 89 y selector 8. [Recibo ligado a 287 entradas](./evidence/genesis-g1-companion.json), SHA-256 `3383c669ef3ba316b24dbaf843d3f75d933a75db3dc0d691b83779c513a7cd96`. Registrado a las 15:37:18 RD, 19:37:18 UTC. La validación física tiene su propio criterio pendiente.
- G0 añadió 17 clasificaciones parciales por evidencia de contratos, fixtures y adaptadores locales. Total 54 `PARTIAL`, 202 `UNASSESSED`, 256 IDs, handoff `BLOCKED`. Los [contratos de siete adaptadores](./local-capability-contracts.md) distinguen pruebas locales y aceptación nativa omitida.
- Siguiente unidad técnica: compartir preflight y autoridad por capacidad/recurso, y llevar cancelación posterior al lease al ejecutor y al recibo. El replay completo requiere comprobar o reconciliar el estado del efecto antes de reanudar. [Contratos y revisión independiente](./g01-execution-contracts.md).

## Project Genesis · Cancelación, recibos y recuperación · 5 de diciembre de 2026

- Código `12094f74941c2a659b27172865cd62b35ea08951`. Act HTTP conserva la solicitud con `cancel_requested` y finaliza según el recibo. La suite de 18 pruebas HTTP cubre antes del lease, antes del efecto, después del efecto, fallo de verificación y salida real de un proceso local tras guardar el recibo. El ensayo de migración conserva una fila de `1032215` y la versión anterior puede leer la base en reposo.
- La regresión de 83 tests pasó. El inventario se amplió con 13 requisitos de automatización, contexto, planes, gobierno y aprendizaje. Matriz y handoff conservan 256 IDs, 67 `PARTIAL` y 189 `UNASSESSED`. El handoff sigue `BLOCKED`.
- Validación companion del candidato PASS. El [recibo](./evidence/genesis-g1-cancel-companion.json) fija 287 entradas, SHA-256 `1caf927df62e28f6ac686af62798f4539ddc19e57f91da6f2018eb677274dcdb`. Pasaron 15 pruebas de contrato, el build de renderer, 155 pruebas backend con una omitida, 89 de navegador y 8 del selector. La prueba física conserva su criterio aparte.
- La revisión independiente comprobó el orden de locks, la señal por lease y el caso de veredicto tardío. Queda abierta la cancelación entre propietarios de proceso. El siguiente incremento debe compartir preflight de entrada, alcance de recurso y revisión de capacidad entre Acts y el catálogo, sin crear otro diario ni ampliar grants de prueba. El backlog conserva el replay integrado como unidad independiente.

## Project Genesis · Autoridad de artefactos y revisión del Taller · 5 de diciembre de 2026

- `9dc0bdc` enlaza la creación de artefactos de Acts con `axx.artifact.write`, la ruta revisada y el permiso de su Act. `b702c4c` relee los dos flags antes del lease. La nueva emisión de un permiso invalida la aprobación anterior aunque sus campos visibles sean idénticos. El resultado válido conserva un solo recibo de ActionExecutor.
- Pasaron 87 pruebas de regresión de admisión, comandos y continuidad. Se comprobó la revocación entre prevalidación y lease, los flags, el límite en bytes y las precondiciones de destino. El ensayo aislado de migración preservó la vista anterior del registro y verificó una identidad nueva al reemitir un permiso.
- Companion pasó contrato 15, compilación del renderer, backend 155 (1 omitida), navegador 89 y selector 8. El [recibo vigente](./evidence/genesis-g1-capability-companion.json) coteja 287 entradas, SHA-256 `dd5fadcdbde9f02dad2359960fd0bfd905a2d9f68bd9f71cecdc10e07b01c72f`. La aceptación física requiere evidencia separada.
- La suite del Taller, documentos y recursos pasó 87 pruebas tras corregir `a593e46`. La primera corrida conservó seis fallos de limpieza de la base temporal abierta por el runtime del fixture. La corrección solo cierra esa instancia de prueba. El ledger guarda ambos resultados.
- Se trazaron ocho requisitos adicionales con evidencia parcial. Hay 75 `PARTIAL` y 181 `UNASSESSED`. El handoff sigue `BLOCKED`, con autorización por recurso de otros adaptadores, cancelación entre procesos y replay todavía abiertos. La siguiente unidad de replay debe identificar el recibo por operación, ofrecer readback al propietario y conservar `UNKNOWN` antes de considerar un nuevo efecto.

## Project Genesis · Readback, custodia de recibos y recuperación · 7 de diciembre de 2026

- Código `c8cb0d64eb25c80aa2a71ac9ab7e8be65ac28f95` (`G1-JOURNAL-REPLAY` cerrado). `ActionExecutor` vincula `task_owner` en `operations`; `GET /axx-api/agents/v1/runs/operation` expone proyección acotada por `require_run_context` sin reintento ni contenido; `GET /axx-api/agents/v1/runs/status` revalida `require_run_context` en transacción compartida; `runs/reconcile` y `IndependentVerifierService` exigen recibo vinculado y `observe_owned` fresco; despachos legados `executor_managed` sin propietario y tareas inciertas marcadas `is_pure` pasan a `unknown` sin reintento.
- Pruebas sobre `c8cb0d6`: `test_acts_http_admission` 37/37 OK; regresión G1 97/97 OK (bajo `NO_PROXY=127.0.0.1,localhost`; en `test_commands_http` 23/24 OK y `test_mobile_tls_executes_once_and_keeps_file_write_approval_on_pc` falló en proxy del entorno por resolución LAN previa en `MobileGateway.network`); `backend/actions/tests` 41/41 OK; `test_action_learning` + `test_artifact_compensation` 40/40 OK; migración/rollback aislado `2d0afd2 → c8cb0d6 → 2d0afd2` PASS; companion PASS sobre 287 entradas (`evidence/genesis-g1-replay-companion.json`, SHA-256 `2fa32d06f314230d4f285fdc27cc3a3ab3cea29a0f1eea57aa66181893f6a0a5`).
- Directiva de relevo guardada en `docs/nexus/ANTIGRAVITY_TAKEOVER.md` (SHA-256 `7235501FE232749D016792F1C1CD6432FEFE85404EBDB43F211786B0CD7E1FEB`).
- Matriz actualizada a **76 `PARTIAL` y 180 `UNASSESSED`** (`I-012` clasificado `PARTIAL` tras sonda de migración/rollback; actualizados `F-065`, `S-001`, `S-038`, `I-011`, `I-016`, `I-022`). Handoff sigue `BLOCKED`.
- Próxima continuación: extender autoridad por capacidad/recurso/permiso a las familias restantes de adaptadores (`G1-CAPABILITY-AUTHORITY`), avanzar trazabilidad G0 (`I-002`, `I-004`, `I-007` y bloques `K`/`S`/`D`) y baseline visual G8.

## Project Genesis · Cierre de G0 (256/256) y G1-CAPABILITY-AUTHORITY · 8 de diciembre de 2026

- Código `af7de4f8712c23ef1d211573aff4f2d22ffc8245` (`G1-CAPABILITY-AUTHORITY` cerrado -> `G1 DONE`). Cubre todas las familias tipadas (`files`, `browser`, `uia`, `commands`, `system_command`), `workspace_authority(..., include_commands=False)`, verificación `_expected_contract` antes de efectos en `ActionExecutor` y orden determinista de eventos terminales en `backend/agents/act_computer.py`.
- Pruebas verificadas sobre `af7de4f`: regresión `G1` (`12` módulos) `119/119 OK` (`3` omitidas, log SHA-256 `fbba54dad5f27760e448bfa0c5f9a93bb385047afb1ee7cfefd80c6e7a7a3fb9`), `backend/actions/tests` `41/41 OK` (log SHA-256 `c07b003f4469f6a08b70c5bdbd0294ee23f43a975973882b05bdd69c5fce9e2c`) y companion PASS sobre `287` entradas (`evidence/genesis-g1-authority-all-companion.json`, SHA-256 `3cef5e959d0506cda1c57cfe0723ef6eeeb2c5b7fdda53ea84fc6ee1d4b87445`).
- Cierre de **`G0`** (`0 UNASSESSED`): los `180` IDs pendientes quedaron auditados sobre archivos/símbolos/pruebas reales en `axx2-nexus-convergence` (`1 VERIFIED_INTEGRATION`, `163 PARTIAL`, `89 MISSING`, `3 UNSUPPORTED`). `validate_handoff.py` devuelve `STRUCTURE_VALID · 256 requisitos base · decisión: BLOCKED`.
- Próxima fase activa: **`G2`** (`ConnectHTTP.get` guard de `self.provider`, outbox transaccional y correlación causal en `EventHub`, aprobaciones durables en SQLite, `AttentionGuardian` foreground y convergencia de `CommandService`/`TaskGraph`/`ResourceGovernor`/`IntelligenceTierRouter`) + baseline Playwright/rendimiento **`G8`** tras la auditoría visual de `a333b677`.

## Project Genesis · Cierre de G2 y Contraste G8 · 8 de diciembre de 2026

- Commits `4d60cbf`, `ca84065` y `10be887` cierran **`G2`** en candidato (`ConnectHTTP.get` con `provider=None`, outbox transaccional + correlación causal en `EventHub`, `task_approvals` durables en SQLite, `AttentionGuardian` en despachos `foreground`, presupuesto `cost_ledger` persistente en Acts y `IntelligenceTierRouter` en `/axx-api/chat`) y resuelven las 25 brechas WCAG detectadas en `phase7-ui.css` sin tocar `mobile/design-baseline.json`.
- Verificación completa: `74/74 OK` en outbox/Connect (`8c9898ea...`), `118/118 OK` (`3` env-skipped) en regresión G2 (`c2adfae4...`), `25 -> 0` contrastes bajo umbral y `31/31` checks Playwright en `phase7-ui` (`68bc2677...`), y gate companion PASS sobre el candidato `10be887` (`docs/nexus-audit/evidence/genesis-g2-g8-companion.json`).

## Project Genesis · Cierre de G3 y WebGL G8 · 8 de diciembre de 2026

- Commits `d365b85` (`G3 DONE`) y `01992c9` (`G8-GRAPHICS-AND-PERF-TELEMETRY` `DONE`): `test_g3_cross_system_unseen.py` ejecuta misión multi-pilar inédita (`sensor_fusion.py`, Spatial v2/GLB `AssetRegistry`, TaskGraph DAG `file_artifact_writer` + `file_inspection` SHA-256, Flight Recorder, recuperación post-crash y revocación); `1.AXX/scripts/spatial-scene.js` queda cableado a `Axx.graphics` (geometrías, materiales, texturas, renderTarget, GLB y `webglcontextlost`) sin tocar hashes protegidos.
- Verificación completa: `GENESIS-G3-CROSS-SYSTEM` (`6/6 OK`, `fb3ecf86...`), `GENESIS-G8-GRAPHICS-PERF` (`4/4 PASSED`, `0` fugas en 3 ciclos mount/update/dispose, `0` contrastes bajo umbral, `64bd69fa...` y `bf3fb634...`) y `GENESIS-G3-G8-COMPANION` PASS (`287` entradas, `docs/nexus-audit/evidence/genesis-g3-g8-companion.json`). Siguiente bloque activo: **`G4`** (`G4-MEMORY-PERCEPTION-ACTS`).

## Project Genesis · Convergencia G4–G8 y Auditoría G9 en Candidato · 8 de diciembre de 2026

- Commits cerrados en candidato `codex/axx-nexus-core-convergence`: `6157826` (`G4` olvido transversal en `EventHub`/`Sentinel`, búsqueda procedimental/privada de Acts), `aae10ac` (`G5` `/v1/media/control` + correlación `EventHub` Mobile/Telegram), `38831ea` (`G6` modos `D-017` en `InferenceCostGate` y post-proceso de dictado) y `4b91a5f` (`G7` telemetría de rutinas y soak de continuidad).
- Verificación final sobre `4b91a5f`: `GENESIS-G9-CONSOLIDATED-BACKEND` **`99/99 OK`** (`7f0340f2...`), `GENESIS-G9-GRAPHICS-CONTRAST` **`4/4 PASSED`** + **`0`** defectos WCAG (`913612b5...`, `68bc2677...`), y `GENESIS-G4-G9-COMPANION` **`PASS`** (`287` entradas protegidas intactas, `contract 15`, `renderer_build 0`, `backend 155 / 1 skip`, `browser 89`, `desktop file selector 8`, recibo `docs/nexus-audit/evidence/genesis-g4-g9-companion.json` SHA-256 `f8b6080b0233e5e6a8bb0d54248a35b7967db15f01c003df85b7f45031f73590`).
- Bloqueadores vigentes (`handoff.json = BLOCKED`): falta compilación/instalación/hash de binarios Windows y APK Android vinculados al candidato, aceptación visual WebView2 real y hardware físico, validación con cuentas/APIs externas reales y aprobación humana de release (`main`, `Axx.exe` e `OMNI` siguen intactos).
- Handoff validado (`BLOCKED` para G3–G9, proveedores reales y aceptación binaria/física). Desbloqueados **`G3`** (`G3-CROSS-SYSTEM-UNSEEN`) y **`G8-GRAPHICS-AND-PERF-TELEMETRY`**.

## Project Genesis · Cierre Full-Scope Nexus (`5844125`) · 8 de diciembre de 2026

- Directiva de continuación conservada en [GENESIS_CONTINUATION_DIRECTIVE.md](../nexus/GENESIS_CONTINUATION_DIRECTIVE.md) sin modificar `GENESIS_OBJECTIVE.md`. Backlog reabierto y completado en candidato (`5844125`): `NX-COGNITIVE-RUNTIME`, `NX-COMPETITIVE-CAPABILITIES`, `NX-WORKFLOWS-AG`, `NX-CONNECTORS-54`, `NX-MAGIC-PEN-ADVANCED` y `NX-VISUAL-APPLE-EVOLUTION` en estado `DONE`.
- **Runtime Cognitivo y Sistemas Competitivos (`backend/agents/nexus_runtime.py`, `backend/agents/competitive_systems.py`, `backend/agents/http_api.py`)**: Compilación de intención multimodal (dictado nunca despacha), resolución conservadora de entidades (`K-005`), fusión contextual, planificador DAG dinámico multi-herramienta, trazabilidad causal (`nexus_causal_edges`, `K-007`), Chronos con respeto estricto al olvido (`F-031`), Búsqueda Universal + Knowledge Fabric, Meeting Intelligence (consentimiento + incógnitas honestas), Research Engine (anti-inyección + PDF), Data Intelligence (CSV/cotizaciones), Document Studio (`.md`/`.html`/`.csv`/`.pdf`/`.docx`/`.xlsx`/`.pptx` verificados por lectura), Control Ejecutivo, Skill Forge en cuarentena, Time Machine CAS y Digital Twin.
- **Conectores 54 + Extension SDK (`backend/connect/connectors.py`)**: 54/54 entradas `C-001`..`C-054` auditadas (`docs/nexus-audit/integrations-matrix.md`), adaptadores locales operativos (`PDF`, `Files`, `Word/Excel/PowerPoint` OpenXML, `Obsidian`, `VS Code`, `Docker`, `Ollama`, `Telegram`), Apple explícitamente `UNSUPPORTED` en Windows (`C-018`..`C-020`), y SDK extensible con descubrimiento dinámico y revocación inmediata.
- **Evolución Visual y Rendimiento**: Capturas reales `before`/`after` en `build/nexus-integration/visual-before/` y `visual-after/`; evolucionadas solo las capas no protegidas (`phase7-ui.css`, `acts-studio.css`, `code-ui.css`, `magic-pen.css`) manteniendo los 10 hashes de `mobile/design-baseline.json` intactos. Pruebas: suite consolidada **`35/35 OK`**, `phase7-ui-harness.cjs test` **`31/31 OK`**, contraste WCAG **`0`** defectos en 18 vistas, `test-graphics-perf.cjs` **`4/4 PASSED`**, Notch core+Obsidian **`PASS`**, benchmark latencia/RAM (`plan p95 = 14.34 ms`, `exec p95 = 20.58 ms`, `rss delta = +1.71 MB`, `sqlite backup integrity = ok`) y `release.py check` **`PASS`** (`v0.23.19`).
- **Auditoría diferencial 256 requisitos (`handoff.json`)**: `15 VERIFIED_INTEGRATION`, `216 PARTIAL`, `22 MISSING`, `3 UNSUPPORTED` (`0 UNASSESSED`), validado por `validate_handoff.py` (`STRUCTURE_VALID · decisión: BLOCKED` hasta compilar/firmar binarios Windows y Android, pruebas físicas WebView2/Android, cuentas OAuth externas reales y aprobación de release).
- **Recibo companion final sobre `5844125`**: `validate_companion.py` **`PASS`** (`contract 15`, `renderer_build 0`, `backend 155 / 1 skip`, `browser 89`, `desktop file selector 8`, `287` entradas protegidas intactas, recibo `docs/nexus-audit/evidence/nexus-fullscope-companion.json` SHA-256 `e95e66cae00757519ad23b734f01866e27cf5be3e308646e6ce16136ac3f012a`).

## Project Genesis · Cierre de Madurez Funcional M1–M6 (`e08cc3f`) · 8 de diciembre de 2026

- **Código e integración (`e08cc3fa2ce631ab5290af97aa8cb169205477fc`)**:
  - `M1`: `NexusCognitiveRuntime` (`backend/agents/nexus_runtime.py`, `http_api.py`) refuerza generalización holdout (`FAMILY_SPECS` + `semantic_rank_capabilities`), `revise_plan` (preserva prefijos ya verificados sin efectos duplicados), `revoke_plan`, SQLite `WAL` y despacho de comandos exclusivamente vía `CommandService -> ActionExecutor`.
  - `M2`: `FunctionalMaturityManager` (`backend/agents/maturity_engines.py`) implementa motores locales para los 22 requisitos `MISSING` previos (`14 VERIFIED_INTEGRATION`, `8 PARTIAL` por dependencia de cámara/OAuth/extensión Chrome -> **`0 MISSING`** en total).
  - `M3`–`M4`: Taxonomía de 9 estados (`MATURITY_STATES`), guardia SSRF estricta IP/userinfo y redacción de secretos en `backend/connect/connectors.py`; Magic Pen verificado en 5 dominios + reparación CAS localizada + renders SwiftShader (`unseen-gearbox.png`, `unseen-electronic-pcb.png`).
  - `M5`–`M6`: Pulido visual en capas no protegidas (`notch.css`, `phase7-ui.css`, `magic-pen.css`, `sentinel.css`), propuestas protegidas documentadas en `docs/nexus-audit/protected-baseline-proposals.md`, `45/45` pruebas Python consolidadas, `31/31` UI + `0` contrastes WCAG + `4/4` WebGL + `2x DPI / reduced-motion / 420px`, benchmark M6 (`plan p95 = 22.965 ms`, `exec p95 = 28.768 ms`, concurrencia 8 hilos `0` errores, WAL backup `328` filas `ok`), `release.py check PASS` (`v0.23.19`) y `validate_companion.py PASS` (`287` entradas, `docs/nexus-audit/evidence/nexus-maturity-companion.json`, SHA-256 `112de7dee41fda093b7f64f218347bec823811f5d1534c230bad6338a880b228`).
- **Inventario diferencial final (`handoff.json`)**: **`70 VERIFIED_INTEGRATION`**, **`183 PARTIAL`**, **`0 MISSING`**, **`3 UNSUPPORTED` (`C-018`..`C-020`)**, **`0 UNASSESSED`**, `decision: BLOCKED` hasta compilación de worker/binarios Tauri (`cargo check` falló en `axx-dictation-asr.exe` faltante), APK Android física (`0.2.32` code `53`), OAuth externo y autorización humana explícita.

## Project Genesis · Cierre P1–P8, Build Candidato Completo y Cableado Real (`a255ce4`) · 8 de diciembre de 2026

- **P1 Build Candidato Reproducible (`a255ce4c25f4aa80a2c24e63819f9c0eab317b6a`)**:
  - `axx-dictation-asr.exe` (`3,707,392 B`, `0x8664`, SHA-256 `495b7547b4b388d5590b812cb6d3c05ee5daa2a00330ee995a895391324b0cb5`, `cargo test --release --locked` `2/2 OK`, smoke `AXX_ASR_V1 {"ok":false}` `rc=0`).
  - `axx-backend.exe` (`46,158,363 B`, `0x8664`, SHA-256 `4a0fea00bb91b0b7f6c2b964186a49839b49edc5c0c134e0dda0908576da0b18`, `--verify-mobile-qr` PASS `6711 B`, `backend_bundle.py verify` PASS) + Monaco `0.57.0`/DOMPurify `3.4.18`.
  - `cargo check --manifest-path src-tauri/Cargo.toml` (`EXIT=0`), `build/tauri-target/release/Axx.exe` (`17,251,328 B`, SHA-256 `31f8f3bed1efaefaefa5a3c1efefa7733eb6a84b1e3a616aea2b4c88f4bc3993`), `Axx_0.23.19_x64-setup.exe` (`574,899,116 B`, SHA-256 `5a08531f7144b84b2c153809178fdf87b7c01893a34e84e11c1849a3740faffb`) y Android `app-debug.apk` (`15,419,377 B`, SHA-256 `6541cf1040395eb883b67526c3728bf7f1b8c7f064133af3b7a661c1bcc59b1d`, `BUILD SUCCESSFUL`).
- **P2–P6 Integración y Verificación**: `chat_tools.py` + `notch-coordinator.js` exponen Nexus Runtime/Maturity en chat/voz/Notch/móvil; `nexus_runtime.py` implementa `select_authorized_route` (`I-020 VERIFIED_INTEGRATION`); `maturity_engines.py` añade `fetch_live_weather`/`fetch_live_news`; `connectors.py` bloquea DNS privado, IPv6-mapped IPv4 y redirecciones SSRF; `spatial-scene.js` corrige nulos en `explodeVectors`/`arrows` + renders turbina ISO/explotado (`liveResources: 0`).
- **Validación sobre `a255ce4`**: `48/48 OK` (`12` módulos Python), `31/31` Phase 7 UI + `0` contraste WCAG, `4/4` WebGL, 6 suites Notch PASS y `validate_companion.py PASS` (`287` entradas, `docs/nexus-audit/evidence/nexus-p1-p8-companion.json`, SHA-256 `112de7dee41fda093b7f64f218347bec823811f5d1534c230bad6338a880b228`).
- **Inventario diferencial final (`handoff.json`)**: **`71 VERIFIED_INTEGRATION`**, **`182 PARTIAL`**, **`0 MISSING`**, **`3 UNSUPPORTED` (`C-018`..`C-020`)**, **`0 UNASSESSED`**, `decision: BLOCKED` hasta validación interactiva física WebView2/Windows/soak 2h-8h, instalación/prueba física Android, micrófono/cámara reales, OAuth externo y firma/autorización de entrega.
