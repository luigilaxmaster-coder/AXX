# PROJECT SENTINEL — Handoff compacto para Codex

**Fecha:** 2026-12-18
**Referencia independiente conservada:** `audit/axx-sentinel-supply-chain@95f5d919` (no modificar)
**Rama de este handoff:** `audit/axx-sentinel-codex-handoff` (solo documentación; ningún parche aplicado al código de producto)
**Base:** `4f82d262`; **OMEGA verificado:** `codex/axx-omega-final-convergence@ca603215`
**Evidencia adicional:** `docs/security/SENTINEL-FINAL-VERIFICATION.md`
**Restricciones vigentes:** Microsoft ya recibió la solicitud (no reenviar ni reinstalar 0.37.0); no modificar Defender; no comprar certificados; no ejecutar muestras; no publicar 0.37.0; usar una versión nueva; preservar autoría humana y `AGENTS.md`/`docs/mobile/COMPATIBILITY-PROTOCOL.md`.

---

## 1. Prioridades de ejecución

### P0 — antes de cualquier publicación

1. **Cerrar F-16 (Microsoft):** mantener 0.37.0 bloqueada/en cuarentena; esperar veredicto de Microsoft; no reenviar muestras ni pedir exclusiones. La publicación de una **nueva versión** requiere escaneo limpio/veredicto y aceptación nativa/física.
2. **Dependencias (F-01..F-04) en rama nueva:** aplicar `docs/security/patches/01-dependency-security-bumps-rev2.patch` (Pillow 13.0.0, **pypdf 6.21.4**, cryptography 50.0.0) y `04-build-converter-pin-check.patch`; ejecutar `cargo update -p tokio --precise 1.54.1` (actualiza `src-tauri/Cargo.lock` y su checksum). **No usar el parche 01 de 95f5d919 (pypdf 6.16.1 sigue vulnerable).**
3. **Integrar F-05 desde OMEGA:** `cca8340e` ya corrige el Job Object de `ai-memory` y SQLite `cached_statements=0` en `ca603215`. Si se parte de `4f82d262`, aplicar `patches/02-ai-memory-process-lifecycle.patch` e integrar el resto de `cca8340e`/OMEGA; no duplicar el arreglo.
4. **Reducir empaquetado (F-09):** aplicar `patches/03-bundle-surface-reduction.patch` (excluye `jax`, `jaxlib`, `safetensors`, `diffractsim`); reconstruir en entorno aislado y verificar bundle/smoke tests.
5. **Resolver bloqueos de distribución:** confirmar licencia/autorización del corpus `procedure-library.zip` (BLK-01) antes de distribución pública; no incorporar al instalador los runtimes opcionales no verificados. Resolver firma Authenticode (F-15) con certificado/decisión del propietario si se va a distribuir ampliamente.
6. **Validación nativa:** cualquier cambio de CSP/UI (F-07) y la aceptación de la nueva candidata requieren pruebas nativas/visuales; no publicar hasta aprobarlas.

### P1 — endurecimiento planificado (antes de publicación amplia o siguiente iteración)

- Lock Python con hashes + venv aislado + versión de PyInstaller fijada (F-08).
- CSP restrictiva y evaluar `withGlobalTauri: false` (F-07).
- Endurecer scripts Piper/FreeLLMAPI (F-10, BLK-02/03).
- Preflight de hashes de vendors (F-11).
- Regenerar `license-notices` y completar avisos MIT/Apache/BSD (F-12/F-14).
- Gradle Android: `distributionSha256Sum` + dependency verification/lockfile (F-13).
- Firmar artefactos con Authenticode (F-15).

### P2 — seguimiento

- Evaluar si Playwright `driver/node.exe` (94 MB) debe seguir empaquetado siempre (F-09).
- Ampliar consulta OSV a dependencias transitivas y automatizar SBOM/OSV en CI.
- Formalizar recibo de verificación de procedencia (F-06) en cada release.

---

## 2. Hallazgos F-01–F-16: estado, archivos, parche, pruebas y dependencias

