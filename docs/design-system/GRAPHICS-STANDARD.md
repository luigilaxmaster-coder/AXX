# AXX GRAPHICS STANDARD 1.0
## 1. Identidad y fuentes
Dirección: Spatial Industrial Luxury. Cristal ahumado, metal líquido, precisión industrial, controles físicos, composición espacial y claridad. Evitar neón excesivo, glassmorphism genérico, tarjetas repetitivas y decoraciones sin función. Preservar renderer, formas, paletas, materiales y preferencias del avatar. El verde lima es una variante, no una imposición.

Referencias visuales originales: `references/01.png` a `04.png` (en orden de entrega). Estudiar materialidad, proporciones, jerarquía, reflexión y continuidad; no copiar marcas ni interfaces. Referencias funcionales y técnicas:
- Jarvis: https://www.getjarvis.eu/ — asistencia contextual.
- Apple Design Resources: https://github.com/fvanlookeren-bit/apple-design-resources — leer SKILL.md y tokens.
- Apple HIG: https://developer.apple.com/design/human-interface-guidelines/ — materiales, movimiento, tipografía, accesibilidad.
- QuickLiquid: https://github.com/amarnath3003/quickLiquid — leer skills/quick-liquid/SKILL.md y referencias de integración, óptica, movimiento y diagnóstico; validar API publicada.
- Raycast: https://www.raycast.com/ — comandos, compactación y personalización.
- Nothing: https://nothing.tech/ y Teenage Engineering: https://teenage.engineering/ — instrumentación.
- Linear: https://linear.app/ — organización y densidad.
- Shapr3D: https://www.shapr3d.com/; Plasticity: https://www.plasticity.xyz/; Spline: https://spline.design/ — workspaces profesionales.
- NotchNook: https://getnotchnook.com/; Boring Notch: https://github.com/TheBoredTeam/boring.notch — transformaciones espaciales.
- Apple Music: https://music.apple.com/; Endel: https://endel.io/ — continuidad audiovisual.
- Arc: https://arc.net/; Ableton: https://www.ableton.com/; Rainmeter: https://www.rainmeter.net/; Widgy: https://widgy.app/; FancyZones: https://learn.microsoft.com/en-us/windows/powertoys/fancyzones — organización, paneles y personalización.

## 2. Fundamentos (valores iniciales, sujetos a validación)
Usar tokens semánticos compartidos. Espaciado 2/4/6/8/12/16/20/24/32/40/48/64 CSS px. Radios de referencia 6/10/14/18/24/28/36/pill; coordinar curvas anidadas. Texto 14 px base, etiquetas 12–13, títulos 22–32; escala de usuario. Números tabulares en métricas; código monoespaciado. system-ui en Windows no garantiza SF; tracking de Apple solo para la fuente correspondiente. No redistribuir fuentes sin licencia. Paleta inicial oscura: canvas #080C12, surface #111821, raised #1A2430, text #F1F4F8, muted #AAB7C7. Clara: canvas #E9EEF3, surface #F6F8FA, text #18212C, muted #526173. Validar contraste efectivo sobre fondos representativos.

## 3. Componentes y materialidad
| Material | Uso | Implementación |
|---|---|---|
| Solid | Código, datos y textos extensos | CSS estable |
| Frosted | Configuración e inspectores | CSS o QuickLiquid regular |
| Smoked | Widgets | Tintado, reflexión, profundidad |
| Optical | Radial, notch, comandos | QuickLiquid thin/clear según API |
| Adaptive | Superficies flotantes | Selección por contexto y presupuesto |

Separar capas de posición, interacción, óptica y contenido. Los efectos decorativos no capturan puntero. Mantener texto nítido. Una instancia óptica por host; montar, actualizar y destruir conforme a la API real. Empaquetar localmente con esbuild; no introducir React por necesidad del efecto. Probar SVG/refacción en WebView2. No asumir que el escritorio externo es un backdrop disponible; usar fallback local sin capturas continuas decorativas. Integrar con Axx.graphics y Axx.performance existentes si siguen presentes en la rama.

Cada botón, toggle, slider, input, menú, tab y control de ventana debe implementar estados aplicables: reposo, hover, presión inmediata, foco, selección, carga, error, disabled. Controles semánticos, navegación por teclado, nombres accesibles y contraste. No bloquear acciones por animaciones.

