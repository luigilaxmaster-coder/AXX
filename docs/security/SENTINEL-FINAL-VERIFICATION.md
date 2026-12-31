# PROJECT SENTINEL — Verificación focalizada final y bloqueos de procedencia

**Fecha:** 2026-12-18
**Referencia independiente conservada:** `audit/axx-sentinel-supply-chain@95f5d919` (sin cambios)
**Rama de este anexo:** `audit/axx-sentinel-codex-handoff` (solo documentación adicional; sin código de producto modificado)
**Base:** `4f82d262`
**Alcance:** verificación de procedencia de binarios/componentes externos, contraste de versiones y avisos OSV deduplicados, revisión focalizada de scripts de agentes anteriores y estado de OMEGA. No se ejecutaron binarios cuestionados, no se reenviaron muestras (Microsoft ya recibió la solicitud), no se reinstaló/recompiló AXX, no se modificó Defender y no se compraron certificados. Los archivos descargados para hash se guardaron en `build/` ignorado y se eliminaron tras la comprobación.

---

## 1. Verificación de procedencia de binarios y componentes externos

### 1.1 Resultados por componente

| Componente | Versión / fuente oficial | Comprobación realizada | Resultado |
|---|---|---|---|
| `src-tauri/resources/ai-memory.exe` | ai-memory `v3.1.1`, GitHub release `akitaonrails/ai-memory` (publicado 2026-10-17) | Asset oficial `ai-memory-windows-x86_64.zip` (21,983,817 bytes) descargado y hasheado: SHA-256 `26a295fd3268adc5774168c4b01d462c554d65deaa9cda59eba5d592c160ab4f`, idéntico al `digest` de la API de GitHub y a `resources/dependency-manifest.json`. Dentro del zip, `ai-memory.exe` (58,050,560 bytes) SHA-256 `c2ba1391a763e3d68e2b1cb10677f428934d1f54ddf066103c6a9dbea372dc11`, idéntico al repositorio (commit `bab7bf5d`) y a la copia instalada. `LICENSE` MIT coincide con el repositorio tras normalizar CRLF/LF (SHA-256 LF `18332c61780ce8e694d4fa330770cd4d8c85e33f47ac13a80d72d70bb032ae72`). | **PROCEDENCIA VERIFICADA.** Sigue sin firma Authenticode (F-15). |
| `playwright/driver/node.exe` (empaquetado en `_internal`) | `playwright==1.64.1`, PyPI | Rueda oficial `playwright-1.64.1-py3-none-win_amd64.whl` (38,801,836 bytes) SHA-256 `5e240a79464434c9260957b9ef59a5808e02e96e3fcabdc717fd7485260b9730` = PyPI. `playwright/driver/node.exe` (93,915,464 bytes) SHA-256 `d702daa815eabbff763c7d3808e235cf031cf2ca70211b56847bc72f51e240e5`, idéntico al manifiesto del bundle y a la copia instalada. Licencias Node.js/Apache-2.0 presentes en la rueda; PyPI declara Apache-2.0. | **PROCEDENCIA VERIFICADA.** Exceso de superficie/empaquetado opcional (F-09). |
| `mobile/android/gradle/wrapper/gradle-wrapper.jar` | Gradle `v8.14.3` | `gradle-wrapper.jar` oficial de `gradle/gradle` tag `v8.14.3` (43,764 bytes) SHA-256 `7d3a4ac4de1c32b59bc6a4eb8ecb8e612ccd0cf1ae1e99f66902da64df296172`, idéntico al trackeado. SHA-256 oficial de `gradle-8.14.3-all.zip`: `ed1a8d686605fd7c23bdf62c7fc7add1c5b23b2bbc3721e661934ef4a4911d7c`. `gradle-wrapper.properties` sigue sin `distributionSha256Sum` (F-13). | **PROCEDENCIA VERIFICADA.** Falta endurecimiento de verificación (F-13). |
| `1.AXX/scripts/vendor/quickliquid.bundle.js` | npm `quick-liquid@0.2.0` | Tarball oficial `quick-liquid-0.2.0.tgz` (200,766 bytes) integridad `sha512-2QvFpf6BHTa2BQp2xTrZ4iklYOybQ0ZGp+0N/8Xk7WeUzQP1JZ0H/cKH7B80qmCWdXu5cdsBKl5OhpK9smntPA==` = `package-lock.json`; licencia MIT en el paquete. Bundle local es derivado vendorizado (hash propio registrado en el inventario). | **PROCEDENCIA VERIFICADA** (falta copia de licencia MIT en avisos empaquetados: F-14). |
| `1.AXX/scripts/vendor/three-r162/*.js` | three.js `r162` | Hashes upstream de `GLTFLoader.js` (`d073b438…e6a3`) y `BufferGeometryUtils.js` (`b0c64fe6…2113`) coinciden con el README y con los archivos crudos del tag `r162`. Diff local frente a upstream: exactamente 2 líneas en `GLTFLoader.js` y 1 línea en `BufferGeometryUtils.js`, todas cambios de import paths locales; sin otras modificaciones. | **PROCEDENCIA VERIFICADA.** |
| `vendor/cli_anything_blender/**` | CLI-Anything `34f51953…` | 13/13 SHA-256 de `UPSTREAM.json` coinciden con los Git blobs canónicos; `LICENSE` Apache-2.0 presente y empaquetado por `axx-backend.spec`. | **PROCEDENCIA VERIFICADA.** |
| FreeLLMAPI (runtime opcional fuera del instalador) | `v0.16.9`, commit `26484157fd15f5fb66f54d3a86f568997ea304de` | GitHub release `v0.16.9` apunta a ese commit (publicado 2026-10-23); zip `codeload` (8,917,036 bytes) SHA-256 `0511c5372e3be30bf7013dd34285e0dae82d0a4fc0b00fe7eede203a1f8e9883`, idéntico al script/recibo. `LICENSE` MIT (Copyright (c) 2026 Tashfeen Ahmed) dentro del zip. Nota de versión: `desktop/package.json` declara 0.16.9; el `package.json` raíz del monorepo declara 0.8.2. | **ARCHIVO FUENTE Y LICENCIA VERIFICADOS.** Runtime Node/npm parcialmente verificado (ver bloqueos). |
| Piper (runtime/voices opcionales fuera del instalador) | `piper-tts==1.4.1`; voces `rhasspy/piper-voices` | PyPI: `piper-tts 1.4.1`, GPL-3.0-or-later, Python >=3.9. HF API: `rhasspy/piper-voices` licencia MIT. Modelos ONNX locales coinciden con los hashes esperados del script (`d6967732…`, `019b3803…`). Config `es_ES-carlfm-x_low.onnx.json` coincide con upstream actual (`d9bdfa9f…`). **Config `es_MX-ald-medium.onnx.json` local `5a714981…` NO coincide con upstream actual `94bd0137…`** (contenido distinto en parámetros de inferencia y phoneme_id_map; 4,878 vs 6,173 bytes). El script no fija hash para los `.onnx.json`. | **PARCIAL / BLOQUEO DE VERIFICACIÓN PARA VOZ `es_MX`.** No está en el instalador. |
| Laya System One (runtime opcional no instalado) | `convaiinnovations/laya-multilingual` | HF API: licencia `apache-2.0`, sha `d271d5625fc09acfb6e28398584275fdbec9134f` (coincide con `docs/hyperdrive/NATIVE-INTELLIGENCE.md`). Sin pesos, sin `laya-serve` descargado/distribuido por AXX. | **LICENCIA/COMMIT VERIFICADOS.** No distribuido; no evaluado en runtime. |
| MOSS-TTS-Nano / Axxmorcito (runtime local opcional/privado) | `OpenMOSS/MOSS-TTS-Nano` | GitHub API: licencia upstream `Apache-2.0` (el repo AXX no declaraba licencia upstream; F-14 se reduce). AXX no fija commit upstream ni checksum de pesos; los pesos/voces privados están fuera del repo y del instalador. | **LICENCIA UPSTREAM VERIFICADA.** Sin commit/modelo fijado; no redistribuido. |
| `resources/procedure-library.zip` (sí entra en el instalador) | Archivo del propietario desde Google Drive; `AXX_2026-10-18_08-00_REVISADO_v1.zip` | Zip empaquetado (17,604,972 bytes) SHA-256 `01e1f4a59d8c44c3247b4a14e85312aefcd1949f03546d5854e9ae797c88754a`; 7,610 entradas (7,596 json, 12 md, 1 sha256, 1 zip anidado de docs), **0 extensiones ejecutables**; `execution_enabled=false`. Zip fuente trackeado en `evidence/command-library-20261019/source/` SHA-256 `5d9445889c943cdfd22383ce43a719027c1c9698e218d487ba5ee7261f13d93d` = `source_sha256` de `resources/command-library.provenance.json`. `FUENTES_OFICIALES.md` documenta páginas oficiales consultadas (solo documentación; no código). | **CADENA DE HASH DEMOSTRADA.** Licencia/autorización de redistribución del corpus de recetas no documentada → bloqueo de distribución legal (BLK-01). |
| Modelos OCR opcionales | RapidOCR/ModelScope v3.9.2 | `resources/ocr-model-manifest.json` fija URL y SHA-256 de 3 modelos; no están empaquetados ni presentes en el repo. | **MANIFIESTO CON HASH VÁLIDO**; no redescargados en esta pasada (no distribuidos). |
| CUA driver externo (opcional) | `cua-driver-rs-v0.76.3` | `backend/agents/cua_reader.py` fija 3 hashes; el binario no está en repo/instalador y no se verificó presencia local. | **NO DISTRIBUIDO / NO VERIFICADO** (bloqueo solo si se activa CUA driver). |
| Archivos trackeados en `evidence/` y `2.analisis...zip` | Archivos del repositorio | Son zips de revisión/fuente/documentación (contienen `.py/.ps1/.js` de revisión); no están en `axx-backend.spec`, no se instalan ni ejecutan en runtime. | **NO SON COMPONENTES DE INSTALADOR**; sin binarios ejecutables nativos. |

