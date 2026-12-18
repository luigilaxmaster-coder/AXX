# PROJECT SENTINEL — Parches y propuestas para revisión de Codex

Fecha: 2026-12-18
Base de auditoría: `4f82d262` (rama `audit/axx-sentinel-supply-chain`)
Estado: **ningún parche de este directorio está aplicado al código de producto en esta rama**. Son propuestas independientes para que Codex las revise, aplique en una rama de trabajo y valide con build/pruebas. Durante la auditoría no se recompiló, instaló, ejecutó ni restauró ninguna muestra cuestionada.

Referencias:
- Informe: `docs/security/PROJECT-SENTINEL.md`
- Inventario: `docs/security/SUPPLY-CHAIN-INVENTORY.json`
- Hallazgos: `docs/security/SECURITY-FINDINGS.json`

## Parches con diff entregado

Todos los parches se validaron con `git apply --check` individualmente y en conjunto contra `4f82d262`.

| Parche | Hallazgo | Archivos | Qué hace | Prerrequisito / validación |
|---|---|---|---|---|
| `01-dependency-security-bumps.patch` | F-01, F-02, F-03 | `requirements-converter.txt`, `requirements-companion-tests.txt`, `requirements-mobile.txt` | `pypdf` 6.1.3 -> 6.16.1; `Pillow` 12.1.1 -> 13.0.0 (y se mueve el pin a `requirements-converter.txt`); `cryptography` 49.0.0 -> 50.0.0 | Aplicar en entorno aislado con hashes; ejecutar pruebas de converter, captura, OCR, vault/pairing y build PyInstaller; regenerar `license-notices`/SBOM. |
| `02-ai-memory-process-lifecycle.patch` | F-05 | `backend/memory/ai_memory_adapter.py`, `backend/tests/test_ai_memory_lifecycle.py` (nuevo) | Adapta el arreglo ya presente en `cca8340e`: `spawn_managed_process` / `terminate_process_tree` con Job Object y test de ciclo de vida | Aplica limpio sobre `4f82d262`. Ejecutar `python -X utf8 -m pytest -q backend/tests/test_ai_memory_lifecycle.py` (usa un hijo Python inerte y mocks; no inicia `ai-memory.exe` empaquetado). Integrar además el resto de `cca8340e` (SQLite `cached_statements=0` y manifiesto de paquetes empaquetados) o hacer merge de OMEGA `ca603215`. |
| `03-bundle-surface-reduction.patch` | F-09 | `axx-backend.spec` | Añade `jax`, `jaxlib`, `safetensors`, `diffractsim` a `excludes` de PyInstaller | Reconstruir en entorno limpio; comprobar que `backend-bundle.json` no contiene `_internal/jaxlib`/`_internal/safetensors`; ejecutar smoke tests empaquetados de converter/CAD/OCR/ASR/browser; escanear el nuevo artefacto con Defender. Playwright no se elimina en este parche. |
| `04-build-converter-pin-check.patch` | F-01, F-02, F-08 | `scripts/build-windows.ps1` | Endurece el preflight de líneas 30-31 para exigir que las versiones instaladas de `Pillow`/`pypdf` coincidan exactamente con `requirements-converter.txt` | Aplicar junto con el parche 01; si se aplica solo, verifica lo que esté fijado actualmente. Validar sintaxis PowerShell y ejecutar preflight en entorno con los nuevos pins. |

### Orden sugerido de aplicación

```powershell
git apply docs/security/patches/01-dependency-security-bumps.patch
git apply docs/security/patches/02-ai-memory-process-lifecycle.patch
git apply docs/security/patches/03-bundle-surface-reduction.patch
git apply docs/security/patches/04-build-converter-pin-check.patch
```

No se incluyó un diff de `src-tauri/Cargo.lock` para Tokio porque la actualización requiere que Cargo resuelva el checksum real del crate `tokio 1.54.1` (no está en la caché local de esta máquina). No editar `Cargo.lock` a mano.

## Propuestas sin diff (requieren decisión, red o validación nativa)

### Tokio 1.54.0 -> 1.54.1 (F-04)

