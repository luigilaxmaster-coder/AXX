# PROJECT ULTRA CONVERGENCE — Índice Operativo y Handoff

**Rama:** `codex/axx-ultra-convergence`
**Worktree:** `C:/Users/luigi/.codex/worktrees/axx-ultra-convergence/axx2`
**Base integrada:** `codex/axx-dive-integration` (`882a6cd3`, descendiente directo de `origin/codex/axx-skyline-final` `6ee1d261` y `claude/axx-vertex` `3dcf546f` — v0.39.1 fuente)
**Versión fuente:** `0.39.1` (sin cambios de versión, sin tocar `main`, sin tocar worktrees raíz/Skyline/Dive)

## Arquitectura de convergencia (sin backends duplicados)

`UniversalConvergenceHub` (`backend/convergence/__init__.py`), propiedad de `AgentsRuntime`, proyecta y coordina las autoridades existentes de AXX sin duplicar almacenes SQLite ni orquestadores:

| Módulo | Responsabilidad |
|---|---|
| `backend/convergence/artifact_contract.py` | Contrato universal de 17 campos (`UniversalArtifact`), hashes SHA-256, linaje e handoff por referencia segura sin copiar blobs completos. Importa artefactos de `CreativeStudioService.artifacts` y `AssetRegistry`. |
| `backend/convergence/capability_registry.py` | `UniversalCapabilityRegistry` (13 `ENTITY_KINDS`, 19 `TRANSPORT_KINDS`, 8 `HEALTH_STATES`, 19+ campos obligatorios) + invalidación automática de permisos ante cambios de `schema_sha256`/proveedor/cuenta + `CapabilityGraph` con barrera de precisión (`artistic_mesh` ≠ `cad_precision`/`bim`). |
| `backend/convergence/extension_sdk.py` | `ExtensionLifecycleManager` reconciliado con `ConnectorCatalogAndSDK` (10 hooks, manifiesto de 15 campos obligatorios, bloqueo de scopes privilegiados/`*` hosts, `install/upgrade/suspend/resume/rollback/uninstall`) + `SubprocessExtensionRunner` (`python -I`, entorno limpio sin `AXX_API_*`/`*TOKEN*`/`*SECRET*`/`*KEY*`, timeout y cancelación). |
| `backend/convergence/cost_ledger.py` | Ledger multi-unidad (`tokens`, `audio_seconds`, `images`, `video_seconds`, `models_3d`, `storage_mb`, `compute_sec`, `request`), `auto_purchase_credits=False` y reserva AX Connect `30%`. |
| `backend/convergence/model_orchestrator.py` | `ModelBenchmarkEvaluator`, `UniversalEngineSelector` (6 perfiles: `auto`, `fast`, `max`, `economy`, `private_local`, `manual`; precisión nunca degradada por velocidad), `CapabilityComposer` (`native_model` vs `tool_adapter`) y `EcosystemTelemetryAdvisor` (propuestas reversibles, sin auto-activación). |
| `backend/speech/universal_voice.py` | `UniversalVoiceEngine` (ASR/TTS/realtime independientes, identidades vocales por Act, pronunciaciones, streaming con barge-in, `mcp_per_frame=False`). |
| `backend/mcp_host/{worker,client_manager,http_api}.py` | Soporte `resources/list|read`, `prompts/list|get`, `notifications/cancelled`, estado explícito por herramienta (`available/enabled/blocked/verified`) e invalidación por cambio de esquema o enlace. |
| `backend/convergence/openapi_importer.py` | Importación OpenAPI 3.0/3.1 segura: solo `$ref` internos `#/components/...` (bloquea `$ref` remotos SSRF), todas las operaciones deshabilitadas por defecto, habilitación selectiva e invalidación por cambio de esquema. |
| `backend/convergence/a2a_bridge.py` | Descubrimiento A2A SSRF-safe (`/.well-known/agent.json`), delegación acotada en `TaskGraph` sin heredar secretos ni scopes prohibidos y cancelación. |
| `backend/convergence/creative_workflows.py` | Catálogo creativo ampliado (imagen/vídeo/audio/música/plataformas), `creative_jobs` persistente no bloqueante, registro dinámico de adaptadores y pipeline real de 11 etapas con artefactos SHA-256. |
| `backend/convergence/spatial_engines.py` | Motores 3D/CAD/BIM/generadores IA con barrera estricta de precisión y verificador de cabeceras GLB/glTF/OBJ/STL/STEP/IFC/DXF/USD. |
| `backend/convergence/universal_assets.py` | Biblioteca compartida (Poly Haven, ambientCG, Sketchfab gated, local) con licencias, favoritos, colecciones, versiones y bloqueo de redistribución comercial. |
| `backend/convergence/engineering_tools.py` | Herramientas deterministas tipadas (`math`, `data`, `vision`, `geometry`, `document`, `code.analyze_ast`) con `pip install` por modelo estrictamente prohibido. |
| `backend/convergence/obsidian_vault.py` | `ObsidianKnowledgeVault` (separado del `CredentialVault` DPAPI): carpetas autorizadas/excluidas, `.obsidian` bloqueado, parseo frontmatter/tags/wikilinks/embeds, backlinks, actualización atómica de sección con control de concurrencia SHA-256 y rollback. |
| `backend/memory/knowledge_fabric.py` | Conserva `AUTHORIZED_SOURCE_KINDS` (6) para compatibilidad, añade `EXTENDED_SOURCE_KINDS` (17 fuentes Sección 13), `MEMORY_PARTITIONS`, `VECTOR_STORE_BACKENDS` (`sqlite_fts5_numpy` por defecto; qdrant/pgvector/chroma/lancedb opt-in), columnas `memory_partition`/`account_id` y `revoke_source()`. |
| `backend/convergence/{act_capabilities,space_workstations,live_dispatcher,http_routes}.py` | Resolución dinámica para los 12 Acts sin editar prompts, 4 plantillas de Space sin VMs simuladas, despacho LIVE no bloqueante y rutas `/axx-api/agents/v1/convergence/*`. |
| `1.AXX/scripts/universal-connections.{css,js}` | Centro Universal Apple-inspired (12 categorías + Todo, 8 estados reales, 6 perfiles, flujos guiados, cero llamadas a `localStorage`, cero secretos en frontend). |

