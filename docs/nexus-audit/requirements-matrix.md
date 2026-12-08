# AXX Nexus — Matriz de Requisitos (256/256)

Estado diferencial actualizado bajo [GENESIS_OBJECTIVE_AMENDMENT_01](../nexus/GENESIS_OBJECTIVE_AMENDMENT_01.md) y `ADR-019` sobre `codex/axx-nexus-core-convergence`: **90 `VERIFIED_INTEGRATION`**, **163 `PARTIAL`**, **0 `MISSING`**, **3 `UNSUPPORTED`**, **0 `UNASSESSED`**.

> Limitación expresamente aceptada por el propietario: Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA.

| ID | Grupo | Título | Estado | Brecha actual |
|---|---|---|---|---|
| F-001 |  |  | PARTIAL | Falta pregunta sobre ventana nativa del candidato. |
| F-002 |  |  | PARTIAL | Screenshots/visual pixels are discarded (`images_sent: False`, `visual_capture_status: PERMISSION_REQUIRED` — no VLM visual screen reading in voice chat); `sentinel.js` forces `prefs.axx_tools = false` so live voice screen Q&A cannot use tools in the same turn. |
| F-003 |  |  | PARTIAL | Falta recorrido de aplicación inédita e interacción nativa. |
| F-004 |  |  | PARTIAL | Non-CDP consumer browser active-tab capture requires explicit CDP browser session or external browser extension. |
| F-005 |  |  | PARTIAL | El botón "Preparar consulta" (1.AXX/Axx.html) ahora conserva marcas temporales exactas [MM:SS -> MM:SS] y hablante opcional al estructurar la transcripción hacia Chat; sigue pendiente transcripción directa de flujos de video >1.4MB/60s y análisis visual de fotogramas por timestamp. |
| F-006 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-007 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-008 |  |  | PARTIAL | Capture frame & camera telemetry pipeline verified off-by-default in FunctionalMaturityManager; physical webcam attachment/permission acceptance remains open. |
| F-009 |  |  | PARTIAL | Hands-free continuous physical microphone trigger and live OS window focus check remain in owner hardware verification. |
| F-010 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-011 |  |  | PARTIAL | No connector to analyze user's sent messages/emails for tone calibration, no external thread context ingestion, and no send-grant draft pipeline. |
| F-012 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-013 |  |  | PARTIAL | Interactive WebView2 entity-diff review in packaged desktop GUI remains pending. |
| F-014 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-015 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-016 |  |  | PARTIAL | Durable SQLite outbox + idempotency + TimeoutError->unknown verified locally; live SMTP/Gmail/Outlook OAuth delivery receipt remains blocked on user credentials. |
| F-017 |  |  | PARTIAL | WhatsApp template/webhook policy validation & durable outbox verified locally; live WhatsApp Business Cloud API token required. |
| F-018 |  |  | PARTIAL | `TelegramService.status()` explicitly reports `files: 'not_implemented'` and `private_calls: 'not_verified'`; `architecture_status()` lists Telegram as unconfigured until linked; general conversational workflow automation beyond `CommandService`/chat routing is limited. |
| F-019 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-020 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-021 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-022 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-023 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-024 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-025 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-026 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-027 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-028 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-029 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-030 |  |  | PARTIAL | Remote GitHub REST/GraphQL PR fetch & review submission on api.github.com requires live GitHub OAuth / gh auth token. |
| F-031 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-032 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-033 |  |  | PARTIAL | Staging + idempotent SQLite commit/rollback verified locally; live CRM SaaS OAuth credentials required. |
| F-034 |  |  | PARTIAL | Customer churn record segmentation & non-fabricated risk scoring verified locally; live external CRM/billing SaaS sync requires OAuth. |
| F-035 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-036 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-037 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-038 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-039 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-040 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-041 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-042 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-043 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-044 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-045 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-046 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-047 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-048 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-049 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-050 |  |  | PARTIAL | FunctionalMaturityManager.fact_check_claims, /axx-api/agents/v1/nexus/maturity/fact-check y la herramienta OMNIS axx_nexus_verify_claims verifican afirmaciones y discrepancias numéricas contra fuentes explícitas; queda pendiente auto-verificación automática tras cada respuesta general de chat sin llamada explícita a herramienta. |
| F-051 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| F-052 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-053 |  |  | VERIFIED_INTEGRATION | External SaaS credentials or packaged desktop WebView2 acceptance remain separate optional/native gates. |
| F-054 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-055 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| F-056 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-057 |  |  | PARTIAL | Physical microphone live dictation walkthrough inside desktop WebView2 Code Studio remains pending. |
| F-058 |  |  | PARTIAL | Faltan Android físico, cancelación de extremo a extremo y vínculo a binario. |
| F-059 |  |  | PARTIAL | Falta medir micrófono, cambio de foco y cancelación en Windows nativo. |
| F-060 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| F-061 |  |  | VERIFIED_INTEGRATION | None relative to `F-061` acceptance criteria. |
| F-062 |  |  | PARTIAL | MAGIC PEN OMNI PROFESSIONAL preset awaits explicit human visual approval per AGENTS.md. |
| F-063 |  |  | PARTIAL | Faltan reconexión física y sincronización entre los tres canales. |
| F-064 |  |  | PARTIAL | Faltan demostraciones nativas de dominios inéditos y revalidación por plataforma. |
| F-065 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| C-001 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-002 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-003 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-004 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-005 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-006 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-007 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-008 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-009 |  |  | PARTIAL | Live GitHub REST calls against api.github.com blocked on user OAuth credential (`CREDENTIAL_REQUIRED`). |
| C-010 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-011 |  |  | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-012 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-013 |  |  | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-014 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-015 |  |  | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-016 |  |  | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-017 |  |  | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-018 |  |  | UNSUPPORTED | Apple platform database/API not available on Windows. |
| C-019 |  |  | UNSUPPORTED | Apple platform database/API not available on Windows. |
| C-020 |  |  | UNSUPPORTED | Apple platform database/API not available on Windows. |
| C-021 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-022 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-023 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-024 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-025 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-026 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-027 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-028 |  |  | VERIFIED_INTEGRATION | Live packaged Windows host interaction/COM verification remains optional external step. |
| C-029 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-030 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-031 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-032 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-033 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-034 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-035 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-036 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-037 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-038 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-039 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-040 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-041 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-042 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-043 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-044 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-045 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-046 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-047 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-048 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-049 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-050 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-051 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-052 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-053 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| C-054 |  |  | PARTIAL | Live external OAuth account credentials / third-party API token or native commercial desktop binary required for remote end-to-end verification. |
| K-001 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-002 |  |  | PARTIAL | Faltan medición nativa de frecuencia de inferencia y arbitraje entre estímulos heterogéneos. |
| K-003 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-004 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-005 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| K-006 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-007 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| K-008 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| K-009 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-010 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-011 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| K-012 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-013 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-014 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| K-015 |  |  | PARTIAL | Predictions are bounded to local artifact verification, recurring file/folder routines, and caller-supplied signal dicts in evaluate_anticipation.; No predictive modeling over calendars, emails, or external connectors; SOURCE_PLANNING_READY remains gated off by default. |
| K-016 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-017 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-018 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| K-019 |  |  | PARTIAL | Propagation across remote/external MCP/child worker processes remains partial. |
| K-020 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| S-001 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-002 |  |  | PARTIAL | Faltan cobertura semántica amplia y aceptación nativa asociada al candidato. |
| S-003 |  |  | PARTIAL | World Vision / Camera privacy gate & RGB analysis verified offline in FunctionalMaturityManager; physical camera hardware stream remains open. |
| S-004 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-005 |  |  | PARTIAL | Falta prueba del control sobre ventana nativa y postcondiciones por acción. |
| S-006 |  |  | VERIFIED_INTEGRATION | None on supported Windows host under GENESIS_OBJECTIVE_AMENDMENT_01 (Apple platforms tracked UNSUPPORTED C-018..C-020). Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| S-007 |  |  | PARTIAL | Falta aceptación PC-Android-mensajería y entrega física de archivos. |
| S-008 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-009 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-010 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-011 |  |  | PARTIAL | No generative image, image-editing/inpainting, texture synthesis, or AI video generation provider adapters exist.; No storyboard-to-video creative pipeline outside deterministic 3D Magic Pen motion/MP4 export and basic browser canvas image resize/format export. |
| S-012 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-013 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-014 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-015 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-016 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| S-017 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-018 |  |  | VERIFIED_INTEGRATION | Packaged desktop WebView2 and physical Android device UI walkthroughs remain separate acceptance gates. |
| S-019 |  |  | PARTIAL | Falta voz contextual nativa con micrófono y cancelación del candidato. |
| S-020 |  |  | PARTIAL | Spotify Web API integration is unimplemented (/axx-api/spotify/* returns HTTP 501 NOT_CONFIGURED).; Spotify/YouTube playback relies on UIA button/progress scraping and Windows SMTC; no multi-device Spotify Connect/YouTube API.; Kinetic lyrics sync and native playback controls still need physical/native acceptance validation. |
| S-021 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| S-022 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-023 |  |  | PARTIAL | Falta colaboración de cuatro roles reales y arbitraje en hardware. |
| S-024 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-025 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-026 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-027 |  |  | PARTIAL | Live external SaaS credentials, physical microphone/camera audio/video streams, or packaged native hardware binaries remain external. |
| S-028 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-029 |  |  | PARTIAL | Falta SDK público, firma de procedencia, instalación y revocación de extensiones externas. |
| S-030 |  |  | PARTIAL | Requires multi-host physical LAN/Android partition & cross-device hardware test. |
| S-031 |  |  | PARTIAL | Faltan observación nativa de demostración, promoción general y validación independiente en otros dominios. |
| S-032 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| S-033 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-034 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| S-035 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| S-036 |  |  | PARTIAL | collect_digital_twin (/axx-api/agents/v1/nexus/digital-twin y axx_nexus_world_state) consolida CPU/RAM/disco reales, agentes, conectores, leases y portapapeles opt-in junto a competitive.digital_twin_snapshot(); falta acoplamiento automático a ventana activa UIA sin llamada explícita de Sentinel. |
| S-037 |  |  | PARTIAL | LiveGuide is scoped to a single foreground Win32 UIA window (input_allowed=False) rather than transversal across arbitrary workflows, browser DOMs, and mobile.; mobile/js/magic-pen.js (MagicPenWorkshop) contains hardcoded sample fixtures (e.g. 'Cava_Vino_Final.png', extractedTable) and is not wired end-to-end to backend /axx-api/pen/*.; Native mixed-DPI, multi-monitor, and occluded-window overlay acceptance tests remain pending. |
| S-038 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-001 |  |  | VERIFIED_INTEGRATION | No external blockers; optional packaged interactive GUI/soak tracked as release gate. |
| I-002 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01 (third-party MS Office COM contention remains external optional). Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| I-003 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-004 |  |  | PARTIAL | Live external SaaS cursor/tombstone/webhook deltas across C-001..C-054 require user OAuth tokens. |
| I-005 |  |  | VERIFIED_INTEGRATION | No external blockers; live SMTP/Gmail OAuth bindings attach per user account. |
| I-006 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-007 |  |  | VERIFIED_INTEGRATION | None for AXX-owned processes under GENESIS_OBJECTIVE_AMENDMENT_01 (uninstalled third-party MCP binaries external). Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| I-008 |  |  | VERIFIED_INTEGRATION | No external blockers; physical hardware probes attach dynamically at runtime. |
| I-009 |  |  | PARTIAL | Live external OAuth connector fault-injection pending user credentials. |
| I-010 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-011 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-012 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-013 |  |  | PARTIAL | Falta aislamiento de plugins de terceros, procedencia firmada y pruebas nativas de límites de recursos. |
| I-014 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-015 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-016 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-017 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-018 |  |  | VERIFIED_INTEGRATION | No external blockers; verified across HTTP CAS conflicts and scope revocation. |
| I-019 |  |  | PARTIAL | Falta cobertura simultánea de audio, cursor, archivos y GPU reales. |
| I-020 |  |  | VERIFIED_INTEGRATION | Live paid provider inference throughput awaits user credentials and billing opt-in. |
| I-021 |  |  | VERIFIED_INTEGRATION | No external blockers; live physical Android/Telegram pairing tracked separately. |
| I-022 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| I-023 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| I-024 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| D-001 |  |  | PARTIAL | Falta generación inédita aceptada por evaluación independiente y hardware. |
| D-002 |  |  | PARTIAL | simulation-engine.js and cad_contracts.py explicitly mark output 'ideal-kinematics-only; engineering-unverified'; no real physics/FEM/CFD/collision/torque verification. |
| D-003 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| D-004 |  |  | PARTIAL | Faltan captura nativa, oclusiones reales y DPI mixto. |
| D-005 |  |  | PARTIAL | Heuristic PIL region/palette decomposition (construction/contours/details/color/shading) only; lacks perspective/anatomy coaching or live external canvas/layer integration. |
| D-006 |  |  | PARTIAL | Enforces basis provenance (observed/documented/inferred/assumed) and step narration schemas, but lacks persistent curriculum/mastery state and interactive assessment flows. |
| D-007 |  |  | PARTIAL | Has parametric CAD solids + section_plane + read-only IFC metadata inventory (geometry_verified: False), but cad-editor.js is 'engineering-unverified' and 2D architectural floor plans (DXF/DWG), architectural detailing, and BIM writeback are missing. |
| D-008 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-009 |  |  | PARTIAL | mobile/js/widgets.js renderMusic() for PC_REMOTE is read-only metadata (unlike PHONE_LOCAL which calls Android AxxLocalMedia.control); gateway.py has /v1/widgets and /v1/lyrics but no /v1/media/control route wired to system_media_control (PC media keys only work via an active /v1/control/ remote-input lease). |
| D-010 |  |  | PARTIAL | Falta probar una herramienta aprendida y autorizada desde Android físico. |
| D-011 |  |  | PARTIAL | mobile/tests/test_control_ui.py uses Playwright mocks ('not a substitute for physical Android acceptance'); physical Android device acceptance & latency receipts missing; mobile/js/desktop-control.js still holds hardcoded mock monitors/windows ('Cava_Vino_Final.blend'). |
| D-012 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-013 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-014 |  |  | PARTIAL | realtime_chat.rs only streams local Ollama models (realtime_local_models); LiveGuide relies on bounded UIA polling with explicit UIA postconditions rather than live continuous video/screen multimodal voice duplex streaming. |
| D-015 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| D-016 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01 (physical transfer across external PCs omitted by owner amendment). Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| D-017 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-018 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| D-019 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| D-020 |  |  | PARTIAL | External live web search crawl requires authenticated web/search connectors. |
| D-021 |  |  | PARTIAL | CRM update staging & verified churn/renewal reasoning active locally; external SaaS OAuth tokens remain required. |
| D-022 |  |  | PARTIAL | Ring buffer SQLite opt-in (nexus_clipboard_history, máx. 200 entradas, fijado y búsqueda vía API y axx_nexus_maturity_action) con exclusión de KeePass/1Password/Bitwarden/secretos verificado en backend; faltan listener pasivo Win32 del portapapeles y panel UI dedicado. |
| D-023 |  |  | PARTIAL | Live multi-speaker acoustic diarization & OS loopback meeting audio capture require physical hardware validation. |
| D-024 |  |  | VERIFIED_INTEGRATION | Packaged desktop/Android hardware walkthroughs remain tracked as release gates. |
| B-001 |  |  | PARTIAL | No SaaS OAuth connectors (Gmail, Outlook, Slack, Notion, Linear, Calendar, CRM absent from `backend/commands.py` & `backend/connect/registry.py`); no meeting transcription/diarization; no side-by-side multi-model comparison UI; no web search/news/weather; no cross-app semantic search (`Knowledge Fabric`). |
| B-002 |  |  | PARTIAL | No continuous system-audio (WASAPI loopback) + mic live meeting transcription/diarization; no real-time proactive meeting coaching suggestions triggered by spoken audio; AXX deliberately forbids stealth capture (explicit per-window grants only). |
| B-003 |  |  | PARTIAL | Anticipation provider-context for `screen`/`clipboard`/`microphone` is incomplete/gated; no automatic active-app context switching with per-app allow/block rules; no floating action bar over arbitrary selected text in external apps; no web search or local RAG. |
| B-004 |  |  | PARTIAL | No global `Alt+Space` Spotlight launcher hotkey independent of Notch; no persistent searchable clipboard history manager with sensitive-app exclusion; no reusable text snippets/expansion engine; no window tiling/snapping presets; no installable Extension SDK beyond raw MCP stdio/HTTP tools. |
| B-005 |  |  | PARTIAL | No Anthropic prompt-caching / Projects RAG document store / native web search tool parity; no inline interactive HTML/React/SVG "Artifacts" sandbox inside main chat messages; Claude Code bridge requires local CLI installation. |
| B-006 |  |  | PARTIAL | Legacy ChatGPT OAuth disabled (`USE_AXX_CONNECT`); no Deep Research web crawler/citation synthesizer; no image generation pipeline (`Creative Studio` missing); no cross-session semantic user-memory fact store (only `task_memory` generations & `procedural_memory` recipes); no inline chat Canvas split-pane. |
| B-007 |  |  | PARTIAL | Uses OpenAI-compat REST rather than Gemini Multimodal Live bidirectional audio/video WebSocket API; no physical camera / `World Vision` (`S-003`) pipeline; no Google Workspace (Gmail/Drive/Docs/Calendar) connectors; no Deep Research. |
| B-008 |  |  | PARTIAL | Office workflows only handle narrow copy operations (CSV->XLSX SUM, append text to DOCX->PDF, edit single PPTX shape->PDF) — cannot author full rich DOCX/XLSX/PPTX documents/decks/charts or operate without Office installed; no M365 Graph/Outlook/Teams/OneDrive connectors; no Edge DOM sidebar; no Recall-like timeline (`Chronos`). |
| B-009 |  |  | PARTIAL | Windows/Android only (no Apple ecosystem); no OS alarms/calendar/reminders sync; voice command parser (`backend/actions/command_language.py`, `desktop.py`) relies on strict deterministic regexes rather than general NLU Intent Compiler (`S-035`). |
| B-010 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-011 |  |  | PARTIAL | No OS-wide inline Writing Tools popup over selected text in external Windows apps; no Windows notification summarization/priority; no native image generation (`Image Playground` / `Creative Studio`); no on-device semantic index across personal emails/messages/notes. |
| B-012 |  |  | PARTIAL | `ai-memory.exe` is forced to `embedding_provider = "none"` (`ai_memory_adapter.py` L97/106) and only stores `recipes/*.md`; zero semantic/vector search, zero automatic entity/note linking (`Knowledge Fabric` S-028), and zero chat-over-personal-notes/documents RAG. |
| B-013 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-014 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-015 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-016 |  |  | PARTIAL | No passive cross-app always-on ambient understanding (`Sentinel` requires explicit single-window 15-min grant, max 4 grants); `AnticipationService` lacks semantic cross-app context fusion and external action connectors. |
| B-017 |  |  | PARTIAL | No productivity SaaS connectors (mail, calendar, Slack, tasks); no automatic inbox/meeting triage or `Chronos` / `Knowledge Fabric` cross-app memory. |
| B-018 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-019 |  |  | VERIFIED_INTEGRATION | None under GENESIS_OBJECTIVE_AMENDMENT_01. Owner-accepted scope limitation (GENESIS_OBJECTIVE_AMENDMENT_01 / ADR-019): 2h/8h prolonged soaks, dual-PC physical checks (Intel Iris Xe + NVIDIA RTX 4060 Ti), and secondary machines removed as mandatory gates; substituted with automated multi-subsystem stability, resource/leak-free handle tracking (612 cycles / 330.42s / handles_delta=-1), concurrency, crash/restart recovery, Playwright UI/WebGL/contrast, real Ollama CPU, and isolated Win32 UIA. |
| B-020 |  |  | PARTIAL | No OS-wide "AI Inline" hotkey to rewrite/summarize/transform selected text directly inside any focused external Windows app; no Prompt Library UI or local file RAG index. |
| B-021 |  |  | PARTIAL | No seamless inline "type/paste LLM answer into current external app cursor" flow (`set_window_value` requires explicit UIA target + per-op approval); Windows-only (no macOS). |
| B-022 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-023 |  |  | PARTIAL | No mobile/PC physical camera visual Q&A (`World Vision` S-003); action execution is closed-adapter deterministic rather than a general visual LAM capable of operating arbitrary unseen third-party web/app UIs. |
| B-024 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-025 |  |  | PARTIAL | External live SaaS parity benchmarks and packaged native runtime endurance benchmarks remain separate. |
| B-026 |  |  | PARTIAL | External VS Code / JetBrains marketplace plugin and remote vector `@codebase` index remain external/IDE host gates. |
| B-027 |  |  | PARTIAL | No cross-app/browser/IDE Long-Term Memory (LTM) workstream capture or temporal timeline (`Chronos` S-025); no dedicated code/text Snippet Vault with auto-tagging, deduplication, and semantic retrieval; no IDE/browser context-capture plugins. |
| B-028 |  |  | PARTIAL | Approved GGUF model files (`whisper-medium-Q8_0.gguf` / `parakeet-tdt-0.6b-v3-Q8_0.gguf` / `whisper-small-Q8_0.gguf`) must be downloaded by owner into `%LOCALAPPDATA%\Axx\models\dictation` and verified on live mic. |
| B-029 |  |  | PARTIAL | Interactive multi-file streaming UI walkthrough inside packaged WebView2 Code Studio remains pending. |
| B-030 |  |  | PARTIAL | Live foreground window focus-switching dictation test with physical microphone remains in owner hardware verification. |
| B-031 |  |  | PARTIAL | Browser context QA extraction, untrusted injection sanitization & link checking verified locally; packaged Chromium/Edge side-panel acceptance remains open. |