```powershell
cargo update -p tokio --precise 1.54.1
cargo tree -i tokio
cargo check --locked
```

Verificar después `cargo build --locked` en el build de Tauri y que el `Cargo.lock` actualizado entre en el recibo de build. Aviso OSV: `GHSA-5wjr-9356-4wc8` / `RUSTSEC-2026-0384`.

### Verificación upstream de `ai-memory.exe` (F-06)

- Descargar en entorno controlado el release oficial `v3.1.1` de `https://github.com/akitaonrails/ai-memory/releases/tag/v3.1.1`.
- Verificar `archive_sha256 = 26a295fd3268adc5774168c4b01d462c554d65deaa9cda59eba5d592c160ab4f`.
- Extraer `ai-memory.exe` y comprobar SHA-256 `c2ba1391a763e3d68e2b1cb10677f428934d1f54ddf066103c6a9dbea372dc11`.
- Guardar recibo en `build/` (no en Git) y, a medio plazo, firmar con Authenticode o compilar desde fuente verificable.

### CSP de Tauri y `withGlobalTauri` (F-07)

Objetivo: sustituir `"csp": null` (`src-tauri/tauri.conf.json:36`) por una política restrictiva y evaluar `"withGlobalTauri": false` si el frontend no depende de `window.__TAURI__`.

Punto de partida (ajustar tras revisar los recursos que carga la app):

```text
default-src 'self';
script-src 'self';
style-src 'self' 'unsafe-inline';
img-src 'self' data: blob: asset:;
font-src 'self' data:;
connect-src 'self' ipc: http://ipc.localhost;
object-src 'none';
base-uri 'none';
frame-ancestors 'none'
```

No se entregó como diff porque requiere validación visual/funcional nativa: puede romper estilos inline, imágenes `data:`/`blob:`, fuentes, Monaco, carga de GLB o IPC. Prueba mínima: comprobación estática de que `csp` no es `null` ni contiene `unsafe-eval`; ejecutar Playwright/DevTools para detectar violaciones CSP; ejecutar la matriz de aceptación nativa/visual existente (`docs/mobile/COMPATIBILITY-PROTOCOL.md`) en desktop y ventanas pequeñas/grandes.

### Lock Python con hashes y entorno aislado (F-08)

Pasos propuestos:
1. Definir un `requirements-all.txt` que agregue los `requirements-*.txt` de build (incluyendo `Pillow==13.0.0` tras parche 01).
2. Generar un lock con hashes en un entorno limpio (por ejemplo `pip-compile --generate-hashes` o `pip download` + `pip hash`) y commitearlo.
3. En `scripts/build-windows.ps1`: crear un venv dedicado para el build, instalar con `--require-hashes --no-deps`, fijar y comprobar la versión de PyInstaller (observada `6.22.3`), y ejecutar `pip check`.
4. Añadir comprobación de que `package-versions.json`/SBOM se generan desde ese entorno y que no aparecen paquetes no justificados.

Prueba negativa: alterar un hash del lock y comprobar que el preflight falla. Efecto funcional: ninguno en runtime; builds más lentos y lock a mantener.

### Piper y FreeLLMAPI (F-10)

**Piper (`scripts/setup-piper-voices.py`)**
- Reemplazar `pip install piper-tts==1.4.1` por instalación desde lock con hashes (`--require-hashes --no-deps`) o, como mínimo, `--only-binary=:all:` más hashes de wheels.
- Añadir SHA-256 esperado para cada `.onnx.json` a `VOICES` y pasarlo a `download(...)`; actualmente `download()` solo valida si recibe `sha256` (líneas 22-34) y la llamada de líneas 53-55 no lo pasa.
- Prueba: simular descarga con hash incorrecto para modelo y config y verificar que falla antes de instalar.

