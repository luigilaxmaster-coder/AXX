# DIVE — handoff para Claudia

**Base de integración:** `3dcf546f1ff2623738a9dcc92fe68d7a19b1dc1b` (descendiente de `6ee1d2615470079acdd8fc3977899ddac0fedbba`).

**Commit de integración:** `1fb35ef7` · autor humano configurado · sin push todavía. El HEAD posterior a documentación/checkpoint se registra en `build/dive/handoff.json`.

**Fecha:** 2026-12-28

**Estado:** fuente integrada, batería LIVE/desktop PASS y Companion fuente PASS; proveedor Ollama Cloud responde HTTP 401 a chat. No instalar ni publicar con el gate de proveedor y la aceptación física abiertos.

## Checkpoint Git y preservación

- `6ee1d2615470079acdd8fc3977899ddac0fedbba` es ancestro de `3dcf546f1ff2623738a9dcc92fe68d7a19b1dc1b`; el HEAD es el candidato fuente 0.39.1. El branch nuevo parte de ese HEAD, por lo que no vuelve a aplicar ni duplica el checkpoint.
- `78b8da2054524346f46c7ecaad883e3f452942b8` del worktree antiguo de Skyline también es ancestro de este HEAD. Sus commits ya están en la línea del candidato.
- Worktrees activos Claude 0.40 (`claude/axx-0400-system` y `claude/axx-0400-apps`, HEAD `3dcf546f`) permanecen bloqueados e intactos. Se aplicaron snapshots de lectura a este branch aislado y se resolvieron conflictos sin escribir en ellos.
- Worktree antiguo `C:\Users\luigi\.codex\worktrees\axx-skyline-final\axx2`: HEAD `78b8da20`; se conservan 7 archivos modificados y 2 documentos nuevos sin integrar. No copiarlos a ciegas: incluyen cambios de Spaces/Design Studio y documentación que requieren cotejo con el renderer/baseline vigente. Se preservan allí.
- Checkout raíz `C:\Users\luigi\Desktop\axx2`: rama `codex/magic-pen-vie`, versión 0.23.10, 60 entradas de estado sucio. No se editó ni se limpió. El snapshot de recuperación está en `build/dive/snapshots/2026-12-28T14-30-00Z`; contiene 40 archivos fuente/docs/pruebas seleccionados y registra 182 omitidos principalmente por tamaño/tipo. La copia raíz original es la autoridad para esos cambios omitidos.
- El código, pruebas y documentos principales están committeados en `1fb35ef7`; no hubo push, cambios a `main`, publicación, versiones Android ni configuración Git.

## Cambios presentes en el branch

- Integración combinada de sistema/apps 0.40 en backend de acciones, LIVE y UIA. Los conflictos se resolvieron mediante unión de allowlists; lectura residente UIA sigue limitada a operaciones de lectura.
- Añadidos `backend/actions/windows_system.py` y `backend/tests/test_system_controls.py` para adaptadores de control/estado del sistema. El cierre de ventana valida HWND, PID, nacimiento del proceso y título; envía `WM_CLOSE` a esa ventana y nunca termina el proceso.
- LIVE conserva prioridad REFLEX/cancelación local. Dictado explícito con frase negativa se mantiene como texto literal; una frase negativa sin verbo de dictado no queda ejecutable.
- `run_model_arena.py`, `run_model_arena_v2.py` y `run_dive_ab.py` seleccionan proveedor mediante GET `/models`, sin inferencia-sonda. La arena clasifica 401/403 como bloqueo de autenticación y no como error de calidad. El caso de respuesta fallida mantiene `domain` para que el agregador no aborte.
- `bench_native_live.py` escribe p50/p95/p99 de Hybrid y Native fixture.
- Documentación: `PROJECT-DIVE.md`, este handoff y una nueva cabecera operativa en `PROJECT_INFINITY.md`.
- No se cambió el modelo enrutado, la matriz de reserva, el aspecto 3D, la UI de Magic Pen, Vault, Guardian ni la identidad de permisos.

## Evidencia exacta

