# PROJECT EVOLVE — índice compacto

Directiva del propietario (2026-12-22): evolucionar AXX en Spaces, LIVE, Acts, automejora, proactividad, ajustes, modelos, diseño, rendimiento y pruebas reales. Este archivo solo indexa los incrementos y su estado; el estado canónico sigue en [PROJECT_INFINITY](PROJECT_INFINITY.md). Las reglas de [SKYLINE](PROJECT-SKYLINE.md), [VERTEX](PROJECT-VERTEX.md), RESTORE, OMEGA y [SENTINEL](../security/SENTINEL-CODEX-HANDOFF.md) siguen vigentes.

Niveles de evidencia: SOURCE · UNIT · FIXTURE · PROVIDER_REAL · NATIVE · INSTALLED · PHYSICAL. `UNKNOWN`/`BLOCKED` nunca es PASS.

## Incrementos

| # | Área | Cambio | Evidencia | Estado |
|---|---|---|---|---|
| E1 | LIVE | HUD mínimo: Micrófono, Interrumpir, Terminar y «Más» (modo, silenciar, compartir ventana, pausar, tomar control, ajustes, configuración, permisos). Los controles contextuales (salir del control manual, abrir permisos) siguen visibles. | `scripts/test-one-touch-live-ui.py` (oculto/visible, `aria-expanded`), capturas en [evidence-live-look](../recovery/evidence-live-look/README.md) | FIXTURE + capturas inyectadas; INSTALLED pendiente |
| E2 | LIVE · modelos | Ajustes › Inteligencia lista los modelos que pueden responder LIVE (Ollama Cloud, API y Ollama local), leídos de nuevo cada vez que se abre: recomienda el mínimo que funciona (categoría `live` en `model_ranking.py`: conversación declarada, latencia medida, herramientas, gratis/local) y deja elegir otro. Lo no disponible aparece desactivado con su motivo (clave faltante, Ollama local cerrado). | `backend/tests/test_live_manual_model.py`, `test_project_simplicity.py`, prueba UI | UNIT + FIXTURE |
| E3 | LIVE · routing | Una elección manual en una conexión local o API se usa tal cual (`LiveService.manual_connection_route`): sin cambiar de proveedor; si no está lista, LIVE lo dice y no responde con otro. Ollama Cloud y automático siguen por el catálogo verificado. Visión (R3) conserva su ruta de capacidades. | `test_live_manual_model.py` (5 casos) | UNIT |
| E4 | LIVE · barge-in | Interrumpir cancela también la respuesta en camino (`Axx.companion.cancelRequest`), y un turno de voz nuevo sustituye al pendiente en vez de perderse. | `test-freefall-live-ui.py`, `test-live-client-lifecycle.py` | FIXTURE |
| E6 | LIVE · teclado | Esc dos veces en 0,7 s termina LIVE (como Skydive/Freefall). Un Esc solo conserva su uso (cerrar Magic Pen, limpiar búsqueda); en campos de texto y diálogos no cuenta. | `test-freefall-live-ui.py` | FIXTURE |
| E7 | LIVE · micrófono | Si la pista muere o tras una reconexión sin captura, la tecla pasa a «Abrir micrófono» y reanuda la misma sesión (mismo contexto, sin repetir acciones verificadas). Antes había que terminar y volver a empezar. | `test-one-touch-live-ui.py`, `test-live-client-lifecycle.py` | FIXTURE |
| E8 | Computer Use · cursores | Los cursores de AXX y de cada Act (nombre y color propios) se dibujan sobre el escritorio en la ventana nativa ya existente, transparente y que deja pasar los clics (`ambient-perimeter`), sin crear otra ventana. Solo con eventos reales del `ActionExecutor`: «trabajando» al despachar la acción (`tool.progress`), «hecho ✓» solo tras verificar las postcondiciones; un fallo nunca aparece como hecho. Las pulsaciones UIA (la vía principal) muestran el cursor en el centro físico del botón pulsado y, como su efecto queda por confirmar, siguen en «trabajando», nunca «hecho». Frames de Spaces excluidos (van en su vista previa); objetivos fuera del monitor no se dibujan; caducan a los 6 s. Respeta movimiento reducido y modo mínimo. | `test_background_workspaces.py` (2 casos nuevos), `scripts/test-ambient-cursors.py`, fotos en [evidence-evolve](../recovery/evidence-evolve/) | UNIT + BROWSER_FIXTURE; NATIVE pendiente |
| E9 | Acts · ficha técnica | La «Ficha técnica» abierta sigue abierta cuando la lista de Acts se vuelve a dibujar. | `test_acts_ui.py` | FIXTURE |
| E10 | Instalación 3be48b81 | Compilada, 4/4 hashes, Defender 4/4 limpio, Companion PASS, instalada con `result: PASS`. En la app instalada: HUD mínimo, «Más», selector de modelo con datos reales y Esc×2 grabados. Cursores en escritorio real: BLOCKED por cuota de Ollama Cloud y aprobación del propietario. | [evidence-evolve/README.md](../recovery/evidence-evolve/README.md) | INSTALLED |
| E5 | Suscripción ChatGPT | Visible en el selector con su estado real (reserva 30 %; hoy queda 1 % semanal). No se conecta a LIVE: AX Connect solo sirve Magic Pen/Acts y la reserva no se comprueba en un inicio genérico. | lectura `/axx-api/connect/usage` en la app instalada | BLOCKED (diseño + cuota) |

