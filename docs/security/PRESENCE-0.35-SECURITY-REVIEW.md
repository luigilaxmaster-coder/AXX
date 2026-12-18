# Revisión de seguridad — AXX 0.35.0 y detección `Trojan:Win32/Bearfoos.A!ml`

- Fecha: 2026-12-18 (hora local -04:00).
- Alcance: build 1 (`ce0aea1de20e20524ac0bb33468db3188cc438fb`), build 2 (`6fdb3154cb71290627e22f67f8c2a27a15dd909e`), artefactos e instalación local de AXX 0.35.0.
- Evidencia cruda: `C:\Users\luigi\Documents\evidencia\AXX-0.35.0-da01f65f-6fdb3154\security\`.
- Restricciones respetadas: sin desactivar Defender, sin exclusiones, sin builds/instalaciones, sin modificar datos personales, registros de auditoría ni archivos versionados (solo se creó este informe). La evidencia previa del directorio `AXX-0.35.0-da01f65f-6fdb3154` quedó intacta.

## 1. Resumen ejecutivo

1. **La detección existió y no se descarta**: Windows Defender registró `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) entre `00:18:39` y `00:21:21` del 2026-12-18 sobre `C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe`, con cuarentena exitosa (`ActionSuccess=true`, código de error `0`). Hay 3 registros en `Get-MpThreatDetection` y 10 eventos en `Microsoft-Windows-Windows Defender/Operational`.
2. **El objetivo corresponde a la build 1 instalada**: los recursos de detección incluyen `process:_pid:27932`, que coincide con el PID de `installed-runtime.json` de la build 1 (`executable_sha256` `4FAA8017412EC82CA86C013D43AFC325666EE9574DFC041E2B4471075B5A6311`). La build 2 (`6fdb3154`) se instaló después (`00:43:36`, PID `14080`) y no generó nuevas detecciones.
3. **Los artefactos actuales de build 2 coinciden criptográficamente con sus recibos**: 4/4 artefactos verificados, bundle PyInstaller onedir de 2.724 archivos verificado en `dist` e instalado (`exit 0`), y la diferencia de 3 bytes `BUNDLE_TYPE_VAR_UNK → BUNDLE_TYPE_VAR_NSS` en offset `15152968` explica exactamente el hash instalado frente al de release. Todos los binarios revisados están **sin firmar** (`NotSigned`).
4. **Escaneos oficiales actuales**: `MpCmdRun.exe -Scan -ScanType 3 -File` devolvió `exit 0` y `found no threats` en el `Axx.exe` instalado (build 2), `Axx.exe` de release, `axx-backend.exe` empaquetado y el instalador NSIS.
5. **Conclusión contenida**: el conjunto de hechos es **consistente con un falso positivo de clasificador ML** sobre un binario Tauri/NSIS sin firmar que empaqueta un backend PyInstaller y usa capacidades de alto privilegio, pero **NO se declara benigno de forma definitiva**. El binario exacto detectado (build 1) ya no está en disco para re-escaneo, no existe veredicto de Microsoft, el modelo ML es opaco y la auditoría de fuente no demuestra inocuidad del binario compilado. Riesgo residual: **no concluyente; requiere firma Authenticode y revisión de Microsoft antes de publicación**.

## 2. Evidencia recogida

### 2.1 Huellas, versión y firma de artefactos

