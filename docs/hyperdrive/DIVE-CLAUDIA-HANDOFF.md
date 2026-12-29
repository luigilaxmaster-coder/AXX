# DIVE — handoff para Claudia

**Checkpoint:** 2026-12-28
**Branch/source commit:** codex/axx-dive-integration @ 999f43e0c359d1e5cff7d96c8776237ed2935e59 (exit-path fix; 50d0112a remains its integrated DIVE base).
**Base:** 3dcf546f1ff2623738a9dcc92fe68d7a19b1dc1b, descendiente del checkpoint 6ee1d2615470079acdd8fc3977899ddac0fedbba.
**Estado de fuente:** fix de salida y release notes committed; checkpoint de documentación en curso; push del branch pendiente.
**Build:** el candidato 50d0112a pasó antes del fix de salida y quedó superseded. Se requiere rebuild limpio para 999f43e0 antes de instalar.
**Companion:** receipt anterior PASS para 50d0112a (302 inputs; 16 contract, 156 backend/1 skipped, 90 browser, 8 selector); validar de nuevo contra la fuente final después del fix.
**Ollama Cloud:** catálogo HTTP 200 con 30 modelos; tres chat POST dieron HTTP 401, cero casos evaluados y cero tokens. No se cambió modelo ni fallback.
**Android:** instalación local debug 0.2.37/code 58 PASS en el nuevo SM-S906U; firma/hash coinciden y MainActivity quedó foreground/focused. Sin captura visual, pairing, permisos, voz ni acciones. **Desktop:** 0.30.1/PID 28320 terminó con autorización; rebuild/Companion e instalación 0.39.1 pendientes.

## Preservación y Git

- El branch codex/axx-dive-integration contiene los commits de código 29d08afb, 1641982b y 50d0112a. Push solicitado al branch; main no se modifica.
- Se preservó el checkout raíz C:/Users/luigi/Desktop/axx2, branch codex/magic-pen-vie, con sus cambios locales 0.23.10.
- Los worktrees activos Claude 0.40 se preservaron limpios: system HEAD 5748e05a25aa071abc27949dfbd131dcd94f93e2; apps HEAD c74bb590590374ee4d6842e7ad867f919a28b64d. Los deltas se reconciliaron selectivamente en el branch aislado y sus worktrees originales no se editaron.
- El worktree antiguo Skyline conserva sus cambios locales.
- AXX 0.30.1 no cerró con “Salir de Axx” ni desde bandeja ni desde Ajustes. Con autorización expresa del propietario se terminó el PID 28320 y su árbol de procesos; la comprobación posterior encontró cero procesos Axx. El instalador nuevo aún no se ha ejecutado. Android 0.2.37/code 58 está instalado en el teléfono nuevo como build debug local.
- El swarm de 20 especialistas ejecutó implementación, pruebas, medición e integración en cuatro equipos; solo una misión fue auditoría read-only. Misión y resultados: docs/hyperdrive/DIVE-SWARM-ROSTER.md.
- Android conserva su versión independiente 0.2.37/code 58. Build debug, 23 unit tests, lint, firma/hash e instalación PASS; foreground activity/focus PASS tras desbloqueo. Pairing, audio, acciones, concurrencia y recuperación no aceptados.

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
- Salida nativa: bandeja y Ajustes comparten `request_application_exit`, marcan `quitting` y solicitan `app.exit` sin esperar una consulta síncrona del monitor. El guardado de posición sigue en el worker con debounce y en el cierre ordinario.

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
| Android build/install en teléfono nuevo | build/dive/android-new-device/android-install-receipt.json y foreground-check.json | PASS local debug: 23 tests, lint, hash/firma coinciden, MainActivity foreground/focused; screenshot y aceptación de funciones pendientes |
| Rust desktop después del fix de salida | `cargo test --release --locked --manifest-path src-tauri\Cargo.toml --lib` | 35 passed, 0 failed, 2 ignored; incluye compile release |
| Build previo | build/dive/release-final-50d0112a/build-result.json | PASS histórico; superseded por 999f43e0, no instalar ese artefacto |
| Build 999f43e0 / Companion final | Pendiente | Rebuild y receipt Companion requeridos antes de instalación |
| Windows instalado/físico | Sin receipt final | PID antiguo cerrado con autorización; 0.39.1 nuevo no instalado; voz/acciones/concurrencia/recuperación no aceptadas |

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
5. El PID 28320 y su árbol ya fueron terminados con autorización; no queda proceso Axx. La fuente `999f43e0` cambia la ruta de salida para no esperar la consulta del monitor. Falta rebuild exacto y Companion antes de instalar 0.39.1; publicación sigue bloqueada por Ollama 401 y aceptación física incompleta.

## Primera acción exacta de Claudia

No repetir suites enfocadas, benchmark, APK build/lint ni pruebas Rust: sus recibos están arriba. El cambio de salida invalida el instalador anterior y su Companion receipt; ejecuta primero el build documentado y Companion contra el commit actual, luego la instalación verificada:

    powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1 -PythonExecutable build/dive/python-env/locked-install/Scripts/python.exe -PythonDependencyLock build/dive/python-env/windows-python312.lock.txt -PythonInstallReport build/dive/python-env/locked-install-report.json -CargoTargetDirectory build/dive/cargo-target -WorkerTargetDirectory build/dive/worker-target -SkipBackend -EvidenceDirectory build/dive/release-final-999f43e0
    python scripts/validate_companion.py --output build/dive/final-999f43e0/companion-validation.json
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-verified-windows.ps1 -BuildResult build/dive/release-final-999f43e0/build-result.json -EvidenceDirectory build/dive/release-final-999f43e0

Si vuelve HTTP 401, detener evaluación sin cambiar el routing. El PID antiguo está ausente; el instalador debe pasar sus checks de Defender/hash/runtime. Después repetir no-interferencia en condiciones atribuibles y coordinar aceptación física. No publicar hasta que proveedor, Defender y aceptación instalada/física estén verificados.
