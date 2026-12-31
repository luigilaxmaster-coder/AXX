# DIVE — checkpoint y handoff para Claudia

**Vigente (2026-12-30): AXX 0.40.0.** Rama `claude/axx-vertex` = `codex/axx-skyline-final`. Estado, hashes, latencias y límites: [PROJECT_INFINITY](PROJECT_INFINITY.md).

- Instalado: `2bf02fe8`. Spaces y las herramientas locales comprobados en la app; la consola del Notch, en `80adb5e8`. El botón AXX LIVE se comprobó en `757889ca`.
- Integrado de Antigravity: configuración de DIVE, frases puente y pruebas de apoyo. No se integró `takeover_guard.py`: el control existente en `backend/mobile/windows_input.py` es más estricto.
- Integrado de `feat/spaces-reborn`: diseño y actividad. No se integró «Modo Fluido P6».
- Pendiente del propietario: cerrar la retención de Gemini, reconectar `axxx3`. Un reconocedor mejor (`parakeet-tdt-0.6b-v3`, 705 MB) necesita su permiso; `canary-180m-flash` se probó y entiende peor que el actual.
- Pendiente de prueba: véanse las filas `PARTIAL` y `NOT_TESTED` de la matriz.

## Registro del checkpoint 0.39.1 — conservado

**Fecha:** 2026-12-29

**Rama:** `codex/axx-dive-integration`

**Checkpoint de código:** `87eb3fce400f549e79a7686755175fb147fda1df` (HEAD y `origin` coinciden; push confirmado).
**Versión:** 0.39.1. El commit de fuente está integrado; el instalador de este commit todavía no está instalado ni publicado.

## Estado comprobado

- **Build Windows del commit exacto:** PASS, árbol limpio al compilar, 7/7 pasos. Instalador: `build/dive/cargo-target/release/bundle/nsis/Axx_0.39.1_x64-setup.exe`, 507,338,498 bytes, SHA-256 `534ED297F5DE4A8321FA6E457B912CAE9C2BA3F4EF6A47E5E09F5EA6182BF826`. Recibo: `build/dive/release-final-87eb3fce/build-result.json`.
- **Companion del candidato:** PASS, 303 inputs: contract 16, backend mobile 156 (1 skipped), browser 90 y file selector 8. Recibo: `build/dive/final-87eb3fce/companion-validation.json`. La aceptación física requiere recibo separado.
- **Pruebas del cambio de identidad de ventanas:** 42 tests PASS, 1 skipped, `backend/tests/test_application_*.py`. `git diff --check` PASS.
- **Observación real en Windows desde el árbol fuente:** AXX resolvió una ventana exacta (`Tauri Window`, proceso `axx.exe`); Calculator resolvió una ventana actual (`ApplicationFrameWindow`, host `ApplicationFrameHost.exe`) mientras existía un proceso `CalculatorApp.exe` en una ruta de paquete WindowsApps válida. UIA de Calculator expuso 7 controles.
- **Latencia de inventario, 3 calentamientos + 30 medidas, árbol fuente y no el paquete instalado:** AXX p50/p95/p99 = 6.430/8.415/9.043 ms; Calculator = 9.237/15.140/16.922 ms. Recibo: `build/dive/final-87eb3fce/window-inventory-latency.json`. Esto no es comparación antes/después ni benchmark end-to-end.
- **Riesgo restante de Calculator:** la presencia del proceso de paquete es una condición global; no prueba asociación directa entre ese proceso y el HWND. El resolver falla cerrado para procesos/rutas no reconocidos, pero el caso de otro frame UWP homónimo mientras Calculator está activa sigue sin quedar descartado por vínculo HWND-paquete.
- **Instalación del candidato 87eb3fce:** BLOQUEADA correctamente por `scripts/install-verified-windows.ps1`, porque seguía activo PID 2772 (`C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe`). No se terminó ningún proceso. No hay `installed-runtime.json` ni `installed-files.json` para 87eb3fce.
- **Runtime actualmente instalado:** la instalación histórica 0.39.1 de `31ec3d54` sigue ejecutándose como PID 2772. Su receipt de instalación no valida los bytes del candidato 87eb3fce.
- **Defender preflight del candidato:** protección activa; 0 amenazas AXX activas; 14 detecciones históricas; revisión Microsoft `NOT_VERIFIED`. No elimina ni resuelve las detecciones históricas. Recibo: `build/dive/release-final-87eb3fce/security-preflight.json`.
- **Ollama Cloud:** catálogo 30 modelos / HTTP 200; tres POST de chat / HTTP 401; cero casos y cero tokens. No hay evidencia para elegir modelo ni para cambiar fallback. Reautenticación debe realizarla el propietario desde AXX Settings; no copiar secretos a logs.
- **Teléfono:** `adb devices -l` vacío en la comprobación vigente. Android 0.2.37/code 58 tiene evidencia histórica de build/instalación; audio, pairing, acciones y aceptación física actuales siguen pendientes.
- **Captura visual nativa:** el árbol de accesibilidad enlazó la ventana AXX, pero el adaptador CUA devolvió una captura de Chrome. Es una falla de asociación de screenshot; no se usó para pulsar ni cuenta como aceptación visual. La evidencia visual disponible de esta entrega es el gráfico de benchmark `docs/hyperdrive/evidence/DIVE-WINDOW-EVIDENCE-87EB3FCE.png`.
- **Publicación:** no publicada. No sobrescribir assets de release existentes con bytes diferentes.

