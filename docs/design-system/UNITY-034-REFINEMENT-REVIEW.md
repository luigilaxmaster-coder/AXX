# AXX 0.34.0 — Revisión de refinamiento visual (PROJECT UNITY)

Fecha: 2026-12-17
Commit de código revisado: `363627f6` (build definitivo `0.34.0`)

## Autorización

El propietario solicitó explícitamente la revisión integral **PROFESSIONAL PRODUCT REFINEMENT**
(«Revisa visualmente todas las superficies nuevas y existentes. Corrige tamaños, proporciones,
márgenes, tipografía, iconos, scroll, redimensionamiento, DPI, estados y desbordamientos.
Preserva estrictamente la línea gráfica original de AXX») y la corrección de los defectos
detectados antes de cerrar la entrega. Esta revisión documenta el único cambio en un archivo
protegido por `mobile/design-baseline.json`.

## Alcance del cambio protegido

Archivo: `1.AXX/scripts/chat-workspace.css`
Hash anterior: `68478a9e2f976d285af50489ab74c20b1b1e6a272da416ae98f7bb30640f3daa`
Hash nuevo: `8df6d8a56779c480...` (ver `mobile/design-baseline.json`)

Cambio: tres reglas nuevas para presentar los parámetros técnicos de una operación dudosa
dentro de un `<details>` colapsable (`#cw-operation details`, `summary` y `pre`), de modo que
el chat muestra una descripción legible («Subir volumen · 2 pasos») en lugar de JSON interno.
No se modificaron tokens de color, tipografía, radios, materiales, sombras, animaciones ni
la apariencia guardada del usuario.

Cambios visuales adicionales fuera de archivos protegidos (sin impacto en el baseline):
- `1.AXX/scripts/simplicity.js` + `simplicity.css`: los atajos de Inteligencia y Ollama del
  chat salen del encabezado de 40 px (donde se solapaban con Voz/Orden voz) y pasan a una fila
  contextual propia, compacta y con ajuste de línea; controles con área táctil y foco visibles.
- `1.AXX/scripts/notch/notch.css` + `spaces-portal.js`: la galería de Spaces en Notch se
  contiene en el ancho del panel (sin desbordamiento horizontal), usa rejilla adaptativa de
  2 columnas/1 columna, tarjetas compactas con estado legible y ordena primero los Spaces
  listos; se corrigió la barra de herramientas que se pintaba como texto literal.
- `backend/workspaces/auto_window.py`: identidad de aplicaciones UWP (Calculadora) por alias
  exacto de título, manteniendo proceso/UIA reales.

## Evidencia de antes y después

- Antes del ajuste: `build/unity-0.34.0-candidate-audit/iface-01-chat.png` (encabezado solapado
  y tarjeta con JSON de otro chat), `build/unity-0.34.0-candidate-audit/iface-04-notch-spaces.png`
  (galería desbordada), `build/unity-0.34.0-candidate-audit/iface-06-magic-pen.png`.
- Después del ajuste (binario instalado definitivo): capturas `iface-01-chat.png`,
  `iface-02-ollama-center.png`, `iface-03-design-lab.png`, `iface-04-notch-spaces.png`,
  `iface-05-notch-spaces-detail.png`, `iface-06-magic-pen.png` y flujo grabado en el paquete
  `Documents/evidencia/AXX-0.34.0-<hash>-<commit>/`.

## Comprobaciones de regresión registradas

- `python scripts/test-simplicity-ui.py` → PASS (contrato de UI del hub).
- `python scripts/test-spaces-portal.py` → PASS (galería, filtros, misión y visor en fixture).
- `node 1.AXX/scripts/notch/test-notch-core.cjs` y `test-notch-ui.cjs` → PASS.
- `python scripts/verify-design-lab-editing.py` → PASS (preview transaccional, apply/undo,
  export/import y persistencia; sin tocar la apariencia guardada durante la prueba).
- `python scripts/validate_companion.py --output build/companion-validation.json` → PASS
  (contrato Companion, renderer móvil, backend y navegador).
- `python scripts/unity_034_acceptance.py` y `scripts/unity_034_interface_acceptance.py`
  sobre el binario instalado → resultados en el paquete de evidencia.

## Límites

La revisión preserva la identidad Obsidian / cromo líquido / Liquid Glass y los overrides por
ventana, grupo, Act, Space y widget. No se refrescó ningún otro hash del baseline. La
aceptación física Android continúa pendiente por ausencia de dispositivo autorizado.