| ID | Sev. | Hallazgo resumido | Archivos afectados | OMEGA | Acción / parche | Pruebas necesarias | Dependencias |
|---|---|---|---|---|---|---|---|
| F-01 | HIGH | `Pillow 12.1.1` con 98 registros OSV (61 únicos por alias) | `requirements-companion-tests.txt:3`, `requirements-converter.txt:1`, `scripts/build-windows.ps1:30-31` | No corregido (12.1.1) | `01-dependency-security-bumps-rev2.patch` + `04-build-converter-pin-check.patch` → `Pillow==13.0.0` | Lock/venv aislado; instalación con hashes; smoke PIL; conversión/captura/OCR; build PyInstaller; verificar versión empaquetada | Base de F-08; va junto con F-02/F-03 |
| F-02 | MEDIUM | `pypdf 6.1.3` con 109 registros OSV (64 únicos); incluido por `hiddenimports` | `requirements-converter.txt:1`, `axx-backend.spec:74` | No corregido (6.1.3) | **`01-...-rev2.patch` → `pypdf==6.21.4`** (6.16.1 NO es suficiente: 34 registros/26 únicos); `04` | Smoke `PdfReader`/`PdfWriter`; PDFs válidos/corruptos; verificar versión en PYZ/build; pruebas converter/connectors/artifact_verification | Igual que F-01 |
| F-03 | LOW | `cryptography 49.0.0` (1 grupo OSV: oráculo PKCS#7; ruta no usada) | `requirements-mobile.txt:1`, `backend/inference/vault.py`, `backend/mobile/gateway.py` | No corregido (49.0.0) | `01-...-rev2.patch` → `cryptography==50.0.0` | Suite vault/pairing/TLS/mobile gateway; smoke AESGCM/PBKDF2/X509; verificar versión empaquetada | Igual que F-01 |
| F-04 | MEDIUM | `tokio 1.54.0` (1 grupo OSV: race en `time::Interval`; versión yanked) | `src-tauri/Cargo.lock:3451-3454` | No corregido (1.54.0) | `cargo update -p tokio --precise 1.54.1` (checksum `b52fd325…`; dry-run OK, lock sin modificar aún) | `cargo tree -i tokio`; `cargo check/build --locked`; humo realtime_chat/temporizadores; verificar Cargo.lock en recibo | Independiente; requiere build Tauri |
| F-05 | MEDIUM | `ai-memory` sin Job Object en `4f82d262`; huérfanos observados | `backend/memory/ai_memory_adapter.py`, `backend/tests/test_ai_memory_lifecycle.py` (nuevo) | **CORREGIDO en OMEGA** (`cca8340e`/`ca603215`: Job Object + SQLite `cached_statements=0` + test) | Preferir merge/cherry-pick de `cca8340e`/OMEGA; si se parte de `4f82d262`, aplicar `02-ai-memory-process-lifecycle.patch` + resto de `cca8340e` | `pytest -q backend/tests/test_ai_memory_lifecycle.py` (test inocuo con mocks); verificar que no quedan huérfanos tras cerrar backend; SQLite concurrente | No depende de otras correcciones; no tocar el proceso huérfano existente sin autorización |
| F-06 | MEDIUM | `ai-memory.exe`: procedencia declarada y sin firma | `src-tauri/resources/ai-memory.exe`, `resources/dependency-manifest.json`, `src-tauri/resources/ai-memory-LICENSE` | No aplica (binario externo) | **PROCEDENCIA VERIFICADA** en `SENTINEL-FINAL-VERIFICATION.md` (zip oficial + exe + licencia MIT coinciden). Solo queda firma Authenticode (ver F-15) | Comprobar hash de archivo upstream en el futuro; registrar recibo; no sustituir sin revalidar | Independiente; no bloqueo de procedencia |
| F-07 | MEDIUM | CSP `null` y `withGlobalTauri: true` | `src-tauri/tauri.conf.json:10,36` | No corregido | Propuesta en `patches/README.md` (CSP restrictiva + evaluar `withGlobalTauri: false`); no hay parche aplicado | Test estático de config; Playwright/DevTools de violaciones CSP; matriz nativa/visual `docs/mobile/COMPATIBILITY-PROTOCOL.md` | **Depende de validación nativa/visual**; no bloquea backend pero sí publicación |
| F-08 | MEDIUM | Build Python sin lock/hashes; 283 distros; PyInstaller sin versión fijada; Pillow fuera de requisitos de build | `scripts/build-windows.ps1`, `requirements-*.txt`, `axx-backend.spec` | **Parcial:** `cca8340e` mejora SBOM shipped vs build-only; no hay lock/hashes ni pin de PyInstaller | `04-build-converter-pin-check.patch` + `01-rev2`; generar lock con hashes, venv limpio, fijar PyInstaller 6.22.3; ver `patches/README.md` | `pip install --require-hashes --no-deps` en venv limpio; `pip check`; build; comparar bundle/SBOM; prueba negativa de hash | Depende de F-01/F-02/F-03; prerequisito de build reproducible |
| F-09 | MEDIUM | `jaxlib` 221 MB, `jax`, `safetensors`, `playwright node.exe` 94 MB empaquetados sin import de jax/safetensors | `axx-backend.spec:67-80` | No corregido | `03-bundle-surface-reduction.patch` excluye `jax`, `jaxlib`, `safetensors`, `diffractsim`; Playwright se conserva (decisión aparte) | Rebuild limpio; `backend-bundle.json` sin jaxlib/safetensors; smoke empaquetado converter/CAD/OCR/ASR/browser; tamaño; escaneo Defender | Depende del entorno de build (F-08); no bloquea F-01..F-04 |
| F-10 | MEDIUM | Scripts opcionales Piper/FreeLLMAPI con verificación parcial | `scripts/setup-piper-voices.py`, `scripts/setup-freellmapi.ps1`, `backend/inference/freellmapi.py` | No corregido | Ver `patches/README.md` y BLK-02/BLK-03: `--require-hashes`, SHA-256 de configs Piper, Node aislado/hash o firma, aviso MIT | Pruebas negativas de hash de config/Node; verificar lock; arranque solo desde ruta verificada | **Opcional fuera del instalador**; no bloquea build de escritorio, sí afirmar funciones verificadas |
| F-11 | LOW | Vendor sin verificación automática de hashes en build | `vendor/cli_anything_blender/UPSTREAM.json`, `1.AXX/scripts/vendor/three-r162/README.md`, `1.AXX/scripts/vendor/quickliquid.bundle.js`, `scripts/build-windows.ps1:53-71,94-96` | No corregido | Ver `patches/README.md` (manifiesto `vendor-hashes.json` + preflight; actualizar hashes locales de three) | Prueba negativa cambiando 1 byte de copia; prueba positiva actual | Bajo; no bloqueante |
| F-12 | LOW | Avisos de licencia obsoletos: av 17.0.1 vs 19.0.2, ctranslate2 4.7.1 vs 4.8.3, tokenizers 0.22.2 vs 0.23.3 | `src-tauri/resources/license-notices/package-versions.json`, `av/av-17.0.1.dist-info` | No corregido | Regenerar desde distribuciones instaladas y validar en build; actualizar tras rev2 (pypdf/Pillow) | Comparar `package-versions.json` con `importlib.metadata.version()`; revisar licencias | Depende de F-01/F-02 (nuevas versiones) |
| F-13 | LOW | Android Gradle sin dependency verification ni `distributionSha256Sum` | `mobile/android/build.gradle`, `mobile/android/gradle/wrapper/gradle-wrapper.properties`, `gradle-wrapper.jar` | No corregido | Wrapper jar oficial ya verificado; añadir `distributionSha256Sum` (`ed1a8d68…`) y `verification-metadata.xml`/locking; ver `patches/README.md` | `gradlew build --write-verification-metadata sha256`; build offline; verificar APK/firma si aplica | Independiente; **Android no validado físicamente** |
| F-14 | LOW | Licencias/procedencia de terceros incompletas; corpus de recetas sin licencia documentada | `THIRD_PARTY_NOTICES.md`, `src-tauri/resources/license-notices/`, `resources/command-library.provenance.json` | No corregido | Completar avisos MIT/Apache/BSD (DeskDive/Opensky/Spacedive, quick-liquid, FreeLLMAPI, MOSS Apache-2.0 verificado, Laya Apache-2.0+sha HF verificado); resolver **BLK-01** `procedure-library.zip` | Revisión de manifiesto de licencias; confirmación del propietario para corpus | BLK-01 bloquea distribución pública del instalador; resto documental |
| F-15 | MEDIUM | Artefactos sin firma Authenticode | `Axx.exe`, `axx-backend.exe`, `axx-dictation-asr.exe`, `ai-memory.exe`; `scripts/build-windows.ps1` | No corregido | Obtener certificado/decisión del propietario; firmar con timestamp y verificar en pipeline; **no comprar certificados en esta auditoría** | `Get-AuthenticodeSignature` = `Valid` en todos los artefactos; verificar hashes de release; prueba Defender/SmartScreen | Depende de nueva versión tras F-01..F-09; no bloquea código fuente |
| F-16 | INFO | Detección Defender `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) sin veredicto | `docs/security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md`, `docs/security/evidence/defender-detections-threat-2147731250.json` | No aplica | **Microsoft ya recibió la solicitud**; mantener 0.37.0 bloqueada; no reenviar muestras ni reinstalar; esperar veredicto y presentar nueva versión firmada cuando exista | Confirmación/veredicto Microsoft; escaneo limpio nueva candidata; aceptación nativa/física | **Depende de Microsoft** y de nueva versión; no es defecto de código |

---

## 3. Parches y correcciones

### Rama de referencia `95f5d919` (no modificar)
- `docs/security/patches/01-dependency-security-bumps.patch` — **no usar para pypdf 6.16.1** (insuficiente).
- `docs/security/patches/02-ai-memory-process-lifecycle.patch` — válido (ya integrado en OMEGA `cca8340e`).
- `docs/security/patches/03-bundle-surface-reduction.patch` — válido.
- `docs/security/patches/04-build-converter-pin-check.patch` — válido junto con rev2.

### Rama de handoff (nuevo)
- **`docs/security/patches/01-dependency-security-bumps-rev2.patch`** — reemplaza al parche 01: `Pillow==13.0.0`, `pypdf==6.21.4`, `cryptography==50.0.0`; `git apply --check` OK contra `4f82d262`/`95f5d919`.

### Comandos de aplicación sugeridos (rama nueva de Codex, no en main)
```powershell
git switch -c fix/sentinel-remediation   # desde el punto de integración que elija Codex
git apply docs/security/patches/01-dependency-security-bumps-rev2.patch
git apply docs/security/patches/02-ai-memory-process-lifecycle.patch   # si no se integra OMEGA completa
git apply docs/security/patches/03-bundle-surface-reduction.patch
git apply docs/security/patches/04-build-converter-pin-check.patch
cargo update -p tokio --precise 1.54.1   # en src-tauri
```
No editar `src-tauri/Cargo.lock` a mano. No aplicar los parches al worktree activo de Codex sin coordinación.

---

## 4. Orden y dependencias entre correcciones

1. **F-05** (OMEGA `cca8340e` o parche 02) es independiente; idealmente integrar primero OMEGA para evitar conflictos en `ai_memory_adapter.py`, `test_ai_memory_lifecycle.py` y `scripts/build_integrity_manifest.py`.
2. **F-01 + F-02 + F-03** (rev2) + **F-08** (`04` y lock/venv) forman el bloque de build Python; rebuild del backend después de aplicar todo el bloque.
3. **F-04** es independiente del bloque Python, pero requiere build Tauri.
4. **F-09** (excludes) se valida en el mismo rebuild del backend; depende de que el entorno de build esté limpio para demostrar ausencia de jax/safetensors.
5. **F-12/F-14** (licencias/SBOM) se regeneran después de las nuevas versiones del bloque Python.
6. **F-07** (CSP) y **F-15** (firma) se ejecutan antes de publicar la nueva versión; F-07 requiere validación nativa/visual y F-15 requiere certificado/decisión del propietario.
7. **F-16** (Microsoft) y la aceptación física/nativa son el último gate; no publicar 0.37.0 ni reutilizar sus hashes.

## 5. Pruebas mínimas para Codex

- **Backend Python:** entorno limpio Python 3.12+ con hashes; `pip check`; tests de converter/PDF, vault/mobile gateway, captura/OCR, y `pytest -q backend/tests/test_ai_memory_lifecycle.py` (tras integrar F-05); build PyInstaller; `python scripts/backend_bundle.py verify` y recibo de build; comprobar ausencia de `jaxlib`/`safetensors` en `backend-bundle.json`; comprobar versiones empaquetadas Pillow 13.0.0 / pypdf 6.21.4 / cryptography 50.0.0.
- **Rust/Tauri:** `cargo tree -i tokio` (1.54.1); `cargo check/build --locked`; pruebas de humo de `realtime_chat`, ventana Tauri y sidecars; verificar `Cargo.lock` en recibo.
- **Avisos/empaquetado:** regenerar `license-notices`, SBOM y `backend-bundle.json`; verificar que `src-tauri/resources/ai-memory.exe` sigue coincidiendo con `resources/dependency-manifest.json`; verificar hashes de `gradle-wrapper.jar` si se toca Android.
- **Seguridad/release:** escanear nueva candidata (no 0.37.0) con Defender actualizado; verificar firma Authenticode si aplica; ejecutar matriz de compatibilidad visual/nativa `docs/mobile/COMPATIBILITY-PROTOCOL.md`; `validate_companion.py --output build/companion-validation.json` en el código final integrado según `AGENTS.md`.
- **Opcionales:** pruebas negativas de hash para Piper/FreeLLMAPI antes de declararlos verificados; no ejecutarlos ni descargarlos durante la investigación de Defender.

## 6. Bloqueos que Codex debe llevar a su registro de distribución

- **BLK-01 (instalador):** `resources/procedure-library.zip` — cadena de hash y ausencia de ejecutables verificadas, pero falta licencia/permiso de redistribución del corpus de recetas. Obtener confirmación del propietario o excluir del instalador público.
- **BLK-02 (opcional, fuera del instalador):** Piper `es_MX-ald-medium` config local no coincide con upstream (`5a714981…` vs `94bd0137…`) y no hay pin de hash de configs ni lock de `piper-tts`; re-descargar/verificar con `--require-hashes`.
- **BLK-03 (opcional, fuera del instalador):** FreeLLMAPI usa Node del sistema en el recibo real sin hash y deps npm transitivas no auditadas; usar Node aislado verificado/hash y revisar lock.
- **BLK-04 / BLK-05 / BLK-06:** MOSS sin commit/modelo fijado; CUA driver ausente/no verificado; Laya/OCR opcionales no instalados (licencia/commit Laya y hashes OCR verificados en manifiesto/API). No son bloqueo del instalador de escritorio, pero bloquean afirmar esas funciones como verificadas.
- **BLK-07 (instalador):** ruedas Python de dependencias en entorno compartido (283 distribuciones) sin lock/hashes; procedencia de bytes no anclada por el build. Resolver con F-08 (lock con hashes + venv aislado + `--require-hashes`).

## 7. Entregables de referencia

- `docs/security/PROJECT-SENTINEL.md` (informe base en `95f5d919`)
- `docs/security/SUPPLY-CHAIN-INVENTORY.json` (`95f5d919`)
- `docs/security/SECURITY-FINDINGS.json` (`95f5d919`)
- `docs/security/patches/*` (`95f5d919`) + `01-dependency-security-bumps-rev2.patch` (esta rama)
- `docs/security/SENTINEL-FINAL-VERIFICATION.md` (esta rama)
- `docs/security/SENTINEL-CODEX-HANDOFF.md` (este archivo)

**No se aplicó ningún parche al código de producto. `audit/axx-sentinel-supply-chain` permanece en `95f5d919` como referencia independiente.**
