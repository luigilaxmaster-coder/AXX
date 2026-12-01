# OMNIS: estado de implementación

Checkpoint de código consolidado: `4615de6`+ (Incremento 05 Antigravity sobre `codex/axx-omnis`, continuando `e3bd828` y `c70cadc`).
Escritorio 0.23.15 (fuente), Android de la rama reconciliado a **0.2.30 / code 51** (widgets de Claude recuperados). Ninguna instalación o publicación estable sustituida.

## Incremento actual

En desarrollo: [incremento 05 — consolidación Antigravity, proveedores reales y Android 0.2.30](INCREMENT-05-ANTIGRAVITY-CONSOLIDATION.md).
Incremento anterior: [incremento 04 — integración operativa](INCREMENT-04-ACTIVE-INTELLIGENCE.md).
Recuperación y conciliación actual: [RECOVERY-20261201.md](RECOVERY-20261201.md).
Percepción, DPAPI, presupuestos y aceptación Claude real: [informe técnico](RECOVERY-PERFORMANCE-PROVIDERS-20261201.md).
Invalidación por WinEvents, frescura estricta y límites por aplicación: [evidencia](WINDOW-EVENTS-20261201.md).
Guardian, hallazgos de requisitos y protección del prefijo confirmado: [integración](REQUIREMENT-INTELLIGENCE-20261201.md).
Aceptación actual, fingerprints, métricas finales y Android instalado posterior: [RECOVERY-ACCEPTANCE-20261201.md](RECOVERY-ACCEPTANCE-20261201.md).
Incluye escena semántica, auditoría independiente, continuidad ejecutable tipada,
handoff ACT, guía nativa y evaluación de capacidades; validación final pendiente.
La directiva integral G0–G12 permanece vigente. No se sustituyó la instalación estable.
Los recibos del incremento 03 y pruebas intermedias son históricos; no certifican
por sí solos las fuentes actuales. CUA read tiene binario oficial fijado y
negociación MCP real; la compilación desde fuente sigue bloqueada por MSVC Spectre.

El [informe técnico del incremento 03](INCREMENT-03-SENTINEL-LIVE-CONTEXT.md) documenta
Sentinel por ventana y Live Context en el chat existente. El [contrato visual](SENTINEL-UI.md)
registra el rediseño solicitado por el usuario en este chat.

- Captura dirigida real con HWND/PID/inicio del proceso, escritorio interactivo y geometría.
- Modos al preguntar, adaptativo, enfocado y guía activa; no se consulta un modelo por frame.
- Permisos separados de observación, retención y envío; destinatario exacto y política de admisión por intento.
- Evidencia textual efímera, metadata en el EventHub existente, proyección contextual y respuesta con procedencia.
- Revocación, olvido, caducidad y cambios de perfil impiden reutilizar una autorización antigua.
- Inspector visual de Fuente / Permisos / Evidencia, temas compartidos, teclado y barra compacta en el chat.
- Gates OMNIS OFF por defecto. `SOURCE_PLANNING_READY=False` conservado.

## Evidencia

`build/omnis/increment-03/acceptance.json` concentra los recibos y hashes finales.
No confundir un recibo anterior con el candidato actual. La regresión backend de
235 pruebas pasó; su recibo combinado se invalidó por cambios posteriores de UI.
Los 66 fingerprints backend del momento de esa ejecución se contrastan aparte:
no cambiaron con el rediseño visual. La aceptación de UI y host nativo pasó
contra sus fuentes finales. Compatibilidad PC/teléfono PASS: 202 pruebas, una
omisión y recibo final sin drift. Cuatro pruebas de UI aprobadas más comprobación
de pausa; matriz de 83 criterios. La revisión visual es propia.

El harness nativo utiliza un Tauri de desarrollo con identificador y datos propios,
IPC real, dos ventanas WPF desechables y un modelo local existente. Distingue su
resultado del harness de navegador que sustituye únicamente el transporte IPC.
No acredita instalación estable, micrófono físico, transición a lock ni visión de
contenido sin accesibilidad. El detalle concreto del resultado está en los recibos.

## Continuidad del alcance

El [incremento 02](INCREMENT-02-CONTEXT-CONTINUITY.md) conserva el EventHub,
proyecciones, supervisión de journals Connect, checkpoints y preparación local de
handoffs. Sus evidencias son históricas para aquel candidato.

| Gate | Situación |
|---|---|
| G0 | Auditoría y fixtures; baseline instalado prolongado pendiente |
| G1 | Journal, generaciones, proyección y barreras implementados |
| G2 | Vertical Sentinel/Live Context implementada; aceptación general parcial |
| G3 | CUA read y guía de ventana móvil acreditados; mutación, scroll, DPI mixto y grounding general pendientes |
| G4 | Lectura de journals seleccionados; aceptación real por conector pendiente |
| G5 | Sufijo tipado y handoff ACT/Codex/Claude API reales; recuperación nativa durable acreditada; transferencia mutable general pendiente |
| G6 | Barreras de verificación; criterios generales y repair loop pendientes |
| G7–G9 | Aislamiento, anticipación y Evolution conservan sus gates |
| G10 | PC/móvil fuente PASS; Samsung instalado 0.2.30 posterior a la rama, gateway estable sin listener; aceptación física del candidato pendiente |
| G11 | Mil efectos y 30 min de componentes aprobados; ocho horas y estrés nativo completo pendientes |
| G12 | Sin instalación/publicación de este experimento |

Detener Sentinel y desactivar su flag revoca fuentes sin borrar bases, pairing o
credenciales. Los datos de prueba se aíslan de la instalación estable. Las respuestas
previas del historial manual siguen las reglas de olvido existentes.