## Pendiente priorizado (impacto × evidencia ÷ riesgo)

1. Instalar E1–E9 con los gates y verificar una sesión LIVE real (INSTALLED).
2. LIVE: Hybrid con contexto visual y señalamiento Magic Pen; activar Native desde el HUD solo con consentimiento y presupuesto.
3. Asistente inicial: quitar los modelos fijos de `one-touch-live.js` (paso de inteligencia) y reutilizar el selector de E2.
4. Spaces/Notch, Acts concurrentes, «Aprendizaje y mejoras», perfiles de ajustes: cada uno como incremento propio con su prueba real; no se declaran por fixtures.

## Extensión: acción universal y dispositivos (2026-12-22)

Estado real del punto de partida, verificado en el código (no en documentos):

- Cursores: `VirtualCursorTelemetryService` ya rechaza frames sin evento real (I-10) y el `ActionExecutor` los emite; faltaba verlos fuera de la ventana de AXX → E8.
- Autorización: Guardian/PermissionBroker, perfiles P0–P6 aceptados por el propietario e iniciativa I0–I4 existen; no hay todavía una pantalla única «Autorizar y comenzar» con resumen de alcance. No se crea otro motor: será una vista sobre los perfiles y concesiones actuales.
- Dispositivos: Companion (Android) y AX Connect existen; no hay manifiesto unificado de capacidades por dispositivo.
- Benchmark 5200+: no existe. Un inventario generado no cuenta como pruebas aprobadas.

Orden propuesto (impacto ÷ riesgo), cada uno con su prueba real:

1. Instalar E1–E9 y validar los cursores en la app nativa con una acción real autorizada (NATIVE/INSTALLED).
2. «Autorizar y comenzar»: resumen de alcance (qué, dispositivo, apps, acciones, límites, duración) que crea una concesión con caducidad en el broker existente; revocación y «Detener todo» en el Notch.
3. Manifiesto de dispositivos (PC + Companion) a partir de lo que ya reportan; selección de dispositivo dentro del alcance.
4. Benchmark: matriz capacidad × intención × aplicación × condición, con particiones desarrollo/validación/holdout; ejecutar primero los casos deterministas baratos y publicar solo resultados ejecutados.

## Límites

- Sin gasto nuevo, compras, modelos pesados ni cambios de Vault/permisos. Defender activo; nada de cuarentena.
- No se afirma superioridad sobre Skydive/Freefall sin benchmarks comparables.
