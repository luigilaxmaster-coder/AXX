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
| E5 | Suscripción ChatGPT | Visible en el selector con su estado real (reserva 30 %; hoy queda 1 % semanal). No se conecta a LIVE: AX Connect solo sirve Magic Pen/Acts y la reserva no se comprueba en un inicio genérico. | lectura `/axx-api/connect/usage` en la app instalada | BLOCKED (diseño + cuota) |

## Pendiente priorizado (impacto × evidencia ÷ riesgo)

1. Instalar E1–E4 con los gates y verificar una sesión LIVE real (INSTALLED).
2. LIVE: reabrir micrófono sin reiniciar la sesión; Hybrid con contexto visual y señalamiento Magic Pen; activar Native desde el HUD solo con consentimiento y presupuesto.
3. Asistente inicial: quitar los modelos fijos de `one-touch-live.js` (paso de inteligencia) y reutilizar el selector de E2.
4. Spaces/Notch, Acts concurrentes, «Aprendizaje y mejoras», perfiles de ajustes: cada uno como incremento propio con su prueba real; no se declaran por fixtures.

## Límites

- Sin gasto nuevo, compras, modelos pesados ni cambios de Vault/permisos. Defender activo; nada de cuarentena.
- No se afirma superioridad sobre Skydive/Freefall sin benchmarks comparables.
