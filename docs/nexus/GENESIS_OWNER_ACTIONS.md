# Project Genesis — Owner External / Hardware Decisions & Actions (`codex/axx-nexus-core-convergence`)

Bajo [GENESIS_OBJECTIVE_AMENDMENT_01.md](./GENESIS_OBJECTIVE_AMENDMENT_01.md), la auditoría GPT-6.2 mantiene la dispensa de pruebas prolongadas y equipos adicionales. La [matriz vigente](../nexus-audit/requirements-matrix.md) registra 120 integraciones verificadas, 133 requisitos parciales y 3 incompatibilidades de plataforma. El equipo de ingeniería conserva las [tareas internas](../nexus-audit/GENESIS_GPT62_INDEPENDENT_AUDIT.md). Las acciones de esta guía son opcionales y proceden cuando el requisito interno correspondiente tiene evidencia.

La [Guía Práctica de Activación](./GENESIS_ACTIVATION_GUIDE.md) y **Ajustes → Conexiones** agrupan capacidades por servicio. La lista conserva rutas históricas de aceptación externa.

## 1. Autorizaciones OAuth, API cloud y facturación
- **5 cuentas principales recomendadas**: **Google Workspace** (`Gmail`, `Calendar`, `Drive`, `Docs`, `Sheets`), **Microsoft 365** (`Outlook`, `Teams`, `OneDrive`), **GitHub** (`gh auth login` / OAuth), **Slack** y **Notion**.
- **5 grupos cloud opcionales**: Gestión/Diseño (`Linear`, `Figma`, `Asana`, `Trello`, `ClickUp`, `Todoist`, `Airtable`), Mensajería (`Telegram` Bot API — subida `files` aún no implementada, `WhatsApp Cloud`, `Discord`), Multimedia/Social (`Dropbox`, `Canva`, `Zoom`, `Evernote`, `Spotify` Cloud, `YouTube`, `Reddit`, `X`), DevOps (`Vercel`, `Supabase`, `Cloudflare`) y Modelos/Media IA de Pago (`Claude`, `ChatGPT Codex`, `OpenAI Images`, `Google Imagen/Veo` con `allow_paid=True`).
- La ausencia de cualquiera de estas cuentas **no bloquea** ninguna capacidad local de AXX.

## 2. Dispositivos físicos y sesiones interactivas en el sistema operativo
- **Android físico (`9` requisitos)**: Conectar un teléfono Android vía USB/LAN para probar `app-debug.apk` en hardware real (gateway TLS, emparejamiento QR, cámara, micrófono y control táctil).
- **Cámara física (`2` requisitos)** y **micrófono físico (`8` requisitos)** para captura acústica/vídeo humano en vivo.
- **Sesiones interactivas multi-ventana / atajos globales OS / captura GDI+ desbloqueada (`13` requisitos)**: recorridos humanos de UI sobre aplicaciones externas de terceros o sesión de escritorio desbloqueada para captura `CopyFromScreen` (los flujos automatizables por Win32 UIA sobre WPF, `SentinelService`, `LiveGuide` y el binario empaquetado `Axx.exe v0.23.19` ya superaron las pruebas locales y UIA).

## 3. Aplicaciones de Terceros No Instaladas en Este Host (`LOCAL_APPLICATION_REQUIRED`: 5)
- Instalar en Windows solo si necesitas roundtrip vivo: **AutoCAD** (`C-037`), **SketchUp** (`C-038`), **Revit** (`C-040` / `D-007`) y **Docker Desktop** (`C-042`). Ya detectados y probados en vivo: **Blender 4.5.5 LTS**, **VS Code `1.141.0`**, **Office COM**, **Obsidian** y **Ollama**.

## 4. Activos de Modelos Locales Opcionales (`MODEL_ASSET_REQUIRED`: 4)
- Seleccionar y descargar opt-in (con verificación SHA-256) pesos `.gguf` adicionales en **Conectar IA → Gestor de modelos locales** o `ollama pull qwen2.5vl:7b` para visión local VLM (`F-002`). `faster-whisper-base` y Ollama (`llama3.2:1b`, `qwen2.5:7b-instruct`) ya funcionan sin descargas nuevas.

## 5. Servicios Locales Loopback (`CONFIGURATION_REQUIRED`: 2)
- Arrancar **n8n** (`C-046`) y/o **Home Assistant** (`C-047`) en `127.0.0.1` e introducir su URL y token en **Centro de activación → Automatización local loopback** para conectar tus workflows y entidades reales (cliente HTTP/REST y pruebas loopback en vivo ya completos).

## 6. Aprobación visual OMNI

La revisión personal de **`MAGIC PEN — OMNI PROFESSIONAL`** queda para cuando el candidato supere su comparación geométrica, holdouts y readback de exportación. La [propuesta V12](../magic-pen-vie/OMNI-V12-ACTIVATION-PROPOSAL.md) conserva la comparación histórica.
