# AXX NEXUS — GENESIS OWNER ACTIONS (Intervención Estríctamente Humana/Física)

Bajo la **Actualización Autorizada del Alcance ([GENESIS_OBJECTIVE_AMENDMENT_01.md](./GENESIS_OBJECTIVE_AMENDMENT_01.md) y `ADR-019`)**, han quedado **eliminadas** todas las intervenciones del propietario relacionadas con:
- Ensayos prolongados de **2 horas u 8 horas**.
- Validación física dual en **Intel Iris Xe y RTX 4060 Ti**.
- Acceso o pruebas en **otros ordenadores**.

Tras el cierre de las brechas automatizables en el entorno disponible (incluyendo corrección de fuga de handles `handles_delta = -1`, soak de `330.42 s` / `612` ciclos y reevaluación 1-a-1: **`90 VERIFIED_INTEGRATION`**, **`163 PARTIAL`**, **`0 MISSING`**, **`3 UNSUPPORTED` (`C-018`..`C-020` Apple-only)**, **`0 UNASSESSED`**), esta lista contiene **únicamente** las acciones externas que dependen de credenciales SaaS reales, pesos `.gguf` / hardware de captura/Android físico o aprobaciones humanas de diseño y publicación.

---

## 1. Pesos de Modelos Locales (ASR nativo y Visión/VLM)