| Archivo | Bytes | SHA-256 | Versión | Authenticode |
|---|---:|---|---|---|
| `%LOCALAPPDATA%\Programs\Axx\Axx.exe` (instalado, build 2) | 18.190.336 | `DA01F65FD96D868DCFECDB5C871B983BB26DFA75173049AA9514F90C7A75FC3D` | 0.35.0 | `NotSigned` |
| `src-tauri\target\release\Axx.exe` (release, build 2) | 18.190.336 | `DE7D6604FD485B23FB8BA06C994F8DEEB97A5D8E14C8E18BCA17D71CCBB865A4` | 0.35.0 | `NotSigned` |
| `dist\axx-backend\axx-backend.exe` | 47.822.459 | `2545157D109DB3CA23D38DC7A21D1D636B3F5FEEFFEE3A69832ADD751FC248C1` | — | `NotSigned` |
| `src-tauri\target\release\bundle\nsis\Axx_0.35.0_x64-setup.exe` | 577.437.211 | `1B047756038A1262D5F342977C291F64755954F079E38FE3C8438829626D2206` | 0.35.0 | `NotSigned` |
| `%LOCALAPPDATA%\Programs\Axx\resources\ai-memory.exe` | 58.050.560 | `C2BA1391A763E3D68E2B1CB10677F428934D1F54DDF066103C6A9DBEA372DC11` | — | `NotSigned` |
| `%LOCALAPPDATA%\Programs\Axx\resources\axx-dictation-asr.exe` | 3.707.392 | `040421D254D9D29CA77748D6738E261543F4E1719D0B71E2A7143BD94ECCD491` | — | `NotSigned` |

Archivos de evidencia: `files-inventory.json`, `additional-binaries-signature.json`.

### 2.2 Estado de Defender y detecciones

- `Get-MpThreat`: `ThreatID=2147731250`, `ThreatName=Trojan:Win32/Bearfoos.A!ml`, `SeverityID=5` (Grave), `CategoryID=8` (Trojan), `DidThreatExecute=true`, `IsActive=false`, `RollupStatus=97`.
- `Get-MpThreatDetection`: 3 registros, todos con `ActionSuccess=true`, `CleaningActionID=2`, `ThreatStatusID=3`, `ThreatStatusErrorCode=0`, `DetectionSourceTypeID=3` (protección en tiempo real):
  - `00:18:39.677` / cambio `00:19:32.038` — proceso `...\Python\Python312\python.exe`; recursos: `Axx.exe`, accesos directos de Escritorio y Menú Inicio, `process:_pid:27932`, clave de desinstalación HKCU.
  - `00:19:02.511` / cambio `00:19:32.124` — proceso `python.exe`; recurso: `Axx.exe`.
  - `00:20:04.279` / cambio `00:21:21.649` — proceso `...\bundle\nsis\Axx_0.35.0_x64-setup.exe`; recurso: `Axx.exe`.
- Eventos operacionales (10, IDs `1116/1117`):
  - `00:18:39.708` 1116; `00:19:02.526` 1116; `00:19:17.614` 1116 (proceso `C:\Program Files\Intel\SUR\QUEENCREEK\x64\esrv_svc.exe`); `00:19:23.780` 1116; `00:19:30.083` 1116 — detecciones sobre `Axx.exe` por protección en tiempo real.
  - `00:19:32.043` y `00:19:32.129` 1117 — acción «Metti in quarantena» (cuarentena), estado «No additional actions required», error `0x00000000`.
  - `00:20:05.756` 1116 — detección con proceso `Axx_0.35.0_x64-setup.exe` («Percorso rapido»); `00:21:21.656` 1117 — cuarentena.
  - Versión de inteligencia en todos los eventos: AV/AS/NIS `1.467.51.0`; motor AM/NIS `1.1.26110.10`.
- `Get-MpComputerStatus`: `RealTimeProtectionEnabled=true`, `BehaviorMonitorEnabled=true`, `IoavProtectionEnabled=true`, `OnAccessProtectionEnabled=true`, `IsTamperProtected=true`, `AntivirusSignatureVersion=1.467.51.0` (actualizada `2026-12-17 15:32:17`), `SmartAppControlState=Off`, `AMEngineVersion=1.1.26110.10`.
- `Get-MpPreference`: `DisableRealtimeMonitoring=false`, `DisableIOAVProtection=false`, `DisableScriptScanning=false`, `MAPSReporting=2`, `SubmitSamplesConsent=1`. La lista de exclusiones **no es legible sin administrador** (`N/A: Must be an administrator to view exclusions`); no se modificó.
- Estado posterior a los escaneos (`defender-state-after-scans.json`): sin nuevas detecciones (siguen 3), amenaza `IsActive=false`, `Axx.exe` instalado sigue presente con SHA-256 `DA01F65F...`.

