# Axx â€” complete function reference

This reference covers the **47 registered interface entries** in the current Axx source, plus the additional notch, spatial, coding and connection workflows. It describes product functions and setup boundaries; a catalog entry is not proof of native acceptance or permission to execute an action.

Use the tool catalog in Axx to inspect current availability and typed parameters. AI, microphone, screen capture, external clients, paired devices and project tools require their respective configuration and authorization. The app's current labels may differ from the English documentation labels below.

## Conversations, language and voice

| Function | What it does | Setup / boundary | Source entry |
| --- | --- | --- | --- |
| Chat | Conversations, groups, drafts, attachments, search/export and explicit context sharing. Local commands and model questions use their existing routes. | Model answers require a configured provider; actions keep their own approvals. | `chat` |
| Dictation | Prepares text where you write, with review before insertion or sending. | Microphone and a compatible configured engine; dictation is not auto-submit. | `dictation` |
| Read aloud | Reads selected/prepared text, with playback controls and position. | Available system/local voice. | `reader` |
| Voices | Selects and configures the available voice engine and voices. | Public installers do not include every voice model. | `voices` |
| Translation | Translates prepared text using an available translator or connected model. | Compatible translation/provider route. | `translation` |
| Conversation and subtitles | Works with microphone conversation or imported SRT/VTT subtitle content. | Input/engine permissions and supported formats. | `transcript` |
| Agent personalization | Configures Axx's identity, work context and response instructions. | Local profile configuration; does not grant tools or change another provider's credentials. | `agent` |

[Chat](CHAT-WORKSPACE.md) Â· [Voice](VOICE-CONVERSATION.md) Â· [Prompt contracts](PROMPT-CONTRACTS.md)

## Create, capture and work with content

| Function | What it does | Setup / boundary | Source entry |
| --- | --- | --- | --- |
| Magic Pen | Region, point and lasso selection; ink, selected-context questions, capture history and export. | Local capture permission; analysis requires a vision-capable provider. | `magicpen` |
| Converter and PDF | Enabled image conversions and PDF-page operations with validated output/manifests. | Desktop dependencies and per-operation format limits. | `converter` |
| Text Studio | Cleans spaces, sorts/deduplicates lines, extracts links and formats JSON. | Deterministic local text transforms. | `textstudio` |
| Image preparation | Resizes and converts selected images to supported PNG, JPEG or WebP outputs. | Explicit image selection; output format limits apply. | `images` |
| File library | Browses available commands/files and calculates local file SHA-256 fingerprints. | Registered commands retain their per-entry runnable status. | `files` |
| Screen recording | Opens supported screen-capture/recording controls and explicit stop/export flows. | Screen permission; opening a selector is not a saved recording. | `screen` |
| Learn this | Observes an authorized demonstration and prepares a verifiable skill. | Observation, preparation, review and activation are separate stages. | `learn` |
| Reach | Brings supported objects, files, links and tools into the resident interaction. | Some destinations require Windows services and review. | `reach` |

[Magic Pen](MAGIC-PEN-DESKTOP.md) Â· [Files/PDF](CONVERTIDOR-Y-PDF.md) Â· [Capability workshop](GENERATED-COMMANDS.md)

## Coding, Acts and execution

| Function | What it does | Setup / boundary | Source entry |
| --- | --- | --- | --- |
| Code Studio | Monaco editing over Git projects, file navigation, drafts/recovery, diffs, tests, worktrees and Act handoff. | A selected local project; LSP/debug capabilities require their external servers. Saving changes files. | `codestudio` |
| Acts | Personal agent profiles with their own identity, model, voice, permissions and chat bindings. Supports team/task handoffs and routines through existing services. | Configure profiles and provider models; scope and resource limits remain explicit. | `acts` |
| Commands | Typed capability catalog, parameters, permissions, ordered sequences and execution receipts. | Documented and executable entries are differentiated. | `commands` |
| Application commands | Windows application inventory, UIA observations and application-specific adapters. | Each action needs a fresh observation/verified target; detection is not complete app control. | `applications` |
| Computer Use | Authorized desktop-wide or single-window visual control with explicit stop and postconditions. | Verified ChatGPT route, scoped session and fresh observations; documented gesture/time limits. | `computeruse` |
| MCP connections | Connects verified MCP servers and exposes supported capabilities through the existing execution boundaries. | A configured, checked server; listing a tool does not approve its effects. | `mcp` |

[Code Studio](evolution-3/docs/07_CODE_STUDIO.md) Â· [Acts](evolution-3-1-acts/ACTS-INTEGRATION.md) Â· [Execution](UNIFIED-EXECUTION.md) Â· [Computer Use](COMPUTER-USE.md)

## Everyday productivity

| Function | What it does | Setup / boundary | Source entry |
| --- | --- | --- | --- |
| Timer | Real countdown, pause, resume and cancellation. | Local tool. | `timer` |
| Focus session | Starts a focus countdown with a chosen duration. | Local tool. | `focus` |
| Focus now | Starts the existing 25-minute focus action directly. | Immediate local action when selected. | `focusNow` |
| Stopwatch | Elapsed time, laps and time export. | Local tool. | `stopwatch` |
| Notes | Creates, edits, searches and retrieves notes. | Existing local persistence/retention policies. | `notes` |
| Tasks | Checkable to-dos, completion, export and supported chat commands. | Existing local persistence. | `todos` |
| Calculator and units | Arithmetic, percentages and supported length/mass/temperature conversion. | Deterministic local calculation. | `calculator` |
| Music | Shared system-player detection and controls, with a small detachable controller. | Windows media capabilities determine controls; Core Audio mute is identified separately. | `music` |

