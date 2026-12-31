# PROJECT SKYLINE — FINAL CONVERGENCE
## Recuperación de Claude, evolución integral y aceptación de AXX

Claude agotó su cuota. Asume la continuación completa del proyecto sin reiniciar ni perder su trabajo.

## 1. RECUPERACIÓN OBLIGATORIA

Repositorio:
https://github.com/luigilaxmaster-coder/AXX

Rama Claude:
claude/axx-vertex

HEAD remoto confirmado:
6deb71511cf2f060f89e84a1c29a7a4490f99b5e

Rama OMEGA:
codex/axx-omega-final-convergence

HEAD remoto conocido:
63ad1ac573e3f60a47a906711657a1d393a688b3

Worktree Claude:
C:/Users/luigi/Desktop/axx2/.claude/worktrees/axx-product-refinement-277992

Worktree Codex anterior:
C:/Users/luigi/.codex/worktrees/axx-0371-package/axx2

Claude partió del checkpoint local 332cfb4f y posteriormente integró el trabajo de Codex.

Antes de modificar nada:

- Ejecutar git fetch.
- Enumerar worktrees.
- Inspeccionar HEAD, git status, git diff, archivos nuevos, commits locales y remotos.
- Recuperar cambios de Claude que todavía no se hayan subido.
- Comprobar procesos activos y pruebas pendientes.
- Preservar trabajo sin commit y evidencias.
- Comparar ramas por ancestros y contenido.
- Evitar cherry-picks duplicados.
- Crear un checkpoint de recuperación seguro.

Continuar sobre la base más completa, preferiblemente VERTEX, mediante una rama de convergencia revisada:

codex/axx-skyline-final

No hacer reset destructivo, force push ni sobrescribir trabajo ajeno.

## 2. DOCUMENTACIÓN CANÓNICA

Leer AGENTS.md y consultar:

- docs/hyperdrive/PROJECT-VERTEX.md
- docs/hyperdrive/PROJECT_INFINITY.md
- docs/omnis/PROJECT-INFINITY.md
- docs/hyperdrive/PROJECT-APEX.md
- docs/hyperdrive/PROJECT-APEX-PHASE-II.md
- docs/hyperdrive/PROJECT_PRESENCE.md
- docs/hyperdrive/FREEFALL-PARITY.md
- docs/hyperdrive/NATIVE-INTELLIGENCE.md
- docs/hyperdrive/ONE-TOUCH-LIVE.md
- docs/hyperdrive/PRESENCE-ACCEPTANCE.csv
- docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md
- docs/security/SENTINEL-CODEX-HANDOFF.md
- docs/security/SENTINEL-FINAL-VERIFICATION.md
- docs/security/APEX-CSP.md
- docs/design-system/GRAPHICS-STANDARD.md
- docs/releases/0.37.1.md
- scripts/PYTHON-BUILD-LOCK.md

Resolver contradicciones mediante HEAD, diffs, hashes y evidencia reciente.

No repetir auditorías completas.

## 3. CONSERVAR EL TRABAJO DE CLAUDE

Los siguientes commits contienen mejoras válidas que deben preservarse y verificarse:

e59b2b58 — autorización BYOK sin tope local por identidad de conexión.

8d541595 — paleta Obsidian, Inteligencia y Música.

17453e60 — reorganización de Spaces.

09516594 — integración de controles LIVE de Codex.

3b469963 — delegación multi-Act mediante TaskGraph y /teams/run.

012b73e3 — correcciones del lienzo de equipos y resultados.

749d1194 — hibernación de Spaces.

8e3c130c — conversar con el Act asignado.

1649e1f4 — optimización del etiquetado accesible.

ec350d70 — modos Automático y Económico.

25fddc12 — Smart Intake.

0b3334fb — simplificación visual de Acts.

6445d02c — previews reales de navegador.

35c1de84 — preferencias de routing.

0474aef6 — acceso LIVE desde Notch.

5a866568 — integración y estabilización reportadas.

6deb7151 — Spaces Studio 2.0, miembros persistentes, cuatro vistas y optimización de canvas de tentáculos.

Verificar también commits locales posteriores.

No volver a construir Spaces Studio desde cero. Evolucionarlo sobre esta implementación.

## 4. CIERRE DE ESTABILIZACIÓN

La última suite backend reportada por Claude:

3085 PASS.

10 FAIL.

