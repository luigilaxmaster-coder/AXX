# Invalidación por eventos de ventana

Implementación posterior al checkpoint `37b293f`. Reutiliza Sentinel y su worker;
no añade un ejecutor, proveedor o registro de misiones. Flags originales OFF.

`backend/actions/window_events.py` registra SetWinEventHook OUTOFCONTEXT con el
PID autorizado. Un hilo con message loop mantiene vivo el callback y libera el
hook en el mismo hilo al cerrar. Solo acepta tipos relevantes y HWND autorizado
o sus descendientes con el mismo PID. No obtiene objetos de accesibilidad,
nombres, títulos, portapapeles ni imágenes en el callback.

Cada fuente tiene un único slot de revisión/instante, sin cola por evento. Una
tormenta se agrupa; suelo de un segundo entre capturas y observación completa
mediante el pipeline existente. Los eventos son avisos de invalidación, no
evidencia de qué cambió. Se revalidan nacimiento, sesión, generaciones y permisos
durante captura y envío. ON_DEMAND no crea hooks. Revocación/cierre los elimina.

Un aviso invalida caché y leases anteriores; una captura atravesada por otro
aviso queda STALE y no sirve como escena fresca a Live Guide o chat. La política
de destinatario comprueba también revisión de fuente antes de transmitir y
entregar. Los callbacks no leen contenido ni ejecutan input. La retención no se
amplía y no hay inferencia por evento.

El sondeo acotado original permanece porque WinEvents depende de la aplicación.
Status muestra `active`, `starting` o `unavailable_polling`; ninguna de esas
etiquetas acredita que todos los elementos de una aplicación emitan eventos.

## Evidencia y limitación real

- `event-invalidation-tests.log`: contratos de PID/HWND, 5000 avisos con memoria
  acotada, revocación de leases, invalidación durante captura y cierre.
- `native-reflex-events.json`: FAIL conservado. WPF ordinario no emitió avisos de
  texto/título en este escenario. Un diagnóstico separado confirmó entrega de
  NotifyWinEvent y cierre del hook, pero no cobertura natural WPF.
- `native-reflex-event-fixture.json`: ruta nativa con una ventana WPF propia que
  emite NotifyWinEvent al cambiar su texto. Este fixture instrumenta la fuente;
  el hook, Windows, captura, IPC y escena son reales. No acredita otras apps.
  El primer harness aún podía registrar un cambio durante una captura STALE;
  no usar su latencia como aceptación de escena fresca.
- `native-reflex-event-stable.json`: ensayo más estricto que exige READY/DEGRADED,
  source_dirty=False y cambio textual independiente: PASS_NATIVE_REFLEX_LATENCY.
  Recibió un evento real de la fuente instrumentada, sin recoger contenido en
  el callback ni llamar al proveedor. Detección estable 5960,68 ms (una muestra);
  40 preguntas calientes P50 180,328 / P95 1217,55 / P99 1451,9 ms; 32 preguntas
  concurrentes P50 244,8 / P95 1131 / P99 1133,1 ms. Corrían validaciones de fuentes
  en paralelo; no atribuir diferencias exclusivamente al hook. La frescura
  estricta puede requerir otra captura si un evento atraviesa la lectura.

Regresión de esta fuente: 131 pruebas OMNIS y 166 de inferencia aprobadas;
fixtures y transportes controlados no sustituyen proveedores o aplicaciones reales.

Falta aceptación por aplicación de eventos naturales (navegadores, editores,
documentos), eventos UIA/DOM especializados, distribuciones de latencia amplias,
OCR por regiones y soak residente. El sondeo evita prometer cobertura inexistente.

API primaria: [SetWinEventHook](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwineventhook),
[constantes WinEvent](https://learn.microsoft.com/en-us/windows/win32/winauto/event-constants).