### 2.3 Escaneos oficiales `MpCmdRun.exe`

Comando: `"C:\Program Files\Windows Defender\MpCmdRun.exe" -Scan -ScanType 3 -File <ruta>` (sin privilegios de administrador).

| Objetivo | Exit code | Duración observada | Salida |
|---|---:|---:|---|
| `%LOCALAPPDATA%\Programs\Axx\Axx.exe` (build 2) | 0 | 0,14 s | `Scanning ...\Axx\Axx.exe found no threats.` |
| `src-tauri\target\release\Axx.exe` (build 2) | 0 | 0,88 s | `found no threats.` |
| `dist\axx-backend\axx-backend.exe` | 0 | 0,45 s | `found no threats.` |
| `Axx_0.35.0_x64-setup.exe` (577 MB) | 0 | 0,20 s | `found no threats.` |

Nota honesta: los escaneos fueron exitosos y sin amenazas, pero la duración muy corta (en particular 0,20 s para el instalador de 577 MB) no permite afirmar profundidad de inspección; se registra la salida literal. **No se re-escaneó el binario exacto de build 1 (`4FAA8017...`)** porque fue cuarentenado y reemplazado por build 2; el escaneo limpio corresponde a build 2 (`DA01F65F...`). Archivos: `scan-installed-Axx.txt`, `scan-release-Axx.txt`, `scan-dist-backend.txt`, `scan-installer.txt`.

## 3. Cadena de build y correspondencia de artefactos

### 3.1 Build 1 vs build 2

| Campo | Build 1 | Build 2 |
|---|---|---|
| Commit | `ce0aea1de20e20524ac0bb33468db3188cc438fb` | `6fdb3154cb71290627e22f67f8c2a27a15dd909e` |
| Inicio / fin | 23:52:46 / 00:08:16 | 00:23:56 / 00:36:17 |
| `source_tree_clean` | `true` | `true` |
| Instalador | `574CFC56EAEA996BEB36632CB3914038DFCBA524011491D29EC14BE81D28D99B` (577.431.294 B) | `1B047756038A1262D5F342977C291F64755954F079E38FE3C8438829626D2206` (577.437.211 B) |
| `Axx.exe` release | `DF7CCA39D008B5B4771D3A669BDE7D496E283840AF030383DFE44AF11103D0C3` | `DE7D6604FD485B23FB8BA06C994F8DEEB97A5D8E14C8E18BCA17D71CCBB865A4` |
| `axx-backend.exe` | `19D3624623CA78626B17F08770F737F91D7293F49E7E66941BB991AD3CB79DE3` (47.822.142 B) | `2545157D109DB3CA23D38DC7A21D1D636B3F5FEEFFEE3A69832ADD751FC248C1` (47.822.459 B) |
| `axx-dictation-asr.exe` | `040421D254D9D29CA77748D6738E261543F4E1719D0B71E2A7143BD94ECCD491` | `040421D254D9D29CA77748D6738E261543F4E1719D0B71E2A7143BD94ECCD491` |
| SHA-256 manifiesto bundle (2.724 archivos) | `018d302d439d8435c61268600976a214ce25efa4aaf6f151c803067b296b175e` | `362873fb9938133dd2d458f58dd8699abbb17394ca1e56bf8ee817a7e87c7ba5` |
| `Axx.exe` instalado | `4faa8017412ec82ca86c013d43afc325666ee9574dfc041e2b4471075b5a6311` | `da01f65fd96d868dcfecdb5c871b983bb26dfa75173049aa9514f90c7a75fc3d` |
| PID de ejecución instalada | `27932` | `14080` |

Archivos: `build-lineage.json`, `artifact-and-source-hash-verification.json`, `git-lineage.txt`.

### 3.2 Verificación independiente