### 1.2 Conclusión de procedencia

- **Todos los artefactos externos incorporados explícitamente y verificados en esta pasada tienen procedencia demostrable:** `ai-memory.exe` (coincidencia exacta con release oficial v3.1.1), `playwright/driver/node.exe` (rueda PyPI 1.64.1), y los componentes web vendorizados (quick-liquid, three.js r162, CLI-Anything Blender). El `gradle-wrapper.jar` de Android también coincide con Gradle v8.14.3 oficial.
- **Las ruedas Python de dependencias (directas y transitivas) no tienen hashes/lock en el repositorio:** hay pins `==` directos y metadatos PyPI, pero el build usa un entorno compartido (283 distribuciones observadas) sin verificar el hash de cada wheel. Su procedencia a nivel de bytes no queda anclada por el build; se mantiene como **F-08 / BLK-07** (bloqueo de distribución reproducible).
- **`ai-memory.exe` ya no es un bloqueo de procedencia** (F-06 se cierra como verificado); permanece sin firma Authenticode (F-15) y la detección Defender sigue pendiente de Microsoft (F-16).

---

## 2. Bloqueos de distribución / verificación para Codex

| ID | Componente | Ámbito | Motivo demostrado | Acción requerida |
|---|---|---|---|---|
| BLK-01 | `resources/procedure-library.zip` | **Instalador de escritorio** | Hash de archivo y fuente verificados y sin ejecutables, pero la **licencia/permiso de redistribución del corpus de recetas** (y sus fuentes documentales) no está documentada. | Obtener confirmación/ licencia del propietario antes de distribución pública, o excluir el corpus del instalador público. Mantener `execution_enabled=false`. |
| BLK-02 | Piper `es_MX-ald-medium` config + dependencias `piper-tts` | Runtime opcional fuera del instalador | `es_MX-ald-medium.onnx.json` local no coincide con el upstream actual y el script no fija hash de configs; `pip install piper-tts==1.4.1` no usa hashes/lock. | Fijar SHA-256 de ambos `.onnx.json` en `setup-piper-voices.py` (actuales upstream: `es_ES` `d9bdfa9f…`, `es_MX` `94bd0137…`), re-descargar/verificar la voz `es_MX` y usar `--require-hashes`. No marcar Piper como verificado hasta entonces. |
| BLK-03 | FreeLLMAPI runtime (Node/npm) | Runtime opcional fuera del instalador | Fuente y licencia MIT verificadas; el recibo real usa `node.exe` del sistema sin hash y las dependencias npm transitivas no se auditaron independientemente. | Usar Node aislado verificado por hash o verificar firma/hash del Node del sistema; revisar/`npm ci` con lock y copiar licencia MIT a avisos. |
| BLK-04 | MOSS-TTS-Nano / Axxmorcito | Runtime local privado; no en instalador | Licencia upstream Apache-2.0 confirmada, pero AXX no fija commit upstream ni checksum de pesos; pesos/voces privados fuera del repo. | Documentar commit/modelo y mantener exclusión de pesos; no declarar reproducibilidad del runtime hasta fijarlo. |
| BLK-05 | Cua driver externo (opcional) | Runtime opcional fuera del instalador | Binario no presente en repo/instalador; hashes declarados en código no verificados contra artefacto real. | Verificar hashes oficiales solo si se activa; no incluirlo en el instalador sin esa verificación. |
| BLK-06 | Laya System One / modelos OCR / dependencias opcionales | Runtime opcional fuera del instalador | Laya: licencia Apache-2.0 y commit HF `d271d562…` verificados; no instalado. OCR: URLs y SHA-256 fijados en manifiesto; modelos ausentes. | No son bloqueo del instalador; bloquear cualquier afirmación de evaluación real hasta instalarlos/verificarlos en entorno controlado. |
| BLK-07 | Ruedas Python de dependencias (instalador) | **Instalador de escritorio** | El entorno compartido de build contiene 283 distribuciones; los `requirements-*.txt` fijan versiones directas con `==` pero **no hay hashes de wheels ni lock transitivo aislado**. La procedencia de los bytes de cada wheel no está anclada por el build (F-08). | Generar lock con hashes, construir en venv limpio con `--require-hashes`, verificar hashes antes de empaquetar y registrar el lock en el recibo de build. Bloqueo de distribución reproducible hasta entonces. |

