# Project Genesis — Owner External / Hardware Decisions & Actions (`codex/axx-nexus-core-convergence`)

Bajo [GENESIS_OBJECTIVE_AMENDMENT_01.md](./GENESIS_OBJECTIVE_AMENDMENT_01.md), `ADR-019`, `ADR-020`, `ADR-021` y `ADR-022`, todas las capacidades internas automatizables están completadas, cableadas bajo autoridad única y verificadas (**`128 VERIFIED_INTEGRATION`**, **`125 PARTIAL`**, **`0 MISSING`**, **`3 UNSUPPORTED`**, **`0 UNASSESSED`**), organizadas en tres superficies operativas (**`140 AXX Core`**, **`86 AXX Connect`**, **`30 AXX Devices`**). **Ningún requisito permanece bloqueado por ensayos de 2h/8h ni por acceso a segunda PC física.**

Para uso práctico agrupado por servicio, abre la [Guía Práctica de Activación](./GENESIS_ACTIVATION_GUIDE.md) o el **Centro de activación y conexiones** dentro de **Ajustes → Conexiones**. Las únicas acciones que dependen del propietario, cuentas externas o hardware son:

## 1. Autorizaciones OAuth / API Cloud / Facturación (`EXTERNAL_AUTH_REQUIRED`: 79, consolidadas en 10 grupos)
- **5 cuentas principales recomendadas**: **Google Workspace** (`Gmail`, `Calendar`, `Drive`, `Docs`, `Sheets`), **Microsoft 365** (`Outlook`, `Teams`, `OneDrive`), **GitHub** (`gh auth login` / OAuth), **Slack** y **Notion**.
- **5 grupos cloud opcionales**: Gestión/Diseño (`Linear`, `Figma`, `Asana`, `Trello`, `ClickUp`, `Todoist`, `Airtable`), Mensajería (`Telegram` Bot API — subida `files` aún no implementada, `WhatsApp Cloud`, `Discord`), Multimedia/Social (`Dropbox`, `Canva`, `Zoom`, `Evernote`, `Spotify` Cloud, `YouTube`, `Reddit`, `X`), DevOps (`Vercel`, `Supabase`, `Cloudflare`) y Modelos/Media IA de Pago (`Claude`, `ChatGPT Codex`, `OpenAI Images`, `Google Imagen/Veo` con `allow_paid=True`).
- La ausencia de cualquiera de estas cuentas **no bloquea** ninguna capacidad local de AXX.

## 2. Dispositivos Físicos y Sesiones Interactivas en SO (`PHYSICAL_DEVICE_REQUIRED`: 32)
- **Android físico (`9` requisitos)**: Conectar un teléfono Android vía USB/LAN para probar `app-debug.apk` en hardware real (gateway TLS, emparejamiento QR, cámara, micrófono y control táctil).
- **Cámara física (`2` requisitos)** y **micrófono físico (`8` requisitos)** para captura acústica/vídeo humano en vivo.
- **Sesiones interactivas multi-ventana / atajos globales OS / captura GDI+ desbloqueada (`13` requisitos)**: recorridos humanos de UI sobre aplicaciones externas de terceros o sesión de escritorio desbloqueada para captura `CopyFromScreen` (los flujos automatizables por Win32 UIA sobre WPF, `SentinelService`, `LiveGuide` y el binario empaquetado `Axx.exe v0.23.19` ya superaron las pruebas locales y UIA).

## 3. Aplicaciones de Terceros No Instaladas en Este Host (`LOCAL_APPLICATION_REQUIRED`: 5)
- Instalar en Windows solo si necesitas roundtrip vivo: **AutoCAD** (`C-037`), **SketchUp** (`C-038`), **Revit** (`C-040` / `D-007`) y **Docker Desktop** (`C-042`). Ya detectados y probados en vivo: **Blender 4.5.5 LTS**, **VS Code `1.141.0`**, **Office COM**, **Obsidian** y **Ollama**.

## 4. Activos de Modelos Locales Opcionales (`MODEL_ASSET_REQUIRED`: 4)
- Seleccionar y descargar opt-in (con verificación SHA-256) pesos `.gguf` adicionales en **Conectar IA → Gestor de modelos locales** o `ollama pull qwen2.5vl:7b` para visión local VLM (`F-002`). `faster-whisper-base` y Ollama (`llama3.2:1b`, `qwen2.5:7b-instruct`) ya funcionan sin descargas nuevas.

## 5. Servicios Locales Loopback (`CONFIGURATION_REQUIRED`: 2)
- Arrancar **n8n** (`C-046`) y/o **Home Assistant** (`C-047`) en `127.0.0.1` e introducir su URL y token en **Centro de activación → Automatización local loopback** para conectar tus workflows y entidades reales (cliente HTTP/REST y pruebas loopback en vivo ya completos).

## 6. Aprobación Visual OMNI (`OWNER_APPROVAL_REQUIRED`: 3)
- Revisar evidencia visual en dominios inéditos de **`MAGIC PEN — OMNI PROFESSIONAL`** en [OMNI-V12-ACTIVATION-PROPOSAL.md](../magic-pen-vie/OMNI-V12-ACTIVATION-PROPOSAL.md) antes de decidir su activación explícita (`F-062`, `D-001`, `S-009`). La reconstrucción Windows `v0.23.19`, UIA (`verify_native_uia.ps1`) e instalación en `%LOCALAPPDATA%\Programs\Axx` ya quedaron verificadas (`0` requisitos `PACKAGING_OR_BUILD_REQUIRED`).
