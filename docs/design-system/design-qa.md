# AXX Fluid Expressive — revisión de implementación

## V7 · Windows 0.24.2

El ejecutable instalado difiere solo en los tres bytes del marcador NSIS de Tauri respecto a la compilación de `cacf4c0`. El [registro de WebView2](evidence/V7/native.json) incluye las huellas de las capturas y del instalador. Los perfiles de prueba se mantuvieron fuera del repositorio.

| Superficie | Comprobación |
| --- | --- |
| [Design Lab](evidence/V7/design-lab-dark.png) | 38 entradas en cada tema. Se verificaron el montaje de las vistas, la selección directa y la salida del editor. |
| [Sistema y datos](evidence/V7/settings-light.png) | Navegación, color del estado activo, interruptores, desplazamiento, arrastre y ocho tiradores de tamaño. |
| [Magic Pen](evidence/V7/magic-pen-dark.png) | La herramienta se seleccionó en el inspector sin iniciar una captura. La prueba de navegador comprueba contraste AA y transición de 0 s con movimiento reducido. |
| Conversación y conexión de IA | Se abrieron en ambos temas en WebView2. La revisión visual no certifica cuentas externas. |
| Menú radial y Notch | Se abrió el editor con Ctrl + Alt + D, se seleccionó Magic Pen y se comprobó que el chat del Notch conservaba un borrador al salir y volver. |
| Avatar y Companion | El perfil de apariencia permaneció idéntico tras cerrar el editor. Se validó el contrato para Android 0.2.34, código 55. La actualización física sigue pendiente. |

La prueba instalada generó 88 capturas en un monitor al 125 %. Los demás tamaños del navegador son escenarios de adaptación. En Ajustes se midieron 300 intervalos consecutivos por versión, tras tres series cortas de 99 intervalos con resultados variables. El registro recoge todas las muestras.

| Versión | Mediana | p95 | Más de 25 ms | CPU en reposo | Memoria de procesos (MiB) | GPU 3D puntual |
| --- | --- | --- | --- | --- | --- | --- |
| 0.24.1 | 16.7 ms | 33.4 ms | 71/300 | 12.08 % | [1052.6, 901] | 7 |
| 0.24.2 | 16.7 ms | 49.9 ms | 73/300 | 12.97 % | [1037.5, 896.9] | 4 |

Las mediciones de reposo cubren unos diez segundos después del arranque. La CPU se normaliza por procesadores lógicos. La suma de memoria residente inicial y final por proceso puede contar páginas compartidas varias veces. La GPU representa una muestra de los motores 3D en porcentaje. Las cifras dependen de la carga local y no permiten garantizar una tasa sostenida.

## Historial de revisiones anteriores

**Último commit de implementación:** `a9a7ada`; **versión sincronizada/build:** `0.24.2` en `a4e42b5`; rama subida hasta `121f27d`. **Resultado general: BLOCKED para aceptación nativa/Companion, instalación y publicación.** Los checkpoints V1, V2, V3 y V5 quedan registrados; el resultado browser no equivale a una entrega instalada ni publicada.

## V3 — captura final y regresión integrada

- La revisión V2 anterior queda como historia. El candidato V3 está en `a9a7ada`; la sincronización de versión está en `a4e42b5`.
- Captura final Chromium, 1440×900, DPR 1, tema aplicado antes de abrir cada vista: [contact sheet oscuro](evidence/V3/dark-contact-sheet.jpg), [claro](evidence/V3/light-contact-sheet.jpg), [manifiesto oscuro](evidence/V3/after/final-dark-surfaces/manifest.json) y [claro](evidence/V3/after/final-light-surfaces/manifest.json). Cada manifiesto registra 35 vistas capturadas y Magic Pen `PREVIEW_HOST_ONLY`, 0 errores de página y 0 solicitudes externas. El [índice de evidencias V3](evidence/V3/README.md) distingue capturas finales y artefactos de iteración. No es WebView2 nativo.
- Las 32 superficies registradas desde `Axx.FEATURES` ahora enlazan capturas claras y oscuras en [surface-inventory.json](execution/surface-inventory.json); las 36 capturas del harness incluyen rutas registradas por el puente Tauri. No se equiparan ambos inventarios.
- El avatar original sigue presente en la superficie de escritorio y las pruebas de borde verifican inclinación hacia el interior en cuatro lados, con movimiento reducido sin inclinación. El harness mide el estado del renderer, no certifica físicamente una transición en los bordes.
- Design Lab: `verify-graphics-evolution-f5-f14.py` PASS; panel/canvas de producción, 32 superficies, selección DOM real, inspector, restaurar/cancelar/aplicar y acciones de vista previa aisladas. Evidencia final: [recibo GUI](evidence/F7/GUI-F5-F14-20261212-075802.json).
- La auditoría visual independiente de las capturas finales confirma tema, contraste, paletas, avatar original, Design Lab y scroll completo de Voces/Computer Use. La aceptación de WebView2/DPI/hardware sigue pendiente.