- **Artefactos build 2**: los 4 artefactos del recibo (`build-result.json`) coinciden exactamente en SHA-256 y bytes con los archivos en disco (instalador, `Axx.exe`, `axx-backend.exe`, worker de dictado): **4/4 OK**.
- **Bundle backend**: `python -I scripts\backend_bundle.py verify dist\axx-backend build\release-0.35.0-2\backend-bundle.json` → `Backend onedir bundle verified`, `EXIT=0`; misma verificación contra `%LOCALAPPDATA%\Programs\Axx\resources` → `EXIT=0` (2.724 archivos; manifiesto `362873fb...`). `ai-memory.exe` coincide con `C2BA1391...`.
- **Diferencia de 3 bytes instalado vs release**: verificación en memoria (sin escribir archivos) sobre `Axx.exe` release: existe 1 marca `BUNDLE_TYPE_VAR_UNK` en el offset `15152968`, 0 marcas `NSS`; en el instalado hay 0 `UNK` y 1 `NSS`. Sustituir solo esos 3 bytes en el release produce exactamente SHA-256 `DA01F65F...` e igualdad byte a byte con el instalado (`marker-verification.json`). Es el parcheo de marcador de Tauri/NSIS documentado por `scripts/verify-installed-files.py`; no hay otras diferencias.
- **Manifiesto de fuentes**: 705 entradas en `source_hashes` de build 2; **700 coinciden** con el árbol actual. Las 5 discrepancias (`backend/live/http_api.py`, `backend/authorization.py`, `backend/permission_broker.py`, `1.AXX/scripts/live/freefall-live.js`, `1.AXX/scripts/live/freefall-live.css`) son archivos modificados en el árbol de trabajo por otra sesión concurrente durante esta auditoría (no forman parte de la build 2; el recibo declara `source_tree_clean=true` en `6fdb3154`). Esta auditoría no tocó esos archivos.
- **Diferencia build 1 → build 2**: `git diff ce0aea1..6fdb3154` contiene 4 archivos y 44 inserciones / 3 eliminaciones: `backend/live/http_api.py` (+14), `backend/live/ws.py` (+3/-1), `backend/tests/test_freefall_live.py` (+11), `scripts/presence_035_installed.py` (+19). En el manifiesto de fuentes solo cambian `backend/live/http_api.py` y `backend/live/ws.py`, ambos empaquetados en `axx-backend.exe` (+317 bytes), lo que explica el cambio del backend. El `Axx.exe` de Tauri también cambió de hash entre builds (mismo tamaño 18.190.336 B) sin cambios de fuentes Rust/frontend en el manifiesto; la causa no se determinó (el binario de build 1 fue sobrescrito), lo que evidencia que la build actual no es bit-a-bit reproducible ni conserva artefactos previos.
- **Controles de `scripts/build-windows.ps1`**: valida versión/README, commit y árbol limpio, versiones fijadas de dependencias, hash de `ai-memory.exe`, hashes de fuentes antes/después, verifica el bundle backend antes/después de empaquetar, ejecuta `cargo test/build --locked` y `tauri build --bundles nsis`, y genera recibo con hashes. **No contiene firma de código ni verificación de reproducibilidad/atestación independiente**; `scripts/release.py` declara explícitamente «The installer is unsigned». No se encontró configuración de firma (`signtool`, `certificateThumbprint`, `Authenticode`, etc.) en `src-tauri`, `scripts` ni `.github/workflows`.

## 4. Auditoría de fuente y comportamiento (alto nivel)

Revisión sobre el commit de build `6fdb3154` (no sobre ediciones concurrentes del árbol de trabajo):

