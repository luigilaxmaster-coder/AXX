# AXX Nexus — Matriz de Requisitos (256/256)

Estado diferencial actualizado tras cierre autónomo sobre `codex/axx-nexus-core-convergence`: **76 `VERIFIED_INTEGRATION`**, **177 `PARTIAL`**, **0 `MISSING`**, **3 `UNSUPPORTED`**, **0 `UNASSESSED`**.

| ID | Grupo | Título | Estado | Brecha actual |
|---|---|---|---|---|
| F-001 | percepcion | Preguntar sobre la pantalla | PARTIAL | Falta pregunta sobre ventana nativa del candidato. |
| F-002 | percepcion | Conversar por voz sobre lo visible | PARTIAL | Screenshots/visual pixels are discarded (`images_sent: False`, `visual_capture_status: PERMISSION_REQUIRED` — no VLM visual screen reading in voice chat); `sentinel.js` forces `prefs.axx_tools = false` so live voice screen Q&A cannot use tools in the same turn. |
| F-003 | percepcion | Navegar aplicaciones desconocidas | PARTIAL | Falta recorrido de aplicación inédita e interacción nativa. |
| F-004 | percepcion | Investigar la página actual | PARTIAL | Requires an explicit CDP-configured browser session (no automatic active-tab extraction in normal browser profiles; `Axx.html` L11482 states `"No puede leer otra pestaña por sí solo"`); no web research synthesis, date/authority separation, or full page article extractor into chat. |
| F-005 | percepcion | Preguntar sobre un video | PARTIAL | El botón "Preparar consulta" (1.AXX/Axx.html) ahora conserva marcas temporales exactas [MM:SS -> MM:SS] y hablante opcional al estructurar la transcripción hacia Chat; sigue pendiente transcripción directa de flujos de video >1.4MB/60s y análisis visual de fotogramas por timestamp. |
| F-006 | percepcion | Comparar respuestas entre modelos | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-007 | percepcion | Controlar memoria y permisos | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-008 | percepcion | Visión mediante cámara | PARTIAL | Capture frame & camera telemetry pipeline verified off-by-default in FunctionalMaturityManager; physical webcam attachment/permission acceptance remains open. |
| F-009 | percepcion | Abrir aplicaciones por voz | PARTIAL | Hands-free continuous physical microphone trigger for app opening remains in owner hardware verification. |
| F-010 | comunicacion | Gestionar bandeja de entrada | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-011 | comunicacion | Redactar en el tono del usuario | PARTIAL | No connector to analyze user's sent messages/emails for tone calibration, no external thread context ingestion, and no send-grant draft pipeline. |
| F-012 | comunicacion | Identificar mensajes urgentes | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-013 | comunicacion | Traducir y mejorar inglés | PARTIAL | Interactive WebView2 entity-diff review in packaged desktop GUI remains pending. |
| F-014 | comunicacion | Preparar respuestas a clientes | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-015 | comunicacion | Redactar propuestas de renovación | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-016 | comunicacion | Enviar correos autorizados | PARTIAL | Durable SQLite outbox + idempotency + TimeoutError->unknown verified locally; live SMTP/Gmail/Outlook OAuth delivery receipt remains blocked on user credentials. |
| F-017 | comunicacion | WhatsApp | PARTIAL | WhatsApp template/webhook policy validation & durable outbox verified locally; live WhatsApp Business Cloud API token required. |
| F-018 | comunicacion | Telegram | PARTIAL | `TelegramService.status()` explicitly reports `files: 'not_implemented'` and `private_calls: 'not_verified'`; `architecture_status()` lists Telegram as unconfigured until linked; general conversational workflow automation beyond `CommandService`/chat routing is limited. |
| F-019 | planificacion | Preparar reuniones | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-020 | planificacion | Planificar el día | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-021 | planificacion | Gestionar calendario y recordatorios | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-022 | planificacion | Recuperar sesiones anteriores | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-023 | planificacion | Preparar reuniones individuales | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-024 | planificacion | Resumir llamadas de clientes | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-025 | planificacion | Clima en tiempo real | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-026 | planificacion | Noticias nacionales e internacionales | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-027 | proyectos | Resumir conversaciones de Slack | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-028 | proyectos | Convertir conversaciones en tareas | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-029 | proyectos | Seguimiento de proyectos | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-030 | proyectos | Revisar GitHub | PARTIAL | Zero GitHub REST/GraphQL API connector — cannot fetch remote GitHub PRs, commits, diffs, or submit/read GitHub PR reviews. |
| F-031 | proyectos | Recuperar contexto después de ausencias | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-032 | proyectos | Preparar incorporación de colaboradores | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-033 | proyectos | Generar actualizaciones CRM | PARTIAL | Staging + idempotent SQLite commit/rollback verified locally; live CRM SaaS OAuth credentials required. |
| F-034 | diseno_datos | Revisar diseños Figma | PARTIAL | Customer churn record segmentation & non-fabricated risk scoring verified locally; live external CRM/billing SaaS sync requires OAuth. |
| F-035 | diseno_datos | Convertir feedback en acciones | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-036 | diseno_datos | Generar notas de lanzamiento | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-037 | diseno_datos | Interpretar hojas de cálculo | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-038 | diseno_datos | Investigar cambios de métricas | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-039 | diseno_datos | Analizar pérdida de clientes | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-040 | diseno_datos | Comparar cotizaciones | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-041 | diseno_datos | Conciliar gastos | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-042 | conocimiento_creacion | Encontrar archivos y contexto antiguo | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-043 | conocimiento_creacion | Buscar en múltiples aplicaciones | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-044 | conocimiento_creacion | Resumir PDFs y documentos | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-045 | conocimiento_creacion | Estudiar apuntes y clases | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-046 | conocimiento_creacion | Explicar conceptos | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-047 | conocimiento_creacion | Organizar notas y memoria | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-048 | conocimiento_creacion | Encontrar decisiones anteriores | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-049 | conocimiento_creacion | Investigar prospectos | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-050 | conocimiento_creacion | Verificar respuestas | PARTIAL | FunctionalMaturityManager.fact_check_claims, /axx-api/agents/v1/nexus/maturity/fact-check y la herramienta OMNIS axx_nexus_verify_claims verifican afirmaciones y discrepancias numéricas contra fuentes explícitas; queda pendiente auto-verificación automática tras cada respuesta general de chat sin llamada explícita a herramienta. |
| F-051 | conocimiento_creacion | Crear evaluaciones de estudio | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-052 | conocimiento_creacion | Reescribir con tono personal | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-053 | conocimiento_creacion | Crear publicaciones | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-054 | conocimiento_creacion | Generar feedback de entrevistas | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-055 | conocimiento_creacion | Preparar informes ejecutivos | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-056 | conocimiento_creacion | Crear Word, Excel y PowerPoint | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-057 | conocimiento_creacion | Explicar código por voz | PARTIAL | Physical microphone live dictation walkthrough inside desktop WebView2 Code Studio remains pending. |
| F-058 | ejecucion_continuidad | Control remoto desde teléfono | PARTIAL | Faltan Android físico, cancelación de extremo a extremo y vínculo a binario. |
| F-059 | ejecucion_continuidad | Dictado de instrucciones | PARTIAL | Falta medir micrófono, cambio de foco y cancelación en Windows nativo. |
| F-060 | ejecucion_continuidad | Automatizaciones por eventos | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-061 | ejecucion_continuidad | Coordinación multiagente | VERIFIED_INTEGRATION | None relative to `F-061` acceptance criteria. |
| F-062 | ejecucion_continuidad | Explicaciones visuales con Magic Pen | PARTIAL | MAGIC PEN OMNI PROFESSIONAL preset awaits explicit human visual approval per AGENTS.md. |
| F-063 | ejecucion_continuidad | Sincronización multidispositivo | PARTIAL | Faltan reconexión física y sincronización entre los tres canales. |
| F-064 | ejecucion_continuidad | Aprendizaje de procedimientos | PARTIAL | Faltan demostraciones nativas de dominios inéditos y revalidación por plataforma. |
| F-065 | ejecucion_continuidad | Recuperación de operaciones fallidas | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| C-001 | integraciones | Gmail | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-002 | integraciones | Slack | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-003 | integraciones | Notion | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-004 | integraciones | Google Calendar | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-005 | integraciones | Outlook | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-006 | integraciones | Google Docs | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-007 | integraciones | Google Sheets | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-008 | integraciones | Linear | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-009 | integraciones | GitHub | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-010 | integraciones | Figma | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-011 | integraciones | PDF Reader | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-012 | integraciones | Browser Context | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-013 | integraciones | Local Files | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-014 | integraciones | Google Drive | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-015 | integraciones | Microsoft Word | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-016 | integraciones | Microsoft Excel | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-017 | integraciones | PowerPoint | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-018 | integraciones | Apple Notes | UNSUPPORTED | Apple platform database/API not available on Windows. |
| C-019 | integraciones | Apple Calendar | UNSUPPORTED | Apple platform database/API not available on Windows. |
| C-020 | integraciones | Apple Reminders | UNSUPPORTED | Apple platform database/API not available on Windows. |
| C-021 | integraciones | Canva | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-022 | integraciones | Asana | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-023 | integraciones | Trello | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-024 | integraciones | ClickUp | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-025 | integraciones | Todoist | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-026 | integraciones | Discord | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-027 | integraciones | Google Classroom | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-028 | integraciones | Obsidian | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-029 | integraciones | Evernote | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-030 | integraciones | Airtable | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-031 | integraciones | Spotify | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-032 | integraciones | YouTube | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-033 | integraciones | Reddit | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-034 | integraciones | X | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-035 | integraciones | Telegram | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-036 | integraciones | WhatsApp | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-037 | integraciones | AutoCAD | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-038 | integraciones | SketchUp | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-039 | integraciones | Blender | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-040 | integraciones | Revit | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-041 | integraciones | VS Code | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-042 | integraciones | Docker | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-043 | integraciones | Vercel | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-044 | integraciones | Supabase | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-045 | integraciones | Cloudflare | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-046 | integraciones | n8n | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-047 | integraciones | Home Assistant | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-048 | integraciones | Teams | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-049 | integraciones | Dropbox | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-050 | integraciones | Zoom | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-051 | integraciones | OneDrive | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-052 | integraciones | Ollama | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-053 | integraciones | Claude | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-054 | integraciones | ChatGPT | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| K-001 | cognicion | Executive Control | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-002 | cognicion | Attention Engine | PARTIAL | Faltan medición nativa de frecuencia de inferencia y arbitraje entre estímulos heterogéneos. |
| K-003 | cognicion | Context Fusion | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-004 | cognicion | Semantic Bridge | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-005 | cognicion | Entity Resolution | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| K-006 | cognicion | Temporal Reasoning | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-007 | cognicion | Causal Engine | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| K-008 | cognicion | Knowledge Grounding | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| K-009 | cognicion | Goal Manager | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-010 | cognicion | Dynamic Planner | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-011 | cognicion | Task Negotiation | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| K-012 | cognicion | Capability Discovery | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-013 | cognicion | Capability Synthesis | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-014 | cognicion | Experience Learning | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| K-015 | cognicion | Predictive Engine | PARTIAL | Predictions are bounded to local artifact verification, recurring file/folder routines, and caller-supplied signal dicts in evaluate_anticipation.; No predictive modeling over calendars, emails, or external connectors; SOURCE_PLANNING_READY remains gated off by default. |
| K-016 | cognicion | Simulation Engine / Counterfactual | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-017 | cognicion | Human Collaboration | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-018 | cognicion | Distributed Runtime | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-019 | cognicion | Observability Engine | PARTIAL | Propagation across remote/external MCP/child worker processes remains partial. |
| K-020 | cognicion | Quality Intelligence | PARTIAL | Faltan dominios independientes y resultados ligados a un binario candidato. |
| S-001 | plataforma | Nexus Core / AUP | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-002 | plataforma | OMNIS Ambient Intelligence | PARTIAL | Faltan cobertura semántica amplia y aceptación nativa asociada al candidato. |
| S-003 | plataforma | World Vision | PARTIAL | World Vision / Camera privacy gate & RGB analysis verified offline in FunctionalMaturityManager; physical camera hardware stream remains open. |
| S-004 | plataforma | Neural Memory | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-005 | plataforma | Computer Use | PARTIAL | Falta prueba del control sobre ventana nativa y postcondiciones por acción. |
| S-006 | plataforma | Morph Reach | PARTIAL | /axx-api/desktop/discover combina notepad/calc/explorer con enumeración Windows App Paths (winreg, excluyendo shells) y /axx-api/desktop/launch verifica proceso vivo (process.poll() is None); /axx-api/desktop/icon aún no extrae iconos nativos y plataformas no Windows no están soportadas. |
| S-007 | plataforma | AXX Remote / Nexus Remote | PARTIAL | Falta aceptación PC-Android-mensajería y entrega física de archivos. |
| S-008 | plataforma | Nexus Automations / Proactive Engine | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-009 | plataforma | Magic Pen universal | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-010 | plataforma | Document Studio | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-011 | plataforma | Creative Studio | PARTIAL | No generative image, image-editing/inpainting, texture synthesis, or AI video generation provider adapters exist.; No storyboard-to-video creative pipeline outside deterministic 3D Magic Pen motion/MP4 export and basic browser canvas image resize/format export. |
| S-012 | plataforma | Code Studio | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-013 | plataforma | Nexus Connect | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-014 | plataforma | Communication Engine | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-015 | plataforma | Executive Assistant | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-016 | plataforma | Universal Search | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| S-017 | plataforma | Research / Web Intelligence | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-018 | plataforma | Data Intelligence | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| S-019 | plataforma | AXX Live / Voice Intelligence | PARTIAL | Falta voz contextual nativa con micrófono y cancelación del candidato. |
| S-020 | plataforma | AXX Media | PARTIAL | Spotify Web API integration is unimplemented (/axx-api/spotify/* returns HTTP 501 NOT_CONFIGURED).; Spotify/YouTube playback relies on UIA button/progress scraping and Windows SMTC; no multi-device Spotify Connect/YouTube API.; Kinetic lyrics sync and native playback controls still need physical/native acceptance validation. |
| S-021 | plataforma | AXX Morph | PARTIAL | Faltan revisión de materiales y presencia adaptativa en el candidato nativo. |
| S-022 | plataforma | Project Singularity / Notch | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-023 | plataforma | Acts / Parallel Workspaces | PARTIAL | Falta colaboración de cuatro roles reales y arbitraje en hardware. |
| S-024 | plataforma | Control Center | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-025 | plataforma | Chronos | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-026 | plataforma | Command Center | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-027 | plataforma | Meeting Intelligence | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-028 | plataforma | Knowledge Fabric | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-029 | plataforma | Extension Ecosystem / SDK | PARTIAL | Falta SDK público, firma de procedencia, instalación y revocación de extensiones externas. |
| S-030 | plataforma | Device Mesh | PARTIAL | Requires multi-host physical LAN/Android partition & cross-device hardware test. |
| S-031 | plataforma | AXX Teach / Skill Forge | PARTIAL | Faltan observación nativa de demostración, promoción general y validación independiente en otros dominios. |
| S-032 | plataforma | AXX Workspace | PARTIAL | Falta restaurar estado de proyecto, permisos y recursos de varias apps tras reinicio. |
| S-033 | plataforma | Time Machine | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-034 | plataforma | Self-Diagnostics / Self-Evolution | PARTIAL | Autonomous git branch/edit/test self-modification and live WebView2 GPU telemetry loop remain pending. |
| S-035 | plataforma | Intent Compiler | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-036 | plataforma | Digital Twin / World State | PARTIAL | collect_digital_twin (/axx-api/agents/v1/nexus/digital-twin y axx_nexus_world_state) consolida CPU/RAM/disco reales, agentes, conectores, leases y portapapeles opt-in junto a competitive.digital_twin_snapshot(); falta acoplamiento automático a ventana activa UIA sin llamada explícita de Sentinel. |
| S-037 | plataforma | Visual Operating Layer | PARTIAL | LiveGuide is scoped to a single foreground Win32 UIA window (input_allowed=False) rather than transversal across arbitrary workflows, browser DOMs, and mobile.; mobile/js/magic-pen.js (MagicPenWorkshop) contains hardcoded sample fixtures (e.g. 'Cava_Vino_Final.png', extractedTable) and is not wired end-to-end to backend /axx-api/pen/*.; Native mixed-DPI, multi-monitor, and occluded-window overlay acceptance tests remain pending. |
| S-038 | plataforma | Mission Control | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-001 | infraestructura | Schema Registry | VERIFIED_INTEGRATION | No external blockers; optional packaged interactive GUI/soak tracked as release gate. |
| I-002 | infraestructura | Lifecycle Manager | PARTIAL | No centralized Lifecycle Manager registry coordinating all workers; each subsystem owns its own threads/subprocesses.; AiMemoryAdapter.start(start_owned=True) launches eagerly in backend/server.py:run_server instead of purely on-demand.; Office COM workers (_excel_worker, _word_worker, powerpoint_worker) abort if user Office is open and cannot confirm cleanup if stalled before ownership verification.; No packaged Windows binary verification receipt proving zero window flicker/console blink across all worker transitions. |
| I-003 | infraestructura | Artifact Store | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-004 | infraestructura | Connector Sync Engine | PARTIAL | No generic Connector Sync Engine exists for external SaaS/app connectors (Gmail, Slack, Notion, Linear, Calendar, Drive, etc.).; Cursor/delta/tombstone logic only covers internal event streams (SharedState, EventHub), MCP tools/list nextCursor pagination, and Codex/Claude/Antigravity session lists.; No per-connector sync watermark store, incremental delta sync scheduler, or remote tombstone propagation. |
| I-005 | infraestructura | Identity Broker | VERIFIED_INTEGRATION | No external blockers; live SMTP/Gmail OAuth bindings attach per user account. |
| I-006 | infraestructura | Policy Engine / Guardian | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-007 | infraestructura | Data Governance | PARTIAL | Pending Rust worker native log filter and per-external MCP server egress enforcement. |
| I-008 | infraestructura | Health Monitor | VERIFIED_INTEGRATION | No external blockers; physical hardware probes attach dynamically at runtime. |
| I-009 | infraestructura | Circuit Breaker | PARTIAL | Live external OAuth connector fault-injection pending user credentials. |
| I-010 | infraestructura | Durable Scheduler | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-011 | infraestructura | Transaction Coordinator | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-012 | infraestructura | Migration Manager | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-013 | infraestructura | Plugin Sandbox | PARTIAL | Falta aislamiento de plugins de terceros, procedencia firmada y pruebas nativas de límites de recursos. |
| I-014 | infraestructura | Backup & Restore | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-015 | infraestructura | Evaluation Harness | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-016 | infraestructura | Diagnostic Tracing | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-017 | infraestructura | Event Fabric / EventHub | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-018 | infraestructura | Shared Blackboard | VERIFIED_INTEGRATION | No external blockers; verified across HTTP CAS conflicts and scope revocation. |
| I-019 | infraestructura | Resource Governor | PARTIAL | Falta cobertura simultánea de audio, cursor, archivos y GPU reales. |
| I-020 | infraestructura | Model Router | VERIFIED_INTEGRATION | Live paid provider inference throughput awaits user credentials and billing opt-in. |
| I-021 | infraestructura | Unified Session Gateway | VERIFIED_INTEGRATION | No external blockers; live physical Android/Telegram pairing tracked separately. |
| I-022 | infraestructura | ActionExecutor / Verification | PARTIAL | Falta demostrar autoridad única frente a todas las rutas legacy y externas. |
| I-023 | infraestructura | Cost Governance / Vault | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-024 | infraestructura | Continuous Acceptance | PARTIAL | Faltan 120 minutos completos, 8h funcionales y validación física/hardware del candidato. |
| D-001 | detalle_funcional | Magic Pen 3D generalización | PARTIAL | Falta generación inédita aceptada por evaluación independiente y hardware. |
| D-002 | detalle_funcional | Magic Pen Mechanics | PARTIAL | simulation-engine.js and cad_contracts.py explicitly mark output 'ideal-kinematics-only; engineering-unverified'; no real physics/FEM/CFD/collision/torque verification. |
| D-003 | detalle_funcional | Magic Pen Diagrams | PARTIAL | Interactive graph/Mermaid AST + SVG/PNG export exist, but full diagram family breadth (sequence/ER/state) and installed WebView2 visual QA remain incomplete. |
| D-004 | detalle_funcional | Magic Pen Guidance | PARTIAL | Faltan captura nativa, oclusiones reales y DPI mixto. |
| D-005 | detalle_funcional | Magic Pen Art Guide | PARTIAL | Heuristic PIL region/palette decomposition (construction/contours/details/color/shading) only; lacks perspective/anatomy coaching or live external canvas/layer integration. |
| D-006 | detalle_funcional | Magic Pen Education | PARTIAL | Enforces basis provenance (observed/documented/inferred/assumed) and step narration schemas, but lacks persistent curriculum/mastery state and interactive assessment flows. |
| D-007 | detalle_funcional | Magic Pen Architecture | PARTIAL | Has parametric CAD solids + section_plane + read-only IFC metadata inventory (geometry_verified: False), but cad-editor.js is 'engineering-unverified' and 2D architectural floor plans (DXF/DWG), architectural detailing, and BIM writeback are missing. |
| D-008 | detalle_funcional | Multimedia: letras cinéticas | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-009 | detalle_funcional | Multimedia: reproducción desde teléfono | PARTIAL | mobile/js/widgets.js renderMusic() for PC_REMOTE is read-only metadata (unlike PHONE_LOCAL which calls Android AxxLocalMedia.control); gateway.py has /v1/widgets and /v1/lyrics but no /v1/media/control route wired to system_media_control (PC media keys only work via an active /v1/control/ remote-input lease). |
| D-010 | detalle_funcional | Mobile: prompt natural | PARTIAL | Falta probar una herramienta aprendida y autorizada desde Android físico. |
| D-011 | detalle_funcional | Mobile: ratón y teclado | PARTIAL | mobile/tests/test_control_ui.py uses Playwright mocks ('not a substitute for physical Android acceptance'); physical Android device acceptance & latency receipts missing; mobile/js/desktop-control.js still holds hardcoded mock monitors/windows ('Cava_Vino_Final.blend'). |
| D-012 | detalle_funcional | Transferencia cifrada de archivos | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-013 | detalle_funcional | Dictado contextual | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-014 | detalle_funcional | Voz: conversación sobre video/código/pantalla | PARTIAL | realtime_chat.rs only streams local Ollama models (realtime_local_models); LiveGuide relies on bounded UIA polling with explicit UIA postconditions rather than live continuous video/screen multimodal voice duplex streaming. |
| D-015 | detalle_funcional | Interrupciones y procesos visibles | PARTIAL | Packaged WebView2 installed runtime telemetry (CPU/VRAM/no-console verification across full 3D + worker load) and owner diagnostics panel integration remain incomplete. |
| D-016 | detalle_funcional | AXX portable | PARTIAL | Full standalone portable app directory packaging with SQLite data clone remains pending. |
| D-017 | detalle_funcional | Presupuesto simple | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-018 | detalle_funcional | Avatar y Notch adaptativo | PARTIAL | Falta revisión visual nativa de estados, bordes y monitores. |
| D-019 | detalle_funcional | Capacidades transversales de creación | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-020 | detalle_funcional | Web Quick Search / Deep Research / Browser Brain | PARTIAL | External live web search crawl requires authenticated web/search connectors. |
| D-021 | detalle_funcional | Actualizaciones de CRM y atención al cliente | PARTIAL | CRM update staging & verified churn/renewal reasoning active locally; external SaaS OAuth tokens remain required. |
| D-022 | detalle_funcional | Historial de portapapeles y snippets | PARTIAL | Ring buffer SQLite opt-in (nexus_clipboard_history, máx. 200 entradas, fijado y búsqueda vía API y axx_nexus_maturity_action) con exclusión de KeePass/1Password/Bitwarden/secretos verificado en backend; faltan listener pasivo Win32 del portapapeles y panel UI dedicado. |
| D-023 | detalle_funcional | Reuniones y audio | PARTIAL | Live multi-speaker acoustic diarization & OS loopback meeting audio capture require physical hardware validation. |
| D-024 | detalle_funcional | Coordinación multiagente real | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| B-001 | benchmark | Jarvis | PARTIAL | No SaaS OAuth connectors (Gmail, Outlook, Slack, Notion, Linear, Calendar, CRM absent from `backend/commands.py` & `backend/connect/registry.py`); no meeting transcription/diarization; no side-by-side multi-model comparison UI; no web search/news/weather; no cross-app semantic search (`Knowledge Fabric`). |
| B-002 | benchmark | Cluely | PARTIAL | No continuous system-audio (WASAPI loopback) + mic live meeting transcription/diarization; no real-time proactive meeting coaching suggestions triggered by spoken audio; AXX deliberately forbids stealth capture (explicit per-window grants only). |
| B-003 | benchmark | Highlight AI | PARTIAL | Anticipation provider-context for `screen`/`clipboard`/`microphone` is incomplete/gated; no automatic active-app context switching with per-app allow/block rules; no floating action bar over arbitrary selected text in external apps; no web search or local RAG. |
| B-004 | benchmark | Raycast AI | PARTIAL | No global `Alt+Space` Spotlight launcher hotkey independent of Notch; no persistent searchable clipboard history manager with sensitive-app exclusion; no reusable text snippets/expansion engine; no window tiling/snapping presets; no installable Extension SDK beyond raw MCP stdio/HTTP tools. |
| B-005 | benchmark | Claude | PARTIAL | No Anthropic prompt-caching / Projects RAG document store / native web search tool parity; no inline interactive HTML/React/SVG "Artifacts" sandbox inside main chat messages; Claude Code bridge requires local CLI installation. |
| B-006 | benchmark | ChatGPT | PARTIAL | Legacy ChatGPT OAuth disabled (`USE_AXX_CONNECT`); no Deep Research web crawler/citation synthesizer; no image generation pipeline (`Creative Studio` missing); no cross-session semantic user-memory fact store (only `task_memory` generations & `procedural_memory` recipes); no inline chat Canvas split-pane. |
| B-007 | benchmark | Gemini | PARTIAL | Uses OpenAI-compat REST rather than Gemini Multimodal Live bidirectional audio/video WebSocket API; no physical camera / `World Vision` (`S-003`) pipeline; no Google Workspace (Gmail/Drive/Docs/Calendar) connectors; no Deep Research. |
| B-008 | benchmark | Microsoft Copilot | PARTIAL | Office workflows only handle narrow copy operations (CSV->XLSX SUM, append text to DOCX->PDF, edit single PPTX shape->PDF) — cannot author full rich DOCX/XLSX/PPTX documents/decks/charts or operate without Office installed; no M365 Graph/Outlook/Teams/OneDrive connectors; no Edge DOM sidebar; no Recall-like timeline (`Chronos`). |
| B-009 | benchmark | Siri | PARTIAL | Windows/Android only (no Apple ecosystem); no OS alarms/calendar/reminders sync; voice command parser (`backend/actions/command_language.py`, `desktop.py`) relies on strict deterministic regexes rather than general NLU Intent Compiler (`S-035`). |
| B-010 | benchmark | Notion AI | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-011 | benchmark | Apple Intelligence | PARTIAL | No OS-wide inline Writing Tools popup over selected text in external Windows apps; no Windows notification summarization/priority; no native image generation (`Image Playground` / `Creative Studio`); no on-device semantic index across personal emails/messages/notes. |
| B-012 | benchmark | Mem | PARTIAL | `ai-memory.exe` is forced to `embedding_provider = "none"` (`ai_memory_adapter.py` L97/106) and only stores `recipes/*.md`; zero semantic/vector search, zero automatic entity/note linking (`Knowledge Fabric` S-028), and zero chat-over-personal-notes/documents RAG. |
| B-013 | benchmark | Perplexity | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-014 | benchmark | Granola | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-015 | benchmark | Arc Search | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-016 | benchmark | Crade | PARTIAL | No passive cross-app always-on ambient understanding (`Sentinel` requires explicit single-window 15-min grant, max 4 grants); `AnticipationService` lacks semantic cross-app context fusion and external action connectors. |
| B-017 | benchmark | Dottie | PARTIAL | No productivity SaaS connectors (mail, calendar, Slack, tasks); no automatic inbox/meeting triage or `Chronos` / `Knowledge Fabric` cross-app memory. |
| B-018 | benchmark | Saner AI | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-019 | benchmark | TypingMind | PARTIAL | Desktop chat UI modal for slash prompt library management remains pending interactive approval. |
| B-020 | benchmark | BoltAI | PARTIAL | No OS-wide "AI Inline" hotkey to rewrite/summarize/transform selected text directly inside any focused external Windows app; no Prompt Library UI or local file RAG index. |
| B-021 | benchmark | MacGPT | PARTIAL | No seamless inline "type/paste LLM answer into current external app cursor" flow (`set_window_value` requires explicit UIA target + per-op approval); Windows-only (no macOS). |
| B-022 | benchmark | Limitless AI | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-023 | benchmark | Rabbit R1 | PARTIAL | No mobile/PC physical camera visual Q&A (`World Vision` S-003); action execution is closed-adapter deterministic rather than a general visual LAM capable of operating arbitrary unseen third-party web/app UIs. |
| B-024 | benchmark | Screenpipe | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-025 | benchmark | Shadow | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-026 | benchmark | Continue | PARTIAL | No VS Code / JetBrains IDE plugin (`C-041` missing); no inline FIM ghost-text autocomplete in Monaco; no semantic vector `@codebase` RAG; no `.continuerules` / repo-rules auto-injection into Code Studio turns. |
| B-027 | benchmark | Pieces | PARTIAL | No cross-app/browser/IDE Long-Term Memory (LTM) workstream capture or temporal timeline (`Chronos` S-025); no dedicated code/text Snippet Vault with auto-tagging, deduplication, and semantic retrieval; no IDE/browser context-capture plugins. |
| B-028 | benchmark | Superwhisper | PARTIAL | Live active-app LLM tone reformatter and transcribe-cpp GGUF weights remain pending user weights. |
| B-029 | benchmark | Windsurf | PARTIAL | Lacks Cascade-style fluid in-editor multi-file streaming edit + hunk accept/reject UX; no semantic vector codebase RAG or auto-learned Memories/Rules; no inline `Ctrl+K` edit or FIM autocomplete; no integrated live web preview/browser console feedback loop. |
| B-030 | benchmark | Wispr Flow | PARTIAL | Dynamic per-foreground-app tone switching & voice snippet learning require GUI/user setup. |
| B-031 | benchmark | Sider AI | PARTIAL | Browser context QA extraction, untrusted injection sanitization & link checking verified locally; packaged Chromium/Edge side-panel acceptance remains open. |
