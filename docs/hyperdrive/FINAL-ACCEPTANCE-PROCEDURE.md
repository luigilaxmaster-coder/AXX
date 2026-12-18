# AXX PROJECT PRESENCE — Procedimiento reproducible de aceptación definitiva

Actualizado: 2026-12-18. Base de trabajo: rama `codex/axx-luna-convergence` y la integración de la auditoría independiente `codex/presence-independent-audit` (GLM-5.4).

Este documento no declara PASS. Define el orden exacto, los gates y los recibos exigidos para aceptar la candidata **después** de que el propietario resuelva legítimamente Defender/Microsoft y GLM consolide la cadena de suministro. No se desactiva Defender, no se añaden exclusiones, no se compran créditos, no se publica una candidata incompleta y no se acepta el perfil real de Luigi en su lugar.

## 0. Reglas invariantes

- **Perfil real:** `%LOCALAPPDATA%\Axx\state.db` debe conservar `AXX LIVE — PERSONAL` (`personal`) en `SAVED`, con `accepted_at=null`, `acceptance_ref=null`, `ax_connect_reserve_percent=30` y `auto_purchase_credits=false`. Toda prueba instalada usa `LOCALAPPDATA` temporal; Luigi acepta PERSONAL explícitamente en Autorizaciones.
- **Datos y preferencias:** no borrar credenciales, Vault, historial, Spaces, preferencias, apariencia ni `mobile/design-baseline.json`. No refrescar hashes protegidos para pasar checks.
- **Ejecutables:** no reinstalar ni relanzar el build 7 bloqueado (`75CC11AF…` / `6471C111…`). Una candidata nueva requiere build desde fuente limpia integrada, firma Authenticode verificable con timestamp y veredicto/resolución legítima del incidente `Trojan:Win32/Bearfoos.A!ml`.
- **Evidencia:** distinguir `UNIT/SOURCE`, `FIXTURE`, `NATIVE_FIXTURE`, `INSTALLED_RUNTIME`, `PHYSICAL_HUMAN` y `PHYSICAL_DEVICE`. Un fixture no cierra acepciones instaladas, físicas ni humanas.

## 1. Gate de readiness (solo lectura)

```powershell
python -X utf8 scripts/final_acceptance_readiness.py `
  --installer build/release-final/Axx_0.36.0_x64-setup.exe `
  --owner-resolution-evidence build/release-final/owner-defender-resolution.json `
  --output build/presence-0.36.0-final-readiness.json --require-ready