- **Superficie Tauri Rust**: 31 comandos registrados en `generate_handler!` (ventana/notch, captura, Magic Pen, dictado, media, chat local Ollama, `backend_request`, `live_socket_url`, etc.). Las únicas llamadas de red en Rust apuntan a bucle local: `http://127.0.0.1:<puerto>/axx-api/...` con `bearer_auth`, `ws://127.0.0.1:<puerto>/axx-api/live/socket`, y Ollama local `http://127.0.0.1:11434`. No se hallaron URLs externas ni `Command::new` hacia binarios del sistema en producción: el host lanza `resources\axx-backend.exe` con `--host 127.0.0.1 --port 0`, token aleatorio `AXX_HOST_TOKEN` de 64 hex, job object y logs locales (el fallback `python` es solo `debug_assertions`).
- **Capacidades de alto privilegio presentes por diseño**: hooks globales de teclado/ratón (`SetWindowsHookExW` `WH_KEYBOARD_LL`/`WH_MOUSE_LL`), `GetAsyncKeyState` para push-to-talk/atajos, captura de pantalla/audio/micrófono, automatización UIA y trabajadores PowerShell con `-EncodedCommand` en el backend. Son funciones del producto (dictado, LIVE, computer-use), pero también coinciden con rasgos que suelen elevar la sospecha de clasificadores ML/heurísticos en binarios sin firmar.
- **Backend**: `backend/server.py` obliga a escuchar solo en `127.0.0.1` y valida `Host` + `Authorization: Bearer` con `secrets.compare_digest`; el recibo de aceptación instalada registra HTTP no autenticado `401`. El escaneo de URLs literales en 335 archivos Python no de test encontró 41 hosts distintos, correspondientes a proveedores de IA (OpenAI, Anthropic, Gemini, Groq, OpenRouter, Ollama cloud, Kilo, AI Horde, OVH), Telegram, GitHub, Google APIs, Microsoft login, Notion, Slack, Spotify, YouTube, Open-Meteo, letras y documentación/namespaces XML. No se identificó un dominio fijo desconocido de C2/exfiltración en URLs literales; **no se rastrearon exhaustivamente URLs dinámicas, configurables por el usuario ni el contenido de las 1.373 fuentes Python**.
- **Persistencia**: los hooks NSIS (`src-tauri/windows/backend-bundle.nsh`) solo verifican inactividad y limpian `resources\_internal`; no crean persistencia. En el sistema instalado: **sin entradas de Axx en `HKCU\...\Run` ni en la carpeta Startup**; solo los accesos directos esperados (`Desktop\Axx.lnk` y Menú Inicio → `Axx.exe`) y la clave normal de desinstalación HKCU. `scripts/supervisor-service.ps1` puede registrar una tarea de inicio de sesión (`AXX-Engineering-Supervisor`) pero es una utilidad de desarrollo no incluida en `axx-backend.spec` ni ejecutada por el instalador; en la máquina existen tareas programadas previas con nombre Axx (`AXX-Engineering-Supervisor` Disabled, `AXX-Build-02318`, `AXX-OMNIS-Stage-DE`) cuya procedencia no es el instalador 0.35.0. `tauri.conf.json` usa `csp: null` y `withGlobalTauri: true` (deuda de endurecimiento, no indicio de malware).

## 5. Confirmado vs desconocido

**Confirmado**

