# Handoff DeepSeek → Codex (chat de al lado)

_Actualizado: 2026-12-18 (rama `codex/axx-luna-convergence`; correcciones posteriores a `a56810f6` incluidas)._

## Lo que se hizo aquí

- **AXX LIVE (0.35.0 + 0.36.0)**: motor `backend/live/` (PCM 16 kHz/20 ms `AXL1`, ring ≥250 ms, VAD 140/300/600 ms, prefijo estable/provisional, REFLEX determinista con variantes ASR, invalidación por negación/intención, barge-in/backchannels, TTS heard-only, percepción con dedupe/backpressure, presencia/iniciativa I0–I4, aprendizaje con holdout, misiones, backups). Cliente `1.AXX/scripts/live/` con AudioWorklet, duck local <50 ms, stop <150 ms, hotkeys `Ctrl+Alt+L`/`Ctrl+Alt+I`, HUD flotante compacto y centro de Autorizaciones.
- **Correcciones críticas**: (1) WebSocket LIVE acepta solo origine Tauri (`http://tauri.localhost`…) con ticket de un solo uso; (2) **admisión atómica**: `simplicity.execute_local_command` ahora pasa `memory_scope`/`memory_context_id`/`memory_dependencies` de la conversación a `CommandService.prepare`, desbloqueando órdenes deterministas y LIVE reales (antes fallaban con «Captured chat context is required» / «La autorización cambió antes del despacho»).
- **Autorización P0–P6**: motor en `backend/authorization.py`, integración con `UnifiedPermissionBroker` (generación/fencing SQLite, admisión atómica, revocación global que pausa el perfil). Perfiles del propietario; **`AXX LIVE — PERSONAL` (P6 · I2)** sembrado `SAVED` con `owner_confirmed` obligatorio, exclusiones de gestores de contraseñas, `auto_grant:false`, reserva AX Connect 30 %, sin compras. **Delegación persistente hasta revocación** (`persistent: true`), suspensión inmediata al editar/pausar/revocar, renovación compatible sin diálogo (`/authorization/renew`), reglas `ALLOW` de alto impacto solo con alcance concreto (destinos/recurso/comando; presupuesto USD en compras).
- **UI Autorizaciones**: perfiles priorizados (Personal primero, activo primero), tarjetas compactas, secciones colapsables, matriz responsive, editor de política avanzada por categoría con alcance y presupuesto.
- **Verificación**: 104+ tests de fuente, prueba de audio real local instalado (Piper→Whisper→REFLEX→ventana Win32, negación, cierre, barge-in), aceptación instalada aislada, Companion PASS, revisión de seguridad Defender (`docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`), APK Android `0.2.36-companion`/57 (debug cert `d1ae0589…61a8`).

## Revisión completa obligatoria que debes hacer (Codex)

1. **Funcional LIVE**: conversación full-duplex real con micrófono físico, AEC/double-talk, barge-in con voz humana, naturalidad/errores en español; continuidad, correcciones, negaciones, pausa, backchannels y tareas independientes.
2. **Ejecución natural**: Chat, Acts (12 Acts), voz, Notch y Companion abriendo/cerrando/enfocando/identificando/señalando/corrigiendo/deteniendo con efectos OS independientes y Auto Window + Live Context + Computer Use + Magic Pen coexistiendo.
3. **Autorización**: revisar P0–P6 × I0–I4, alcances, destinos, presupuesto, exclusión de credenciales, hard denies, fencing, prioridad humana, persistencia hasta revocación y ausencia de auto-concesión; confirmar que nunca se restaura micrófono/capturas tras reinicio.
4. **Inteligencia y memoria**: AttentionGuardian, AnticipationService, Nexus, ActionLearning, ProcedureLibrary, SessionMemory, TaskGraph, grounding por cursor, aprendizaje con validación/holdout; no confundir registros con autonomía.
5. **Spaces/Notch/Acts/Viewer**: arrastre nativo desde Explorer, creación de Spaces, Gallery, Smart Intake, Live Viewer, cursores virtuales reales, human takeover, 3 misiones concurrentes, recursos/entregables/aislamiento honesto.
6. **Ollama Center**: datos oficiales de balance/consumo/plan/renovación/modelos, presupuesto interno, reserva 30 %, sin compras ni doble conteo, snapshot compartido con Chat/Notch/Spaces/Companion y routing/fallback sin fuga.
7. **Seguridad**: revisar `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`; no desactivar Defender ni añadir exclusiones automáticas; evaluar firma Authenticode + timestamp y envío oficial a Microsoft; preservar evidencia.
8. **Matriz R01–R89**: reconciliar PASS con evidencia del nivel exigido (UNIT ≠ NATIVE_UI, FIXTURE ≠ PHYSICAL_HUMAN, HTTP ≠ efecto Windows). Completar los pendientes técnicos, mantener BLOCKED reales.