**No queda ningún binario externo incorporado explícitamente (fuera de dependencias de gestor) con procedencia no demostrable.** BLK-01 (licencia del corpus de recetas) y BLK-07 (hashes de ruedas Python) afectan al instalador; BLK-02..06 aplican a runtimes opcionales fuera del instalador y a afirmaciones de verificación de esas funciones.

---

## 3. Revisión focalizada de scripts/comportamientos de agentes anteriores

- Se revisaron los **54 scripts añadidos desde `v0.30.0`** (`git diff --name-status v0.30.0..HEAD -- scripts .github`). Son herramientas de desarrollo, pruebas, sondas, benchmarks, evaluación y auditoría; no se incorporan al runtime excepto los ya incluidos como datos en `axx-backend.spec` (`scripts/setup-freellmapi.ps1`, `scripts/configure-native-gateway.py`, `scripts/anythingmcp-local.py`).
- `scripts/security_bearfoos_audit.py` (añadido en `7a80dd22`/`385740c9`) es un script **de solo lectura**: ejecuta consultas `Get-MpPreference` para observar exclusiones, hashea artefactos, verifica bundles y ejecuta escaneos de texto. No modifica Defender, no crea exclusiones, no restaura cuarentena ni sube muestras. No está en el instalador.
- Los hits de red/ejecución en scripts nuevos corresponden a sondas/pruebas contra `127.0.0.1` (puertos locales de AXX/CDP), pruebas UI/fallback y scripts de evaluación (`eval_laya_dominican.py`, `run_model_arena*.py`) que apuntan a endpoints configurables/locales; no se encontraron descargas ocultas, telemetría nueva, C2 ni comandos de persistencia.
- Los zips trackeados de `evidence/` y `2.analisis...` contienen copias de fuente/documentación de revisión (sin binarios nativos) y no están referenciados por el instalador; no forman parte del runtime.
- **Conclusión:** no se identificó ningún script, descarga, dependencia o comportamiento añadido por agentes anteriores que no corresponda a funcionalidad/documentación solicitada de AXX o a utilidades de desarrollo/pruebas no empaquetadas. Se mantienen como riesgos conocidos los runtimes opcionales de F-10 y el corpus de recetas de F-14/BLK-01.

