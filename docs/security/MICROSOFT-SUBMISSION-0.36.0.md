# Microsoft Security Intelligence — posible falso positivo `Trojan:Win32/Bearfoos.A!ml` (AXX 0.36.0)

> **Estado:** borrador listo para envío. **No enviado**: requiere cuenta/portal de Microsoft del propietario; no se automatizó el envío ni se adjuntaron muestras a terceros. No se desactivó Defender ni se añadieron exclusiones.

## Resumen

AXX es una aplicación de escritorio de asistencia personal para Windows (Tauri 2 + backend Python local + WebView2) creada por el propietario del repositorio `luigilaxmaster-coder/AXX`. Microsoft Defender la clasificó como `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`, Severity Grave, categoría Trojan, etiqueta `!ml` de aprendizaje automático) sobre ejecutables **sin firma Authenticode**. El veredicto ha variado entre builds con el mismo código fuente y no se observó comportamiento malicioso en la auditoría de fuente, empaquetado y persistencia. Se solicita revisión de clasificación como falso positivo.

## Muestras y hashes SHA-256

Build 7 (`f16edb28538cd48bc04d1ea9fbb917e0f80e8e78`, árbol limpio según recibo):

| Archivo | SHA-256 | Estado actual |
| --- | --- | --- |
| `Axx_0.36.0_x64-setup.exe` | `F2064D7A22C240C8A6B8A04C2B53B1C8669A548CFDB26DB9724F196D9F2C38F0` | Presente; escaneo manual `MpCmdRun` limpio (RC 0); `NotSigned` |
| `Axx.exe` (release) | `6471C111901C423040806D880062A48E1171DAFF8596C34B5847522815E8357B` | Marcado por Defender; archivo retirado/bloqueado en disco al cierre |
| `Axx.exe` instalado marker-patched | `75CC11AF9A2135046BA444C9B0CA7CD844D67AEFD2DA4CF2A18D504124776859` | Detectado 2026-12-18 08:23:41 en `%LOCALAPPDATA%\Programs\Axx\Axx.exe` |
| `axx-backend.exe` | `FF55A86E3B44D25D7AFEE031CFE70CA7BBC5E17CAD8E0BCBAAEBFECE35379469` | Presente; hash coincide con recibo; `NotSigned` |
| `axx-dictation-asr.exe` | `040421D254D9D29CA77748D6738E261543F4E1719D0B71E2A7143BD94ECCD491` | Presente; hash coincide con recibo; `NotSigned` |

Otras builds afectadas en la misma sesión: build 1 0.35 (`4FAA8017…`, commit `ce0aea1`), build 2 0.35 (`DA01F65F…`, commit `6fdb3154`), build 0.36.0-2 (`5B9E213D…`), build 0.36.0-3 release (`2C29EE3B…`) y build 0.36.0-7 (`75CC11AF…` / `6471C111…`). Detalle crudo en `build/security-0.36.0/BEARFOOS_AUDIT.json`, `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md` y `C:\Users\luigi\Documents\evidencia\AXX-0.35.0-da01f65f-6fdb3154\security\`.

## Evidencia de detección (solo lectura)

- Motor/servicio: Defender activo, protección en tiempo real activada; firma observada `1.467.57.0` al cierre de la auditoría (las detecciones históricas se registraron con firmas previas; no se modificó la configuración).
- Detecciones `ThreatID=2147731250` con acción correctiva exitosa (`ActionSuccess=true`); eventos 1116/1117 en `Microsoft-Windows-Windows Defender/Operational`.
- Rutas afectadas: `%LOCALAPPDATA%\Programs\Axx\Axx.exe` (instalado NSIS) y `…\axx2-graphics-evolution\src-tauri\target\release\Axx.exe` (release); también copias del release en `Programs\Axx`/staging.
- Procesos que dispararon el escaneo/escritura: `esrv_svc.exe` (Intel), `powershell.exe`, `python.exe`, `cargo.exe`.
- Exclusiones de Defender: la consulta sin privilegios de administrador devuelve `N/A: Must be an administrator to view exclusions`; no se añadieron exclusiones.

## Auditoría de procedencia y empaquetado

- Repositorio y rama: `https://github.com/luigilaxmaster-coder/AXX`, rama `codex/axx-luna-convergence`; build 7 generado desde commit limpio `f16edb28…` con `scripts/build-windows.ps1`.
- Integridad: instalador, `axx-backend.exe` y worker ASR coinciden exactamente con los hashes del recibo de build; `scripts/backend_bundle.py verify` sobre `dist/axx-backend` contra el manifiesto del build devolvió **exit 0**. El `Axx.exe` release no estaba disponible en disco al cierre (bloqueado/retirado por Defender).
- PE del backend (`dist/axx-backend/axx-backend.exe`, PE32+ x86-64, subsistema consola, secciones estándar `.text/.rdata/.data/.pdata/.fptable/.rsrc/.reloc`): coincide con el artefacto empaquetado por PyInstaller del recibo.
- Dependencias: manifiesto de dependencias y verificación de bundle; `ai-memory.exe` verificado contra `resources/dependency-manifest.json` en build. No se descargaron modelos pesados ni créditos.
- Firma: los cuatro binarios inspeccionados (instalador, backend, worker) son `NotSigned`; **no hay certificados de firma de código** en `Cert:\CurrentUser\My` ni `Cert:\LocalMachine\My` (0/0) y `signtool` no está en PATH. La firma Authenticode + timestamp RFC 3161 queda pendiente de que el propietario aporte un certificado autorizado.