1. **Modelos GGUF para `axx-dictation-asr.exe` (`transcribe-cpp`, `F-009`/`B-028`)**
   - **Dónde**: `%LOCALAPPDATA%\Axx\models\dictation\`
   - **Por qué**: El worker nativo C++/Rust (`workers/dictation-asr/target/release/axx-dictation-asr.exe`) compila (`cargo test` 2/2 PASS) y valida hashes SHA-256 (`backend/speech/dictation_models.py` / `dictation-models.json`), pero ningún archivo `.gguf` está instalado aún. Actualmente solo `faster-whisper-base` (`C:\Users\luigi\AppData\Local\Axx\models\faster-whisper-base`) está activo.
   - **Especificaciones verificadas (`backend/speech/dictation-models.json`, engine `transcribe-cpp`, `Q8_0`)**:
     - `whisper-medium`: `whisper-medium-Q8_0.gguf` · repo `handy-computer/whisper-medium-gguf` (`ec78f06f...`) · licencia `apache-2.0` · `831,538,144` bytes · SHA-256 `09e6a65e7de377aa5b10bae24608bc6f8ca2ed04b3993ef10d4a02bcd9a82adf`
     - `parakeet-tdt-0.6b-v3`: `parakeet-tdt-0.6b-v3-Q8_0.gguf` · repo `handy-computer/parakeet-tdt-0.6b-v3-gguf` (`85ac09ea...`) · licencia `cc-by-4.0` · `739,508,576` bytes · SHA-256 `5859f77944efcd8eafa23a6350731960b2b55b2203df51f319665c807d802cc7`
     - `whisper-small`: `whisper-small-Q8_0.gguf` · repo `handy-computer/whisper-small-gguf` (`c0214bd3...`) · licencia `apache-2.0` · `269,751,136` bytes · SHA-256 `9b9c8811bbcc82a7766f0fb0925614bdacb0923b2cc630daeac17108b655b860`
     - `canary-180m-flash`: `canary-180m-flash-Q8_0.gguf` · repo `handy-computer/canary-180m-flash-gguf` (`46b86384...`) · licencia `cc-by-4.0` · `218,447,648` bytes · SHA-256 `f942ab746040b531a29ab78ca3afc8dc564efd8e4c942b5541e53644be9c408`
   - **Cómo comprobar**: En AXX → **Sonido y dictado** → descargar o colocar cualquiera de estos `.gguf` aprobados en `%LOCALAPPDATA%\Axx\models\dictation\`, o ejecutar `POST /axx-api/speech/models/prepare`.
2. **Modelo local multimodal VLM (opcional para `F-002` lectura visual de pantalla en chat por voz)**
   - **Dónde**: Ollama local (`ollama pull <vlm-autorizado>`) si deseas visión de píxeles 100 % offline sin nube.
   - **Por qué**: Los modelos Ollama actualmente presentes en disco (`llama3.2:1b`, `qwen2.5:7b-instruct`, `qwen2.5:latest`) son solo texto/código.

## 2. Credenciales OAuth, Tokens de Conectores Cloud y Proveedores de Pago

3. **Cuentas OAuth / API Externas (`C-001`..`C-054` externos, `F-016`, `F-017`, `F-018`)**
   - **Dónde**: Panel **IA y proveedores** / **AXX Connect** dentro de la aplicación (bóveda cifrada DPAPI local).
   - **Servicios pendientes de credencial real**: Gmail / Google Workspace, Microsoft Outlook / Graph, Slack, Notion, Linear, Jira, GitHub OAuth, Discord, WhatsApp Business Cloud API, pairing activo del bot Telegram (`/axx-api/telegram`), Spotify y claves comerciales opcionales (Anthropic / OpenAI) si deseas activar inferencia en nube más allá de Ollama local.
   - **Nota**: Todas las máquinas de estado fail-closed, outbox SQLite, idempotencia, rate-limits, cursor incremental `I-004` y guardias SSRF ya pasaron las pruebas automatizadas locales sin gastar cuota.

## 3. Periféricos de Captura Local y Teléfono Android Físico

4. **Prueba de captura en vivo con micrófono / cámara física del equipo actual (`F-008`, `F-009`, `D-023`)**
   - **Dónde**: En la estación actual usando `build\tauri-target\release\Axx.exe` con micrófono WASAPI / cámara física conectados (la verificación offline ya cubrió corpus WAV real, privacidad off-by-default y RGB sintético).
5. **Instalación y Aceptación Física Android (`mobile/android/app/build/outputs/apk/debug/app-debug.apk`)**
   - **Dónde**: Teléfono Android físico conectado por USB (`adb devices`) o LAN. (`adb devices` estuvo vacío y el emulador Android SDK no está instalado en este equipo).
   - **Qué validar**: Emparejamiento QR/TLS real PC ↔ teléfono, notificaciones y aprobaciones `/v1` (`E2E-08`), control multimedia `/v1/media/control` y sincronización en LAN real.

## 4. Aprobaciones de Diseño, Presets e Instalación/Publicación de Release

6. **Aprobación Visual Humana de `MAGIC PEN — OMNI PROFESSIONAL` (`AGENTS.md`)**
   - **Dónde**: Inspeccionar los renders multi-dominio en `build/magic-pen-eval/` (`pc_workstation`, `planetary_gearbox`, `pcb_embedded`, `architectural_pavilion` sección, `anatomical_heart`, `centrifugal_pump`, `dna_double_helix`).
   - **Nota**: `OMNI` permanece **inactivo** según `AGENTS.md` hasta tu aprobación visual explícita.
7. **Capas visuales protegidas (`mobile/design-baseline.json`)**
   - Los 10 hashes aprobados permanecen 100 % intactos (`validate_companion.py PASS`).
8. **Instalación sobre `%LOCALAPPDATA%\Programs\Axx`, Firma de Código, Tag y Publicación (`docs/RELEASING.md`)**
   - Cuando apruebes los puntos anteriores, autoriza explícitamente:
     1. Incremento de versión con `python scripts/release.py sync --version X.Y.Z`.
     2. Firma Authenticode / keystore Android (si aplica) e instalación del setup NSIS (`build\tauri-target\release\bundle\nsis\Axx_<ver>_x64-setup.exe`).
     3. `git push` y `python scripts/release.py publish --companion-result docs/nexus-audit/evidence/nexus-final-closure-companion.json` desde identidad humana configurada (`luigilaxmaster-coder`).