### Regresiones V3 ejecutadas

| Verificación | Resultado | Alcance / límite |
|---|---|---|
| `node 1.AXX/scripts/phase7-ui-harness.cjs test` (`P7_TIMEOUT_MS=15000`, Chromium secuencial) | PASS | Grupos de Ajustes, handlers, pestañas de IA y personalización, persistencia, teclado, tamaños, ventanas, chat, forma/materiales, dictado, presets ópticos, activación y errores JS. Comprueba el scroll inferior de Voces y Computer Use en ambos temas; guarda capturas y `scroll-review.json`. El servidor del harness carga hojas y recursos reales del renderer. |
| `node 1.AXX/scripts/test-interface-theme.cjs` (Chrome instalado) | PASS | 11 paletas, claro/oscuro, personalización, contraste, persistencia, preview/cancelación/aplicación y respuesta en los cuatro bordes. Capturas en `1.AXX/evidence/interface-theme/`; puente Tauri controlado. |
| `node 1.AXX/scripts/test-chat-usability.cjs` | PASS 9/9 | Lectura, compositor, borrador, flujo local, controles y anchura reducida. |
| `node 1.AXX/scripts/test-desktop-frontend.cjs` | PASS 42/42 | Contratos frontend controlados, avatar y permisos; no certifica operación física. |
| `node 1.AXX/scripts/test-code-studio-ui-e2e.cjs` | PASS | Aprobación explícita, rollback CAS y overflow horizontal cero en claro/oscuro. |
| `node 1.AXX/scripts/test-graphics-perf.cjs` | PASS 4/4 | Inicialización, montaje/desmontaje, visibilidad e idle del renderer. No mide GPU, RAM ni p95 del instalador. |
| `node 1.AXX/scripts/test-window-scroll-layout.cjs` | PASS | 1920×1080, 1280×800 y 800×560; wheel, resize y límites en harness. No cubre trackpad ni DPI nativo. |
| `node 1.AXX/scripts/test-static-assets.cjs` | PASS 90 URLs | Recursos legacy/nested y rechazo de traversal. |
| `node 1.AXX/scripts/test-voice-surprise.cjs` | PASS | Reproducción local, estados ocupado/oculto y ruta de voz existentes. |
| `node scripts/test-computer-use.cjs` | PASS | Ruta real de Computer Use: readiness, consentimiento opt-in, sesión, quick actions y cierre; no concede permisos reales. |
| `python scripts/verify-graphics-evolution-f5-f14.py` | PASS | 32 superficies e inspector del Design Lab productivo; evidencia GUI listada arriba. |
| `python scripts/validate_companion.py --output build/companion-validation-0.24.2.json` | BLOCKED, exit 1 | Gate final sobre v0.24.2 rechazó el hash aprobado de `chat-workspace.css` antes de emitir recibo; no se modificó `mobile/design-baseline.json`. |
| `scripts/build-windows.ps1 -EvidenceDirectory build/release-0.24.2 -CargoTargetDirectory build/tauri-0.24.2` | PASS | Source commit `a4e42b5`, árbol limpio; instalador NSIS x64 de 576046971 bytes, SHA-256 `77C1D4DAF7DE43B7E32B10AABE03DD9A2DE17F4654A2ECFD1B57C00AE41F5B12`. Los cuatro artefactos coinciden con `build/release-0.24.2/build-result.json`. |
| `node --check` en JavaScript modificado, `python -m py_compile` en capturador/verificador, `git diff --check` | PASS | Sintaxis y whitespace. |

### Bloqueos de aceptación y entrega

- La interfaz clara/oscura y las nuevas huellas de `chat-workspace.css` e `interface-theme.css` todavía no han pasado a `REBASELINED` en D-1. `mobile/design-baseline.json` conserva los hashes aprobados; no se alteró para ocultar el gate Companion.
- `python scripts/validate_companion.py --output build/companion-validation.json` se repitió sobre esta fuente y salió con código 1 antes de emitir recibo: el contrato rechazó el hash de `chat-workspace.css`. El baseline protegido sigue intacto.
- La auditoría D-1 de la fuente original confirmó que el commit `91208d0` está en la historia candidata, pero 46 de sus 47 cambios locales no están representados exactamente. Incluyen Notch/medios, backend, medios nativos y herramientas/evidencia de Magic Pen VIE. El checkout original se mantuvo intacto; instalar esta candidata podría omitir ese trabajo, así que la instalación queda bloqueada hasta integrarlo y repetir las regresiones pertinentes. Registros: [inventario](evidence/F0/dirty-inventory.json), [revisión de capacidad](evidence/F0/dirty-worktree-audit-20261212.json) y [checkpoint](execution/CHECKPOINT.json).
- Pendientes: WebView2/Windows instalado, DPI, foco y resize nativos; integrar y regresar los 47 cambios locales; resolver D-1/Companion; actualizar instalación y merge/publicación conforme a `docs/RELEASING.md`. La rama `codex/axx-graphics-evolution` se subió a origin; `main` no se actualizó. La instalación activa sigue en 0.24.1 y su proceso está abierto; el instalador oficial rechaza una instancia activa. No cerré la aplicación del usuario. Computer Use tampoco pudo activar su ventana transparente, así que no se marca aceptación nativa como PASS.
- Estado de entrega: **versión 0.24.2 sincronizada y build PASS; instalación y publicación bloqueadas**. No se sustituyó el AXX 0.24.1 activo. Las capturas de Chromium y los tests de navegador no sustituyen la aceptación nativa.

