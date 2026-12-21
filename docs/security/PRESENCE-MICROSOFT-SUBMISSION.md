# Expediente para Microsoft Security Intelligence

Fecha de elaboración 2026-12-18. Estado `NOT_SUBMITTED`; veredicto `UNRESOLVED`. Este documento no contiene ninguna respuesta de Microsoft.

- [Portal de envío](https://www.microsoft.com/en-us/wdsi/filesubmission)
- [Tratamiento oficial de falsos positivos y negativos](https://learn.microsoft.com/en-us/defender-endpoint/defender-endpoint-false-positives-negatives)
- [Consulta de detecciones con Get-MpThreatDetection](https://learn.microsoft.com/en-us/powershell/module/defender/get-mpthreatdetection)

## 1. Detección

| Campo | Valor |
| --- | --- |
| Nombre de la amenaza | `Trojan:Win32/Bearfoos.A!ml` |
| ThreatID | `2147731250` |
| Familia de producto | AXX, asistente de escritorio Windows (Rust/Tauri, WebView2, instalador NSIS, backend Python con PyInstaller) |
| Versiones afectadas | 0.35.0 y 0.36.0 (ejecutables nativos sin firma Authenticode) |
| Firmas de Defender durante las detecciones | `1.467.57.0` |
| Protección en tiempo real | Activada durante todo el incidente |

No se afirma que sea un falso positivo ni que el archivo sea malicioso: se solicita el análisis de Microsoft.

### Historial de detecciones

Diez detecciones el 2026-12-18 (hora local, UTC−4). Todas con acción de remediación completada (`ActionSuccess=True`). Defender informa `IsActive=False` y, para la amenaza, `DidThreatExecute=True`. No se restauró la cuarentena.

| Hora | Proceso que accedió al archivo | Recurso |
| --- | --- | --- |
| 00:18:39 | `python.exe` | `Axx.exe`, accesos directos |
| 00:19:02 | `python.exe` | `Axx.exe` |
| 00:20:04 | `esrv_svc.exe` (Intel System Usage Report) | `Axx_0.35.0_x64-setup.exe` |
| 03:02:56 | `esrv_svc.exe` | `Axx.exe` |
| 03:05:19 | `esrv_svc.exe` | `Axx.exe`, accesos directos |
| 03:26:30 | `cargo.exe` | `Axx.exe` |
| 08:23:41 | `esrv_svc.exe` | `Axx.exe` (build 7 instalado) |
| 08:24:03 | `powershell.exe` | `Axx.exe` |
| 08:24:49 | `powershell.exe` | `Axx-runtime.exe` |
| 08:25:19 | `powershell.exe` | `Axx.exe` |

`esrv_svc.exe` es el servicio de telemetría de Intel que lee archivos ejecutables recién creados. Su aparición como «proceso» de la detección no indica que ese servicio sea el origen.

### Muestras históricas detectadas (bytes no disponibles)

| Artefacto | SHA-256 | Estado |
| --- | --- | --- |
| Instalador NSIS 0.36.0 build 7 | `F2064D7A22C240C8A6B8A04C2B53B1C8669A548CFDB26DB9724F196D9F2C38F0` | No comprobado por bytes; el archivo fue remediado |
| `Axx.exe` de release, build 7 | `6471C111901C423040806D880062A48E1171DAFF8596C34B5847522815E8357B` | Remediado |
| `Axx.exe` instalado por NSIS, build 7 | `75CC11AF9A2135046BA444C9B0CA7CD844D67AEFD2DA4CF2A18D504124776859` | Remediado |
| Backend Python empaquetado, build 7 | `FF55A86E3B44D25D7AFEE031CFE70CA7BBC5E17CAD8E0BCBAAEBFECE35379469` | Legible y con hash verificado; no es el ejecutable detectado |

Estas muestras no están disponibles: no se restauró la cuarentena ni se reconstruyó para obtener un hash distinto. Si Microsoft las necesita, la recuperación de cuarentena es una decisión del propietario del equipo.

## 2. Muestras disponibles de la candidata 0.37.0

Compiladas desde el código fuente confirmado `18f4baae4777cbb2bf7bebaef3f551b47ad0b7cd` (árbol limpio verificado al inicio y al final de la compilación, recibo en `build/release-0.37.0-analysis-1/build-result.json`, campo `analysis_only=true`). **Ninguno de estos archivos se ha ejecutado ni instalado.** Fueron construidos únicamente para análisis de seguridad.

| Artefacto | Tamaño | SHA-256 |
| --- | --- | --- |
| `Axx.exe` (ejecutable nativo de escritorio) | 18 197 504 bytes | `D297510C0CB25D6C4D6C0ADA1A9FD270CCB7D75C8183743A064F6EF750DD1B66` |
| `axx-backend.exe` (backend Python empaquetado, PyInstaller onedir) | 47 847 951 bytes | `94A7701CAA09A20FFC7A9475B2545DE8A8FC827E35AD290EA805D296FB28D4DE` |
| `axx-dictation-asr.exe` (worker local de transcripción) | 3 707 392 bytes | `FFA241EAB3E69EEC841EB8F25749BAA4F33494610862AC61BAFC20EB32C75E21` |
| `Axx_0.37.0_x64-setup.exe` (instalador NSIS) | 577 460 543 bytes | `E1F192AFE7C15D53EEE10E8B54CF8A3D093D5182DE445D8161F6017BC60F151E` |

Ubicación local del propietario: `C:\Users\luigi\.codex\worktrees\presence-independent-audit\axx2\`. Recibos: `build\release-0.37.0-analysis-1\`. Los archivos de este directorio `build\` no se publican en Git.

### Análisis de Defender sobre la candidata

| Artefacto | Resultado de `MpCmdRun -Scan -ScanType 3` |
| --- | --- |
| Los cuatro archivos, uno por uno | Código de salida 0 (sin amenazas) |
| Carpeta `src-tauri\target\release` completa (análisis personalizado real, 136,8 s) | Código de salida 0 (sin amenazas) |

- Los análisis por archivo se ejecutaron con `-DisableRemediation`, que informa sin poner en cuarentena; no se cambió ninguna preferencia de Defender ni se añadió ninguna exclusión.
- Los análisis por archivo terminaron en menos de un segundo, lo que encaja con veredictos ya asignados por la protección en tiempo real al crearse los archivos; el análisis de carpeta es la prueba de un análisis completo.
- Tras la compilación y los análisis, Defender no registra detecciones nuevas: diez detecciones históricas, ninguna activa, y los cuatro archivos siguen presentes con su hash original.
- Este resultado no es un veredicto de Microsoft y no resuelve las detecciones históricas.

## 3. Texto preparado para el caso (inglés)

> AXX is a Windows desktop assistant built with Rust/Tauri, WebView2, an NSIS installer and a Python backend packaged with PyInstaller. Microsoft Defender has repeatedly detected Trojan:Win32/Bearfoos.A!ml (ThreatID 2147731250) on our unsigned native Axx.exe built from our own source. Please review whether the detected artifacts contain malicious behavior or were incorrectly classified. We are not asserting a false positive.
>
> Defender real-time protection stayed enabled throughout. Ten detections were recorded on 2026-12-18 by signatures 1.467.57.0; Get-MpThreat reports IsActive=false and DidThreatExecute=true. The originally detected executables were remediated by Defender and are not available to us; we did not restore quarantine or alter Defender settings, exclusions or samples.
>
> For analysis we built a new candidate from a clean source commit without executing or installing it. All four artifacts are unsigned. Their SHA-256 values and the Defender scan results are listed below. A full custom Defender scan of the build output reported no threats, which we understand not to be a Microsoft determination.
>
> The native executable legitimately performs desktop automation on behalf of the user: synthetic keyboard and mouse input, window focus and identification, screen and region capture, optional microphone sessions for voice commands, local HTTP and WebSocket servers bound to 127.0.0.1, and local sidecar processes started and stopped by the backend. The application is not signed with Authenticode.
>
> Candidate source commit: 18f4baae4777cbb2bf7bebaef3f551b47ad0b7cd
> - Axx.exe (desktop executable, 18,197,504 bytes): D297510C0CB25D6C4D6C0ADA1A9FD270CCB7D75C8183743A064F6EF750DD1B66
> - axx-backend.exe (packaged Python backend, 47,847,951 bytes): 94A7701CAA09A20FFC7A9475B2545DE8A8FC827E35AD290EA805D296FB28D4DE
> - axx-dictation-asr.exe (local transcription worker, 3,707,392 bytes): FFA241EAB3E69EEC841EB8F25749BAA4F33494610862AC61BAFC20EB32C75E21
> - Axx_0.37.0_x64-setup.exe (installer, 577,460,543 bytes): E1F192AFE7C15D53EEE10E8B54CF8A3D093D5182DE445D8161F6017BC60F151E
>
> Please let us know if you need the installer, the source repository or any additional file.

## 4. Procedencia de la candidata

| Capa | Resultado |
| --- | --- |
| npm de escritorio | 44 paquetes, todos resueltos desde registry.npmjs.org con integridad SHA-512 |
| npm de Companion | 98 paquetes, todos desde registry.npmjs.org |
| Cargo de escritorio | 434 paquetes desde crates.io con checksum del lockfile y el paquete local `axx`; compilación con `--locked` |
| Cargo del worker de dictado | 20 paquetes desde crates.io con checksum y el paquete local; compilación con `--locked` |
| Python del entorno de compilación | 283 paquetes instalados desde PyPI; 74 se distribuyen dentro del backend empaquetado y 209 son herramientas de compilación |
| Archivos Python distribuidos | 1694 archivos dentro del paquete backend, todos idénticos por bytes a los paquetes instalados |
| `ai-memory.exe` | SHA-256 `C2BA1391A763E3D68E2B1CB10677F428934D1F54DDF066103C6A9DBEA372DC11`, coincide con `resources/dependency-manifest.json` (dependencia externa v3.1.1) |
| Firmas | Ningún artefacto está firmado; no se compró ni configuró ningún certificado |

El SBOM CycloneDX y el manifiesto de integridad se generan con `python scripts/build_integrity_manifest.py`. Copia de esta candidata: `build/security-0.37.0/sbom.cyclonedx.json` e `INTEGRITY.json`.

Observaciones de empaquetado (no son indicios de comportamiento malicioso): el backend incluye `coverage/tracer`, una herramienta de pruebas, y archivos de `jaxlib`; `opencv-python` y `opencv-python-headless` aportan los mismos archivos `cv2`.

## 5. Procesos y persistencia observados (solo lectura)

- No hay servicios de Windows ni claves `Run` de AXX.
- Existen tres tareas programadas de desarrollo creadas por herramientas de agentes, ninguna por el instalador: `AXX-Build-02318` y `AXX-OMNIS-Stage-DE` (estado Ready) y `AXX-Engineering-Supervisor` (deshabilitada). PowerShell no muestra disparadores para ninguna. No se modificaron.
- Nueve procesos `ai-memory.exe` quedaron huérfanos de ejecuciones anteriores del backend; su ejecutable coincide con el hash del manifiesto. No se terminaron. El defecto de ciclo de vida que los origina está corregido en el código fuente (`cca8340e`), no en esta candidata.

## 6. Lo que falta

1. Enviar el caso desde la cuenta del propietario y conservar el identificador de envío.
2. Adjuntar `Axx.exe` (18 MB) y, si el portal lo admite, el instalador. Antes de adjuntar registros, quitar rutas locales, identificadores y direcciones.
3. Registrar la respuesta oficial y la fecha en este documento.
4. La instalación, la activación del perfil P6 y la aceptación instalada quedan condicionadas a esa respuesta.

### Autorización posterior del propietario — 21 de diciembre de 2026

Para la recuperación funcional actual, el propietario autorizó expresamente:
«Autorizar las pruebas nativas y la instalación sin esperar el dictamen».
Se mantienen Defender activo, verificación de hashes, análisis de los artefactos
finales y conservación de datos, preferencias, conexiones y credenciales. Esta
decisión permite continuar la entrega Windows y su aceptación nativa; no es
un veredicto de Microsoft, no resuelve el estado `UNRESOLVED` y no autoriza
exclusiones del antivirus, evasión, limpieza de datos ni cambios de permisos.
