# PROJECT APEX — registro de implementación y evidencia

El estado operativo canónico permanece en [PROJECT-INFINITY](../omnis/PROJECT-INFINITY.md). Este registro detalla el incremento APEX, sin reemplazar OMEGA ni sus matrices.

## Alcance confirmado

Base OMEGA aceptada `4fa8d206`; handoff SENTINEL rev2 `6ecdec33` conservado mediante merge `bf78bbc6`. La aclaración posterior del propietario limita el rediseño al catálogo ampliado de los seis puntos (Todo, Crear, Organizar y Asistencia). El avatar Obsidian, radial, tentáculos, aplicaciones seleccionadas y apariencia de las demás vistas conservan sus autoridades. Los hallazgos del equipo OpenCode se incorporaron como correcciones verificables en Phase II; no se atribuye una revisión independiente a este incremento.

## Cambios concretos

- Catálogo: muestra las 47 funciones del registro real, búsqueda global, descripciones, nombres completos, cuatro filtros y acciones existentes. Una columna y margen de 12px en anchos compactos; dos columnas en escritorio. Objetivos táctiles de 44px y contraste de texto mínimo 4.5:1 en las combinaciones medidas. La hoja `1.AXX/scripts/feature-catalog.css` reutiliza los tokens existentes y afecta solamente al estado ampliado.
- Favoritos: escritura antes de confirmar, error visible sin perder accesos, foco y scroll conservados. La selección vacía y los accesos de registro tardío sobreviven al reinicio. Se preserva el radial heredado de ocho accesos; se pueden quitar accesos aunque exceda cinco. Las nuevas adiciones mantienen el límite existente de cinco. Transfer ya no reinserta un acceso eliminado.
- Escape: primero borra una búsqueda activa y mantiene abierto el catálogo. Notas y los destinos existentes conservan sus rutas reales.
- Arrastre: la transición configurada de `transform` causaba saltos al soltar paneles, reproducibles también en la base anterior. Se suspende solamente durante el gesto y se restaura después de consolidar la posición. Se preservan las preferencias de movimiento y el renderer original.
- SENTINEL: actualización rev2 de Pillow/pypdf/cryptography, Tokio y exclusiones de empaquetado. El gate Python exige entorno aislado, versiones, lock completo, hashes e informe de instalación. Los detalles y comandos están en [PYTHON-BUILD-LOCK](../../scripts/PYTHON-BUILD-LOCK.md). F-08 y F-09 no acreditan todavía un bundle reconstruido.

## Phase II — cierre de catálogo y LIVE

- Catálogo: cada tarjeta muestra disponibilidad real (`Axx Desktop`, permiso, conexión, micrófono, teléfono o local); el índice busca títulos canónicos y alias; las pestañas cubren las 47 funciones sin huérfanas; 320 px usa pestañas 2×2, tarjetas de una columna con descripción de dos líneas y disponibilidad visible; los iconos se validan a ≥3:1 y el texto a ≥4.5:1. La prueba recorre 18 combinaciones y comprueba que cada función tiene destino real, sin tocar avatar, radial ni renderer.
- LIVE: composer de texto en el HUD conectado a la sesión persistente; `POST /axx-api/live/session/share` habilita o detiene la captura y `perceive(capture=true)` exige consentimiento vigente en servidor; el mute detiene TTS Hybrid e interrumpe/dropea audio Native; «Tomar control» ejecuta la interrupción manual existente; el WebSocket reintenta con `resume_session_id` y fencing del backend; un punto verificado de LIVE se convierte en anotación reversible de Magic Pen cuando hay captura activa.
- El recibo de esta fase está en [evidence/apex-phase2/receipt.json](evidence/apex-phase2/receipt.json). Incluye 18 casos de catálogo, 71 pruebas backend LIVE, UI ONE TOUCH/FREEFALL, 33 de release, 12 de lock, 8 de transferencia y validación sintáctica de 97 scripts.
- Límites de Phase II: la evidencia es browser con frontera Tauri simulada, no WebView2/DPI físico; el test de versión SENTINEL no se ejecutó contra el lock instalado porque este entorno conserva Pillow 12.1.1 y el lock fija 13.0.0; Playwright Node no tiene Chromium local; no se instaló ni descargó software.

## Evidencia de fuente