---

## 4. Verificación de versiones propuestas, compatibilidad y OSV deduplicado

Consulta OSV realizada el 2026-12-18 sobre versiones exactas. **Deduplicación por ID + aliases** (fusión de registros GHSA/PYSEC/RUSTSEC que comparten alias):

| Paquete | Actual | Avisos OSV actuales (raw → únicos por alias) | Versión propuesta | Existe | Requisitos / compatibilidad | OSV propuesta | Veredicto |
|---|---|---|---|---|---:|---|
| Pillow | `12.1.1` | 98 → **61 grupos únicos** | `13.0.0` | Sí (PyPI; rueda `cp312-win_amd64` SHA-256 `ff3fe9eb…`) | Python `>=3.11`; proyecto exige Python 3.12+; Python local 3.12.10; smoke de imports/operaciones Pillow OK en entorno temporal | **0** | **Válida y corrige.** Licencia MIT-CMU. |
| pypdf | `6.1.3` | 109 → **64 grupos únicos** | **`6.21.4`** | Sí (PyPI; wheel `py3-none-any` SHA-256 `33e4fb41…`) | Python `>=3.9`; smoke de `PdfWriter`/`PdfReader` OK en entorno temporal | **0** | **Válida y corrige.** BSD-3-Clause. |
| cryptography | `49.0.0` | 2 → **1 grupo único** (`GHSA-g6cj-pr64-35w5`/`PYSEC-2026-3552`) | `50.0.0` | Sí (PyPI; `cp311-abi3-win_amd64` SHA-256 `bd1c592e…`) | Python `>=3.9`; smoke AESGCM/PBKDF2/X.509/EC OK en entorno temporal | **0** | **Válida y corrige.** Apache-2.0 OR BSD-3-Clause. |
| tokio | `1.54.0` (yanked en crates.io) | 2 → **1 grupo único** (`GHSA-5wjr-9356-4wc8`/`RUSTSEC-2026-0384`) | `1.54.1` | Sí (crates.io; checksum `b52fd3255258d26fac7264ab5a76b53c13367136dc011d3d6ad4f8ed070396a3`) | `rust_version 1.85` ≤ `Cargo.toml rust-version 1.90`; rustc local 1.96.0; `cargo update -p tokio --precise 1.54.1 --dry-run` resolvió solo `tokio 1.54.0 -> 1.54.1` sin modificar el lock | **0** | **Válida y corrige.** Requiere build/pruebas Tauri (no ejecutado). |