## Superficies y evidencia visual

- Inventario basado en `Axx.FEATURES` y `#view-*`: 32 vistas reales.
- Capturas comparables: Chromium local, 1440×900, DPR 1, movimiento reducido. 31 vistas se abrieron con la navegación AXX; Magic Pen quedó como host inerte porque abrir su overlay real inicia comportamiento de sesión/captura.
- Errores de página y solicitudes externas durante la captura candidata: 0.
- Comparación de 32 superficies: [contact sheet antes/después](evidence/F15/after/before-after-contact-sheet.png). Las capturas fuente y su estado están en [inventario candidato](evidence/F15/after/surfaces-live/manifest.json) y [inventario baseline](evidence/F15/before/surfaces/manifest.json).
- Design Lab real: [vista 1440×900](evidence/F15/after/design-lab-1440x900.png), [vista compacta 820×620](evidence/F15/after/design-lab-820x620.png) y [comparación con la referencia](evidence/F15/after/reference-vs-live-design-lab.png).
- El canvas usa el panel productivo y las 32 vistas existentes; la selección apunta a elementos DOM reales. Durante edición, las acciones quedan inertes. El borrador pasa por `Axx.prefs`; cancelar restaura valores y apariencia, aplicar persiste un solo cambio normal en la autoridad existente.
- La revisión visual fue propia y comparativa. No se asigna una puntuación estética por aserciones automáticas; la rúbrica independiente de 90/100 por superficie aún no está completada.

## Regresiones ejecutadas

| Verificación | Resultado | Evidencia / límite |
|---|---|---|
| `python scripts/verify-graphics-evolution-f5-f14.py` | PASS | `evidence/F7/GUI-F5-F14-20261212-023733.json`: vistas reales, selección, aislamiento, comparar/restaurar, cancelar sin persistencia y aplicar con persistencia. |
| `node 1.AXX/scripts/test-window-scroll-layout.cjs` | PASS | 1920×1080, 1280×800 y 800×560; scroll, resize y límites de ventana del harness. No sustituye DPI/WebView2 nativo. |
| `node 1.AXX/scripts/test-static-assets.cjs` | PASS | 90 URL anidadas/legacy y traversal. |
| `node 1.AXX/scripts/test-graphics-perf.cjs` | PASS 4/4 | Inicialización, ciclos de recursos y estados de visibilidad/idle. No incluye p95 de frames o medición de RAM/CPU del instalador. |
| `node 1.AXX/scripts/test-desktop-frontend.cjs` | PASS 42/42 | Contratos del frontend y avatar original presentes en el harness. No acredita aceptación física. |
| `$env:AXX_TEST_CHROMIUM='C:\Program Files\Google\Chrome\Application\chrome.exe'; node 1.AXX/scripts/test-chat-usability.cjs` | PASS 9/9 | Lectura, anclaje, selección, envío, streaming local, borrador y ventana angosta. |
| `node 1.AXX/scripts/test-code-studio-ui-e2e.cjs` | PASS | Flujo UI y cero overflow horizontal en el harness. |
| `node --check` (módulos JS modificados), `python -m py_compile` (captura/verificador), `git diff --check` | PASS | Validación sintáctica y whitespace del worktree. |
| `python scripts/validate_companion.py --output build/companion-validation.json` | BLOCKED, exit 1 | El contrato detectó `1.AXX/scripts/chat-workspace.css` diferente del hash aprobado. Se mantuvo intacto `mobile/design-baseline.json`; no se forzó el gate. El siguiente archivo no llegó a comprobarse. |

## Gates y límites