**FreeLLMAPI (`scripts/setup-freellmapi.ps1`, `backend/inference/freellmapi.py`)**
- Preferir por defecto el Node aislado verificado (`-IsolatedNode`) o exigir hash/firma del Node del sistema; actualmente líneas 21-34 aceptan cualquier `node.exe` en el rango `>=20.18.0 <25.0.0` sin verificar integridad.
- Verificar la integridad del `package-lock.json`/dependencias npm antes de `npm ci` y documentar la política de scripts npm; mantener `npm ci` sin `--no-audit` si se quiere auditoría.
- Copiar la licencia MIT del runtime a `THIRD_PARTY_NOTICES.md`/avisos y registrar commit/hash ya fijados (`26484157...`, `0511c537...`).
- Prueba: hash incorrecto de Node/archivo debe abortar antes de `npm ci`; arrancar el gateway solo si el recibo coincide. No ejecutar estos scripts durante la investigación de Defender.

### Manifiesto y preflight de vendor (F-11)

- Añadir `vendor-hashes.json` con SHA-256 (contenido normalizado LF) de `vendor/cli_anything_blender/**`, `1.AXX/scripts/vendor/quickliquid.bundle.js`, `1.AXX/scripts/vendor/three-r162/GLTFLoader.js` y `BufferGeometryUtils.js`.
- Hacer que `scripts/build-windows.ps1` falle si un hash no coincide antes de empaquetar.
- Actualizar `1.AXX/scripts/vendor/three-r162/README.md` con los hashes locales esperados (los actuales son upstream y difieren por los import paths localizados).

### Avisos de licencia y SBOM (F-12, F-14)

- Regenerar `src-tauri/resources/license-notices/` desde las distribuciones instaladas en el entorno de build en vez de mantener versiones obsoletas: `av 17.0.1` -> `19.0.2`, `ctranslate2 4.7.1` -> `4.8.3`, `tokenizers 0.22.2` -> `0.23.3`; tras el parche 01 actualizar `pypdf` a 6.16.1 y añadir la licencia de Pillow 13.0.0.
- Añadir al build una comprobación que compare `package-versions.json` con `importlib.metadata.version()` de cada distribución empaquetada.
- Completar `THIRD_PARTY_NOTICES.md`/avisos con textos completos o enlaces verificados para DeskDive/Opensky/Spacedive, quick-liquid, FreeLLMAPI MIT y MOSS/Laya si se redistribuyen; documentar la licencia del contenido de `resources/procedure-library.zip` o mantenerlo marcado como no redistribuible sin revisión.

### Android Gradle (F-13)

- Añadir `distributionSha256Sum` a `mobile/android/gradle/wrapper/gradle-wrapper.properties` para `gradle-8.14.3-all.zip`.
- Generar `mobile/android/gradle/verification-metadata.xml` (`gradlew --write-verification-metadata sha256`) y habilitar dependency locking; validar después con `--offline`.
- No declarar Android validado hasta compilar, firmar (si aplica), instalar y probar físicamente el APK en un entorno seguro.

### Firma Authenticode (F-15)

- Obtener un certificado de firma de código (no adquirido en esta auditoría) y firmar con sello de tiempo `Axx.exe`, `axx-backend.exe`, `axx-dictation-asr.exe` y, si se distribuye, `ai-memory.exe`.
- Añadir al pipeline de publicación una comprobación `Get-AuthenticodeSignature` = `Valid` y publicar hashes firmados del instalador y ejecutable.
- Sin certificado, como mínimo publicar hashes SHA-256 en un canal controlado y añadir reputación de archivo en Microsoft; no desactivar Defender ni pedir exclusiones.

## Verificación global antes de publicar una nueva candidata

1. Aplicar y probar parches 01-04 en una rama de trabajo limpia.
2. Actualizar Tokio y regenerar lock/SBOM/avisos.
3. Construir en venv aislado con hashes y verificar `backend-bundle.json` y `installed-files.json`.
4. Ejecutar pruebas unitarias/integración afectadas y la aceptación nativa/visual existente.
5. Obtener veredicto de Microsoft o un escaneo limpio reproducible de la nueva candidata firmada; no reutilizar el veredicto de 0.37.0 para otros bytes.
6. No publicar 0.37.0 (hash `83C3F29D…` / `D213F79D…`); usar una versión nueva con hashes nuevos.