```

El script no instala ni modifica nada. Salida esperada antes de la resolución: `BLOCKED` con la lista de gates pendientes. Debe estar `READY` antes de continuar. Gates:

| Gate | Exigencia |
| --- | --- |
| `source_clean` | `git status --porcelain` vacío; commit exacto que se construirá. |
| `companion_contract` | `build/companion-validation.json` vigente y `PASS` sobre la fuente integrada. |
| `release_check` | `python -X utf8 scripts/release.py check` exit 0. |
| `glm_supply_chain_gate` | Integrados `scripts/windows-security-preflight.ps1` y `scripts/install-verified-windows.ps1` de GLM (inventario Rust/Cargo lock, árbol limpio, hash instalado↔release, preflight Defender, `--locked`, DOMPurify 3.5.0 en Monaco). |
| `defender_protection_active` / `no_active_axx_threat` | Consulta oficial de solo lectura: protección activa y cero amenazas AXX/Bearfoos activas. No resuelve el historial. |
| `microsoft_or_owner_resolution` | Evidencia aportada por el propietario: ID/veredicto de Microsoft o resolución administrada legítima, con hash de muestra, fecha y responsable. |
| `installer_authenticode_valid` | `Get-AuthenticodeSignature` del instalador = `Valid`, firmado con certificado autorizado y timestamp. |
| `personal_profile_preserved_saved` | Perfil real `personal` en `SAVED`, sin aceptación, con reserva 30 % y sin compra automática. |

`owner-defender-resolution.json` es un recibo aportado por el propietario (no lo genera este repo):

```json
{
  "resolution": "microsoft_verdict | owner_managed_allowlist | vendor_clearance",
  "reference": "ID de caso oficial o referencia administrativa",
  "recorded_utc": "2026-12-18T00:00:00Z",
  "sample_sha256": "<hash del instalador/muestra enviada>",
  "signed_by": "<propietario o autoridad competente>"
}
```

## 2. Backup, sincronización y rollback (antes de instalar)

1. Cerrar `Axx.exe`/`axx-backend.exe` de forma identificada; no tocar procesos ajenos.
2. Crear copia verificada del estado real sin tocar el perfil: ejecutar `python scripts/backup-mobile-upgrade.py` (realiza copias SQLite consistentes con `PRAGMA integrity_check`, SHA-256 por archivo, `manifest.json` y `excluded-directories.json` en `build/mobile-backups/<marca>`; excluye cachés reconstruibles). Conservar también el instalador anterior y su hash.
3. Registrar en el recibo de entrega: versión/commit de origen, hashes de instalador y `Axx.exe`, ruta del backup y hash de `manifest.json`.
4. **Rollback si falla instalación o aceptación:** detener Axx; verificar `manifest.json` del backup; restaurar únicamente `data`, `webview` e `installation` desde copias verificadas (los `.db` restaurados deben pasar `PRAGMA integrity_check`); conservar `%LOCALAPPDATA%\Axx\backups`; relanzar la versión anterior si hace falta; comprobar que `personal` sigue `SAVED` y que credenciales, Vault, historial, Spaces y preferencias están intactos. No borrar datos del usuario automáticamente.

## 3. Build, firma e instalación gobernada

Previamente GLM debe haber integrado en la rama de convergencia (sin sobrescribir su trabajo):
`scripts/build-windows.ps1`, `scripts/install-verified-windows.ps1`, `scripts/windows-security-preflight.ps1`, `scripts/verify-installed-files.py`, `scripts/release.py`, `scripts/prepare-monaco.cjs`, `backend/speech/moss_tts.py`, `backend/speech/offline_asr.py`, `backend/live/*`, `backend/permission_broker.py`, pruebas independientes y `docs/security/*`.

```powershell
# 1) Fuente limpia y Companion vigente
python -X utf8 scripts/validate_companion.py --output build/companion-validation.json
python -X utf8 scripts/release.py check

# 2) Compilar (exige árbol limpio; usar directorio de evidencia nuevo)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1 -EvidenceDirectory build/release-final

# 3) Firmar legítimamente instalador/Axx.exe con certificado autorizado + timestamp RFC 3161
#    (herramienta del propietario; no crear certificados autofirmados para simular verificación)
#    y registrar la huella/estado Authenticode en build/release-final/signing.json.

# 4) Instalar con verificación y preflight (GLM), o instalar y verificar hashes equivalentes
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-verified-windows.ps1 `
  -BuildResult build/release-final/build-result.json -EvidenceDirectory build/release-final/installed
```

Requisitos de build: `cargo --locked`, `Cargo.lock`/`build.rs` inventariados, `backend_bundle.py verify` exit 0, árbol limpio al inicio/fin, recibo con commit exacto, hashes de `Axx.exe` release e instalado (transformación de marcador NSIS esperada), `axx-backend.exe`, worker ASR, instalador y bundle. No usar salidas de builds antiguos ni sobrescribir un asset publicado.

## 4. Aceptación instalada aislada (perfil temporal)

Cada script de aceptación usa `LOCALAPPDATA` temporal o perfil aislado; el perfil real solo se consulta por servicios de solo lectura. Ejecutar en sesión Windows desbloqueada y con red/Companion autorizados.

```powershell
New-Item -ItemType Directory -Force build/acceptance-final | Out-Null

# Núcleo instalado, LIVE, funcional y servicios (GET-only, sin compras)
python -X utf8 scripts/presence_036_installed.py build/acceptance-final/installed
python -X utf8 scripts/presence_036_live_e2e.py build/acceptance-final/live
python -X utf8 scripts/presence_036_functional.py build/acceptance-final/functional
python -X utf8 scripts/presence_036_services_check.py build/acceptance-final/services

# Superficies instaladas (WebView2 CDP 9224), capturas y rendimiento
python -X utf8 scripts/presence_036_surfaces.py build/acceptance-final/surfaces
python -X utf8 scripts/presence_036_screencast.py build/acceptance-final/recording

# Companion: contrato/versiones + APK y dispositivo físico
python -X utf8 scripts/validate_companion.py --output build/acceptance-final/companion-validation.json
adb devices -l
# Instalar/actualizar APK conservando datos y firma; registrar versionCode, firma y firstInstallTime.
```

Notas:
- `presence_036_services_check.py` conserva Ollama Cloud y la reserva AX Connect del 30 %; no compra créditos ni escribe credenciales en recibos.
- `presence_036_surfaces.py` requiere `Axx.exe` lanzado en perfil aislado con CDP `9224` y restaura tema/vista originales.
- Si el binario instalado no arranca o Defender lo bloquea, **detener** y conservar evidencia; no reintentar copias ni marcar PASS.

## 5. Pruebas nativas específicas

### 5.1 Notch, Cua, Spaces, Magic Pen/Code Studio

```powershell
# Notch y geometría nativa sobre el renderer instalado/CDP
node 1.AXX/scripts/test-notch-chat-navigation.cjs
node 1.AXX/scripts/test-notch-docking.cjs
node scripts/test-installed-magic-pen.cjs

# Cua 0.76.3 (ventana fixture AXX y Calculadora real en segundo plano)
python -X utf8 scripts/test-spaces-cua-native.py --driver build/cua-driver/0.76.3/extracted/cua-driver.exe --output build/acceptance-final/cua-native.json
python -X utf8 scripts/probe-spaces-cua-real-app.py --driver build/cua-driver/0.76.3/extracted/cua-driver.exe --output build/acceptance-final/cua-real-app.json

# Spaces sobre binario instalado en perfil aislado (repetir cada probe en carpeta nueva)
python -X utf8 scripts/probe_spaces_installed.py
python -X utf8 scripts/probe-spaces-installed-viewer.py
python -X utf8 scripts/probe-spaces-installed-recovery.py
python -X utf8 scripts/probe-spaces-installed-drag.py
python -X utf8 scripts/probe-spaces-installed-concurrency.py
python -X utf8 scripts/probe-spaces-installed-portal.py
python -X utf8 scripts/probe-spaces-installed-team.py
python -X utf8 scripts/probe-spaces-installed-desktop-ui.py
python -X utf8 scripts/probe-spaces-installed-missions.py
python -X utf8 scripts/probe-spaces-installed-cursors-fencing.py
```

Registrar en `build/acceptance-final/omega4` cada recibo y su `installed_exe_sha256`; después:

```powershell
python -X utf8 scripts/run-omega-v4.py --output build/acceptance-final/omega4/acceptance.json `
  --browser --driver build/cua-driver/0.76.3/extracted/cua-driver.exe `
  --installed-probe <probe.json> --installed-viewer-receipt <viewer.json> `
  --installed-recovery-receipt <recovery.json> --installed-drag-receipt <drag.json> `
  --installed-portal-receipt <portal.json> --installed-concurrency-receipt <concurrency.json> `
  --installed-desktop-ui-receipt <desktop-ui.json> --installed-team-receipt <team.json> `
  --installed-missions-receipt <missions.json> --installed-cursors-receipt <cursors.json> `
  --cua-real-app-receipt build/acceptance-final/cua-real-app.json `
  --companion-receipt build/acceptance-final/companion-validation.json
```

Cierres reales exigidos: `SPC-04/05/06/07/11/12/13/14/18/24/28/29/30/31/33/34` con recibo nativo coincidente; `SPC-26/27` solo con inferencia real autorizada y reserva 30 % intacta (si falta cuota, `BLOCKED`, no PASS artificial). `SPC-29` requiere host remoto físico autorizado, no loopback SSH.

### 5.2 Voz física, AEC, barge-in y naturalidad (`PHYSICAL_HUMAN`)

Ejecutar con Luigi frente al equipo, micrófono y altavoces reales, habitación con eco normal, sesión `AXX LIVE — PERSONAL` aceptada explícitamente **por Luigi** en Autorizaciones (nunca por el agente). Registrar operador, fecha, dispositivo de audio, versión instalada y recibo.

| Caso | Acción | Medición/evidencia |
| --- | --- | --- |
| AEC/double-talk | Axx habla; Luigi habla encima sin palabra clave. | Sin autoactivación por TTS; `tts_played` vs captura; video/registro; resultado humano. |
| Barge-in | Interrumpir durante respuesta TTS con frases natural. | Tiempo desde voz hasta duck local (<50 ms) y stop de audio (<150 ms); recibo de estado; sin cortar trabajo verificado. |
| Backchannels | «Ajá», «sí» durante explicación; «espérate» como interrupción. | Continuación vs interrupción correcta; sin acciones falsas. |
| Corrección/negación | «Abre Chrome… no, cierra Excel»; «No abras la calculadora». | Cancelación de preparaciones incompatibles; cero efecto indebido; acción final verificada por ventana Win32. |
| Naturalidad/holdout | 10–20 frases en español rioplatense/caribeño con ruido y pausas. | WER, falsos disparos, preguntas, pérdida de contexto; tabla de resultados y limitaciones. |
| Latencias | Medir captura→parcial→intención→acción/voz audible. | n≥20 por caso, cold/warm separados; p50/p95/p99; no usar pruebas unitarias como latencia. |

Sin esta prueba humana, R13/R14/R82 permanecen `BLOCKED`; el fixture sintético no se promueve a físico.

### 5.3 Ollama Center y Companion físico

- **Ollama:** `presence_036_services_check.py` (GET-only) + captura de dashboard con datos reales, estados `current/legacy/partial/error`, sin cifras inventadas; verificar reserva AX Connect 30 % y `auto_purchase=false`; no comprar créditos.
- **Companion físico:** reconectar Tailscale autorizada o re-vincular por QR/LAN con el mismo teléfono; `adb install -r` de `build/android-0.2.36/Axx_0.2.36-companion.apk` (SHA-256 `9D36FA2564…`; firma `d1ae0589…61a8`; no borrar datos); probar pairing, revocación, chat, voz, handoff Live, touchpad/teclado, widget Ollama, widgets Spaces/Acts y widget asistencia. Un widget nativo solo PASS con evidencia de dispositivo; el contrato/HTTP no sustituye prueba física.

### 5.4 OMEGA V, OMEGA III/IV y Orbit

```powershell
# OMEGA III quick (sin tokens cloud) y verificación
python -X utf8 scripts/run_omega_v3.py --profile quick   # crea su run_dir bajo build/omega3/runs
python -X utf8 scripts/verify_omega_v3.py --run-dir <run_dir>

# OMEGA V (perfil live; consume proveedor real; solo con presupuesto autorizado y sin reserva AX Connect)
python -X utf8 scripts/run_omega.py --profile live --executable "%LOCALAPPDATA%\Programs\Axx\Axx.exe" --workspace build/acceptance-final/omega5-holdout --budget-usd 2.0
python -X utf8 scripts/verify_omega.py build/omega/runs/<run_id>

# Orbit / apariencia / tentáculos nativos (CDP 9224, perfil aislado)
node scripts/test-installed-appearance.cjs build/acceptance-final/orbit/appearance
node scripts/test-installed-tentacles.cjs build/acceptance-final/orbit/tentacles
node 1.AXX/scripts/test-notch-core.cjs
```

Registrar resultados sin promover `NOT_VERIFIED`/`BLOCKED` a PASS. El OMEGA IV debe ser `run-omega-v4.py` con recibos freshly ligados al ejecutable instalado y sin usar artefactos de builds previas como si aceptaran la nueva.

## 6. Cierre documental y entrega

1. Verificar que cada recibo referencia el `installed_exe_sha256` correcto y que no contiene secretos.
2. Actualizar `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv` (89 filas), `PROJECT_PRESENCE.md`, `PROJECT_INFINITY.md`, `docs/hyperdrive/PRESENCE-DEEPSEEK-HANDOFF.md` y notas de versión solo con resultados reales.
3. Empaquetar evidencia con `SHA256SUMS.txt`, `SUMMARY.md` y manifiesto; conservar `build/release-final` y backups.
4. `python scripts/release.py publish ... --dry-run` y luego publicación solo si `check` de release/Companion/fuente limpia y todos los gates están PASS; confirmar hash del asset en GitHub antes de declarar publicado.
5. **Checklist mínimo para aceptación definitiva:** Defender/firma resueltos; perfil real PERSONAL `SAVED` (aceptación explícita de Luigi); aceptación instalada aislada; LIVE humano (AEC/barge-in/naturalidad); acciones Windows; Notch; Spaces (Gallery, Smart Intake, Viewer, Cua, cursores, Team, recuperación); Magic Pen/Code Studio; Ollama Center; Companion físico (pairing/voz/widgets/touchpad/teclado); OMEGA III/IV/V; Orbit; grabación nativa de escritorio; rendimiento; backup/rollback verificado; evidencia y publicación confirmada.

## 7. Limitaciones actuales (18/12/2026)

- Defender mantiene el bloqueo del build 7 y no existe veredicto Microsoft ni certificado de firma; el script de readiness debe devolver `BLOCKED` hasta aportar evidencia legítima.
- GLM-5.4 aún debe consolidar su rama `codex/presence-independent-audit` (preflight de suministro, correcciones LIVE/P6/MOSS/DOMPurify); este procedimiento asume esa integración.
- La sesión Windows puede estar bloqueada para algunas pruebas nativas; la aceptación física de voz y Companion requiere intervención del propietario y conexión Tailscale/LAN/vincular de nuevo.
- Las pruebas de fuente/fixtures (auditoría responsive 288 filas, widgets, galería/cursores, LIVE/P6/MOSS) no sustituyen los pasos instalados/físicos anteriores.