### 4.1 Corrección importante sobre pypdf

El parche `01-dependency-security-bumps.patch` de `95f5d919` proponía `pypdf==6.16.1`. **La verificación demuestra que 6.16.1 NO corrige todos los avisos:** OSV devuelve **34 registros / 26 grupos únicos** para `pypdf@6.16.1` (eventos `fixed` hasta `6.21.4`). La primera versión 6.x limpia es **`6.21.4`** (0 registros); `7.4.1` también tiene 0 (Python `>=3.10`, cambio de major). Se entrega **`docs/security/patches/01-dependency-security-bumps-rev2.patch`** con `pypdf==6.21.4`, `Pillow==13.0.0` y `cryptography==50.0.0`; **usar rev2 en lugar del parche 01 original**. La rama `audit/axx-sentinel-supply-chain@95f5d919` se conserva sin modificar como referencia.

Ejemplos de deduplicación: `cryptography` 2 registros (`GHSA-g6cj-pr64-35w5`, `PYSEC-2026-3552`) → 1 vulnerabilidad; `tokio` 2 registros (`GHSA-5wjr-9356-4wc8`, `RUSTSEC-2026-0384`) → 1; los 98/109 registros de Pillow/pypdf incluyen pares GHSA+PYSEC que se fusionan en 61/64 grupos respectivamente.