## Persistencia observada

- `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`: sin entradas que mencionen Axx.
- Carpeta Inicio (usuario/común): sin accesos directos de Axx (hay entradas de otros productos: Jarvis, Ollama, Tailscale).
- Servicios Windows: ninguno que coincida con Axx.
- Programador de tareas: existen tareas previas de desarrollo `AXX-Build-02318`, `AXX-Engineering-Supervisor`, `AXX-OMNIS-Stage-DE` (no creadas por el instalador NSIS; el instalador no registra tareas).
- Desinstalación: sin entrada visible de Axx en las claves Uninstall consultadas al cierre (Defender retiró el ejecutable y las claves/shortcuts quedaron afectados); los accesos directos de Desktop/Start Menu apuntan a `%LOCALAPPDATA%\Programs\Axx\Axx.exe`, que no existe.

## Comportamiento relevante para el clasificador

AXX incluye por diseño funciones de alto privilegio que pueden elevar la sospecha de modelos heurísticos/ML: hooks globales de teclado/ratón (`SetWindowsHookEx` en `src-tauri/src/lib.rs` y `backend/mobile/windows_input.py`), automatización UIA, dictado/captura, workers PowerShell con `-EncodedCommand` (14 archivos de backend, p.ej. `windows_tts.py`, `desktop.py`, `windows_automation.py`) y `os.startfile` para abrir aplicaciones/URLs (5 archivos). No se identificó C2 ni persistencia oculta en la revisión; el backend escucha solo en `127.0.0.1` con token Bearer y el detalle previo está en `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`. La cobertura no es una garantía de inocuidad ni sustituye el análisis de Microsoft.

## Acción solicitada a Microsoft

Revisar la clasificación `Trojan:Win32/Bearfoos.A!ml` para los hashes indicados como **posible falso positivo de ML**. Somos el desarrollador del software; el ejecutable es una app de asistencia personal compilada desde fuente propia, sin firma de código todavía. Adjuntar (si el portal lo permite): `Axx_0.36.0_x64-setup.exe`, `axx-backend.exe`, `Axx.exe` (si se dispone de una copia legible) y este resumen. Tras el veredicto, añadir firma Authenticode con timestamp a instalador y ejecutables y publicar una build firmada.

## Limitaciones del análisis

- No se envió ninguna muestra ni se consultó el portal de Microsoft en esta pasada.
- El binario exacto detectado en algunos builds ya no está disponible en disco; no se puede garantizar reproducibilidad bit a bit.
- La consulta de exclusiones de Defender requiere administrador y no se ejecutó con elevación.
- No se desactivó Defender ni se añadieron exclusiones; cualquier allowlist es decisión del propietario.
