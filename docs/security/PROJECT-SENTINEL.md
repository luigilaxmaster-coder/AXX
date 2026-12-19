# PROJECT SENTINEL — Auditoría forense independiente de seguridad y cadena de suministro de AXX

**Fecha:** 2026-12-18
**Rama de auditoría:** `audit/axx-sentinel-supply-chain`
**Commit base:** `4f82d262` (`feature/axx-freefall-parity`; `0.37.0` se compiló desde `3ed3cc26`, ancestro de este commit)
**Alcance:** fuente, historial Git, cadena de suministro, empaquetado, red y procesos de AXX, con inspección de solo lectura de artefactos existentes.
**Estado:** auditoría estática completada; veredicto de Microsoft pendiente; **la candidata 0.37.0 no es publicable**.

**Entregables:**
- Este informe: `docs/security/PROJECT-SENTINEL.md`
- Inventario y clasificación: `docs/security/SUPPLY-CHAIN-INVENTORY.json`
- Hallazgos con evidencia: `docs/security/SECURITY-FINDINGS.json`
- Parches y propuestas: `docs/security/patches/`

> **Restricciones respetadas:** no se desactivó Defender, no se crearon exclusiones, no se restauró cuarentena, no se ejecutaron muestras cuestionadas ni instaladores, no se recompiló ni reinstaló AXX, no se consumieron créditos externos ni se compraron certificados, y no se modificó `main` ni el worktree activo de Codex. Las pruebas se hicieron en un worktree independiente y solo se lleva a Git documentación sanitizada.

---

## 1. Respuesta ejecutiva