24 SKIP.

Reconciliar:

- Tres bloqueos relacionados con npm/Monaco.
- Seis fallos reproducibles heredados.
- Un timeout intermitente DeskDive.

Revisar los contratos de las herramientas OMNIS, generadores Magic Pen y expectativas del prompt.

No modificar tests únicamente para conseguir PASS.

Resolver defectos del producto cuando existan.

Actualizar fixtures exclusivamente cuando el contrato real haya evolucionado legítimamente.

Conservar correcciones de reutilización de PID, hora de creación y Popen.wait() en pruebas ai-memory.

Verificar lifecycle de producción independientemente.

Resolver el harness de captura nativa, CSS real, backendReady, viewport y geometría residente.

## 5. MONACO Y SEGURIDAD

Claude identificó DOMPurify obsoleto en Monaco generado:

Bundle observado: 3.4.15.

node_modules observado: 3.4.18.

Lock esperado: 3.5.0.

Verificar estado efectivo.

Regenerar dependencias mediante lockfile revisado, npm ci --ignore-scripts y prepare-monaco.cjs conforme al contrato vigente.

Si requiere acceso de red o autorización no disponible, solicitar únicamente ese requisito.

No copiar node_modules ni bundles obsoletos desde otro checkout.

Preservar CSP restrictiva y remediaciones SENTINEL.

Verificar IPC, capabilities, hashes, lock Python, SBOM, licencias y procedure-library.zip.

No incorporar dependencias innecesarias.

## 6. OPTIMIZACIÓN GLOBAL

Claude reportó:

Ocupación del hilo principal:
23.75% → 12.92% en reposo.

Mutaciones DOM:
230 → 24 por segundo.

Después de recorrer 42 superficies:
18.6% y 51 FPS.

Recuperar sus últimas modificaciones locales y completar el perfilado.

Revisar:

- Companion.tick.
- MusicStudio.sync.
- ActionDesk.sync.
- interactiveRegions.
- Canvas.
- WebGL.
- Tentáculos.
- Timers.
- Listeners.
- Workers.
- Capturas.
- Recursos de ventanas cerradas.

Implementar actualizaciones por eventos, caché, dirty flags, render bajo demanda, invalidación selectiva y suspensión de superficies invisibles.

La reproducción musical puede continuar aunque su interfaz esté cerrada.

No reducir arbitrariamente la calidad gráfica.

Comparar baseline y candidato bajo condiciones equivalentes.

No confundir ocupación del hilo principal de Chromium con CPU total.

## 7. SPACES STUDIO 2.0 — PRIORIDAD PRINCIPAL

El commit 6deb7151 ya incorpora:

Overview.

Live.

Misiones.

Focus.

Asignación de Acts.

Arrastre para reorganizar.

Smart Intake.

Miembros persistentes.

Actividad.

Previews disponibles.

Controles de misión.

Evoluciona esta base hasta convertirla en una experiencia de trabajo inteligente realmente nueva.

Quiero que Spaces sea el centro operativo de AXX.

Mejorar profundamente:

- Galería espacial estilo Mission Control.
- Live Viewer.
- Aplicaciones vinculadas.
- Contextos de navegador.
- Ventanas independientes cuando sean compatibles.
- Proyectos y archivos.
- Cursores virtuales correlacionados con acciones.
- Mission Flow visual con dependencias reales.
- Drag/drop entre Spaces.
- Asignación de equipos.
- Chat contextual.
- Actividad en tiempo real.
- Control manual.
- Handoff.
- Hibernación.
- Recuperación.
- Ejecución en segundo plano.
- Gestión de recursos.

Reutilizar los contratos de:

backend/workspaces/spaces.py

backend/agents/http_api.py

1.AXX/scripts/spaces/spaces-studio.js

1.AXX/scripts/spaces/spaces-studio.css

1.AXX/scripts/notch/spaces-portal.js

Y los servicios existentes de CUA, TaskGraph, Guardian y OMNIS.

No crear otro runtime.

No crear doce máquinas virtuales.

No simular aislamiento, cursores, capturas o actividad.

Quiero una experiencia visual completamente renovada, pero respaldada por ejecución real.

## 8. ACTS Y EQUIPOS

Conservar los doce especialistas existentes:

ATLAS, FORGE, PRISM, SCOUT, LEDGER, CHRONOS, SENTINEL, ARCHIVE, OPERATOR, PULSE, MUSE y FLOW.