| Gate | Evidencia actual | Estado |
|---|---|---|
| LIVE/desktop/control | `python -m pytest -q -p no:cacheprovider backend/tests/test_live_orders.py backend/tests/test_live_effective_routing.py backend/tests/test_live_capture_authority.py backend/tests/test_live_manual_control.py backend/tests/test_uia_resident.py backend/tests/test_desktop_commands.py backend/tests/test_command_sequences.py backend/tests/test_system_controls.py backend/tests/test_model_arena_catalog.py` | **128 passed, 1.724 subtests passed** (236.82 s). |
| LIVE Hybrid vs Native | `build/dive/native-live-benchmark/BENCH_NATIVE_LIVE.json`, 30 × 12 escenarios; 7/7 robustness checks | **PASS source/fixture.** No incluye ASR acústico, proveedor de voz, escritorio instalado ni Gemini. Para `open_app`, Hybrid p50/p95/p99 = 15.078/17.949/23.851 ms; 30 muestras hacen que p99 sea el máximo muestral. |
| Release metadata | `python scripts/release.py check` | **PASS:** source/README 0.39.1. |
| Companion completo | `build/dive/companion-validation.json` | **PASS:** contrato 16, renderer, backend 156 (1 skip), navegador 90 y selector de archivos 8. Advertencia de Pillow `Image.getdata` deprecado; no falló el gate. |
| Ollama Cloud catálogo | `build/dive/model-catalog.json` | GET `/models` PASS; 30 modelos. Candidatos listados: DeepSeek V4.1 Flash, Kimi K2.7 Code, Kimi K3.1 Pro, GLM 5.4 y MiMo V2.6 Pro. Disponibilidad no equivale a permiso de chat. |
| Ollama Cloud chat | `build/dive/model-arena-kimi-k27.json` | **BLOCKED_PROVIDER_AUTH:** 3 respuestas HTTP 401, 0 casos evaluados, 0 tokens de inferencia reportados. No cambiar routing ni volver a enviar hasta corregir autenticación. El resumen fue normalizado offline tras corregir el estado engañoso del runner; no se repitieron llamadas. |
| Defender / instalación actual | consulta local Windows del 2026-12-28 | AMService, Antivirus, RTP, Behavior y IOAV `True`; antigüedad de firma 0 días; 1 registro de amenaza y 0 activos. La app instalada sigue en **0.37.0**. |
| Instalador, prueba nativa/física, Android, publicación | No hay recibos en este checkpoint | No ejecutados. No se afirma aceptación de micrófono, barge-in físico, cursor visible, acciones reales, concurrencia con Acts, recuperación instalada ni hashes de release. |

Los 6.916 ejemplos simulados no sustituyen pruebas físicas. Los objetivos p50/p95/p99 por cada etapa (feedback, REFLEX, barge-in, acción simple y primera respuesta audible) siguen **NOT VERIFIED**. `bench_native_live.py` sólo mide rutas locales/falsas.

## Bloqueos y siguiente acción exacta

1. Reautenticar el perfil Ollama Cloud habilitado desde AXX/Settings (el perfil reportado por el runner es `axxx3`; no copiar ni pegar la credencial en logs). Después ejecutar:

   ```powershell
   python scripts/run_model_arena_v2.py --catalog-only --models deepseek-v4.1-flash:1214,kimi-k2.7-code --max-models 2 --output build/dive/model-catalog.json
   python scripts/run_model_arena_v2.py --suites dev --cases T01,T03,T16 --models deepseek-v4.1-flash:1214,kimi-k2.7-code --max-models 2 --timeout 30 --output build/dive/model-arena-ollama-cloud.json
   ```

   Si chat sigue 401, parar allí. No seleccionar modelo, tocar compras ni usar AX Connect para ocultar la falla. Si responde, comprobar exactitud de seguridad y latencia por caso antes de modificar routing.

2. Ejecutar `python scripts/release.py check` sobre el source final y revalidar Defender. El build aún no se ejecutó: `build-windows.ps1` exige `PythonDependencyLock` y `PythonInstallReport` de un venv limpio con instalación `--require-hashes`; no hay esos recibos dentro de este checkout. No saltar ese requisito ni reutilizar el entorno global.
3. Resolver autorización de Ollama Cloud y gates nativos antes de instalar. Si se obtiene el entorno Python aislado con hashes, ejecutar un build final en `build/dive/release`; comparar hashes/inputs y mantener el instalador aislado. Instalar sólo si el build y los recibos habilitantes corresponden a este HEAD.
4. Completar pruebas físicas reales de voz, stop/corrección, acciones y concurrencia. Sin esa evidencia no marcar el release ni el físico como aceptado.
5. Revisar el commit `1fb35ef7` y los deltas de documentación; luego hacer push fast-forward de `codex/axx-dive-integration` con identidad humana y sin `Co-authored-by`. No empujar `main` ni publicar instalador sin recibo de instalación y asset hash verificado.

No repetir la batería de 128 tests ni el benchmark 30×12 si no cambian esos archivos fuente. Para cambios sólo de documentación, ejecutar `git diff --check` y la revisión de enlaces/recibos.