| Gate | Estado | Motivo |
|---|---|---|
| WIN | BLOCKED | No se pudo completar la observación interactiva de WebView2; tampoco hay recepción nativa de DPI/múltiples monitores. |
| SCR | PARTIAL | Scroll inferior de Voces y Computer Use pasó en dos temas; trackpad y scroll anidado en WebView2 quedan pendientes. |
| LAY | PARTIAL | Harness probado en 1920×1080, 1280×800 y 800×560, más Design Lab compacto; falta matriz nativa, escala de texto y revisión de todas las acciones. |
| MAT | PARTIAL | Materiales y fallback probados en Chromium; apariencia QuickLiquid en host nativo pendiente. |
| MOT | PARTIAL | Movimiento de borde, reducción de movimiento y renderer idle probados en harness; interrupción/reversión y medición nativas pendientes. |
| PER | PARTIAL | Preview, cancelar, restaurar, aplicar y persistencia probados; import/export y flujos de secreto no se certifican en esta pasada. |
| ACC | PARTIAL | Las 11 paletas, contraste de texto/controles y teclado cubiertos por pruebas; auditoría exhaustiva por estado, escalado y lector de pantalla pendiente. |
| GUI | PASS_BROWSER / BLOCKED_NATIVE | Canvas productivo, selección DOM, inspector y acciones inertes pasan en recibo GUI; falta aceptación instalada. |
| FUN | BLOCKED | Los handlers principales probados pasan; no se verificaron todos los apartados/estados/dependencias/resultados reales ni Companion. |
| PERF | PARTIAL | `test-graphics-perf` 4/4; faltan CPU/GPU/RAM y p95 comparables en host/instalación real. |
| VIS | PARTIAL | 36 estados por tema capturados y revisados; la rúbrica independiente ≥90/100 por cada superficie aún no está registrada. |

## Baseline D-1 y entrega

Los candidatos de `chat-workspace.css` e `interface-theme.css` están documentados con hash y evidencia en [baseline-review.md](baseline-review.md), pero `mobile/design-baseline.json` conserva los hashes aprobados. No se completó el rebaseline mientras falten gates críticos. No se cambió `/v1`, Android, el renderer del avatar ni la versión. No se instaló ni publicó.

## Checkpoints de Fluid Expressive

- **V1 — DONE_BROWSER_VERIFIED**, commit `5e63ffc`: tokens de forma, jerarquía de controles y materiales semánticos; 32 capturas antes/después, 42 pruebas frontend, 9 de chat, 4/4 de gráficos, 90 assets y tres viewports de layout. Ver [V1 review](evidence/V1/review.json).
- **V2 — IMPLEMENTED_BROWSER_VERIFIED_BLOCKED_ACCEPTANCE**, commits `1eec8e7` (radial) y `73bc794` (Notch): radial conserva avatar/órbita/hit targets mientras reemplaza el acabado brillante por estados tonales; Notch usa agrupación tonal y el reproductor separado queda acotado a 356×320 como máximo, con scroll y movimiento probados. Las 32 vistas `Axx.FEATURES` se recapturaron en el mismo viewport y su comparación dio delta RGB medio 0. Ver [V2 review](evidence/V2/review.json), [comparación de superficies](evidence/V2/after/before-after-contact-sheet.png), [radial](evidence/V2/after/radial/avatar-radial-1440x900.png) y [Notch](evidence/V2/after/notch/appearance-1536x816.png).
- **V5 — IMPLEMENTED_BROWSER_VERIFIED_BLOCKED_ACCEPTANCE**, commit `320b167`: preview real limitado al canvas, inspector compacto sin solapamiento a 820×620 y 390×844, etiquetas legibles y controles conservados. Ver [V5 review](evidence/V5/review.json).
- **Pendiente de entrega:** integrar y verificar los 47 cambios locales preservados, aceptación WebView2/DPI, rúbrica visual por superficie, D-1 con gates completos, Companion físico, versionado/build/instalación, push y release.

## V8 · Estudio y preferencias compartidas

En Chromium 156, el cambio de geometría pasó de 14 px a 999 px en el botón de diagnóstico y en Chat. Dos ventanas compartieron el acento coral y la misma revisión. Se probaron reinicio del documento, conflicto entre ventanas, deshacer, conservación de excepciones, unificación selectiva, selección múltiple y recuperación de herencia. El error de cuota dejó el borrador abierto. Siete importaciones malformadas se rechazaron.

Se revisaron la [galería](evidence/V8/studio.png) y el [inspector de grupo](evidence/V8/group.png). La columna estrecha dividía nombres y escondía la cabecera. Se corrigió la composición y el foco inicial. Se aisló el desplazamiento residual al pasar de Interfaz a Movimiento. Pasaron tres recorridos consecutivos de cinco pestañas en tres tamaños de ventana.

La [matriz de estilos](evidence/V8/surfaces.json) recorre 38 superficies y 24 estilos mediante la vista previa de producción. Verifica el montaje, los tokens de superficie y tema, la forma solicitada, la identidad del renderer y la inactividad de Magic Pen. Esta evidencia de navegador no acredita los dispositivos físicos ni los resultados operativos de los servicios externos. La instalación y la publicación se validan con recibos separados.
