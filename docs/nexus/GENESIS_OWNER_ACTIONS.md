# Project Genesis — Owner External / Hardware Decisions & Actions (`codex/axx-nexus-core-convergence`)

Bajo [GENESIS_OBJECTIVE_AMENDMENT_01.md](./GENESIS_OBJECTIVE_AMENDMENT_01.md), `ADR-019` y `ADR-020`, todas las capacidades internas automatizables están completadas, cableadas bajo autoridad única y verificadas (`122 VERIFIED_INTEGRATION`, `131 PARTIAL`, `0 MISSING`, `3 UNSUPPORTED`, `0 UNASSESSED`). **Ningún requisito permanece bloqueado por ensayos de 2h/8h ni por acceso a segunda PC física.**

Las únicas acciones pendientes requieren intervención humana, credenciales externas, binarios de terceros no instalados o dispositivos físicos:

## 1. Autorizaciones OAuth / API Cloud / Facturación (`EXTERNAL_AUTH_REQUIRED`: 79)
- Cuentas SaaS reales (`Gmail`, `Outlook`, `Google Calendar/Docs/Sheets/Drive/Classroom`, `Slack`, `Notion`, `Linear`, `GitHub` remoto tras `gh auth`, `Figma`, `Canva`, `Asana`, `Trello`, `ClickUp`, `Todoist`, `Discord`, `Evernote`, `Airtable`, `Reddit`, `X`, `Teams`, `Dropbox`, `Zoom`, `OneDrive`) y canales `Telegram` Bot API (`+ upload archivos`) / `WhatsApp Cloud` / `Vercel` / `Supabase` / `Cloudflare`.
- Claves y autorización explícita de pago (`allow_paid=True`) para generación de imagen/vídeo cloud en `Creative Studio` (`OPENAI_API_KEY` / `GEMINI_API_KEY`) e inferencia cloud (`Claude Console` / `ChatGPT Codex` / `Gemini`). La ruta local gratuita (`Ollama` `C-052`, PBR/PIL/cv2/ffmpeg/Blender `C-039`) ya opera localmente.

## 2. Dispositivos Físicos y Sesiones Interactivas en SO (`PHYSICAL_DEVICE_REQUIRED`: 36)
- Conectar un teléfono **Android físico** vía ADB/LAN e instalar/probar `app-debug.apk` en hardware real (emparejamiento TLS, cámara, micrófono, control táctil y entrega física de archivos).
- Realizar sesiones de audio/vídeo en vivo con **micrófono y webcam físicos** del equipo.
- Si se desea usar las extensiones ya creadas en navegador/IDE real del usuario: cargar `extensions/axx-browser-companion/` (`Load unpacked` + registrar Native Messaging `com.axx.nexus.browser.json`) e instalar `extensions/axx-vscode/` en VS Code interactivo.

## 3. Aplicaciones de Terceros No Instaladas en Este Host (`LOCAL_APPLICATION_REQUIRED`: 6)
- Instalar en Windows si se requiere roundtrip nativo vivo: **Docker Desktop** (`C-042`), **Autodesk AutoCAD** (`C-037`), **Autodesk Revit** (`C-040`), y **SketchUp** (`C-038`) (`D-007`). Los adaptadores locales **Blender 4.5.5 LTS**, **VS Code `1.141.0`**, **Microsoft Office COM**, **Obsidian** y **Ollama** ya están detectados y verificados en vivo.

## 4. Activos de Modelos Locales Opcionales (`MODEL_ASSET_REQUIRED`: 4)
- Colocar pesos locales `.gguf` aprobados en `%LOCALAPPDATA%\Axx\models\dictation` (ej. `whisper-medium-Q8_0.gguf` o `parakeet-tdt-0.6b-v3-Q8_0.gguf`) si se quiere activar `transcribe-cpp` además de `faster-whisper-base` (`int8`) ya verificado.
- Configurar un modelo multimodal VLM local habilitado para visión si se desea activar lectura directa de píxeles en chat de voz (`F-002`).

## 5. Servicios Locales de Automatización (`CONFIGURATION_REQUIRED`: 2)
- Arrancar e indicar URL loopback + token para **n8n** (`C-046`) y **Home Assistant** (`C-047`) si se desea probar flujos reales de automatización local.

## 6. Decisión Visual de Propietario (`OWNER_APPROVAL_REQUIRED`: 3) y Confirmación UIA Final (`PACKAGING_OR_BUILD_REQUIRED`: 1)
- Revisar evidencia visual en dominios inéditos de **`MAGIC PEN — OMNI PROFESSIONAL`** (`default=False`, `state='candidate'`) antes de decidir su activación explícita (`F-062`, `D-001`, `S-009`).
- Re-ejecución automática de reconstrucción aislada Windows + `scripts/verify_native_uia.ps1` sobre el commit final (`S-022`), ejecutada en el paso final de entrega sin sobrescribir `%LOCALAPPDATA%\Programs\Axx` ni credenciales.