| Comprobación | Resultado | Evidencia y límites |
| --- | --- | --- |
| Catálogo real | PASS, 18 combinaciones, 0 errores de página | `build/apex-catalog/after.json`; Chromium 156, puente IPC inerte, movimiento reducido. 320/360/390/412 y escritorio, claro/oscuro; DPR emulado 1/1.25/1.5/2. No es DPI físico. Phase II añade disponibilidad, alias, contraste de iconos y cobertura de categorías. |
| LIVE Phase II | PASS browser/unit; nativo pendiente | 71 pruebas backend LIVE; 64 requests ONE TOUCH con composer/takeover/share/mute/reconexión; 20 requests FREEFALL; sin aceptación WebView2. |
| Interacción | PASS, 12 casos | `build/omega-final/apex-radial.log`; arrastre, límites, escala simulada, avatar y tentáculos. La base con fallos queda en `apex-radial-baseline.log`. |
| Design Studio | PASS navegador | `build/omega-final/apex-design-parity.log`; preview, aplicación y recarga, sin prueba WebView2 nueva. |
| Recursos gráficos | PASS, 4 casos | `build/omega-final/apex-graphics-perf.log`; ciclo de recursos y visibilidad. No mide CPU/GPU ni latencia física. |
| Dependencias | PASS, 19 pruebas focalizadas + 33 de entrega | `build/sentinel-targeted-result.json`, lock mínimo de 14 paquetes, pip check y AST PowerShell. La suite Vault aislada carece de win32api; no se declara aprobada. |
| Companion integrado | PASS, 268 aprobadas y 1 skip | [Recibo](evidence/companion-apex-source.json), `build/omega-final/companion-apex-final.log`; 16 contrato, 155 backend (1 skip), 90 navegador, 8 selector. Hashes de inputs finales comprobados; sin APK ni teléfono físico. |

Capturas antes/después e inventario de rutas: [recibo conservado](evidence/apex-catalog/receipt.json), [antes móvil](evidence/apex-catalog/before-light-390.png), [después móvil](evidence/apex-catalog/after-light-390.png), [360px](evidence/apex-catalog/after-light-360.png), [412px](evidence/apex-catalog/after-light-412.png), [oscuro](evidence/apex-catalog/after-dark-390.png) y [escritorio](evidence/apex-catalog/after-dark-1366.png). Los originales y casos DPR están en `build/apex-catalog/`. El `before.json` conserva el SHA del HTML anterior; `after.json` identifica los inputs finales. Las imágenes corresponden al renderer real con frontera nativa simulada, sin datos privados ni inferencias. La revisión visual es propia.

## Continuación VERTEX

El refinamiento posterior (BYOK sin tope local con autorización por conexión, paleta Obsidian, Inteligencia, Música y Spaces) se registra en [PROJECT-VERTEX](PROJECT-VERTEX.md). No modifica el catálogo APEX ni sus recibos.

## Límites y continuidad

- Defender Bearfoos/Microsoft sigue pendiente. Sin exclusiones, restauración de cuarentena, ejecución de candidatos cuestionados, instaladores nuevos ni publicación.
- CSP restrictiva y retirada de `withGlobalTauri` siguen pendientes de integración y prueba nativa; no se presenta `csp: null` como remediado. La firma por sí sola no cierra Defender.
- Continúan pendientes el lock Windows completo y el bundle verificado, SBOM/avisos actualizados del artefacto, licencia de redistribución del corpus, opcionales Piper/FreeLLMAPI, controles Android y firma, según el [handoff SENTINEL](../security/SENTINEL-CODEX-HANDOFF.md). No se ampliaron instalaciones para simular su cierre.
- Se conservan Ollama Cloud, Gemini Native, Hybrid independiente, REFLEX, MOSS, Laya opcional y la reserva AX Connect del 30%; no se cambian rutas ni se hacen inferencias facturables en este incremento.
- [R01–R89](PRESENCE-ACCEPTANCE.csv), [FF01–FF30](FREEFALL-PARITY.md) y OMEGA V mantienen su clasificación histórica. Las nuevas pruebas se añaden como evidencia de fuente; no promueven aceptación instalada, humana, telefónica ni de ocho horas.

Implementación: `3f550350` (catálogo), `b3b4cdb4` (SENTINEL), `e3b8d4eb` (contrato/recibos), `2864c0ac` (candidata 0.37.1 y lock aislado) y el incremento Phase II de catálogo/LIVE. La matriz añade evidencia de fuente sin cambiar sus estados. Tras resolución externa legítima se podrá preparar otra candidata y ejecutar aceptación nativa/física; no queda autorizada aquí una compilación, instalación o publicación.
