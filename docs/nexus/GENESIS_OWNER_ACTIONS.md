# AXX NEXUS — GENESIS OWNER ACTIONS (Intervención Estríctamente Humana/Física)

Toda la ingeniería interna viable sin hardware físico adicional, credenciales OAuth externas ni descargas de pesos ha sido implementada, verificada y registrada sobre `codex/axx-nexus-core-convergence` (con **76 `VERIFIED_INTEGRATION`**, **177 `PARTIAL`**, **0 `MISSING`**, **3 `UNSUPPORTED` (`C-018`..`C-020` Apple-only)**, **0 `UNASSESSED`**).

Esta lista contiene **únicamente** las acciones que dependen de tu hardware físico, cuentas/credenciales, descargas explícitas de modelos o aprobaciones de diseño/release. Ningún otro cambio requiere tu intervención.

---

## 1. Pesos de Modelos Locales (ASR nativo y Visión/VLM)

1. **Modelos GGUF para `axx-dictation-asr.exe` (`transcribe-cpp`, `F-009`/`B-028`)**
   - **Dónde**: `%LOCALAPPDATA%\Axx\models\dictation\`
   - **Por qué**: El worker nativo C++/Rust (`workers/dictation-asr/target/release/axx-dictation-asr.exe`) compila y valida hashes SHA-256 (`backend/speech/dictation_models.py` / `dictation-models.json`), pero ningún archivo `.gguf` está instalado aún. Actualmente solo `faster-whisper-base` (`C:\Users\luigi\AppData\Local\Axx\models\faster-whisper-base`) está activo.
   - **Especificaciones verificadas (`backend/speech/dictation-models.json`, engine `transcribe-cpp`, `Q8_0`)**:
     - `whisper-medium`: `whisper-medium-Q8_0.gguf` · repo `handy-computer/whisper-medium-gguf` (`ec78f06f...`) · licencia `apache-2.0` · `831,538,144` bytes · SHA-256 `09e6a65e7de377aa5b10bae24608bc6f8ca2ed04b3993ef10d4a02bcd9a82adf`
     - `parakeet-tdt-0.6b-v3`: `parakeet-tdt-0.6b-v3-Q8_0.gguf` · repo `handy-computer/parakeet-tdt-0.6b-v3-gguf` (`85ac09ea...`) · licencia `cc-by-4.0` · `739,508,576` bytes · SHA-256 `5859f77944efcd8eafa23a6350731960b2b55b2203df51f319665c807d802cc7`
     - `whisper-small`: `whisper-small-Q8_0.gguf` · repo `handy-computer/whisper-small-gguf` (`c0214bd3...`) · licencia `apache-2.0` · `269,751,136` bytes · SHA-256 `9b9c8811bbcc82a7766f0fb0925614bdacb0923b2cc630daeac17108b655b860`
     - `canary-180m-flash`: `canary-180m-flash-Q8_0.gguf` · repo `handy-computer/canary-180m-flash-gguf` (`46b86384...`) · licencia `cc-by-4.0` · `218,447,648` bytes · SHA-256 `f942ab746040b531a29ab78ca3afc8dc564efd8e4c942b5541e53644be9c408`
   - **Cómo comprobar**: En AXX → **Sonido y dictado** → descargar o colocar cualquiera de estos `.gguf` aprobados en `%LOCALAPPDATA%\Axx\models\dictation\`, o ejecutar `POST /axx-api/speech/models/prepare`.
2. **Modelo local multimodal VLM (opcional para `F-002` / `F-051` lectura visual de pantalla en chat por voz)**
   - **Dónde**: Ollama local (`ollama pull <vlm-autorizado>`, ej. un modelo visión pequeño) si deseas visión de píxeles 100 % offline sin nube.
   - **Por qué**: Los modelos Ollama actualmente presentes en disco (`llama3.2:1b`, `qwen2.5:7b-instruct`, `qwen2.5:latest`) son solo texto/código.

## 2. Credenciales OAuth, Tokens de Conectores Cloud y Proveedores de Pago

3. **Cuentas OAuth / API Externas (`C-001`..`C-054` externos, `F-016`, `F-017`, `F-018`)**
   - **Dónde**: Panel **IA y proveedores** / **AXX Connect** dentro de la aplicación (o bóveda cifrada local `Secure Vault`).
   - **Servicios pendientes de credencial real**: Gmail / Google Workspace, Microsoft Outlook / Graph, Slack, Notion, Linear, Jira, GitHub OAuth, Discord, WhatsApp Business Cloud API, pairing activo del bot Telegram (`/axx-api/telegram`), y claves comerciales opcionales (Anthropic / OpenAI) si deseas activar inferencia en nube más allá de Ollama local.
   - **Nota**: Todas las máquinas de estado fail-closed, outbox SQLite, idempotencia y guardias SSRF ya pasaron las pruebas locales sin gastar cuota.

## 3. Hardware Físico, Sesión GUI Interactiva y Android Real

4. **Aceptación interactiva GUI WebView2 en GPU física (Iris Xe / RTX 4060 Ti) y Soak Prolongado (2h–8h)**
   - **Dónde**: Ejecutar manualmente el candidato compilado `build\tauri-target\release\Axx.exe` (aislado primero antes de instalar) sobre escritorio interactivo con hardware gráfico real.
   - **Por qué**: El entorno automatizado verificó el arranque aislado completo de `Axx.exe`, el árbol Win32 UIA (`Tauri Window` + `WRY_WEBVIEW` + `Chrome_WidgetWin_1`), la inferencia real con Ollama CPU (`llama3.2:1b` + `qwen2.5:7b-instruct`, `ActCodeRealOllamaTests 2/2 OK`), y el soak sostenido multi-subsistema de `330 s` (`5.5 min`, `0` errores, integridad WAL `ok`), pero las sesiones automatizadas no reemplazan la sesión GUI humana continua de 2h–8h ni la prueba real con micrófono y cámara físicos (`F-008`, `F-009`, `D-023`).
   - **Referencia completa de brechas**: Ver trazabilidad individual de los `177 PARTIAL` en [GENESIS_FINAL_GAP_REPORT.json](../nexus-audit/GENESIS_FINAL_GAP_REPORT.json).
5. **Instalación y Aceptación Física Android (`mobile/android/app/build/outputs/apk/debug/app-debug.apk`)**
   - **Dónde**: Teléfono Android físico conectado por USB (`adb devices`) o LAN. (`adb devices` estuvo vacío y el emulador Android SDK no está instalado en este equipo).
   - **Qué validar**: Emparejamiento QR/TLS real PC ↔ teléfono, notificaciones y aprobaciones `/v1` (`E2E-08`), control multimedia `/v1/media/control` y captura física en cámara/micrófono.

## 4. Aprobaciones de Diseño, Presets e Instalación/Publicación de Release

6. **Aprobación Visual Humana de `MAGIC PEN — OMNI PROFESSIONAL` (`AGENTS.md`)**
   - **Dónde**: Inspeccionar los renders multi-dominio en `build/magic-pen-eval/` (`pc_workstation`, `planetary_gearbox`, `pcb_embedded`, `architectural_pavilion` sección, `anatomical_heart`, `centrifugal_pump`, `dna_double_helix`, más renders previos de turbina/engranaje).
   - **Nota**: `OMNI` permanece **inactivo** según `AGENTS.md` hasta tu aprobación visual explícita.
7. **Capas visuales protegidas (`mobile/design-baseline.json`)**
   - Los 10 hashes aprobados permanecen 100 % intactos. Si en el futuro deseas promover propuestas para la home móvil o estilos inline de `Axx.html`, revisa `docs/nexus-audit/protected-baseline-proposals.md` antes de regenerar `mobile/design-baseline.json`.
8. **Instalación sobre `%LOCALAPPDATA%\Programs\Axx`, Firma de Código, Tag y Publicación (`docs/RELEASING.md`)**
   - Cuando apruebes los puntos 4–7, autoriza explícitamente:
     1. Incremento de versión con `python scripts/release.py sync --version X.Y.Z`.
     2. Firma Authenticode / keystore Android (si aplica) e instalación del setup NSIS (`build\tauri-target\release\bundle\nsis\Axx_<ver>_x64-setup.exe`).
     3. `git push` y `python scripts/release.py publish --companion-result docs/nexus-audit/evidence/nexus-p1-p8-companion.json` desde identidad humana configurada (`luigilaxmaster-coder`).