Además se ampliaron `PRESETS` (+15 proveedores en `backend/inference/provider_settings.py`), `PREFERENCES` (`private_local` en `backend/inference/intelligence_profile.py`) y `CAPABILITIES` (en `backend/provider_capabilities.py`).

## Tabla de puertas G0–G11 y niveles de evidencia

| Gate | Estado | Tier de evidencia / notas |
|---|---|---|
| G0 · Consolidación y baseline | PASS | Worktree limpio desde `882a6cd3`; `release.py check` PASS (v0.39.1); 42 passed, 7 subtests (`build/ultra-convergence/g0-baseline.json`). |
| G1 · Registro, artefactos y SDK | PASS | `LOCAL_REAL_EFFECT` (SQLite, SHA-256, subproceso aislado `python -I`). |
| G2 · Inteligencia, 6 perfiles y ledger | PASS | `LOCAL_REAL_EFFECT` (micro-benchmark, routing `private_local`, ledger multi-unidad, reserva AX Connect 30%). |
| G3 · Universal Voice Engine | PASS | `CONTRACT_TESTED` (adaptadores dinámicos, identidad vocal por Act, barge-in, `mcp_per_frame=False`). Proveedores cloud requieren claves del Vault. |
| G4 · MCP, OpenAPI y A2A | PASS | `LOCAL_REAL_EFFECT` (servidor OpenAPI HTTP local + invalidación por esquema + SSRF `$ref` block) y `CONTRACT_TESTED` (A2A + MCP Host). |
| G5 · Creatividad y workflows | PASS | `LOCAL_REAL_EFFECT` (pipeline real de 11 etapas con artefactos verificados SHA-256). Motores cloud (`runway`, `veo`, `kling`, etc.) `LIVE_PROVIDER_REQUIRED`. |
| G6 · 3D/CAD, assets e ingeniería | PASS | `LOCAL_REAL_EFFECT` (verificación GLB, barrera artística→CAD, AST, CSV determinista, bloqueo `pip install`). |
| G7 · Obsidian y conocimiento | PASS | `LOCAL_REAL_EFFECT` (vault temporal, backlinks, actualización atómica, conflicto SHA-256, rollback, FTS5 + `revoke_source`). |
| G8 · Acts, Spaces y LIVE | PASS | `LOCAL_REAL_EFFECT` / `CONTRACT_TESTED` (PRISM recibe capacidad inédita sin tocar prompts; LIVE no bloquea audio). |
| G9 · API y Centro Universal UI | PASS | `CONTRACT_TESTED` (`ConvergenceRoutes` E2E + `UNIVERSAL_CONNECTIONS_UI_PASS`). |
| G10 · Extensibilidad y regresiones | PASS | 7 proveedores inéditos probados sin editar núcleo; 8 workflows multimodales + 2 tests E2E de `KnowledgeFabricIndex` y `ConvergenceRoutes`; suite final **291 passed, 7 subtests passed** (198.09s); `test-universal-connections.cjs` PASS; `release.py check` PASS (v0.39.1); Companion **PASS** (`build/ultra-convergence/companion-validation.json`: contrato 16, renderer_build, backend 156 [1 skip], navegador 90, selector de archivos 8). |
| G11 · Docs, commit, push y handoff | PASS | `PROJECT_INFINITY.md` actualizado, recibo Companion PASS registrado, commit con autor humano y push en `origin/codex/axx-ultra-convergence`. |
| G12 · Apple Obsidian, Google OAuth PKCE, MCP Rápido y DPAPI Vault | PASS | `LOCAL_REAL_EFFECT` (`backend/convergence/{google_oauth,local_discovery,http_routes}.py` + **21 passed** en 15.10s) + `BROWSER_FIXTURE` (`scripts/verify-universal-connections-ui.py`, **7 capturas** `uc-apple-*.png`): Google OAuth 2.0 PKCE loopback cifrado en DPAPI `CredentialVault` con desbloqueo de Gmail/Drive/Calendar y puente directo `use_google_auth` hacia `McpHost` (`mcp/overview`, `mcp/quick-connect`, `mcp/tool-toggle`, `mcp/disconnect`); `connections/credentials` con probes HTTP autenticados sin fuga de secretos; auto-detección local paralela (`discover/local`) con activación en 1 clic; UI Apple Obsidian con emblema Google G, bandeja local inline, selector Cuadrícula/Lista, barras de latencia, badges `Vault`/`Google`/`Local` (sin duplicar `Local`), inspector de 3 pestañas (`Resumen | Credenciales | Apariencia`), modal `Acceso rápido` (Google Auth + MCP) y cero `localStorage`. Contraste WCAG AA: oscuro **5.18:1** (110), claro **5.57:1** (110), móvil 390×844 **5.18:1** (132); `0` fallos, `0 px` overflow, `0` errores consola/página, `50` POSTs (`build/ultra-convergence/visual-evidence/receipt.json`). |

