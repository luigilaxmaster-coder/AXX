# Expediente preparado para Microsoft Security Intelligence

Fecha de observación 2026-12-18. Estado `NOT_SUBMITTED`, veredicto `UNRESOLVED`.

El portal oficial permite seleccionar Software developer y solicitar análisis de una detección. Microsoft recomienda aportar los archivos específicos afectados. El expediente contiene información para esa revisión y no constituye una respuesta de Microsoft.

- [Portal de envío](https://www.microsoft.com/en-us/wdsi/filesubmission)
- [Tratamiento oficial de falsos positivos y negativos](https://learn.microsoft.com/en-us/defender-endpoint/defender-endpoint-false-positives-negatives)
- [Consulta de detecciones históricas](https://learn.microsoft.com/en-us/powershell/module/defender/get-mpthreatdetection)

## Texto preparado para el caso

AXX is a Windows desktop assistant built with Rust/Tauri, WebView2, an NSIS installer and a Python backend. Microsoft Defender has repeatedly detected Trojan:Win32/Bearfoos.A!ml, ThreatID 2147731250, on the native Axx.exe built from our repository. Please investigate whether the detected artifacts contain malicious behavior or were incorrectly classified. We have no confirmed false-positive determination.

Defender real-time protection remains enabled. Ten historical detections were collected on 2026-12-18. Get-MpThreat reports IsActive=false and DidThreatExecute=true. The exact quarantined native executables are currently unavailable to our read-only investigation. We have neither restored them nor modified samples to obtain a different verdict. Existing historical clean scans do not resolve subsequent detections.

The latest historical build receipt identifies source f16edb28538cd48bc04d1ea9fbb917e0f80e8e78, version 0.36.0, build release-0.36.0-7. Expected hashes from that receipt and the installation evidence follow.

| Artifact | SHA-256 | Evidence limitation |
| --- | --- | --- |
| NSIS installer | F2064D7A22C240C8A6B8A04C2B53B1C8669A548CFDB26DB9724F196D9F2C38F0 | Historical receipt, verify original bytes before attaching |
| Release Axx.exe | 6471C111901C423040806D880062A48E1171DAFF8596C34B5847522815E8357B | Currently unavailable |
| NSIS-installed Axx.exe | 75CC11AF9A2135046BA444C9B0CA7CD844D67AEFD2DA4CF2A18D504124776859 | Historical installation receipt, currently unavailable |
| Installed Python backend | FF55A86E3B44D25D7AFEE031CFE70CA7BBC5E17CAD8E0BCBAAEBFECE35379469 | Independently readable and hashed, not equivalent to the detected native EXE |

The native executable supports authorized desktop automation, capture, microphone sessions, local sidecar processes and configurable cloud providers. These capabilities require security review. Their presence and the absence of an Authenticode signature do not establish the cause of the detection.

## Evidencia conservada

`build/security-incident-independent/` contiene respuestas de Defender, eventos, identidades de archivos, recibos de build, procesos y conexiones con sumas SHA-256. Son datos privados. Los eventos incluyen rutas, identificadores locales y direcciones. Deben sanearse antes de adjuntar información al portal.

La recolección puede repetirse con `scripts/collect-presence-security.ps1`, usando otra carpeta de salida. El script no lanza muestras ni altera el antivirus. La ausencia de amenazas activas y la finalización del análisis rápido no son una resolución de este caso.

## Cierre del expediente

Faltan una muestra original accesible por un mecanismo autorizado, el identificador de envío y la respuesta oficial. No se ha comprado ni configurado un certificado. Si se adopta firma de código, verificar la firma del ejecutable efectivamente instalado y el orden de parcheo del marcador NSIS. La firma tampoco sustituye el análisis del incidente.

La nueva aceptación instalada, OMEGA IV/V, Orbit y publicación permanecen pendientes hasta resolver el incidente. Conservar las evidencias históricas y los datos del usuario durante la recuperación.
