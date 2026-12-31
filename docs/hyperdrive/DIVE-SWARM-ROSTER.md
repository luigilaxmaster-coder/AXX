# DIVE — swarm roster y resultados

Este registro distingue auditoría de implementación. La plataforma limitó la ejecución a tres especialistas simultáneos más el coordinador; las 20 misiones se ejecutaron por olas. De los 20 especialistas únicos, solo el workstream Windows grounding fue auditoría de solo lectura. Las demás misiones implementaron código, pruebas, medición o handoff. Resultados de fuente/fixture no se etiquetan como aceptación física.

Los conteos por especialista son resultados de implementación, pruebas o medición. Después de integrar 0.40, la corrida enfocada de apps pasó 113 tests + 1.657 subtests y la suite combinada de controles/sistema pasó 166 tests + 1.791 subtests. Se solapan y no deben sumarse; no existe un recibo bruto agregado de esas corridas.

| # | Equipo | Especialista | Tipo | Misión y resultado |
|---:|---|---|---|---|
| 1 | UI/Notch | delivery_evidence_audit | Worker, con auditoría inicial | Corrigió el lifecycle del pill Música: visible en home, oculto cuando está abierto el composer chat, restaurado al cerrar. node test-notch-ui.cjs PASS. |
| 2 | LIVE/medición | live_interruptions_audit | Worker, con auditoría inicial | Añadió reflex_resolution_ms y barge_in_signal_ms con semántica de etapa y gate de muestras; pruebas de LIVE PASS. La métrica de barge-in mide señal del servidor, no supresión acústica. |
| 3 | Windows/grounding | windows_grounding_audit | Auditor read-only | Identificó cierre sin token, cierre de pestañas sin browser-family, gaps de inventario/latencia y generalización parcial. No editó código; hallazgos pasaron a #4, #5, #6 y #8. |
| 4 | Windows/identidad | close_identity_patch | Worker | Cierre requiere process-start observado; título se compara si disponible; no samplea proceso nuevo; preserva WM_CLOSE. ApplicationTool forwardea identidad. 115 tests +117 subtests PASS. |
| 5 | Windows/performance | windows_latency_bench | Worker/benchmark | Añadió probe seguro de inventario, Get-StartApps, PowerShell y UIA con p50/p95/p99 sin identidad ni contenido de controles. Pruebas pasaron; mediciones finales en build/dive/final-50d0112a/windows-latency-stage.json. p99 de n<100 es diagnóstico. |
| 6 | Browser/seguridad | browser_tab_guard | Worker | close_tabs exige proceso browser allowlisted, HWND/PID/start token vigente antes de cada Ctrl+W; mantiene aprobación y deja una pestaña abierta. 20 tests +64 subtests PASS. |
| 7 | LIVE/cancelación | barge_correction_fence | Worker | Corrección explícita parcial cancela temprano; backchannel ambiguo no cancela; recibos tardíos y cancel_unconfirmed se preservan. 50 tests +37 subtests PASS. |
| 8 | Apps desconocidas | unknown_app_launch | Worker de pruebas | La ruta segura única por nombre normalizado/AppID ya existía; agregó pruebas de nombre, AppID, ambigüedad, ausencia y no despacho de texto shell. 28 tests +63 subtests PASS; runtime no requirió cambio. |
| 9 | Inventario Windows | inventory_nonblocking | Worker | Un miss con cache stale ya no bloquea la conversación durante el Get-StartApps síncrono; programa refresh deduplicado en background y preserva refresh explícito. 10 tests +5 subtests PASS. |
| 10 | Cursor/grounding | cursor_telemetry_ui | Worker | Endureció validación de event ID y añadió browser test para cursor virtual working/verified sobre coordenadas observadas, rechazo de evento inválido y limpieza al cerrar. test-virtual-cursors.cjs PASS. No mueve cursor físico. |
| 11 | Audio/streaming | streamed_audio_cancel | Worker | Cancelar limpia lease/pending de su propio stream e ignora PCM tardío sin alterar stream nuevo. test-custom-speech-cancel-race.cjs y test-custom-speech.cjs PASS; no prueba acústica. |
| 12 | Acts/Spaces | acts_space_isolation | Worker | cursor_binding exige sesión única, run, fencing, state/lease y Space READY; cursor de host/otro Space no se mezcla. Dos Spaces/Acts probados; 19 tests PASS. |
| 13 | Guardian | guardian_scope_tests | Worker | Broker conserva project/workspace/Space/Act solo desde target_identity confiable; app launch no pierde scope; revoke-before-dispatch y sensitive ASK probados. 40 tests +6 subtests PASS. |
| 14 | Ollama Cloud | ollama_auth_gate | Worker | 401/403 dan BLOCKED_PROVIDER_AUTH y no provocan fallback automático a AX Connect/local/Gemini; REFLEX local se conserva. 22 tests +8 subtests PASS; cero solicitudes reales. |
| 15 | Setup/voz | one_touch_setup | Worker | Mic readiness exige etiqueta activa de dispositivo; AEC por sí solo no marca ready; sin mic muestra NEEDS_ACTION. 15 tests PASS; no llamada cloud ni cambio de credenciales. |
| 16 | Nexus/Action Learning | nexus_learning_gates | Worker | Reuso/promoción exige efecto verificado y revalidación aprobada; rollback usa versión actual, CAS y evidencia sin despacho de comandos. 23 tests +2 subtests PASS. |
| 17 | Scope/Live | auth_scope_context | Worker | Filtró target_identity de REFLEX a campos observados, evitando scope spoof por inputs del modelo; Act usa grant/account fingerprint y Space lease/fence. 4 focused tests, simplicity 28 y Live orders 15 +1.600 subtests PASS. LiveSession sigue conversation-scoped por falta de IDs Act/Space. |
| 18 | Apps AI | antigravity_app_aliases | Worker | Añadió aliases Antigravity/Codex/Claude Code; resuelve AppID observado y abstiene con ausencia/ambigüedad; no usa shell. 28 tests +59 subtests PASS. |
| 19 | Windows/native-evidence | native_noninterference_fix | Worker de instrumentación | Añadió fase por operación, idle y LastInputInfo más clasificador. 4 classifier tests PASS. Ejecución nativa quedó INCONCLUSIVE: 0 foco, 214 puntero, 214 LastInputInfo; no hay atribución suficiente para PASS. |
| 20 | Delivery/handoff | dive_handoff_docs | Worker documental | Actualizó PROJECT_DIVE, PROJECT_INFINITY, DIVE-CLAUDIA-HANDOFF, handoff.json y este roster usando commit/evidencia final; no modificó source ni receipts. |

