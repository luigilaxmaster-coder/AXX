# Informe de auditoría — AXX NEXUS Core Convergence (Etapa A)

Dictamen: BLOCKED. Inspección 5 diciembre 2026, America/Santo_Domingo.

## Resumen ejecutivo
Hechos: checkout fuente codex/magic-pen-vie, HEAD 91208d0, está dirty; VIE tiene 5 commits exclusivos y OMNIS 61 frente a main. Se observaron 11 worktrees. Axx.exe activo/instalado 0.23.19; source manifests 0.23.10. Hashes runtime/source no vinculados. El paquete tiene 256 IDs únicos y el handoff conserva todos.
Inferencia: la convergencia es viable como monolito modular, pero ownership/contratos entre ramas no están demostrados. Código/documentación no equivale a operación.
No se inspeccionaron requisito por requisito los 256 IDs; todos UNASSESSED. No declarar READY.

## Arquitectura AS-IS
Host Tauri/Rust + WebView JS, backend Python/SQLite y workers. Ruta identificada CommandService.prepare/execute → ActionExecutor.execute_action. TaskGraph dispatch puede usar executor; EventHub publica; registry lista capacidades. Memoria distribuida entre session/task/procedural/skill/action-learning. MobileGateway tiene trust/approvals/transfer/shared state. OMNIS agrega context/continuity/live guide/CUA/Sentinel/performance en otra rama. VIE agrega Presentation/SceneDocument/recipes/geometry/quality/export. No todos los entrypoints fueron trazados de extremo a extremo.

Flujo a probar: canal → identidad/modo/contexto/consentimiento → intención/plan → capability registry → TaskGraph → CommandService → ActionExecutor → adapter → verifier/receipt → SQLite/EventHub → UI/móvil/memoria. Ni UI ni modelo conceden permisos.

## Subsistemas
- OMNIS: reutilizar observación/UIA/CUA/contexto; medir freshness, opt-in, exclusiones, coste local y cancelación. No streaming de frames a nube.
- Magic Pen VIE: preservar PresentationPlan 1.0 y SceneDocument 2.0, IDs/provenance/GLB. IMPLEMENTATION.md registra browser/source tests, fallos de review visual y aceptación Windows/unseen domain/Iris Xe/companion pendiente. OMNI preset sigue inactivo.
- Acts: ActInferenceService/TaskGraph; propone/descompone, no concede grants ni posee otro executor.
- ActionExecutor: autoridad existente mediante CommandService; mapear rutas que la eviten.
- Guardian: AttentionGuardian cubre foco/entrada, no Guardian universal. Componer controles existentes con tests de denegación.
- Neural Memory: evolucionar session/task/procedural/skill/action-learning, preservando scopes, provenance y revocación.
- Continuity: backend/agents/continuity, RemoteWorkerContinuityService y flujos móviles tienen ownership que debe reconciliar workflow/operation/lease.
- AXX Connect: registry/service/provider/MCP/vault/router; diferenciar conexión, permisos y capacidad probada por cuenta.
- Mobile Gateway: mantener /v1 aditivo y preservar identidad/TLS/scopes/IDs/drafts; físico separado.
- Code Studio: reutilizar project/context/indexer/patch/git/test/recovery, con diff y autorización por ejecutor.
- Voz: separar dictado, conversación y comando; no convertir transcript en ejecución.
- Avatar/Notch: proyecciones de estado; no autoridad. Cambios locales de Notch quedan fuera del staging.