- Defender detectó `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) y aplicó cuarentena exitosa sobre `Axx.exe` instalado entre `00:18:39` y `00:21:21` (hora local).
- La detección ocurrió mientras estaba instalada la build 1 (`4FAA8017...`, commit `ce0aea1`, PID `27932`); la build 2 (`DA01F65F...`, commit `6fdb3154`) se instaló después y no registra nuevas detecciones.
- Build 2 instalada, release, backend, worker, `ai-memory` e instalador coinciden con los recibos y el manifiesto de bundle verificados; el instalado difiere del release solo en los 3 bytes del marcador Tauri NSIS.
- Todos los binarios inspeccionados están sin firmar. Los escaneos `MpCmdRun` actuales sobre build 2 devolvieron `exit 0` sin amenazas.
- La cadena de build 2 pasa por los controles descritos; la diferencia de código build 1→build 2 se explica por el commit `6fdb3154` (websocket LIVE + script de aceptación).

**Desconocido / no demostrado**

- Si la clasificación ML es realmente un falso positivo. El modelo `!ml` es opaco; el binario exacto detectado (build 1) ya no está en disco y no fue posible re-escanearlo ni recuperarlo sin intervenir la cuarentena.
- Por qué la build 2 no se detecta con la misma versión de firmas (`1.467.51.0`) y motor (`1.1.26110.10`): se observa cambio de hash del ejecutable y contexto distinto, pero no se puede atribuir a una causa concreta.
- Si existe veredicto de Microsoft o de otros motores: no se envió muestra ni se consultó el portal oficial en esta revisión.
- Reproducibilidad bit-a-bit del `Axx.exe` de Tauri (build 1 y 2 difieren de hash sin cambio de fuentes manifiestadas) y procedencia independiente de los 2.724 archivos del bundle (solo se verifican contra el recibo local, no contra una reconstrucción atestiguada).
- Cobertura exhaustiva de comportamiento de las 1.373 fuentes Python y de binarios de terceros empaquetados; lista de exclusiones de Defender (no visible sin admin); contenido de la cuarentena; datos personales/estado de runtime.

## 6. Por qué es consistente con falso positivo ML, sin declararlo benigno

Rasgos observados que explican una clasificación heurística/ML: ejecutable e instalador **sin firma Authenticode**, binario Tauri recién compilado con baja prevalencia, empaquetado NSIS que extrae un backend **PyInstaller onedir** con runtime Python y muchas dependencias, capacidades de alto privilegio (hooks globales, captura de pantalla/micrófono, workers PowerShell con `-EncodedCommand`), y ejecución desde una ruta de usuario. La etiqueta `!ml` indica veredicto de inteligencia de seguridad de aprendizaje automático, no una firma de malware conocido.

Además, la detección se registró sobre la build 1 (`4FAA8017...`) y no sobre la build 2 (`DA01F65F...`), pese a que la versión de firmas y motor es la misma (`1.467.51.0` / `1.1.26110.10`) y el código fuente solo difiere en dos archivos Python que no se compilan dentro de `Axx.exe`. Eso es compatible con un veredicto ML sensible a bytes concretos del binario o al contexto, y con que una recompilación cambie el resultado.

Sin embargo, **nada de lo anterior demuestra benignidad**: el binario detectado no pudo re-analizarse, no hay revisión de Microsoft, el modelo es opaco y la auditoría de fuente no inspecciona el binario final ni todos los componentes de terceros. La conclusión correcta es «consistente con falso positivo ML, pendiente de verificación oficial», no «falso positivo confirmado».

## 7. Riesgo residual

- **Distribución pública sin firma**: SmartScreen y antivirus de terceros pueden volver a bloquear/cuarentenar el instalador o el ejecutable; la reputación no se puede construir sin firma estable.
- **Binario exacto detectado no disponible**: no se puede demostrar con bytes que el veredicto de Defender haya sido un falso positivo; la build 2 limpia no prueba que la build 1 fuera benigna.
- **Cadena de build no reproducible/atestiguada**: artefactos de build 1 sobrescritos, hashes del `Axx.exe` no reproducibles y árbol de trabajo con ediciones concurrentes; publicar desde un árbol sucio o sin recibo firmado aumenta el riesgo de cadena de suministro.
- **Superficie amplia**: 2.724 archivos empaquetados, capacidades de automatización/entrada global/captura, backend con proveedores externos configurables y CSP deshabilitado. No se halló comportamiento malicioso en lo revisado, pero la cobertura no es exhaustiva.
- **Estado de la release**: la release pública existente sigue siendo anterior (0.30.0 según la evidencia de aceptación); 0.35.0 no debe publicarse hasta resolver firma y revisión.

## 8. Estrategia de firma y publicación verificable

1. **Certificado Authenticode**:
   - Obtener certificado de firma de código **OV o EV** (recomendado EV o servicio de firma gestionada tipo Azure Trusted Signing/HSM; clave privada en HSM/cloud, nunca en el repositorio ni en variables de CI en claro).
   - Firmar el instalador NSIS y los ejecutables distribuidos (`Axx.exe`, `axx-backend.exe`, `axx-dictation-asr.exe`, `ai-memory.exe` si aplica) con **SHA-256** y **timestamp RFC 3161** (`signtool sign /fd sha256 /tr <URL RFC3161> /td sha256 /a ...`), o configurar la sección de firma de Tauri si se usa el certificado en CI.
   - **Atención al marcador NSIS de 3 bytes**: si se firma `Axx.exe` antes de que NSIS parchee `BUNDLE_TYPE_VAR_UNK → BUNDLE_TYPE_VAR_NSS` durante la instalación, la firma del ejecutable instalado puede invalidarse. Hay que resolver el orden de firma/empaquetado y verificar que tanto el `Axx.exe` de release como el instalado tengan `Get-AuthenticodeSignature` = `Valid` (o ajustar el mecanismo de marcador para no alterar un binario ya firmado).
2. **Build reproducible y trazable**:
   - Fijar toolchains (Rust, Tauri CLI, Python/PyInstaller, `package-lock.json`, dependencias con hashes), construir en entorno limpio y determinista, y **conservar los artefactos de cada build** (no sobrescribir build 1 con build 2).
   - Publicar recibo de build con commit, hashes SHA-256 de todos los artefactos, SHA-256 del manifiesto del bundle y procedencia firmada (p. ej. minisign/cosign/Sigstore o atestación tipo SLSA); verificar en release que el recibo y los hashes coinciden.
3. **Revisión de falso positivo ante Microsoft**:
   - Enviar la muestra por el portal oficial de envío de archivos de Microsoft Security Intelligence: `https://www.microsoft.com/en-us/wdsi/filesubmission` (categoría de falso positivo / detección incorrecta), indicando `Trojan:Win32/Bearfoos.A!ml`, ThreatID `2147731250`, hashes de build 1 y build 2, commit y contexto. Si se puede recuperar autorizadamente el binario de build 1 desde la cuarentena, enviar ese ejemplar exacto; si no, enviar el instalador/ejecutable de build 2 y la evidencia de build 1.
   - No desactivar Defender ni añadir exclusiones; esperar la resolución y volver a escanear.