## Re-engagement de especialistas existentes

No añade identidades al conteo de 20; son follow-ups en la misma rama de misiones:

- live_interruptions_audit: corrigió fixtures de test_speech_text.py para preservar kwargs/creationflags; 25 tests PASS; ASR de producción no cambió.
- windows_latency_bench: endureció test de privacidad con HWND/PID centinela únicos y comprobación de claves exactas; 7 tests PASS. El probe nativo conserva output anonimizado.

## Integración 0.40 ejecutada después de la primera ronda

- Apps: se integró el delta de controles nombrados, readback de estado, cambios de checkbox, escritura verificada y envío explícito. Commit 1641982b; suite enfocada PASS (113 tests, 1.657 subtests).
- Sistema: se integraron controles exactos de volumen/brillo, radios, bloqueo, energía, Settings y pestañas. Se preservaron aprobaciones explícitas para acciones sensibles. Commit 50d0112a; suite combinada PASS (166 tests, 1.791 subtests, con solapamiento de apps).
- Los worktrees Claude de origen no se editaron. La comparación de origen fue una misión; la integración, corrección y validación produjeron cambios y commits en el branch DIVE.

## Cuatro equipos de trabajo

- **LIVE y audio:** #2, #7, #11, #14, #15. Métricas, cancelación, reproducción incremental, guard de proveedor y readiness.
- **Windows, apps y grounding:** #3, #4, #5, #6, #8, #9, #18, #19. Identidad, pestañas, inventario, aliases y evidencia nativa.
- **Acts, Spaces, Guardian y Nexus:** #12, #13, #16, #17. Leases, scope trusted, evaluación y rollback.
- **UI y entrega:** #1, #10, #20. Composer, cursor virtual basado en eventos y handoff.

## Evidencia global y límites

- Apps 0.40: 113 tests + 1.657 subtests PASS. Controles/sistema: 166 tests + 1.791 subtests PASS; se solapan, no sumar.
- Companion final: build/dive/final-50d0112a/companion-validation.json PASS, validado por validate_receipt con 302 inputs y cuatro pasos; 16 contract, 156 backend (1 skipped), 90 browser y 8 file selector.
- Native Windows latency stage probe: cache 0.001/0.002/0.005 ms; Get-StartApps 1071.975/1127.518/1127.518 ms; PowerShell 181.264/201.178/201.178 ms; UIA warm 111.319/139.500/146.016 ms; first UIA+startup 1000.640 ms. n<100 p99 diagnóstico.
- Native no-interference: INCONCLUSIVE, no PASS.
- Model chat: Ollama Cloud HTTP 401; cero casos evaluados y cero tokens.
- Final build: PASS para 50d0112a, source tree clean, siete pasos exit 0. NSIS 507321887 bytes, SHA-256 C4768EC6E0DBC77E087825FE1F16E6F86ED4E0C5A91D8183707EF0AAB9C802A0. No installation/publication; physical voice/actions/concurrency not accepted.