## Mejora visual obligatoria (G8)

- Auditar en el binario instalado todas las superficies: avatar/radial/tentáculos/Notch/Obsidian/cromo líquido, Chat, Ollama Center, Spaces/Gallery/Viewer, Magic Pen, Code Studio, Design Lab, Companion y widgets.
- Revisar tamaños, proporciones, tipografía, espaciado, contraste, materiales/blur, scroll, resize, DPI 100–200 %, multi-monitor, reduced-motion y accesibilidad.
- Mantener identidad AXX; sin dashboards genéricos; no refrescar hashes de `mobile/design-baseline.json` sin autorización y revisión documentada. Capturas antes/después de la misma superficie/estado/viewport.
- Verificar Design Studio con aplicación global, overrides por ventana/Act/Space/widget, preview/cancel/apply/undo/import/export y persistencia.

## Mejora de todas las funciones (pendientes sugeridos)

- **LIVE**: precisión ASR en español rioplatense/caribeño, TTS streaming real por frases, latencias p95 completas (detección→parcial→intención→acción), barge-in medido con hardware real.
- **P6**: ampliar editor UI para alcance/identidad por regla y perfiles por proyecto/espacio; pruebas de renovación y revocación bajo concurrencia.
- **Spaces**: Smart Intake nativo, previsualizaciones reales, entregables y delegación entre Acts; 3 misiones concurrentes con control humano.
- **Ollama**: estadísticas por tarea y sincronización Companion; verificar fallback sin transferencia no autorizada.
- **Magic Pen/Code Studio**: regresiones de grounding, 3D, BOM/GLB, edición y ejecución autorizada; integrarlos con voz/memoria/Acts.
- **Rendimiento**: medir árbol completo (CPU/RAM/GPU/WebView2/ASR/TTS), reposo y trabajo concurrente; sin LLM pesados locales.
- **Android**: mantener `0.2.36-companion`/57, misma firma; probar instalación/actualización sobre datos y Companion/widgets en dispositivo físico cuando Luigi lo conecte.

## Comandos útiles

```powershell
python -X utf8 -m unittest backend.tests.test_project_simplicity backend.tests.test_presence_authorization backend.tests.test_presence_chrome backend.tests.test_presence_profiles backend.tests.test_freefall_live backend.tests.test_procedure_integration -q
python scripts/validate_companion.py --output build/companion-validation.json
python -X utf8 scripts/presence_036_installed.py build/presence-0.36.0-installed
python -X utf8 scripts/presence_036_live_e2e.py build/presence-0.36.0-live
python -X utf8 scripts/presence_036_functional.py build/presence-0.36.0-functional
```

**Regla de honestidad**: no declarar PASS sin recibo real; mantener `BLOCKED` en física/Android/Native Live; no fabricar aceptación humana del perfil Personal (queda `SAVED` para que Luigi lo acepte).

- **Android f?sico 05:00 AM (18/12):** dispositivo `SM-A217M` (`R58NA1YYWRV`, Android 12/API 31) conectado por USB; se actualiz? `com.axx.mobile` de `0.2.34-companion`/55 a `0.2.36-companion`/57 con `adb install -r` (firma compatible `d1ae0589?61a8`, `firstInstallTime` intacto, sin borrar datos); la app abri? (`MainActivity`, PID 1539, captura `build/android-0.2.36/device/screen-after-launch.png`). Conexi?n Companion con la PC qued? `BLOCKED_EXTERNAL_NETWORK`: la app apunta a `100.88.67.31` (Tailscale) y la PC tiene Tailscale en `NoState` (interfaz APIPA `169.254.83.107`), backend solo en loopback; reconectar Tailscale o re-vincular por QR/LAN antes de probar Companion.