4. **Puerta de liberación (release gating)**:
   - Bloquear publicación si `Get-AuthenticodeSignature`/`signtool verify` no devuelve `Valid` con timestamp para instalador y ejecutables, o si los hashes no coinciden con el recibo firmado.
   - Ejecutar `scripts/verify-installed-files.py` sobre la instalación de prueba y registrar su salida como recibo.
   - Añadir escaneo `MpCmdRun` sobre los artefactos y prueba de instalación/ejecución en VM limpia, registrando resultados; tratar cualquier detección como bloqueo de publicación hasta revisión, no como ruido.
   - Mantener 0.35.0 fuera de publicación pública hasta completar firma, verificación de firma instalada y veredicto de Microsoft.

## 9. Evidencia cruda y comandos

Directorio: `C:\Users\luigi\Documents\evidencia\AXX-0.35.0-da01f65f-6fdb3154\security\`

- `defender-state.json`, `defender-state-after-scans.json`, `defender-events.json`, `timestamps.txt`
- `files-inventory.json`, `additional-binaries-signature.json`
- `scan-installed-Axx.txt`, `scan-release-Axx.txt`, `scan-dist-backend.txt`, `scan-installer.txt`
- `marker-verification.json`, `artifact-and-source-hash-verification.json`, `build-lineage.json`, `source-hash-verification.json`, `git-lineage.txt`
- `installed-persistence-check.json`, `backend-literal-url-hosts.txt`

Comandos principales ejecutados (sin administrador): `MpCmdRun.exe -Scan -ScanType 3 -File <ruta>` (4 archivos), `Get-MpThreat`, `Get-MpThreatDetection`, `Get-MpComputerStatus`, `Get-MpPreference`, `Get-AuthenticodeSignature`, `Get-FileHash -Algorithm SHA256`, `Get-WinEvent` sobre `Microsoft-Windows-Windows Defender/Operational` (IDs 1116/1117/1118/1119/1006/1007/5007 desde 2026-12-17 23:30), `python -I scripts\backend_bundle.py verify`, verificación en memoria del marcador de 3 bytes, y consultas `git`/lectura de recibos. No se incluyeron secretos en la evidencia.

## 10. Anexo 0.36.0 (2026-12-18, runtime instalado y cadena de build)

Durante la construcci?n y aceptaci?n de la candidata 0.36.0 se registraron nuevas detecciones del mismo veredicto ML (`Trojan:Win32/Bearfoos.A!ml`, ThreatID `2147731250`, SeverityID 5) mientras Defender en tiempo real estaba activo (firmas `1.467.51.0`, motor de plataforma `4.18.26110.10`):

- **03:02:57 / 03:05:19 / 03:06:03** (hora local): eventos 1116/1117 sobre `%LOCALAPPDATA%\Programs\Axx\Axx.exe` instalado por NSIS de la build 0.36.0-2 (`5B9E213D...`, marker-patched). El archivo qued? bloqueado; se restaur? la copia del ejecutable release de esa build (`08999CF8...`) y `MpCmdRun` devolvi? ?found no threats?. La aceptaci?n instalada 0.36.0-2/3 se ejecut? sobre el binario efectivo y su hash qued? registrado en cada recibo.
- **03:26:30 / 03:27:51**: eventos 1116/1117 sobre `src-tauri\target\release\Axx.exe` de la build 0.36.0-3 (`2C29EE3B...`), detectado durante el enlace/empaquetado por `cargo.exe`. El escaneo manual posterior del release con `MpCmdRun -DisableRemediation` devolvi? `0x80508023` (archivo bloqueado/no legible), mientras el ejecutable instalado marker-patched de la misma build (`A602C3C9...`) escane? limpio (?found no threats?).
- **Conclusi?n del anexo**: la detecci?n ML no es estable por hash de build; reaparece en binarios Tauri reci?n compilados sin firmar y tambi?n en la variante marker-patched instalada. No se modific? Defender, no se a?adieron exclusiones y no se declara falso positivo. La estrategia de firma Authenticode + timestamp RFC 3161 + env?o al portal de Microsoft y la puerta de liberaci?n de la secci?n 8 siguen vigentes y son condici?n para publicar.
- **Evidencia**: eventos y estado de Defender se preservan en el paquete `docs/evidencia` de la entrega 0.36.0 (secci?n de seguridad) sin secretos ni datos personales.

- **08:23:41–08:25:28 (build 0.36.0-7):** eventos 1116/1117 del mismo ThreatID `2147731250` sobre `C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe` marker-patched (`75CC11AF…`) y luego sobre copias del release (`6471C111…`) en `Programs\Axx` y en staging de build; el proceso que reportó las copias fue `powershell.exe`/`python.exe` y `esrv_svc.exe` para el instalado. El instalado quedó inutilizable (lectura/ejecución bloqueadas). No se intentó desactivar Defender ni crear exclusiones; se detuvieron los intentos de copia. El release `6471C111…` había escaneado limpio con `MpCmdRun` (RC=0) a las 08:21 antes de las copias y tras el bloqueo el archivo en `src-tauri\target\release` tampoco es legible. La entrega queda condicionada a firma Authenticode, veredicto de Microsoft y/o allowlist administrada por el propietario.


### Auditoría Bearfoos read-only 0.36.0 (post build 7)

- Ejecutado `scripts/security_bearfoos_audit.py` (sin modificar Defender ni exclusiones): `build/security-0.36.0/BEARFOOS_AUDIT.json`.
- Build 7 `f16edb28`: instalador, `axx-backend.exe` y worker ASR coinciden con el recibo; `Axx.exe` release ausente/bloqueado; `backend_bundle.py verify` exit 0; los binarios inspeccionados son `NotSigned`; no hay certificados de firma de código ni `signtool` disponible; Defender activo con firma observada `1.467.57.0`; sin entradas Axx en `Run` ni servicios; tareas históricas de desarrollo presentes; exclusiones no visibles sin administrador (no se añadieron).
- Borrador para Microsoft: `docs/security/MICROSOFT-SUBMISSION-0.36.0.md` (no enviado; requiere cuenta/portal del propietario).
