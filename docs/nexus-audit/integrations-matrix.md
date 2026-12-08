# Nexus 54 Integrations & Extension SDK Matrix

Audited source baseline across all C-001..C-054 connectors + dynamic SDK.

| Req ID | Connector ID | Title | Family | Mechanism | Availability | Operations | Scopes | Notes |
|---|---|---|---|---|---|---|---|---|
| C-001 | `connect.gmail` | Gmail | `comms.email` | `official_rest_oauth` | `authorization_required` | search, read, draft, send | gmail.readonly, gmail.compose, gmail.send | OAuth token stored in DPAPI Vault; draft allowed read/write, send requires explicit grant. |
| C-002 | `connect.slack` | Slack | `comms.chat` | `official_rest_oauth` | `authorization_required` | search, read_channel, draft, post_message | channels:read, chat:write | Requires workspace OAuth token; no user impersonation. |
| C-003 | `connect.notion` | Notion | `workspace.notes` | `official_rest_oauth` | `authorization_required` | search, read_page, append_block, query_db | read_content, insert_content | Catalogued + schema/SSRF contract ready |
| C-004 | `connect.google_calendar` | Google Calendar | `calendar` | `official_rest_oauth` | `authorization_required` | list_events, freebusy, create_event | calendar.readonly, calendar.events | Catalogued + schema/SSRF contract ready |
| C-005 | `connect.outlook` | Outlook | `comms.email` | `official_rest_oauth` | `authorization_required` | search, read, draft, send, list_events | Mail.Read, Mail.Send, Calendars.ReadWrite | Catalogued + schema/SSRF contract ready |
| C-006 | `connect.google_docs` | Google Docs | `office.docs` | `official_rest_oauth` | `authorization_required` | read_doc, create_doc, append_text | documents | Catalogued + schema/SSRF contract ready |
| C-007 | `connect.google_sheets` | Google Sheets | `office.docs` | `official_rest_oauth` | `authorization_required` | read_range, append_rows | spreadsheets | Catalogued + schema/SSRF contract ready |
| C-008 | `connect.linear` | Linear | `project.issues` | `official_rest_oauth` | `authorization_required` | list_issues, create_issue, update_status | read, write | Catalogued + schema/SSRF contract ready |
| C-009 | `connect.github` | GitHub | `project.issues` | `official_rest_oauth` | `authorization_required` | list_issues, list_prs, read_pr, create_comment | repo:status, read:user | Catalogued + schema/SSRF contract ready |
| C-010 | `connect.figma` | Figma | `design` | `official_rest_oauth` | `authorization_required` | read_file, list_comments, post_comment | file_read | Catalogued + schema/SSRF contract ready |
| C-011 | `connect.pdf_reader` | PDF Reader | `office.docs` | `local_adapter` | `operational` | read_pdf, extract_pages, create_pdf | workspace_read, workspace_write | Operational locally via pypdf and DocumentStudio. |
| C-012 | `connect.browser_context` | Browser Context | `workspace.browser` | `local_adapter` | `operational` | list_sessions, extract_authorized_dom | browser_isolated | Operational in isolated Playwright profiles; never scrapes unauthorized sessions. |
| C-013 | `connect.local_files` | Local Files | `storage` | `local_adapter` | `operational` | read, sha256, compare, search | workspace_read | Operational via ActionExecutor + UniversalSearch with root boundary enforcement. |
| C-014 | `connect.google_drive` | Google Drive | `storage` | `official_rest_oauth` | `authorization_required` | search, download_meta, upload | drive.readonly, drive.file | Catalogued + schema/SSRF contract ready |
| C-015 | `connect.word` | Microsoft Word | `office.docs` | `local_adapter` | `operational` | create_docx, verify_docx, read_docx | workspace_write | Operational via OpenXML DOCX writer/reader without requiring desktop MS Word. |
| C-016 | `connect.excel` | Microsoft Excel | `office.docs` | `local_adapter` | `operational` | create_xlsx, verify_xlsx, reconcile_csv | workspace_write | Operational via OpenXML XLSX writer/reader and DataIntelligence. |
| C-017 | `connect.powerpoint` | PowerPoint | `office.docs` | `local_adapter` | `operational` | create_pptx, verify_pptx | workspace_write | Operational via OpenXML PPTX deck builder & structural verifier. |
| C-018 | `connect.apple_notes` | Apple Notes | `workspace.notes` | `unsupported_os` | `unsupported` | none | none | macOS/AppleScript/Notes database unavailable on Windows host. |
| C-019 | `connect.apple_calendar` | Apple Calendar | `calendar` | `unsupported_os` | `unsupported` | none | none | macOS EventKit unavailable on Windows host. |
| C-020 | `connect.apple_reminders` | Apple Reminders | `calendar` | `unsupported_os` | `unsupported` | none | none | macOS EventKit unavailable on Windows host. |
| C-021 | `connect.canva` | Canva | `design` | `official_rest_oauth` | `authorization_required` | list_designs, export_asset | design:meta:read | Catalogued + schema/SSRF contract ready |
| C-022 | `connect.asana` | Asana | `project.issues` | `official_rest_oauth` | `authorization_required` | list_tasks, create_task | default | Catalogued + schema/SSRF contract ready |
| C-023 | `connect.trello` | Trello | `project.issues` | `official_rest_oauth` | `authorization_required` | list_cards, create_card | read, write | Catalogued + schema/SSRF contract ready |
| C-024 | `connect.clickup` | ClickUp | `project.issues` | `official_rest_oauth` | `authorization_required` | list_tasks, update_task | task:read, task:write | Catalogued + schema/SSRF contract ready |
| C-025 | `connect.todoist` | Todoist | `project.issues` | `official_rest_oauth` | `authorization_required` | list_tasks, create_task | data:read_write | Catalogued + schema/SSRF contract ready |
| C-026 | `connect.discord` | Discord | `comms.chat` | `official_rest_oauth` | `authorization_required` | read_messages, send_bot_message | bot | Authorized bot token only; self-botting prohibited. |
| C-027 | `connect.google_classroom` | Google Classroom | `workspace.education` | `official_rest_oauth` | `authorization_required` | list_courses, list_coursework | classroom.courses.readonly | Catalogued + schema/SSRF contract ready |
| C-028 | `connect.obsidian` | Obsidian | `workspace.notes` | `local_adapter` | `operational` | search_vault, read_note, write_note | workspace_read, workspace_write | Direct Markdown + wikilink local vault adapter under allowed workspace roots. |
| C-029 | `connect.evernote` | Evernote | `workspace.notes` | `official_rest_oauth` | `authorization_required` | search_notes, read_note | read_note | Catalogued + schema/SSRF contract ready |
| C-030 | `connect.airtable` | Airtable | `workspace.db` | `official_rest_oauth` | `authorization_required` | list_records, create_record | data.records:read, data.records:write | Catalogued + schema/SSRF contract ready |
| C-031 | `connect.spotify` | Spotify | `media` | `windows_uia_media` | `degraded` | play, pause, next, previous, web_metadata | local_media_session | Local Windows SMTC controls play/pause/skip; Web API search requires Spotify OAuth. |
| C-032 | `connect.youtube` | YouTube | `media` | `windows_uia_media` | `degraded` | play_observed, data_api_search | youtube.readonly | Browser media controls active; Data API requires OAuth/API key. |
| C-033 | `connect.reddit` | Reddit | `comms.social` | `official_rest_oauth` | `authorization_required` | search_posts, read_thread | read | Catalogued + schema/SSRF contract ready |
| C-034 | `connect.x` | X | `comms.social` | `official_rest_oauth` | `authorization_required` | read_timeline, draft_post, publish_post | tweet.read, tweet.write | Catalogued + schema/SSRF contract ready |
| C-035 | `connect.telegram` | Telegram | `comms.chat` | `local_vault_cli` | `operational` | poll_updates, decide_operation, send_reply | telegram_bot_vault | Wired through backend/telegram/service.py + EventHub. |
| C-036 | `connect.whatsapp` | WhatsApp | `comms.chat` | `official_rest_oauth` | `authorization_required` | send_template, receive_webhook | whatsapp_business_messaging | Cloud API official webhook/token only; unauthorized unofficial scraping avoided. |
| C-037 | `connect.autocad` | AutoCAD | `cad.3d` | `local_adapter` | `degraded` | dxf_export_prepare, cad_contract_check | workspace_write | COM automation requires local AutoCAD installation; contract metadata + CAD geometry checks operational. |
| C-038 | `connect.sketchup` | SketchUp | `cad.3d` | `local_adapter` | `degraded` | glb_exchange_check, scene_bridge | workspace_write | Offline GLB/geometry bridge operational; native SKP binary requires SketchUp SDK. |
| C-039 | `connect.blender` | Blender | `cad.3d` | `local_adapter` | `degraded` | export_glb_roundtrip, probe_blender_exe | workspace_write | Offline GLB validated; physical Blender binary renders depend on installed blender.exe. |
| C-040 | `connect.revit` | Revit | `cad.3d` | `local_adapter` | `degraded` | ifc_scene_contract, bim_metadata_check | workspace_read | Native Revit COM requires Autodesk Revit binary; spatial metadata validation active. |
| C-041 | `connect.vscode` | VS Code | `dev.tools` | `local_vault_cli` | `operational` | code_studio_bridge, lsp_probe, workspace_status | workspace_read | Local workspace files + Code Studio indexer + CLI `code` probe operational. |
| C-042 | `connect.docker` | Docker | `dev.tools` | `local_vault_cli` | `operational` | probe_daemon, list_containers | docker_read | Local Docker CLI probe; daemon availability depends on Docker Desktop running. |
| C-043 | `connect.vercel` | Vercel | `infra` | `official_rest_oauth` | `authorization_required` | list_deployments, get_logs | read | Catalogued + schema/SSRF contract ready |
| C-044 | `connect.supabase` | Supabase | `infra` | `official_rest_oauth` | `authorization_required` | list_projects, read_schema | projects:read | Catalogued + schema/SSRF contract ready |
| C-045 | `connect.cloudflare` | Cloudflare | `infra` | `official_rest_oauth` | `authorization_required` | list_zones, worker_status | zone:read | Catalogued + schema/SSRF contract ready |
| C-046 | `connect.n8n` | n8n | `automation` | `official_rest_oauth` | `authorization_required` | list_workflows, trigger_webhook | workflow:read, workflow:execute | Catalogued + schema/SSRF contract ready |
| C-047 | `connect.home_assistant` | Home Assistant | `iot` | `official_rest_oauth` | `authorization_required` | get_states, call_service | state:read, service:call | Catalogued + schema/SSRF contract ready |
| C-048 | `connect.teams` | Teams | `comms.chat` | `official_rest_oauth` | `authorization_required` | list_chats, post_message | Chat.ReadWrite | Catalogued + schema/SSRF contract ready |
| C-049 | `connect.dropbox` | Dropbox | `storage` | `official_rest_oauth` | `authorization_required` | list_folder, download_meta | files.metadata.read | Catalogued + schema/SSRF contract ready |
| C-050 | `connect.zoom` | Zoom | `comms.meetings` | `official_rest_oauth` | `authorization_required` | list_meetings, read_transcript | meeting:read, recording:read | Catalogued + schema/SSRF contract ready |
| C-051 | `connect.onedrive` | OneDrive | `storage` | `official_rest_oauth` | `authorization_required` | list_children, download_meta | Files.Read | Catalogued + schema/SSRF contract ready |
| C-052 | `connect.ollama` | Ollama | `llm` | `local_vault_cli` | `operational` | list_models, health_check | loopback_ollama | Wired through backend/ollama_models.py and InferenceRouter. |
| C-053 | `connect.claude` | Claude | `llm` | `official_rest_oauth` | `operational` | subscription_status, infer | claude_connect | Subscription/API bridge present in backend/connect/claude_project.py & provider.py. |
| C-054 | `connect.chatgpt` | ChatGPT | `llm` | `official_rest_oauth` | `operational` | subscription_status, infer | codex_connect | Subscription/API bridge present in backend/connect/codex_project.py & provider.py. |