## Pruebas no sustituidas / requisitos pendientes para producción

- **Reautenticación Ollama Cloud (`axxx3`)**: heredada de DIVE (`BLOCKED_PROVIDER_AUTH` HTTP 401 en chat; `/models` HTTP 200).
- **Proveedores externos facturables / OAuth** (`LIVE_PROVIDER_REQUIRED`): OpenAI, Anthropic, ElevenLabs, Deepgram, Runway, Veo, Kling, Tripo, Meshy, Sketchfab, Notion, Zotero, Google Workspace, Microsoft 365 requieren autorización explícita del propietario en el Vault y `allow_paid=True` cuando corresponda.
- **Instalación nativa Windows y voz física** (`NATIVE_INSTALL_PENDING`): no se construyó ni instaló binario v0.39.1 en esta sesión; `mobile/design-baseline.json` permanece intacto.

## Handoff para Claudia

1. Verificar `git log -n 3 --oneline` en `codex/axx-ultra-convergence` y revisar `build/ultra-convergence/companion-validation.json`.
2. Reautenticar Ollama Cloud en Settings/Vault y ejecutar la arena real:
   ```powershell
   python scripts/run_model_arena_v2.py --suites dev --cases T01,T03,T16 --models deepseek-v4.1-flash:1214,kimi-k2.7-code --max-models 2 --timeout 30 --output build/dive/model-arena-ollama-cloud.json
   ```
3. Con proveedores y entorno Python con hashes listos, ejecutar validación nativa Windows y pruebas físicas de voz/barge-in antes de promover a `main` o publicar.