## Character, workspace and personalization

| Function | What it does | Setup / boundary | Source entry |
| --- | --- | --- | --- |
| Forms and surface | 24 forms, nine palettes, material/finish, light, roughness, size and motion. | Preserves saved identity through transient activity. | `appearance` |
| 3D Studio | Inspects the character's volume, camera, normals and body response. | Existing local renderer. | `studio` |
| Personalize Axx | Central appearance and interaction controls, including the current notch settings. | Local preference configuration. | `personalize` |
| Presence and materials | Configures the resident presentation and available material controls. | Local presentation. | `morphui` |
| Adjust workspace | Adjusts the available workspace layout. | Existing local layout controls. | `layout11` |
| Organic workspace | Opens the existing organic desktop/window presentation. | Local presentation; task services remain shared. | `organic` |
| Reactive audio | Drives supported visual deformation from an audio file or microphone input. | Explicit file selection or microphone permission. | `audio` |
| Sound and silence | Sound profiles, volume, category levels, silence and signal previews. | Audio starts after the required interaction/consent. | `sound` |
| Visual lab | Previews identified activity states and transitions. | **Demonstration**; does not execute the illustrated task. | `lab` |
| Guided openings | Guides the access, catalog and detail interaction. | **Demonstration** without new permissions. | `tour` |
| Try Axx | Demonstrates the resident interaction and an explicitly started ten-second countdown. | Explicit local action. | `experience` |

## Connections, system and help

| Function | What it does | Setup / boundary | Source entry |
| --- | --- | --- | --- |
| Connect AI | Configures available local, ChatGPT/Codex, personal API and eligible automatic routes. | Requires a real reachable provider and capability checks. | `ai` |
| Telegram | Configures the account and existing desktop-side Telegram connection. | Authenticated account and granted scopes; calls/voice/files have separate status. | `telegram` |
| Phone transfer | Opens supported file-transfer workflows with the paired phone. | Paired device, grants and per-direction verification. | `transfer` |
| System and data | Quality, accessibility, backups/imports, local configuration and diagnostics. | Data changes keep explicit controls. | `settings` |
| Activity | Displays session events and attention items. | Event availability follows the running services. | `inbox` |
| Help | Included controls, shortcuts, privacy and browser/native distinctions. | Local documentation. | `help` |
| Capability status | Shows what is implemented, available or still pending. | A status reference, not a promise of every integration. | `roadmap` |

## Additional integrated workflows

These expand the entries above; they are not separate clones of the executor.

| Workflow | Included surfaces | Requirements / reference |
| --- | --- | --- |
| Notch | Compact, peek and expanded views; Home, Actions, Files, Chat, settings, music, voice, agents, system and recent activity. | [Adaptive notch](notch/ADAPTIVE-NOTCH-AND-DIRECT-CHAT-0.23.7.md) |
| Notch personalization | Size presets and dimensions, panel height, themes/materials, fonts, borders, contrast, reduced motion, presence delay and display selection. | [Personalization](notch/ADAPTIVE-NOTCH-AND-DIRECT-CHAT-0.23.7.md) |
| Direct coding chat | Provider/project/conversation selection, persistent drafts, delivery state, connection setup and same-request reconciliation. Optional project work exposes individual tool review and a configured deadline. | Official authenticated Codex, Claude Code or Antigravity CLI. |
| Provider usage | Reported plan, five-hour/weekly model-group windows, percentages, remaining amounts and reset times. Claude CLI usage events and optional official status-line bridges; stale/reset balances are marked. | [Setup and provider limitations](notch/IDENTITY-DOCKING-AND-CHAT-0.23.9.md#connection-and-subscription-state); Antigravity ACP alone does not expose consumer quotas. |
| Spatial/visual content | Visual canvas, scene objects, assets, diagrams, CAD and motion/timeline editors. | [Editors/assets](evolution-3/docs/08_MAGIC_PEN_Y_ASSETS.md); model output, verification and export are distinct. |
| Workspace staging | Window, browser and VM stages, focus guards, leases and virtual-cursor modules. | [Workspace code](../1.AXX/scripts/workspaces/); configured adapters and per-surface gates apply. |
| Agent teams | Task graphs, handoffs, profile-specific model/voice, approvals, budgets, worktrees, review and integration. | [Acts integration](evolution-3-1-acts/ACTS-INTEGRATION.md); external services/tools retain their setup requirements. |
| Procedures and reasoning | Reviewed demonstrations, versioned skills, goal contracts, reasoning evaluation and capability proposals. | [Evaluation](REASONING-EVALUATION.md), [workshop](GENERATED-COMMANDS.md), [initiative scope](anticipation/IMPLEMENTATION-STATUS.md). |
| Android | Pairing, supported appearance/text sharing, remote input and file surfaces, work approvals and device-scoped grants. | [Mobile guide](mobile/README.md); APK build/signature/install and physical validation are independent. |
| Local integration | Axx Connect/MCP status, capability discovery, explicit operations and durable task receipts. | [Local MCP](MCP-LOCAL.md); no arbitrary shell or recursive planner delegation through the connector. |

## Finding a function

Open the character's tool catalog, use the notch navigation, or search the registered command catalog. Setup-dependent controls explain their current availability. The UI catalog is declared in `Axx.FEATURES` and extended by the existing modules; typed actions are described by `backend/commands.py` and `backend/connect/registry.py`.

This reference was checked against all 47 entry IDs exported from an isolated rendering of the current application. The documentation scenes never use personal accounts, device pairing, private conversations, model calls or desktop actions. See the [gallery provenance](images/showcase/v0.23.9/README.md) and [release evidence boundaries](releases/0.23.9.md).