**No se encontró evidencia de código malicioso confirmado** —ni troyano, ni C2 oculto, ni persistencia maliciosa, ni robo de credenciales, ni secretos reales embebidos— en el alcance revisado de AXX en `4f82d262`. **Esto no equivale a declarar que la detección de Defender sea un falso positivo** ni sustituye el veredicto de Microsoft. La detección `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) sigue sin explicación definitiva.

La auditoría sí encontró **16 hallazgos reales** de cadena de suministro, endurecimiento y ciclo de vida: **1 HIGH, 9 MEDIUM, 5 LOW y 1 INFORMATIONAL** (`SECURITY-FINDINGS.json`). Los más relevantes:

- **Pillow 12.1.1** empaquetada con 98 avisos OSV (corregida en 13.0.0) y pin solo en `requirements-companion-tests.txt` (F-01, HIGH).
- **pypdf 6.1.3** incluido vía `hiddenimports` con 109 avisos OSV, principalmente DoS de parseo (corregido en 6.16.1) (F-02, MEDIUM).
- **Tokio 1.54.0** con race condition en `tokio::time::Interval` (corregido en 1.54.1) (F-04, MEDIUM).
- **`ai-memory.exe`**: el fix de ciclo de vida `cca8340e` (Job Object + SQLite `cached_statements=0`) existe en OMEGA `ca603215` pero **no está en `4f82d262` ni en 0.37.0**; se observaron 9 procesos `ai-memory.exe` huérfanos de pruebas antiguas (F-05, MEDIUM; parche 02).
- **`ai-memory.exe`** coincide con el manifiesto local pero no se verificó contra el release upstream en esta auditoría y no tiene firma Authenticode (F-06, MEDIUM).
- **CSP desactivada (`null`) y `withGlobalTauri: true`** (F-07, MEDIUM).
- **Entorno Python de build sin lock aislado ni hashes** (25 líneas de pin directo, 0 hashes, 283 distribuciones en el entorno; PyInstaller toma paquetes transitivos) (F-08, MEDIUM).
- **Binarios opcionales/pesados empaquetados**: `jaxlib` (25 archivos, 221.2 MB; `jax_common.dll` 219.4 MB), `playwright/driver/node.exe` (93.9 MB), `safetensors`, sin import estático de jax/safetensors en el código revisado (F-09, MEDIUM; parche 03).
- **Scripts opcionales Piper/FreeLLMAPI** con verificación parcial de integridad (F-10, MEDIUM).
- Artefactos distribuidos **sin firma Authenticode** (F-15, MEDIUM).

La detección de Defender disparó 13 registros históricos sobre `Axx.exe` (instalado/release/staging 0.35.0, 0.36.0, 0.37.0) y sobre la copia derivada `Axx-0.37.0-installed-equivalent.exe`; **no** sobre `axx-backend.exe`, `ai-memory.exe` ni el worker de dictado/ASR. La diferencia de 3 bytes `BUNDLE_TYPE_VAR_UNK -> BUNDLE_TYPE_VAR_NSS` es el parcheo legítimo documentado de Tauri, no una causa raíz demostrada ni una prueba de falso positivo.

---

## 2. Alcance, método y evidencia utilizada

### 2.1 Fuentes revisadas

- Árbol de trabajo en `audit/axx-sentinel-supply-chain` (`4f82d262`), incluyendo `backend/`, `src-tauri/`, `1.AXX/`, `resources/`, `scripts/`, `vendor/`, `mobile/`, `workers/` y `docs/`.
- Historial Git y comparación con `origin/feature/axx-freefall-parity` (`4f82d262`), `origin/codex/presence-independent-audit` (`4a5662f9`), `origin/codex/axx-omega-final-convergence` (`ca603215`) y `origin/main` (`9375d65c`).
- Worktree OMEGA `ca603215` (solo lectura) para confirmar que `cca8340e` y sus pruebas están integrados allí.
- Artefactos ignorados de auditoría en `build/` del worktree de auditoría: SBOM generado con el script existente, resumen OSV, escaneos de patrones/secretos/spawns/URLs. No se copian binarios ni evidencia cruda a Git.
- Artefactos de release/instalación existentes de 0.37.0 (solo lectura): `backend-bundle.json` (2,724 archivos, SHA-256 `a0a3f54d20488e8af23e7f9685e3a8589bfeec6c2dc8511bd6fa45345a37c2f0`), `build-result.json` (`5c0a9e2c…`), `installed-files.json` (`f03c1916…`) y el árbol residual `%LOCALAPPDATA%\Programs\Axx\resources\_internal`.
- Documentación previa reutilizada (verificada, no duplicada): `docs/security/PRESENCE-INDEPENDENT-SUPPLY-CHAIN.md` (SC-01…SC-07), `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`, `docs/security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md`, `docs/security/evidence/defender-detections-threat-2147731250.json`, `docs/hyperdrive/PRESENCE-REFERENCES.md`, `THIRD_PARTY_NOTICES.md`.

### 2.2 SBOM y dependencias

- SBOM generado en auditoría con el script existente (`scripts/build_integrity_manifest.py`): `build/audit-sentinel-sbom/sbom.cyclonedx.json`, SHA-256 `c397d0df5590041590652ab04b49fa73570fb991422ef9fcac0f3d3ceb7f1479`.
- Conteos: npm desktop 44 paquetes, npm companion 98, Cargo desktop 435, worker Cargo 21, Python instalado 283 distribuciones; 25 líneas de pin directo en `requirements-*.txt`.
- Orígenes npm: todos `registry.npmjs.org` con integridad en lockfile; único `install` script: `esbuild@0.28.2` (desktop); companion sin install scripts. Cargo: 434 crates.io + workspace (desktop), 20 + workspace (worker), todos con checksum. Python: pins con `==` pero **sin hashes ni lock transitivo**.
- Consulta OSV de 39 dependencias directas (no agotó transitivas). Resultados con avisos: `Pillow@12.1.1` (98), `pypdf@6.1.3` (109), `cryptography@49.0.0` (2), `tokio@1.54.0` (2). Resto de directas consultadas: 0 avisos.

### 2.3 Inventario de componentes externos

`SUPPLY-CHAIN-INVENTORY.json` contiene **31 componentes** clasificados:

| Clasificación | Cantidad | Componentes |
|---|---:|---|
| `REFERENCE_ONLY` | 4 | Freefall; Valen-Team open-skydive; Rikinshah787 open-skydive; pesach/parachuting |
| `SOURCE_IMPORTED` | 7 | Opensky; Spacedive; DeskDive; trycua/cua; three.js r162; CLI-Anything Blender; librería de procedimientos |
| `DEPENDENCY` | 12 | quick-liquid; Monaco; DOMPurify; faster-whisper/ctranslate2/tokenizers; PyAV; Playwright; JAX/JAXLIB/safetensors; CadQuery/OCP/VTK; ifcopenshell; RapidOCR/ONNX Runtime/OpenCV; Telegram; Android/Capacitor/Gradle |
| `BINARY_IMPORTED` | 2 | ai-memory 3.1.1; Piper runtime/voices |
| `RUNTIME` | 4 | Laya System One; MOSS-TTS-Nano/Axxmorcito; FreeLLMAPI; superficies nativas Windows/PowerShell/UIA |
| `BUILD_ONLY` | 2 | Node.js/npm; PyInstaller/NSIS/Tauri CLI/Cargo/Git/GitHub Actions |
| `UNKNOWN_ORIGIN` | 0 | — |

Cada componente incluye URL/repositorio, mantenedor, licencia, versión/commit, commit de introducción en AXX, archivos afectados, hashes, método de descarga, permisos requeridos, dependencias transitivas, si entra en el instalador, si se ejecuta automáticamente, justificación funcional, estado de seguridad y evidencia. Notas destacadas:

- **Freefall**: `REFERENCE_ONLY`, MIT, estudio de patrones; no se encontraron archivos upstream vendorizados.
- **DeskDive / Opensky / Spacedive / trycua/cua**: `SOURCE_IMPORTED` con commits fijados; adaptaciones en captura nativa, input/hooks y CUA. El driver externo opcional de CUA no está en repo/instalador y tiene hashes declarados.
- **quick-liquid 0.2.0**, **three.js r162**, **CLI-Anything Blender**: vendorizados; hashes de CLI-Anything verificados 13/13 contra Git blobs canónicos; hash del bundle quick-liquid registrado en el inventario.
- **ai-memory 3.1.1**: `BINARY_IMPORTED`, SHA-256 `c2ba1391…`, archive declarado `26a295fd…`, `NotSigned`.
- **FreeLLMAPI 0.16.9 (`26484157…`)**: runtime opcional fuera del instalador; MIT en la instalación local, no copiada al repo; `enabled=true` en el perfil local (puerto loopback 50062) según estado previo observado.
- **Piper**: runtime/voices fuera del instalador (GPL-3.0-or-later), script de setup parcialmente verificado.
- **MOSS-TTS-Nano/Axxmorcito y Laya**: modelos/pesos no están en repo ni instalador; licencia upstream de MOSS no declarada; Laya declara Apache-2.0 en `systemone.py` pero no se verificó independientemente.
- **Librería de procedimientos**: `resources/procedure-library.zip` SHA-256 `01e1f4a59d8c44c3247b4a14e85312aefcd1949f03546d5854e9ae797c88754a`; 7,610 entradas (7,596 JSON, 12 MD, 1 sha256, 1 zip anidado de docs); sin miembros ejecutables; `execution_enabled=false`; origen Google Drive del propietario con provenance local.

---

## 3. Respuestas a las 10 preguntas de la auditoría

### 1. ¿AXX contiene código malicioso o un troyano?

No se encontró evidencia de ello en el código y artefactos revisados. Los escaneos estáticos de patrones de alto riesgo dieron: 0 `certutil`/`bitsadmin`/`regsvr32`/`wmic`, 0 cadenas download-exec, 0 escrituras de claves `Run`/servicios, 0 manipulación de Defender fuera de scripts de lectura/auditoría. Los `-EncodedCommand` de PowerShell (8 archivos) son plantillas estáticas generadas por AXX; `desktop_spaces.py` solo decodifica el `SOURCE` estático local de `x11_guest.py` para WSL opcional; el listener de portapapeles es opt-in con exclusiones de secretos/tarjetas/JWT. **No se puede declarar inmunidad**: no hubo análisis dinámico de la candidata ni veredicto de Microsoft.

### 2. ¿Las detecciones de Defender pueden explicarse por componentes legítimos de alto perfil heurístico?

Hay varios factores legítimos que aumentan la sensibilidad heurística, aunque **ninguno está demostrado como causa**:

- `Axx.exe` es un binario Tauri/NSIS sin firma Authenticode (F-15), con superposición de overlay/recursos y parcheo de marcador NSIS de 3 bytes documentado por Tauri (`BUNDLE_TYPE_VAR_UNK -> BUNDLE_TYPE_VAR_NSS`).
- Hooks globales `SetWindowsHookEx` en `src-tauri/src/lib.rs:1381-1490` y `backend/mobile/windows_input.py` limitados a cancelación/teclado de dictado y routing de puntero con lease/opt-in; automatización UIA/captura/input nativo; spawns de PowerShell/UIA.
- Backend PyInstaller de ~1.65 GB con 2,724 archivos, DLLs nativas y binarios auxiliares (`ai-memory.exe`, `node.exe` de Playwright, worker ASR), muchos sin firma.
- La copia derivada `D213F79D…` disparó detección al leerse con `python.exe`; el release `83C3F29D…` fue legible bajo las mismas firmas. Es un dato reproducible útil para Microsoft, no una causa raíz.

**Conclusión:** las detecciones no deben ignorarse ni etiquetarse como falso positivo; el expediente de Microsoft está preparado y debe enviarse si no se hizo. No se debe restaurar cuarentena ni añadir exclusiones.

### 3. ¿Hay dependencias comprometidas o vulnerables?

- **Comprometidas:** no se detectó ningún paquete con señales de compromiso en lockfiles/SBOM (todos los orígenes npm son `registry.npmjs.org` con integridad; Cargo con checksums; archive de FreeLLMAPI fijado por SHA-256; ai-memory coincide con manifiesto local).
- **Vulnerables:** sí. `Pillow 12.1.1` (98 avisos OSV, HIGH), `pypdf 6.1.3` (109, MEDIUM), `cryptography 49.0.0` (2, LOW en el uso actual), `tokio 1.54.0` (race condition, MEDIUM). Parches de actualización disponibles en `01-dependency-security-bumps.patch` y propuesta Tokio en `docs/security/patches/README.md`.
- **Transitivas:** no se consultaron exhaustivamente todas las transitivas Python/npm/Cargo/Android; ver límites.

### 4. ¿Hay procedencia opaca?

Parcialmente. Los componentes principales tienen procedencia documentada con commits/hashes, pero hay brechas reales:

- `ai-memory.exe` solo se verificó contra el manifiesto local; no se descargó el release upstream para comparación byte a byte (F-06).
- `src-tauri/resources/license-notices/package-versions.json` tiene versiones obsoletas frente a lo instalado (`av 17.0.1` vs `19.0.2`, `ctranslate2 4.7.1` vs `4.8.3`, `tokenizers 0.22.2` vs `0.23.3`) (F-12).
- El build no verifica automáticamente hashes de vendors ni de wheels Python (F-08, F-11).
- Hay huecos documentales de licencias/procedencia (DeskDive/Opensky/Spacedive sin textos completos empaquetados; FreeLLMAPI MIT no copiada; MOSS sin licencia upstream declarada; librería de procedimientos sin licencia explícita) (F-14).
- Android Gradle no tiene verificación de dependencias ni SHA-256 del wrapper distribution (F-13).
- La procedencia declarada de componentes `REFERENCE_ONLY` (Freefall y otros) depende de la documentación del repo; no se hizo diff de similitud de patrones.

### 5. ¿Hay secretos, credenciales o datos exfiltrados?

- Escaneo de archivos trackeados: sin API keys reales; solo fixtures de tests (`sk-…`, `ghp_…`, `test-host.pem`), y `providers.json` raíz solo contiene nombres de variables de entorno.
- No se encontró exfiltración oculta en código revisado. La red de AXX es loopback (`127.0.0.1`, valida Host/Origin/Bearer; WS LIVE con ticket de un solo uso y origen Tauri; gateway móvil TLS>=1.2 con pairing/scopes) y conexiones a proveedores configurados por el usuario (Ollama/Gemini/Telegram/FreeLLMAPI).
- `ai-memory` recibe variables de entorno filtradas (excluye `AXX_`, `AI_MEMORY_`, `TOKEN/SECRET/PASSWORD/API_KEY`); vault con DPAPI + ACL usuario/SYSTEM.
- **Riesgo residual:** FreeLLMAPI puede enviar datos a proveedores externos según configuración del usuario; no se auditó el código upstream npm de ese gateway ni se ejecutó durante la auditoría.

### 6. ¿Qué se empaqueta realmente y qué sobra?

- Backend 0.37.0: 2,724 archivos, ~1.65 GB en `_internal` / 2,768 archivos en el árbol instalado residual. Incluye legítimamente CAD (CadQuery/OCP/VTK/casadi/numba/llvmlite/scipy), OCR (RapidOCR/ONNX Runtime/OpenCV), ASR (faster-whisper/ctranslate2/av), Playwright, etc.
- **Sobra o es cuestionable:** `jaxlib` (25 archivos, 221.2 MB; `jax_common.dll` 219.4 MB), `jax`, `safetensors` (`_safetensors_rust.pyd`) y `diffractsim` (no está en el bundle pero arrastra jax); sin import estático en `backend/`/`src-tauri/`. `playwright/driver/node.exe` (93.9 MB) se empaqueta siempre aunque la automatización de navegador sea opcional (F-09; parche 03 excluye jax/jaxlib/safetensors/diffractsim; Playwright se conserva).
- Instalador NSIS 0.37.0: 577,648,366 bytes, SHA-256 `93959B13CBB177B879AC6CF87FD8EC46B0F7E0E79AC95B3CE1721F6EC90D9AF7`.
- Modelos/pesos (MOSS, Piper, Whisper, OCR, CUA driver, FreeLLMAPI) quedan fuera del instalador; se descargan o instalan aparte.

### 7. ¿Qué procesos auxiliares y permisos usa AXX?

- `Axx.exe` (Tauri) lanza `axx-backend.exe` (`127.0.0.1`, puerto efímero, token Bearer) y el worker `axx-dictation-asr.exe`; el backend lanza `ai-memory.exe` en loopback con token propio.
- Servicios gestionados con Job Object (`spawn_managed_process`/`terminate_process_tree`): MOSS, Piper, FreeLLMAPI, ASR/otros; **excepción en la base de auditoría:** `ai-memory_adapter.py` usa `subprocess.Popen` directo (F-05), lo que permitió 9 huérfanos de pruebas antiguas (no iniciados por 0.37.0; no se terminaron).
- Permisos sensibles: hooks globales de teclado/ratón, captura de pantalla/ventana, UIA, inyección de entrada, micrófono, portapapeles opt-in, archivos; cada uno con permisos/leases de sesión o features opt-in. No se encontró captura/logging de teclas ni persistencia maliciosa.

### 8. ¿Cómo está la cadena de suministro y el build?

Fortalezas existentes: build-windows.ps1 exige árbol limpio, ejecuta `release.py check`, valida hashes de `ai-memory.exe` contra manifiesto, verifica versiones de varios requirements, hashea fuentes antes/después de PyInstaller, inventaría el bundle onedir y verifica hashes de archivos instalados; Cargo usa `--locked`; CI fija acciones por SHA; `scripts/prepare-monaco.cjs` fija versión y DOMPurify 3.5.0; SBOM/source integrity manifest existen (SC-01…SC-05 previos).

Brechas: Python sin lock aislado con hashes y sin pin exacto de Pillow en requisitos de build (F-08); vendors sin preflight de hashes (F-11); avisos de licencia obsoletos (F-12); scripts opcionales con verificación parcial (F-10); Gradle Android sin verificación (F-13); artefactos sin Authenticode (F-15); `ai-memory` sin verificación upstream independiente (F-06); CSP desactivada (F-07).

### 9. ¿Qué NO se puede concluir?

- **No** se puede afirmar que `Trojan:Win32/Bearfoos.A!ml` sea un falso positivo: el veredicto de Microsoft sigue pendiente y el propio comportamiento al leer la copia derivada es un hecho a explicar.
- **No** se puede afirmar que AXX esté libre de malware: la auditoría fue estática, sin ejecución dinámica de la candidata ni análisis de cada byte del PYZ/instalador; no se descargaron todos los upstream ni se consultaron todas las transitivas.
- **No** se puede afirmar que el binario `ai-memory.exe` corresponda byte a byte al release oficial v3.1.1 hasta verificar el archivo upstream.
- **No** se puede declarar Android validado: no se construyó, firmó, instaló ni probó el APK.
- **No** se puede usar esta auditoría para atribuir autoría de IA al proyecto; se respeta la autoría humana existente.

### 10. ¿Qué hacer ahora?

**P0 — antes de cualquier publicación/instalación:**

1. Mantener 0.37.0 bloqueada/en cuarentena; no desactivar Defender ni añadir exclusiones; no publicar `Axx_0.37.0_x64-setup.exe`.
2. Enviar el expediente existente a Microsoft si no se hizo (`build/security-20261218/AXX-0.37.0-defender-submission.zip`, SHA-256 `FF0E19ADD6360C7DA327E1723255CF74A38191ED970B942D95AF348CC35BCE3D`; no restaurar la muestra en cuarentena).
3. Aplicar y validar los parches 01–04 en una rama nueva: bumps Pillow/pypdf/cryptography + pin check, Job Object ai-memory, exclusión jax/safetensors; actualizar Tokio 1.54.1; integrar `cca8340e` completo/OMEGA.
4. Verificar upstream de `ai-memory.exe` y añadir firma Authenticode a los artefactos de una **nueva versión** (nunca sobrescribir 0.37.0).
5. Construir en venv aislado con hashes; regenerar SBOM, `license-notices` y `backend-bundle.json`; ejecutar pruebas nativas/visuales y aceptación física; escanear la nueva candidata con Defender/Microsoft antes de publicar.

**P1 — endurecimiento planificado:** CSP + evaluar `withGlobalTauri: false`; lock Python con hashes y PyInstaller fijado; endurecer scripts Piper/FreeLLMAPI; preflight de hashes de vendors; avisos/licencias completos; Gradle verification/lock Android; evaluar empaquetado opcional de Playwright node.exe.

**P2 — seguimiento:** revisar transitivas OSV, añadir escaneo continuo de SBOM/OSV al CI, documentar runbook de cadena de suministro.

---

## 4. Evidencia clave (resumen verificable)

| Evidencia | Valor / estado |
|---|---|
| Base de auditoría | `4f82d262`; `origin/feature/axx-freefall-parity=4f82d262`, `origin/codex/presence-independent-audit=4a5662f9`, `origin/codex/axx-omega-final-convergence=ca603215`, `origin/main=9375d65c` |
| Candidata 0.37.0 | Compilada desde `3ed3cc26`; release `Axx.exe` SHA-256 `83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212`; instalado `D213F79DD84C13C3B23DC3530D46C0B94C5F7F0AE19EDB6A344B7BF1FCA56551` |
| Instalador NSIS | 577,648,366 bytes; SHA-256 `93959B13CBB177B879AC6CF87FD8EC46B0F7E0E79AC95B3CE1721F6EC90D9AF7` |
| Backend bundle 0.37.0 | 2,724 archivos; manifiesto SHA-256 `a0a3f54d20488e8af23e7f9685e3a8589bfeec6c2dc8511bd6fa45345a37c2f0`; backend `B5D09979A2C05A32196B7BBDC2D3520EE5779F328FB33B080730B9466BAC440D` |
| `build-result.json` / `installed-files.json` | `5c0a9e2cac714dd5f8c17c7e31aa8e0322e046fba3ab36468a899c5a6d934dfa` / `f03c1916d2babe2c05ad81e354fe6dbb3c0c4c7c87406122c32af0bcb9d9b965` |
| `ai-memory.exe` | 58,050,560 bytes; SHA-256 `c2ba1391a763e3d68e2b1cb10677f428934d1f54ddf066103c6a9dbea372dc11`; `NotSigned`; archive declarado `26a295fd3268adc5774168c4b01d462c554d65deaa9cda59eba5d592c160ab4f` |
| `procedure-library.zip` | SHA-256 `01e1f4a59d8c44c3247b4a14e85312aefcd1949f03546d5854e9ae797c88754a`; 7,610 entradas; sin ejecutables; `execution_enabled=false` |
| `quickliquid.bundle.js` | SHA-256 `e0cfcde3bf2c3fc4b72560620ce91f27e6d0865d8403328d6c7fbb967c85621d` (30376 bytes) |
| `vendor/cli_anything_blender` | 13/13 hashes de `UPSTREAM.json` coinciden con Git blobs canónicos |
| SBOM auditoría | `build/audit-sentinel-sbom/sbom.cyclonedx.json` SHA-256 `c397d0df5590041590652ab04b49fa73570fb991422ef9fcac0f3d3ceb7f1479` (ignorado por Git) |
| OSV (directas) | Pillow 12.1.1: 98; pypdf 6.1.3: 109; cryptography 49.0.0: 2; tokio 1.54.0: 2 |
| Detecciones Defender | 13 registros en `docs/security/evidence/defender-detections-threat-2147731250.json`; veredicto Microsoft pendiente |
| Expediente Microsoft | Zip `build/security-20261218/AXX-0.37.0-defender-submission.zip`, 79,991,058 bytes, SHA-256 `FF0E19ADD6360C7DA327E1723255CF74A38191ED970B942D95AF348CC35BCE3D` (ignorado por Git) |
| `cca8340e` | Ausente en `4f82d262` (`git merge-base --is-ancestor` = 1); presente en OMEGA `ca603215` (ancestro = 0); incluye adaptador Job Object + test + SQLite `cached_statements=0` + manifiesto de paquetes empaquetados |

### 4.1 Detecciones históricas reconciliadas

`defender-detections-threat-2147731250.json` contiene 13 registros:

- 0.35.0: 00:18–00:20 (instalado/release/staging de `Axx.exe` vía python/NSIS); 03:02–03:26 (instalado vía Intel SUR y release vía cargo).
- 0.36.0: 08:23–08:25 (instalado, `Axx-runtime.exe`, staging/release vía powershell/Intel SUR).
- 0.37.0: 16:18:13 y 16:18:59 (instalado PID 26068 y shortcuts/uninstall key vía svchost/Intel SUR); 16:30:56 (copia derivada `Axx-0.37.0-installed-equivalent.exe` al leerla con python).
- Ninguna detección sobre `axx-backend.exe`, `ai-memory.exe`, worker ASR ni dictation. No se encontró persistencia maliciosa.

---

## 5. Hallazgos priorizados

El detalle completo (evidencia, archivos/líneas, commit, impacto, recomendación, prueba de seguridad y efecto funcional) está en `SECURITY-FINDINGS.json`.

| ID | Severidad | Certeza | Título | Estado / parche |
|---|---|---|---|---|
| SENTINEL-F-01 | HIGH | HIGH | Pillow 12.1.1 vulnerable y empaquetada; pin solo en companion-tests | `OPEN_PATCH_PROPOSED` — parches 01 + 04 |
| SENTINEL-F-02 | MEDIUM | HIGH | pypdf 6.1.3 vulnerable e incluido como hiddenimport | `OPEN_PATCH_PROPOSED` — parche 01 |
| SENTINEL-F-03 | LOW | HIGH | cryptography 49.0.0 (oráculo PKCS#7) | `OPEN_PATCH_PROPOSED` — parche 01 |
| SENTINEL-F-04 | MEDIUM | HIGH | tokio 1.54.0 race condition | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-05 | MEDIUM | HIGH | ai-memory sin Job Object / fix `cca8340e` ausente; 9 huérfanos observados | `OPEN_PATCH_PROPOSED` — parche 02 |
| SENTINEL-F-06 | MEDIUM | HIGH | ai-memory.exe sin verificación upstream independiente; `NotSigned` | `OPEN_VERIFICATION_GAP` |
| SENTINEL-F-07 | MEDIUM | HIGH | CSP `null` + `withGlobalTauri: true` | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-08 | MEDIUM | HIGH | Entorno Python de build sin lock/hashes; 283 distribuciones; pin Pillow fuera de build requirements | `OPEN_PATCH_PROPOSED` — parches 01 + 04 |
| SENTINEL-F-09 | MEDIUM | HIGH | Binarios pesados/opcionales empaquetados (jaxlib 221 MB, Playwright node 94 MB, safetensors) | `OPEN_PATCH_PROPOSED` — parche 03 |
| SENTINEL-F-10 | MEDIUM | HIGH | Scripts opcionales Piper/FreeLLMAPI con verificación parcial | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-11 | LOW | HIGH | Vendor sin verificación automática de hashes en build | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-12 | LOW | HIGH | Avisos de licencia con versiones obsoletas (av/ctranslate2/tokenizers) | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-13 | LOW | HIGH | Android Gradle sin verificación de dependencias/wrapper SHA-256 | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-14 | LOW | HIGH | Cobertura incompleta de licencias/procedencia de terceros | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-15 | MEDIUM | HIGH | Artefactos distribuidos sin firma Authenticode | `OPEN_PROPOSAL_ONLY` |
| SENTINEL-F-16 | INFORMATIONAL | HIGH | Detección Defender sin veredicto de Microsoft | `INFORMATIONAL_OPEN` |

---

## 6. Parches entregados

Validados con `git apply --check` individualmente y en conjunto contra `4f82d262`; **no aplicados al código de producto en esta rama**. Ver `docs/security/patches/README.md` para instrucciones, pruebas y propuestas sin diff (Tokio, CSP, lock Python, Piper/FreeLLMAPI, vendor, licencias, Android, firma).

| Archivo | Hallazgos | Cambio |
|---|---|---|
| `docs/security/patches/01-dependency-security-bumps.patch` | F-01, F-02, F-03 | `Pillow==13.0.0` (movida a `requirements-converter.txt`), `pypdf==6.16.1`, `cryptography==50.0.0` |
| `docs/security/patches/02-ai-memory-process-lifecycle.patch` | F-05 | Job Object + `test_ai_memory_lifecycle.py` tomados de `cca8340e` |
| `docs/security/patches/03-bundle-surface-reduction.patch` | F-09 | `excludes` de PyInstaller para `jax`, `jaxlib`, `safetensors`, `diffractsim` |
| `docs/security/patches/04-build-converter-pin-check.patch` | F-01, F-02, F-08 | Preflight de versiones exactas de `requirements-converter.txt` en `build-windows.ps1` |

---

## 7. Límites de esta auditoría

- Auditoría **estática**; no se ejecutó `Axx.exe`, `axx-backend.exe`, `ai-memory.exe` ni instaladores; no se extrajo el PYZ del backend (la inclusión de pypdf en el PYZ se deriva de `axx-backend.spec:74`).
- No se descargaron releases/repos upstream para comparación byte a byte; la verificación de `ai-memory.exe` contra el release oficial queda pendiente.
- OSV se consultó para 39 dependencias directas; no se agotaron las transitivas Python/npm/Cargo/Android.
- No se construyó, firmó, instaló ni probó el APK Android.
- Las evidencias crudas de auditoría (SBOM, OSV, logs de escaneo) están en `build/` del worktree de auditoría, ignoradas por Git; no se incluyen binarios, muestras ni secretos.
- El veredicto de Microsoft sobre `Trojan:Win32/Bearfoos.A!ml` sigue pendiente; nada en este informe debe presentarse como veredicto limpio ni como falso positivo.

---

## 8. Handoff

- Rama: `audit/axx-sentinel-supply-chain` en el worktree independiente de auditoría.
- Archivos a revisar/mergear: `docs/security/PROJECT-SENTINEL.md`, `docs/security/SUPPLY-CHAIN-INVENTORY.json`, `docs/security/SECURITY-FINDINGS.json`, `docs/security/patches/`.
- No publicar 0.37.0; no reutilizar sus hashes para una versión corregida; usar una versión nueva con nuevos hashes y recepción de build/compatibilidad.
- Mantener la autoría humana y las reglas de entrega de `AGENTS.md` / `docs/mobile/COMPATIBILITY-PROTOCOL.md`; cualquier cambio visual/CSP requiere validación nativa y revisión de regresión.
