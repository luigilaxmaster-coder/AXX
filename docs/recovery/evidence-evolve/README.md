# Evidencias PROJECT EVOLVE · 22-12-2026

Candidata `3be48b81` (versión 0.37.1, sin release). Niveles: SOURCE · UNIT · BROWSER_FIXTURE · INSTALLED.
`BLOCKED` y `NOT_TESTED` no cuentan como PASS.

## Instalación (INSTALLED · PASS)

| Puerta | Resultado |
|---|---|
| Compilación `build-windows.ps1` | exit 0, árbol limpio |
| Hashes de los 4 artefactos (setup, Axx.exe, axx-backend.exe, axx-dictation-asr.exe) | 4/4 coinciden con `build-result.json` |
| Defender, escaneo por archivo (`MpCmdRun -ScanType 3`) | 4/4 «found no threats»; AV y protección en tiempo real activos; 0 detecciones nuevas; sin exclusiones |
| Companion `validate_companion.py` | PASS, recibo `build/companion-validation.json` |
| `install-verified-windows.ps1` | `result: PASS`; Axx.exe instalado = `cd599d46…` (el instalador verifica su propio hash de instalación) y backend = `17c32077…`, idéntico al compilado |

## Vídeo y fotos (INSTALLED)

Grabados **solo dentro de la ventana de AXX** (screencast de su propia página por CDP, sin capturar el escritorio).
La app instalada corría en modo de prueba con un micrófono simulado (`live_restore.wav`).

| Archivo | Qué muestra | Nivel |
|---|---|---|
| `live-evolve.mp4` (16,7 s, 450 fotogramas reales) | Ctrl+Alt+L abre LIVE → HUD mínimo → «Más» → Ajustes › Inteligencia → cierre → Esc dos veces termina LIVE | INSTALLED · PASS |
| `01-live-minimal.png` | HUD con solo cuatro teclas: Micrófono, Interrumpir, Terminar, Más | INSTALLED · PASS |
| `02-live-more.png` | «Más» abierto: Native Live, Pausar, Permisos, Silenciar respuesta, Compartir ventana, Tomar control, Ajustes rápidos, Configuración inicial | INSTALLED · PASS |
| `03-live-model-picker.png` | Selector «Modelo que responde en LIVE» leído de datos reales: mínimo recomendado `deepseek-v4.1-flash:1214 · axx1.1 · 1,7 s` | INSTALLED · PASS |
| `04-live-ended-esc.png` | Panel con LIVE ya terminado (botón «Voz en vivo» de nuevo disponible) | INSTALLED · PASS |
| `05-blocked-provider-quota.png` | La orden real «en la calculadora pulsa 7 + 5 =» no se ejecutó: Ollama Cloud `axx1.1` respondió `NO_PROVIDER_AVAILABLE` (cuota/cooldown). AXX lo dice y **no** cambió a un proveedor facturable | INSTALLED · BLOCKED |
| `cursors-working.png`, `cursors-verified.png` | Capa de cursores de escritorio con fotogramas de prueba: FORGE trabajando y PRISM «hecho ✓», en su posición física | BROWSER_FIXTURE · PASS |

## Qué queda sin demostrar

- **Cursores sobre el escritorio real** (`BLOCKED`): necesitan una acción real del ejecutor. Esta vez la bloqueó la cuota de Ollama Cloud.
  Además, la acción pide «Aprobar y ejecutar», y esa aprobación la da el propietario, no el agente. Para repetirla:
  esperar a que vuelva la cuota, pedir en LIVE «en la calculadora pulsa 7, más, 5, igual» y aprobar la tarjeta.
  Con una pulsación UIA el cursor debe aparecer en el centro del botón en «trabajando» y no pasar a «hecho» (el efecto UIA queda sin confirmar).
- **Reabrir micrófono** en la app instalada: cubierto por pruebas de navegador (`test-one-touch-live-ui.py`, `test-live-client-lifecycle.py`), no grabado aquí.
- **Barge-in real con voz** y **Native Live**: Native aparece «no disponible» en este equipo; no se probó.
- Contraste de tema y movimiento reducido: no se volvieron a medir.

## Pruebas automáticas de esta entrega

| Suite | Resultado |
|---|---|
| pytest LIVE (`test_live_manual_model`, `test_project_simplicity`, `test_one_touch_live`, `test_freefall_live`) | 89 passed |
| pytest escritorio/UIA/gateway (`test_native_gateway`, `test_*desktop*`, `test_uia_resident`) | 114 passed, 1 skipped |
| `test_background_workspaces.py` (incluye cursores de host y pulsación UIA) | 9 passed |
| `test-one-touch-live-ui.py`, `test-live-client-lifecycle.py`, `test-freefall-live-ui.py`, `test-ambient-cursors.py` | PASS (el umbral de latencia de barge-in, 150 ms, falló una vez bajo carga paralela y pasó 2/2 en solitario) |