## Contratos externos consultados
Gmail users.messages.send exige scope OAuth; gmail.send/gmail.compose son scopes de escritura más acotados que mail.google.com. [Scopes](https://developers.google.com/workspace/gmail/api/auth/scopes), [send](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send). Esto no prueba integración AXX.
Telegram sendMessage usa bot token/chat_id; getUpdates confirma por offset y no se puede usar con webhook. No significa acceso arbitrario a cuentas personales. [Telegram Bot API](https://core.telegram.org/bots/api).
Meta documenta WhatsApp Business Platform/Cloud API y número de negocio; no automatización genérica de WhatsApp personal. [Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview).
MCP HTTP auth no concede autoridad de efectos ni demuestra configuración de AXX. [MCP Authorization](https://modelcontextprotocol.io/specification/draft/basic/authorization).
Los 31 benchmarks requieren fuente oficial con fecha/alcance y medición comparable. No declarar paridad ni superioridad por marketing.

## Riesgos
P0: worktree fuente dirty/compartido; staging o checkout puede capturar/perder trabajo. P0: runtime/source mismatch. P1: 5/61 commits y rutas compartidas. P1: sin trazabilidad individual de 256 requirements. P1: sin evidencia nueva de proveedor, efectos, native Windows, Android físico, soak, holdout o visual acceptance. P1: VIE ledger indica aceptación visual/native incompleta. Sin secretos leídos.

## Baseline reproducible
Manifiesto del paquete cotejado. Siete tests del validador pasan usando PYTHONPATH correcto; primera invocación falló por import path, corregida sin cambiar paquete. La suite AXX focal se registra RUNNING en test-ledger; recuperar exit antes de declarar resultado. No se corrieron proveedor real, instalación, UI nativa, Android físico, soak, holdout o companion gate final. Los recibos VIE son históricos, no reproducidos.

## Plan de gates
G0 baseline/ownership; G1 contracts/authority; G2 durable state/EventHub/TaskGraph/recovery; G3 vertical OMNIS→memory→execution→Magic Pen→document→Mobile; G4 Acts/knowledge; G5 connector batches; G6 voice/perception/productivity; G7 distributed; G8 UI/performance; G9 independent acceptance. Handoff lista rollback, tests, owner, budget, checkpoints, deps y blockers.
Siguiente tarea: terminar resultado de AXX-CORE-01, validar handoff, hacer diff semántico de worktrees OMNIS/VIE. Sin merge ciego ni install/publicación.

## Referencias oficiales verificadas (alcance documental; 5 dic 2026)
- Gmail users.messages.send requiere uno de los OAuth scopes documentados; gmail.send y gmail.compose son scopes de escritura más limitados que mail.google.com: https://developers.google.com/workspace/gmail/api/auth/scopes y https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send
- Telegram Bot API sendMessage usa identidad de bot/chat_id. getUpdates confirma updates por offset y no opera mientras un webhook está configurado: https://core.telegram.org/bots/api
- Meta documenta WhatsApp Business Platform/Cloud API con número Business, permisos y webhooks; esto no equivale a automatización genérica de cuenta personal: https://developers.facebook.com/documentation/business-messaging/whatsapp/overview
- No se consultaron cuentas reales. Estos contratos no acreditan que AXX tenga OAuth, bot, scopes, cuotas o integración operacional.
- Las 31 referencias de benchmark aún requieren verificación oficial individual, fecha, capacidad y método comparable.

## Actualización posterior: integración candidata validada
A petición del usuario se abrió la rama aislada `codex/axx-nexus-core-convergence` desde main. Se aplicó auditoría, se integraron OMNIS y VIE tras revisión de cuatro colisiones, preservando renderer performance cap, VIE geometry/inspection, provider receipts y Vault binding. Una declaración exportada perdida se restauró tras detectarla con E2E.
El merge VIE quedó en `97a70f3fd49afa26edac016c06cd4001194c24d7`. Pruebas fuente/fixture candidatas: core 108/108; three-pillars 5/5 tras arreglo; VIE quality/context 20/20; Magic Pen UI 20 checks. El gate companion del árbol final pasó contract 15, renderer build, backend 155 (1 omitida), browser 89 y selector desktop 8. Comandos, logs, hashes y limitaciones están en `test-ledger.json`; el recibo final está bajo `build/nexus-integration/` y verifica hashes de sus entradas.
El gate companion no incluye aceptación física ni runtime instalado. No demuestra proveedor real, aceptación visual, dominio no visto, Android instalado/físico, soak, rendimiento ni aprobación de release. Decision sigue BLOCKED y los 256 requisitos siguen UNASSESSED: integrar ramas no equivale a satisfacer los requisitos.

## Continuación G0/G1 · 5 de diciembre de 2026

Se volvió a comprobar la base de fuente, la ascendencia de OMNIS y VIE, el manifiesto de 16 archivos y las huellas de los binarios activos. Sigue pendiente el vínculo entre el runtime instalado y la rama. La [matriz actualizada](./requirements-matrix.md) clasifica 37 requisitos como `PARTIAL` y deja 219 `UNASSESSED`.

Las entradas del catálogo y de Acts llegan al mismo ActionExecutor con decisiones de admisión distintas. El commit `e458b99` corrigió el orden de validación en TaskGraph. Un modo sin soporte se rechaza antes de persistir operación e intento. Se verificó mediante un artefacto local, con la preparación intacta tras el primer rechazo y una escritura en el siguiente despacho. La [revisión de contratos](./g01-execution-contracts.md) documenta las brechas por entrada y el orden del próximo incremento.