AXX como coordinador.

Mejorar:

- Especialización efectiva.
- Herramientas por función.
- Modelos.
- Contexto.
- Memoria.
- Presupuesto.
- Permisos.
- Equipos.
- Delegación.
- TaskGraph.
- Handoff.
- Resultados.
- Cancelación.
- Recuperación.

Aprovechar el pipeline /teams/run ya incorporado.

El propietario debe poder decir:

«Pon a FORGE a trabajar en el código, a PRISM en el diseño y a SENTINEL a verificarlo, mientras seguimos hablando».

El sistema debe organizar dependencias, ejecutar nodos independientes en paralelo y verificar resultados.

No duplicar agentes ni motores.

## 9. SKYLINE — EXPERIENCIA PROPIA DE SKYDIVE

Completar la integración de AXX LIVE con Acts, Spaces y Magic Pen.

Quiero:

- Conversación audiovisual natural.
- Texto durante conversación.
- Percepción contextual.
- Grounding.
- Control de aplicaciones.
- Acciones verificadas.
- Anotaciones.
- Full-duplex.
- Barge-in.
- Interrupciones.
- Correcciones.
- Silencio.
- Takeover.
- Reconexión.
- Continuidad.
- Delegación mientras conversamos.

Reutilizar Native, Hybrid y REFLEX.

No crear un segundo sistema Live.

Estudiar selectivamente:

https://github.com/walidboulanouar/freefall

https://github.com/MiG-NJU/MiniSkydive

https://github.com/lymvista/DeskDive

https://github.com/trycua/cua

https://github.com/microsoft/UFO

https://github.com/Anil-matcha/open-skydive

https://github.com/NandhaKishorM/laya

https://github.com/livekit/agents

https://ai.google.dev/gemini-api/docs/live-api

https://docs.ollama.com/api

https://platform.openai.com/docs/guides/realtime

Verificar vigencia, licencia, procedencia y compatibilidad antes de incorporar código.

No importar repositorios completos.

Superar a Skydive/Freefall es un objetivo que debe demostrarse mediante benchmarks comparables.

## 10. INTELIGENCIA Y MODELOS

Claude ya consultó los catálogos reales.

Conservar preferencias:

- Automático como modo predeterminado para perfiles nuevos.
- DeepSeek Flash para Rápido.
- MiMo Pro para Máxima calidad.
- Ollama Cloud operativo principal.
- REFLEX para acciones deterministas.
- Gemini Live para conversación audiovisual.
- MOSS para Hybrid.
- Piper como alternativa.
- Laya opcional.
- AX Connect con reserva 30%.

Catálogo reportado:

deepseek-v4.1-flash

mimo-v2.6-pro

mimo-v2.6-flash

kimi-k2.7-code

deepseek-v4-pro:0813

glm-5.4

kimi-k3.1-pro

Gemini:

gemini-live-1

gemini-live-duplex-1

gemini-3.8-live

gemini-4-live

gemini-3.1-flash-live-preview

Verificar disponibilidad efectiva y capacidades.

Mantener gemini-live-1 mientras una alternativa no demuestre mejor funcionamiento mediante pruebas autorizadas.

Configurar automáticamente las conexiones válidas.

Conservar Vault y el gate BYOK implementado por Claude.

Sin tope monetario local requiere autorización específica por conexión e identidad de credencial.

No eliminar cuotas del proveedor, ledger, cancelación, concurrencia o protección contra bucles.

No comprar créditos.

No cargar modelos locales pesados.

Solicitar únicamente credenciales o autorizaciones realmente faltantes mediante mecanismos seguros.

## 11. REDISEÑO ABSOLUTO

Quiero que reorganices visualmente TODO AXX.

Referencia:

https://developer.apple.com/design/human-interface-guidelines/

No solamente modificar colores.

Reorganizar arquitectura de información, navegación, jerarquías, componentes, agrupaciones, preferencias y flujos.

Revisar las 42 superficies identificadas y cualquier otra existente:

Inicio, Chat, LIVE, catálogo, Inteligencia, Modelos, Proveedores, Ajustes, Acts, Spaces, Magic Pen, Code Studio, Notch, Radial, Avatar, Música, Widgets, Dictado, Grabación, Conversores, Memoria, Economía, Autonomía, Privacidad, Dispositivos, Companion, Diagnóstico, menús, modales y overlays.

