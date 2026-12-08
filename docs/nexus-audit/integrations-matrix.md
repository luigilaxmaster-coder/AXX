# AXX Nexus — Matriz de Conectores e Integraciones (54/54)

Clasificación individual separando explícitamente los **12 mecanismos técnicos** (`api_cloud`, `oauth`, `api_local`, `cli`, `ipc`, `native_messaging`, `extension`, `plugin`, `native_automation`, `sdk`, `local_files`, `inference_provider`) plus `unsupported`. Ninguna aplicación local permanece falsamente bloqueada por OAuth.

| Req ID | Connector ID | Mecanismo | OAuth | Alt. Local | Binario/Host Detectado | Lectura | Búsqueda | Escritura | Sync | Estado en Matriz |
|---|---|---|---|---|---|---|---|---|---|---|
| C-001 | `connect.gmail` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-002 | `connect.slack` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-003 | `connect.notion` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-004 | `connect.google_calendar` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-005 | `connect.outlook` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-006 | `connect.google_docs` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-007 | `connect.google_sheets` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-008 | `connect.linear` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-009 | `connect.github` | `oauth` | Sí | Sí | `gh_cli_installed` | — | — | — | — | `PARTIAL` |
| C-010 | `connect.figma` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-011 | `connect.pdf_reader` | `local_files` | No | Sí | `builtin_local_adapter` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-012 | `connect.browser_context` | `extension` | No | Sí | `extension_and_playwright_ready` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-013 | `connect.local_files` | `local_files` | No | Sí | `builtin_local_adapter` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-014 | `connect.google_drive` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-015 | `connect.word` | `local_files` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-016 | `connect.excel` | `local_files` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-017 | `connect.powerpoint` | `local_files` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-018 | `connect.apple_notes` | `unsupported` | No | No | `unsupported_os` | — | — | — | — | `UNSUPPORTED` |
| C-019 | `connect.apple_calendar` | `unsupported` | No | No | `unsupported_os` | — | — | — | — | `UNSUPPORTED` |
| C-020 | `connect.apple_reminders` | `unsupported` | No | No | `unsupported_os` | — | — | — | — | `UNSUPPORTED` |
| C-021 | `connect.canva` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-022 | `connect.asana` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-023 | `connect.trello` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-024 | `connect.clickup` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-025 | `connect.todoist` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-026 | `connect.discord` | `api_cloud` | No | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-027 | `connect.google_classroom` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-028 | `connect.obsidian` | `local_files` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-029 | `connect.evernote` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-030 | `connect.airtable` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-031 | `connect.spotify` | `native_automation` | No | Sí | `windows_smtc_available` | — | — | — | — | `PARTIAL` |
| C-032 | `connect.youtube` | `native_automation` | No | Sí | `windows_smtc_available` | — | — | — | — | `PARTIAL` |
| C-033 | `connect.reddit` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-034 | `connect.x` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-035 | `connect.telegram` | `api_cloud` | No | Sí | `remote_service` | — | — | — | — | `PARTIAL` |
| C-036 | `connect.whatsapp` | `api_cloud` | No | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-037 | `connect.autocad` | `native_automation` | No | Sí | `binary_not_installed` | — | — | — | — | `PARTIAL` |
| C-038 | `connect.sketchup` | `sdk` | No | Sí | `binary_not_installed` | — | — | — | — | `PARTIAL` |
| C-039 | `connect.blender` | `cli` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-040 | `connect.revit` | `native_automation` | No | Sí | `binary_not_installed` | — | — | — | — | `PARTIAL` |
| C-041 | `connect.vscode` | `extension` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-042 | `connect.docker` | `cli` | No | No | `cli_missing` | — | — | — | — | `PARTIAL` |
| C-043 | `connect.vercel` | `api_cloud` | No | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-044 | `connect.supabase` | `api_cloud` | No | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-045 | `connect.cloudflare` | `api_cloud` | No | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-046 | `connect.n8n` | `api_local` | No | Sí | `local_service_unconfigured` | — | — | — | — | `PARTIAL` |
| C-047 | `connect.home_assistant` | `api_local` | No | Sí | `local_service_unconfigured` | — | — | — | — | `PARTIAL` |
| C-048 | `connect.teams` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-049 | `connect.dropbox` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-050 | `connect.zoom` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-051 | `connect.onedrive` | `oauth` | Sí | No | `remote_service` | — | — | — | — | `PARTIAL` |
| C-052 | `connect.ollama` | `inference_provider` | No | Sí | `installed` | — | — | — | — | `VERIFIED_INTEGRATION` |
| C-053 | `connect.claude` | `inference_provider` | No | Sí | `provider_bridge_configured` | — | — | — | — | `PARTIAL` |
| C-054 | `connect.chatgpt` | `inference_provider` | No | Sí | `provider_bridge_configured` | — | — | — | — | `PARTIAL` |
