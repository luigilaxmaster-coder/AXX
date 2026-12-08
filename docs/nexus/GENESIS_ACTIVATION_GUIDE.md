# AXX NEXUS — Guía Práctica de Activación y Uso (`codex/axx-nexus-core-convergence`)

> AXX está diseñado bajo **degradación progresiva**: todas las capacidades locales funcionan hoy sin bloquearse si decides no conectar cuentas en la nube, servicios domésticos o hardware opcional. Abre **Ajustes → Conexiones e integraciones → Centro de activación y conexiones (AXX Nexus)** y **Conectar IA → Gestor de modelos locales** para activar solo lo que necesites.

---

## 1. Disponible ahora sin configurar cuentas ni descargas obligatorias

| Bloque práctico | Qué puedes hacer hoy en local (coste $0) | Dónde usarlo |
|---|---|---|
| **Asistente Nexus, RAG y Documentos** | Chat con verificación automática de afirmaciones, memoria relacional, búsqueda híbrida local (FTS5 + embeddings vectoriales + grafo) y creación/exportación verificada de `.md`, `.html`, `.csv`, `.pdf`, `.docx`, `.xlsx`, `.pptx`. | Chat / Archivos / MCP |
| **Code Studio & Extensión VS Code** | Sugerencias inline FIM (`Alt+\` / `Tab`), tarjetas multi-archivo colapsables con aceptar/rechazar por hunk, hashes CAS, confirmación explícita y rollback (`extensions/axx-vscode/` probada con `code.cmd 1.141.0`). | Code Studio / VS Code |
| **Magic Pen 3D y Solvers Científicos** | Escenas 3D/GLB, diagramas (Mermaid flujo/secuencia/estado/ER), Blender `4.5.5 LTS` CLI, análisis estructural **FEM 2D** y fluidodinámica **CFD 2D** con verificación numérica estricta. | Magic Pen / MCP |
| **Creative Studio (Modo Local Determinista)** | Generación de mapas de textura PBR (`albedo`, `normal`, `roughness`), edición PIL, storyboards y vídeo local (`cv2`/`ffmpeg`/Blender). Separado estrictamente de proveedores IA de pago. | Creative Studio |
| **IA Local (`Ollama`)** | Inferencia y herramientas de código sin coste en tu equipo (`llama3.2:1b`, `qwen2.5:7b-instruct` ya detectados en `127.0.0.1:11434`). | Conectar IA → Modelo local |
| **Extensión Chrome/Edge MV3 + Lectura Web** | Captura de artículo/DOM con aislamiento de origen y cuarentena anti-inyección vía `extensions/axx-browser-companion/` y Playwright. | Chrome/Edge (`Load unpacked`) + Web |
| **Ofimática y Notas Locales** | Lectura/validación OpenXML y COM de Word/Excel/PowerPoint + bóvedas locales Markdown de Obsidian. | Archivos / Conectores |

---

## 2. Permisos opcionales con un clic (`PERMISSION_REQUIRED`)

- **Historial de portapapeles opt-in**: Desactivado por defecto al iniciar. Puedes activarlo o purgarlo en cualquier momento desde **Centro de activación → Historial de Portapapeles Opt-In** (`/axx-api/agents/v1/nexus/maturity/clipboard/listener/start` con `opt_in: true`). Excluye automáticamente gestores de contraseñas, ventanas privadas, JWT/API keys y tarjetas.
- **Generación creativa IA Cloud (Opcional, de pago)**: Requiere clave de proveedor (`OPENAI_API_KEY` / `GEMINI_API_KEY`) **y** confirmación explícita `allow_paid=True` + aprobación de presupuesto (`PAYMENT_APPROVAL_REQUIRED` si falta).

---

## 3. Conexiones externas consolidadas (no son 79 ajustes sueltos)

Las **79 capacidades externas** se agrupan por cuenta compartida en el **Centro de activación y conexiones**. Puedes activar, pausar o revocar cualquier grupo sin afectar el funcionamiento local de AXX:

### A. Las 5 cuentas mínimas recomendadas para uso diario
1. **Google Workspace (1 cuenta OAuth 2.0 PKCE)**: Desbloquea Gmail, Google Calendar, Drive, Docs, Sheets y briefs/resúmenes de correo y agenda.
2. **Microsoft 365 (1 cuenta Microsoft Entra OAuth 2.0 PKCE)**: Desbloquea Outlook, Microsoft Teams y OneDrive.
3. **GitHub (`gh auth login` o OAuth)**: Desbloquea repositorios, PRs e issues remotos en GitHub (el CLI local `gh.EXE` ya está detectado en el equipo).
4. **Slack Workspace (Slack OAuth v2 Bot/User)**: Desbloquea resúmenes de canales y conversión de hilos a tareas.
5. **Notion Workspace (OAuth / Token interno)**: Desbloquea sincronización de páginas y bases de conocimiento.

### B. Otros grupos opcionales (solo si usas esos servicios)
- **Gestión de Proyectos y Diseño**: Linear, Figma, Asana, Trello, ClickUp, Todoist, Airtable.
- **Mensajería Cloud**: Telegram Bot API (`files` upload aún no implementado; confirmaciones de texto listas), WhatsApp Business Cloud, Discord Bot.
- **Almacenamiento, Multimedia y Sociales Cloud**: Dropbox, Canva, Zoom, Evernote, Spotify Web API (el control local Windows SMTC ya opera sin cuenta), YouTube, Reddit, X.
- **Infraestructura DevOps Cloud**: Vercel, Supabase, Cloudflare.
- **Proveedores LLM y Media Cloud de Pago**: Anthropic Claude, ChatGPT Codex / OpenAI, Google Imagen/Veo, Perplexity/Arc Search cloud.

---

## 4. Servicios de automatización locales (`CONFIGURATION_REQUIRED`)

No dependen de OAuth en la nube; solo requieren tu URL loopback (`127.0.0.1` o `localhost`) y token en el formulario **Automatización local loopback** del Centro de activación:

1. **n8n Local (`C-046`)**: Inicia n8n en tu equipo (`http://127.0.0.1:5678`), introduce `X-N8N-API-KEY` si corresponde y pulsa **Conectar y probar local** (`healthz`, lista de workflows y disparo de webhooks bajo aprobación).
2. **Home Assistant Local (`C-047`)**: Inicia Home Assistant (`http://127.0.0.1:8123`), introduce tu Long-Lived Access Token y pulsa **Conectar y probar local** (`/api/`, `/api/states` y `call_service` con lectura posterior del estado).

---

## 5. Modelos opcionales descargables (`Gestor de modelos locales`)

En **Conectar IA → Gestor de modelos locales, licencias y compatibilidad** puedes revisar origen oficial, licencia, tamaño en disco, RAM mínima, compatibilidad con tu equipo y firma SHA-256 **antes** de descargar cualquier modelo individual:

- **Voz/Dictado**: `faster-whisper-base` (`mit`, int8) ya funciona localmente. Si quieres motores `.gguf` adicionales (`whisper-small`, `whisper-medium`, `canary-180m-flash`, `parakeet-tdt-0.6b-v3`), instálalos uno por uno con clic explícito en **Instalar opt-in** (se verifica el SHA-256 real antes de habilitar).
- **Visión local VLM (`F-002`, opcional)**: `qwen2.5vl:7b` (`apache-2.0`, ~6 GB, requiere ≥ 8 GB RAM) vía `ollama pull qwen2.5vl:7b` si deseas análisis local directo de píxeles de pantalla por voz.

---

## 6. Aplicaciones externas y extensiones

- **Ya detectadas en este equipo**: Visual Studio Code (`1.141.0`), Blender (`4.5.5 LTS`), Ollama (`ollama.EXE`), Microsoft Office (COM/OpenXML), Obsidian y Chrome/Edge Playwright.
- **Extensiones incluidas listas para cargar manualmente**:
  - Chrome/Edge MV3: `extensions/axx-browser-companion/` (`chrome://extensions` → Cargar descomprimida + registrar `com.axx.nexus.browser.json`).
  - VS Code: `extensions/axx-vscode/` (instalar VSIX o ejecutar con `F5` en VS Code apuntando al puente loopback).
- **No instaladas en este PC (`LOCAL_APPLICATION_REQUIRED`, 5 requisitos)**: Autodesk AutoCAD (`C-037`), SketchUp (`C-038`), Autodesk Revit (`C-040`/`D-007`) y Docker Desktop (`C-042`). AXX nunca las instala automáticamente; los validadores offline de DXF/GLB/IFC siguen operativos hasta que las instales.

---

## 7. Hardware físico y aprobación visual pendiente

- **Hardware físico (`PHYSICAL_DEVICE_REQUIRED`)**: Teléfono Android físico conectado vía USB (`adb devices`) o LAN para `app-debug.apk` (gateway TLS y app compilada están listos), cámara física en vivo, micrófono físico con voz humana en directo y recorridos interactivos multiventana / atajos globales del sistema operativo.
- **Preset `MAGIC PEN — OMNI PROFESSIONAL` (`OWNER_APPROVAL_REQUIRED`)**: Se mantiene **inactivo por defecto (`default=false`, `state='candidate'`)** por normativa `AGENTS.md` hasta que revises capturas en dominios inéditos y apruebes explícitamente su activación.
- **No soportado en Windows (`UNSUPPORTED`)**: Integraciones exclusivas del ecosistema Apple (`C-018`..`C-020`: Apple Calendar / Reminders / Notes).