Aplicar:

Minimalismo.

Menos texto.

Materiales premium.

Controles intuitivos.

Movimiento fluido.

Tipografía consistente.

Divulgación progresiva.

Acciones principales visibles.

Ajustes avanzados plegados.

Preservar Obsidian.

Preservar el avatar original y sus tentáculos.

No eliminar capacidades existentes.

Design Studio debe ser la autoridad visual global, con personalización por grupo, ventana, componente y Act.

No dejar ningún apartado desconectado visual o funcionalmente.

## 12. PRUEBAS OBLIGATORIAS

Reutilizar los harnesses existentes, incluyendo:

scripts/test-spaces-studio-ui.py

scripts/test-apex-catalog.py

scripts/test-freefall-live-ui.py

scripts/test-one-touch-live-ui.py

scripts/measure-renderer-idle.py

scripts/validate_companion.py

scripts/omega_v5_acceptance.py

Verificar rutas y argumentos reales.

Ejecutar pruebas:

Unitarias.

Integración.

E2E.

Playwright.

Concurrencia.

Cancelación.

Persistencia.

Reconexión.

Autorización.

Privacidad.

Regresiones visuales.

Rendimiento.

Capturar antes/después con los mismos datos, tamaños y temas.

Probar 320, 360, 390, 412, 1024, 1366 y 1920 px según corresponda.

Contraste normal 4.5:1.

Contraste no textual aplicable 3:1.

Navegación por teclado.

Reduced motion.

DPI y multimonitor.

No confundir DPR emulado con DPI físico.

## 13. ESCENARIO INTEGRAL DE ACEPTACIÓN

En entorno seguro y autorizado:

1. Iniciar LIVE.
2. Conversar.
3. Preguntar sobre pantalla.
4. Señalar un elemento.
5. Ejecutar una acción de ensayo.
6. Interrumpir.
7. Corregir el objetivo.
8. Delegar a varios Acts.
9. Crear y asignar Spaces.
10. Observar actividad real.
11. Conversar mientras trabajan.
12. Transferir un archivo de ensayo.
13. Tomar control manual.
14. Devolver control.
15. Simular pérdida de conexión.
16. Recuperar sesión.
17. Hibernar Spaces.
18. Reiniciar.
19. Recuperar misiones sin duplicar efectos.
20. Verificar resultados.
21. Liberar recursos.

Ejecutar primero con fixtures y luego físicamente cuando se satisfagan los gates.

Registrar niveles de evidencia:

SOURCE.

UNIT.

BROWSER_FIXTURE.

PROVIDER_REAL.

NATIVE.

INSTALLED.

PHYSICAL.

No promover evidencia artificialmente.

## 14. SEGURIDAD Y BLOQUEOS

Defender debe permanecer activo.

Microsoft/Bearfoos continúa pendiente según el último estado conocido.

Verificar si existe una resolución nueva.

No desactivar protección.

No restaurar cuarentena.

No crear exclusiones.

No ejecutar candidatos cuestionados.

No instalar ni publicar sin satisfacer los gates correspondientes.

No modificar main sin autorización.

Continuar todos los trabajos independientes de fuente.

## 15. EFICIENCIA DEL PLAN

No repetir análisis anteriores.

Recuperar los checkpoints de Claude.

Trabajar por deltas.

Reutilizar componentes, símbolos y contratos.

Razonamiento medio por defecto.

Alto solamente para seguridad, arquitectura, concurrencia y errores difíciles.

No releer archivos masivos innecesariamente.

No repetir suites completas después de cada modificación.

Agrupar regresiones.

Regenerar Companion una vez sobre inputs finales estables.

No realizar inferencias facturables innecesarias.

No crear múltiples agentes que dupliquen el mismo trabajo.

## 16. ENTREGA FINAL

Actualizar PROJECT_INFINITY y PROJECT-VERTEX.

Conservar PROJECT APEX, OMEGA V, R01–R89, FF01–FF30 y SENTINEL.

Commit y push por lotes.

Registrar:

Código.

Cambios visuales.

Efectos verificados.

Pruebas.

Benchmarks.

Capturas.

Configuración.

Bloqueos.

Estado final.

No detenerte en otro informe.

Recupera, integra, organiza, configura, implementa, optimiza, prueba, corrige y entrega.

El objetivo es terminar un producto usable, no generar otro plan de desarrollo.