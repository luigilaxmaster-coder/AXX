# DIVE — handoff para Claudia

**Checkpoint:** 2026-12-28
**Branch/source commit:** codex/axx-dive-integration @ 50d0112a077ff3ecbceeb56d335c6d3da4f28be7.
**Base:** 3dcf546f1ff2623738a9dcc92fe68d7a19b1dc1b, descendiente del checkpoint 6ee1d2615470079acdd8fc3977899ddac0fedbba.
**Estado de fuente:** código integrado, commit local limpio; push del branch pendiente.
**Build final:** PASS para 50d0112a; build/dive/release-final-50d0112a/build-result.json registra source_tree_clean=true y 7/7 pasos exit 0. NSIS 507,321,887 bytes, SHA-256 C4768EC6E0DBC77E087825FE1F16E6F86ED4E0C5A91D8183707EF0AAB9C802A0. Axx.exe 19,632,640 bytes, SHA-256 01E98CD18A14AA8B4F2454CC8754ACE926C0A52556001DF22F9C80769ABAB278.
**Companion:** PASS y receipt validator PASS; build/dive/final-50d0112a/companion-validation.json, 302 inputs, cuatro etapas. 16 contract, 156 backend (1 skipped), 90 browser y 8 selector.
**Ollama Cloud:** catálogo HTTP 200 con 30 modelos; tres chat POST dieron HTTP 401, cero casos evaluados y cero tokens. No se cambió modelo ni fallback.
**Aceptación física:** pendiente. La última prueba de no interferencia sigue INCONCLUSIVE y no se repitió después de integrar 0.40. Voz, acciones, concurrencia y recuperación física no aceptadas.

## Preservación y Git

- El branch codex/axx-dive-integration contiene los commits de código 29d08afb, 1641982b y 50d0112a. Push solicitado al branch; main no se modifica.
- Se preservó el checkout raíz C:/Users/luigi/Desktop/axx2, branch codex/magic-pen-vie, con sus cambios locales 0.23.10.
- Los worktrees activos Claude 0.40 se preservaron limpios: system HEAD 5748e05a25aa071abc27949dfbd131dcd94f93e2; apps HEAD c74bb590590374ee4d6842e7ad867f919a28b64d. Los deltas se reconciliaron selectivamente en el branch aislado y sus worktrees originales no se editaron.
- El worktree antiguo Skyline conserva sus cambios locales.
- AXX instalada permanece en 0.30.1, última versión observada. 0.39.1 no se instaló ni publicó.
- El swarm de 20 especialistas ejecutó implementación, pruebas, medición e integración en cuatro equipos; solo una misión fue auditoría read-only. Misión y resultados: docs/hyperdrive/DIVE-SWARM-ROSTER.md.
- La versión Android continúa independiente; Companion pasó, pero no hay instalación ni aceptación física Android/desktop en esta entrega.

## Cambios implementados

- LIVE: métricas reflex_resolution_ms y barge_in_signal_ms; corrección explícita parcial puede cancelar temprano sin cancelar backchannels ambiguos.
- Audio: al cancelar se limpian el lease y los chunks tardíos del stream cancelado, sin afectar la respuesta nueva.
- Windows: inventario stale se actualiza sin bloquear; app desconocida resuelve solo por nombre normalizado o AppID único observado; aliases Antigravity/Codex/Claude Code; cierre requiere process-start token observado; cierre de pestañas valida familia browser e identidad antes de cada Ctrl+W.
- Reconciliación 0.40 de apps: encontrar/pulsar controles nombrados, leer estado y verificar cambios de checkbox, escritura/append con readback y Enter solo para acción explícita de envío.
- Reconciliación 0.40 de sistema: volumen/brillo exactos, radios, lock, energía, páginas de Settings y varias pestañas. Radio-off, shutdown/restart/sleep y acciones sensibles mantienen aprobación explícita del propietario, incluso en misiones/model-origin/unrestricted contexts.
- UI: el pill Música de Notch se oculta con el composer de chat abierto y vuelve al cerrarlo.
- Grounding/cursor: cursor virtual se publica solo para un event ID real correlacionado; Space requiere sesión, run, fencing token y lease vigente. No acredita movimiento físico.
- Guardian conserva scope confiable y revocación. Acts/Spaces conservan grants y leases propios; LiveSession sigue conversation-scoped porque no contiene IDs de Act/Space.
- Ollama 401/403 queda como bloqueo explícito; no cambia automáticamente a AX Connect, Gemini ni modelos locales.
- Mic readiness requiere etiqueta activa de dispositivo; AEC por sí solo no marca ready.
- Nexus exige efecto verificado, revalidación y permiso; rollback conserva evidencia y usa CAS.

