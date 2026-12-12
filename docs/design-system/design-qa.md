# AXX Fluid Expressive — revisión de implementación

**Commit candidato actual:** `73bc794`. **Resultado general: BLOCKED para aceptación nativa/Companion, rúbrica completa y rebaseline.** Los checkpoints V1, V2 y V5 están registrados abajo; el estado no equivale a una entrega instalada ni publicada.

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
| WIN | BLOCKED | Sin WebView2 instalado, DPI físico, múltiples monitores ni aceptación Windows. |
| SCR | BLOCKED | Harness cubre wheel y scroll; trackpad, operación nativa y revisión completa de scroll anidado no se ejecutaron. |
| LAY | BLOCKED | Tres viewports del harness y captura compacta del Lab; faltan matriz completa, escala de texto y paridad de cada acción. |
| MAT | BLOCKED | Fallback y recursos se ejercitaron en harness; refracción QuickLiquid en host nativo no está verificada aquí. |
| MOT | BLOCKED | El perfil de movimiento reducido está en capturas; falta aceptación de interrupción/reversión en WebView2 y medición idle nativa. |
| PER | BLOCKED | Comparar, cancelación, restauración y persistencia del override pasaron; revisión independiente y todos los casos de import/export de secretos no se certifican aquí. |
| ACC | BLOCKED | Hay foco visible y controles semánticos; falta auditoría de teclado, contraste WCAG AA y escalado en todos los estados. |
| GUI | BLOCKED | Las verificaciones de canvas real, selección y acciones inertes pasaron en harness; falta completar la aceptación del catálogo de estados y la revisión visual por superficie. |
| FUN | BLOCKED | El test frontend cubre funciones existentes seleccionadas; validación Companion rechazada por hash protegido y no hubo comparación nativa instalada. |
| PERF | BLOCKED | `test-graphics-perf` 4/4; faltan CPU/GPU/RAM y p95 comparables en host/instalación real. |
| VIS | BLOCKED | Contact sheet y capturas revisadas; rúbrica independiente ≥90/100 por superficie aún pendiente. |

## Baseline D-1 y entrega

Los candidatos de `chat-workspace.css` e `interface-theme.css` están documentados con hash y evidencia en [baseline-review.md](baseline-review.md), pero `mobile/design-baseline.json` conserva los hashes aprobados. No se completó el rebaseline mientras falten gates críticos. No se cambió `/v1`, Android, el renderer del avatar ni la versión. No se instaló ni publicó.

## Checkpoints de Fluid Expressive

- **V1 — DONE_BROWSER_VERIFIED**, commit `5e63ffc`: tokens de forma, jerarquía de controles y materiales semánticos; 32 capturas antes/después, 42 pruebas frontend, 9 de chat, 4/4 de gráficos, 90 assets y tres viewports de layout. Ver [V1 review](evidence/V1/review.json).
- **V2 — IMPLEMENTED_BROWSER_VERIFIED_BLOCKED_ACCEPTANCE**, commits `1eec8e7` (radial) y `73bc794` (Notch): radial conserva avatar/órbita/hit targets mientras reemplaza el acabado brillante por estados tonales; Notch usa agrupación tonal y el reproductor separado queda acotado a 356×320 como máximo, con scroll y movimiento probados. Las 32 vistas `Axx.FEATURES` se recapturaron en el mismo viewport y su comparación dio delta RGB medio 0. Ver [V2 review](evidence/V2/review.json), [comparación de superficies](evidence/V2/after/before-after-contact-sheet.png), [radial](evidence/V2/after/radial/avatar-radial-1440x900.png) y [Notch](evidence/V2/after/notch/appearance-1536x816.png).
- **V5 — IMPLEMENTED_BROWSER_VERIFIED_BLOCKED_ACCEPTANCE**, commit `320b167`: preview real limitado al canvas, inspector compacto sin solapamiento a 820×620 y 390×844, etiquetas legibles y controles conservados. Ver [V5 review](evidence/V5/review.json).
- **Pendiente de entrega:** native WebView2/DPI, rúbrica visual por superficie, D-1 con gates completos, Companion físico, build/instalación, push y release.