## Cambios de código incluidos

El commit `87eb3fce` endurece la identidad del inventario de ventanas: AXX exige el ejecutable exacto de la instalación del usuario; Calculator exige host/clase/título esperados y un proceso de paquete Calculator vivo bajo WindowsApps. Añade pruebas para ejecutables homónimos incorrectos, proceso de paquete ausente/incorrecto, frames duplicados ambiguos y override de `SystemRoot`. La limitación de asociación HWND-paquete de Calculator queda declarada arriba.

Los deltas anteriores de la rama incluyen resolución de apps conocidas y desconocidas con reglas de ambigüedad, cierre ligado al token de inicio de proceso, validación por familia/identidad para pestañas, cancelación de audio sin chunks tardíos, métricas de REFLEX/barge-in, controles de sistema con autorización, grounding de cursor con correlación por evento, permisos y rollback de Nexus. El pill de Música se oculta con el composer abierto en source/browser; la corrección visual en el runtime exacto aún requiere evidencia instalada. Consulta el roster de los 20 especialistas en `docs/hyperdrive/DIVE-SWARM-ROSTER.md`; no repitas sus misiones completadas.

## Decisiones que se mantienen

- No usar inferencia local pesada, comprar créditos automáticamente ni violar la reserva de AX Connect del 30 %.
- No cambiar Ollama Cloud, Gemini ni fallback basándose en preferencia histórica: autenticar y medir los modelos autorizados primero.
- No degradar Vault, Guardian, SENTINEL ni Defender.
- Aprobación por alcance y verificación de efecto; no ampliar grants ni debilitar puertas de seguridad.
- Diferenciar siempre fuente, fixture, runtime instalado, dispositivo físico y publicación.
- Prioridad funcional que sigue abierta: recuperar LIVE/Lite para uso natural tipo Skydive/Freefall. Los objetivos <100 ms feedback, <50 ms REFLEX, <150 ms barge-in, <500 ms acción y <1.5 s primera voz todavía no tienen aceptación física. Los fixtures no sustituyen voz, acciones ni interrupciones reales.

## Siguiente ejecución exacta

1. **Resolver el bloqueo de instalación:** PID 2772 debe salir mediante cierre normal. Si el cierre normal falla, pedir autorización explícita del propietario para terminar ese PID concreto; la autorización anterior era para PID 28320 y no se reutiliza. Mantener Defender activo.
2. Ejecutar el instalador oficial ya construido con `build/dive/release-final-87eb3fce/build-result.json`; no regenerar build ni Companion mientras sus inputs no cambien. Verificar `installed-runtime.json`, `installed-files.json`, hashes y proceso instalado contra el receipt del commit `87eb3fce`.
3. Reparar/aislar la captura de ventana CUA y obtener screenshot de AXX desde la ventana correcta; probar cierre visual solo después de verificar la captura y sin matar PID por coordenadas ambiguas.
4. Obtener reautenticación Ollama Cloud dentro de AXX Settings; medir modelos autorizados con la misma arena (calidad, latencia p50/p95/p99, consumo, cancelación y errores). Si persiste 401, parar la arena y no activar sustitutos automáticos.
5. Reanudar el producto por un delta de LIVE/Lite: instrumentar pipeline por etapa, comparar baseline/candidato con recibos, corregir primero concurrencia/cancelación/audio incremental y probar voz/acciones físicas cuando el teléfono y micrófono estén disponibles. Mantener Acts/Spaces fuera del camino crítico de LIVE.
6. Repetir únicamente gates invalidados por cambios de fuente; correr no-interferencia atribuible, aceptación de dispositivo/voz y Companion final si cambió un input. Instalar/publicar solo con receipts completos y reglas de release satisfechas.
7. Actualizar `PROJECT_INFINITY.md`, este handoff y `build/dive/handoff.json` con resultados reales. Commit y push en esta rama con la identidad Git humana configurada; no tocar el checkout raíz ni los worktrees Claude 0.40 originales.

### Comando oficial de instalación, después de liberar PID 2772

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-verified-windows.ps1 -BuildResult build/dive/release-final-87eb3fce/build-result.json -EvidenceDirectory build/dive/release-final-87eb3fce
```

## Objetivo de Claudia

Continuar desde este checkpoint hacia la recuperación verificable de AXX como Skydive/Freefall. Priorizar LIVE/Lite, integración/routing universal con proveedores y herramientas autorizados, Acts con estaciones Spaces/Notch, Nexus con aprendizaje y rollback verificables, y simplificación de configuración. Cuestionar implementaciones anteriores con evidencia; reemplazar solo mediante deltas aislados que conserven compatibilidad, datos, permisos, rollback y los gates del proyecto. No declarar terminado el objetivo completo a partir del build o estas mediciones.