### 4.2 Notas de compatibilidad

- **Python de build:** `README.md` y `docs/RELEASING.md` exigen Python 3.12+; Pillow 13.0.0 (`>=3.11`), pypdf 6.21.4 (`>=3.9`) y cryptography 50.0.0 (`>=3.9`) son compatibles con el entorno observado Python 3.12.10. Las ruedas se instalaron en un directorio temporal aislado y los smoke tests de API usada por AXX pasaron; no se ejecutó ningún binario de AXX.
- **Tokio:** la actualización es un parche de versión dentro de 1.54.x; el proyecto declara `rust-version = "1.90"` y el entorno tiene rustc 1.96.0. No se compiló Tauri en esta auditoría (restricción); Codex debe ejecutar `cargo tree -i tokio`, `cargo check/build --locked` y pruebas de runtime.
- **No se añadieron dependencias nuevas:** las tres Python ya estaban en los requisitos; Tokio ya está en `Cargo.lock`.

---

## 5. Estado de OMEGA (`origin/codex/axx-omega-final-convergence = ca603215`)

- `ca603215` es el head remoto verificado; `cca8340e` es ancestro de `ca603215` y está ausente en `4f82d262`.
- **Corregido en OMEGA:** F-05 (Job Object gestionado en `backend/memory/ai_memory_adapter.py` + `backend/tests/test_ai_memory_lifecycle.py` + SQLite `cached_statements=0` en `cca8340e`). También añade en `scripts/build_integrity_manifest.py` la distinción de paquetes empaquetados vs build-only, que mitiga parcialmente la trazabilidad de F-08 pero no el lock/hashes.
- **No corregido en OMEGA (requiere cambios):** F-01 (Pillow 12.1.1), F-02 (pypdf 6.1.3), F-03 (cryptography 49.0.0), F-04 (tokio 1.54.0), F-07 (CSP null/withGlobalTauri true), F-09 (excludes jax/safetensors), F-10 (scripts opcionales), F-11–F-14 (endurecimiento/licencias), F-15 (firma Authenticode).
- **Depende de Microsoft / validación nativa:** F-16 (veredicto Microsoft ya solicitado; no reenviar) y la validación nativa/visual de F-07 y de la nueva candidata; F-15 depende de decisión/certificado del propietario.

---

## 6. Fuentes y límites

- APIs públicas consultadas: GitHub Releases/API (`akitaonrails/ai-memory`, `gradle/gradle`, `tashfeenahmed/freellmapi`, `OpenMOSS/MOSS-TTS-Nano`), PyPI JSON (`Pillow`, `pypdf`, `cryptography`, `playwright`, `piper-tts`), crates.io API (`tokio`), OSV API (`query`), npm registry (`quick-liquid`), Hugging Face API (`rhasspy/piper-voices`, `convaiinnovations/laya-multilingual`), Gradle distributions, raw.githubusercontent.com para three.js y licencias. Los artefactos descargados se hashearon localmente y se eliminaron; no se incorporaron al repositorio.
- No se ejecutaron binarios descargados ni candidatos AXX; no se extrajo el PYZ del backend; no se agotaron transitivas OSV de todos los ecosistemas; no se validó Android físicamente ni se construyó APK.
- Los resultados OSV y de registro son válidos para la fecha de consulta (2026-12-18).