## 4. Ventanas, scroll y layout
Distinguir host espacial del avatar, ventanas nativas, paneles DOM, popovers y overlays. No activar resize global indiscriminadamente en el host transparente. Para superficies móviles usar mecanismo nativo existente o Pointer Events + capture en panel DOM; nunca dos autoridades simultáneas. Arrastre 1:1, ocho regiones de resize, cursores direccionales, cancelación, foco, posiciones persistentes, recuperación de ventanas fuera de pantalla, DPI y multi-monitor. Excluir botones, inputs, scroll y canvas de las regiones de arrastre.
Scroll nativo por defecto: auditar overflow, min-block-size/min-inline-size, clipping y wheel; no interceptar globalmente. Scrollbar compacto, estándar y accesible; no ocultar acceso. Chat mantiene anclaje del usuario durante streaming. Grid/Flex/Container Queries; adaptar estructura a anchura, no escalar toda la interfaz. Paneles plegables y separadores ajustables; nunca ocultar funciones sin alternativa accesible. Validar ventanas pequeñas y texto largo.

## 5. Movimiento y personalización
Movimiento orgánico, interrumpible, reversible, amortiguado. Separar transforms de posición, press y entrada. Arrastre sin easing que retrase el cursor; snap opcional. Valores iniciales: press 60–110 ms, popover 220–320 ms, notch 280–450 ms; ajustar según evidencia. No rAF perpetuo sin actividad. Respetar movimiento reducido y transparencia reducida mediante opciones compatibles.
Personalización: tema claro/oscuro/auto, color, densidad, tipografía, escala, opacidad, material, luz, reflejos, movimiento, posición, tamaño, orientación y widgets. Resolución: defaults → tema → perfil → global → superficie → restricciones de accesibilidad. Previsualizar, cancelar, guardar, restaurar, importar y exportar sin secretos. Validar esquema y límites. Preservar preferencias existentes y autoridad de personaje/tema local en Companion.

## 6. Cobertura del producto
Inventariar todas las superficies reales. Avatar/radial/notch: continuidad espacial con renderer real. Chat: compacto y expandido con misma conversación. Magic Pen: canvas dominante, inspectores y timeline ajustables, conservar geometría y calidad. Acts: estado real, misiones, dependencias, evidencia. Code Studio: Monaco, terminal, Git y paneles ajustables, sin distorsión. Multimedia: composición por widget, carátula y letras reales. OMNIS: señalamiento preciso y privacidad. Voz/dictado: controles y estados reales. Ajustes/proveedores/memoria/Connect/Flow Library: jerarquía, búsqueda, formularios legibles. Companion: adaptar al tacto, orientación y teclado, mantener /v1. Incluir menús, errores, vacíos, carga, onboarding, notificaciones y demás superficies descubiertas. Ninguna función puede desaparecer por el rediseño.

## 7. GUI de referencia — contrato de implementación
Crear un Design Lab de desarrollo local que importe los mismos tokens, componentes, materiales, adaptadores y controladores del producto. No duplicar HTML/CSS ni crear un renderer de muestra como sustituto. Registrar cada componente y estado, con referencia visual, tema, densidad, escala, material y viewport. Montar en fixtures aisladas sin efectos externos, credenciales ni acciones reales no autorizadas. Proveer vistas de componentes, ventanas, scroll, split panes, avatar/notch real, widgets y workspaces; controles de tema, tamaño, movimiento, material y contraste; casos de texto largo, error y carga. Permitir capturas reproducibles con IDs estables y comparación antes/después. Mantener la GUI accesible únicamente en desarrollo o diagnóstico autorizado. Si existe un catálogo equivalente, ampliarlo.

## 8. Secuencia y calidad
F0 baseline/diagnóstico; F1 ventanas/input/scroll/layout; F2 tokens/componentes; F3 óptica/movimiento; F4 personalización; F5 todas las superficies; F6 Companion; F7 pruebas visuales/funcionales/rendimiento; F8 build/release autorizado. F1 bloquea la expansión de efectos ópticos. Consultar acceptance.json para gates. Ejecutar validación Companion y protocolos AGENTS.md/release de la rama. No modificar hashes protegidos sin revisión y autorización. Capturar comparativas con contenido, tamaño, tema, dispositivo y estado equivalentes. Revisar con humanos cuando sea viable: puntuación visual no sustituye aprobación ni pruebas reales. No publicar si faltan gates críticos.

## 9. Evidencia independiente del modelo
Guardar por cambio: surface_id, archivo, referencia aplicada, hash/commit, captura anterior/posterior, pruebas con comandos y exit codes, entorno, métricas, revisión y limitaciones. Estados PASS/FAIL/BLOCKED/NOT_RUN. Un resultado no ejecutado nunca es PASS. No autoaprobar baselines generados por el candidato. El modelo puede proponer mejoras, pero los componentes reales, las referencias aprobadas, las pruebas y la revisión determinan la aceptación.