## Evidencia final

| Gate | Evidencia | Estado |
|---|---|---|
| Suite de apps después de delta 0.40 | Corrida enfocada | 113 tests + 1.657 subtests PASS |
| Suite combinada de controles y sistema | Corrida enfocada; comparte pruebas con la suite de apps | 166 tests + 1.791 subtests PASS; no sumar los conteos |
| Companion | build/dive/final-50d0112a/companion-validation.json; 302 inputs | PASS: contrato 16, backend 156 (1 omitida), browser 90, selector 8 |
| Notch Música | node 1.AXX/scripts/notch/test-notch-ui.cjs | PASS source/browser |
| Cursor virtual | node 1.AXX/scripts/workspaces/test-virtual-cursors.cjs | PASS source/browser; no cursor físico |
| TTS cancel race | node 1.AXX/scripts/test-custom-speech-cancel-race.cjs y test-custom-speech.cjs | PASS source/browser; no acústica |
| LIVE benchmark | build/dive/final-50d0112a/live-benchmark/BENCH_NATIVE_LIVE.json | PASS source/fixture, 30×12 escenarios, 7/7 robustness |
| Windows latency | build/dive/final-50d0112a/windows-latency-stage.json | Probe local read-only: 30 cache, 30 UIA, 10 refresh, 10 PowerShell |
| Ollama Cloud | catálogo 30 modelos; 3 chat POST | GET 200, chat 401, cero casos evaluados |
| No interferencia | build/unified-native/receipt.json, corrida anterior a integración 0.40 | INCONCLUSIVE: foco 0, puntero 214, LastInputInfo 214 |
| Build | build/dive/release-final-50d0112a/build-result.json | PASS; source 50d0112a; árbol limpio; 7/7 pasos exit 0; no instalación ni publicación |
| Instalado/físico | Sin receipt final | micrófono, altavoces, barge-in físico, acciones, Acts/Spaces, recuperación y Companion Android no aceptados |

Latencias nativas por etapa, Windows 11 / Python 3.12.10:

| Etapa | n | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| Inventario cache hit | 30 | 0.001 | 0.002 | 0.005 |
| Get-StartApps fresco | 10 | 1071.975 | 1127.518 | 1127.518 |
| Proceso PowerShell fijo | 10 | 181.264 | 201.178 | 201.178 |
| UIA inspect warm | 30 | 111.319 | 139.500 | 146.016 |
| Primer UIA inspect, incluido startup | 1 | 1000.640 | — | — |

Con menos de 100 muestras, p99 es diagnóstico de cola. La primera UIA incluye startup. El benchmark LIVE fuente/fixture registra open_app Hybrid p50/p95/p99 7.786/13.471/14.520 ms con 30 muestras. No mide ASR, red/modelo, latencia end-to-end, acción nativa ni primera voz. Los objetivos <100 ms feedback, <50 ms REFLEX, <150 ms barge-in, <500 ms acción simple y <1.5 s primera voz no tienen aceptación física.

## Bloqueos

1. Ollama Cloud chat devuelve HTTP 401. El propietario debe reautenticar desde Ajustes; no copiar credenciales a logs ni cambiar el routing para ocultar el bloqueo.
2. La corrida nativa de no interferencia es INCONCLUSIVE y precede a los últimos deltas 0.40; requiere una corrida atribuible.
3. Falta aceptación instalada/física de micrófono, altavoces, barge-in, acciones, Acts/Spaces y recuperación.
4. CUA externo/grounding calibrado no tiene recibo de aceptación.
5. No instalar ni publicar hasta pasar esos gates, revisar Defender de nuevo y mantener aprobación del propietario. El build y Companion no sustituyen aceptación instalada/física.

## Primera acción exacta de Claudia

No repetir suites, Companion, benchmark ni build: la evidencia final de fuente 50d0112a está arriba. Primero confirmar el push del branch codex/axx-dive-integration. El siguiente paso que depende del propietario es reautenticar Ollama Cloud dentro de Ajustes. Solo después de confirmar conexión, ejecutar:

    python scripts/run_model_arena_v2.py --catalog-only --models deepseek-v4.1-flash:1214,kimi-k2.7-code --max-models 2 --output build/dive/model-catalog-final.json
    python scripts/run_model_arena_v2.py --suites dev --cases T01,T03,T16 --models deepseek-v4.1-flash:1214,kimi-k2.7-code --max-models 2 --timeout 30 --output build/dive/model-arena-ollama-cloud-final.json

Si vuelve HTTP 401, detener evaluación sin cambiar el routing. Después, repetir no-interferencia en condiciones atribuibles y coordinar aceptación instalada/física. No instalar ni publicar hasta pasar gates y volver a validar Defender.
