# Por qué Defender y SmartScreen marcan AXX

Estado: análisis desde el repositorio y los expedientes existentes, 21-12-2026. Microsoft no ha revisado ninguna muestra (`microsoft_review = NOT_SUBMITTED`). Este documento no afirma que la detección sea un falso positivo.

## Dos controles distintos

| Control | Qué hace | Cómo afecta a AXX |
| --- | --- | --- |
| Microsoft Defender Antivirus | Analiza archivos y procesos en tiempo real. | Puso en cuarentena `Axx.exe` instalado como `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) en compilaciones 0.35, 0.36.0 y 0.37.0. |
| Microsoft Defender SmartScreen | Comprueba la reputación de archivos **descargados** por hash y por certificado del editor. | Muestra «Windows protegió su PC» ante un instalador sin firma descargado. Microsoft indica que no es el antivirus y que no hay mecanismo para pedir revisión de reputación en equipos de consumo. |
| Smart App Control (Windows 11) | Si está en modo activado, bloquea ejecutables sin firma y sin reputación, descargados o no. | Puede bloquear una compilación local sin firma. El script de evidencias registra su estado sin cambiarlo. |

Inferencia: una compilación hecha en el propio PC no lleva la marca de descarga, así que SmartScreen no la comprueba al ejecutarla. El script anota en `has_download_mark` si cada archivo la tiene.

## Hechos observados

| Hecho | Fuente |
| --- | --- |
| La detección recae en el host `Axx.exe`. En 0.37.0, `axx-backend.exe`, `axx-dictation-asr.exe` y `ai-memory.exe` quedaron en disco con los hashes del recibo. | [DEFENDER-20261218-MICROSOFT-SUBMISSION](DEFENDER-20261218-MICROSOFT-SUBMISSION.md), secciones 3 y 6 |
| El veredicto cambió entre compilaciones del mismo código fuente. | [MICROSOFT-SUBMISSION-0.36.0](MICROSOFT-SUBMISSION-0.36.0.md) |
| En 0.37.0 la copia de release (`83C3F29D…`) se leía sin problema y la copia equivalente a la instalada (`D213F79D…`) se bloqueó al leerla, con detección de tipo «Fast path». Solo difieren en tres bytes del marcador NSIS de Tauri. | Expediente 0.37.0, sección 4 |
| Ningún ejecutable está firmado y no hay certificado de firma configurado. | Expedientes 0.36.0 y 0.37.0 |
| Los metadatos de versión son mínimos: `CompanyName = axx`, sin copyright ni descripción. `src-tauri/tauri.conf.json` no define `publisher`, `copyright` ni `shortDescription`. | Expediente 0.37.0, tabla 2; `src-tauri/tauri.conf.json` |
| Cada compilación produce un hash nuevo que nadie más ha ejecutado. | `build-result.json` de cada versión |

## Rasgos del código que un clasificador puede pesar

Todos son funciones reales y pedidas por el usuario. La combinación se parece a la de programas espía, y eso explica la sospecha mejor que cualquier rasgo aislado. Es una inferencia: Microsoft no publica qué rasgos usa su modelo, y su documentación de nombres solo dice que un sufijo que empieza por `!` es un indicador interno.

- Ganchos globales de teclado y ratón: `SetWindowsHookExW(WH_KEYBOARD_LL…)` y `WH_MOUSE_LL` en `src-tauri/src/lib.rs` (línea 1417) y en `backend/mobile/windows_input.py`.
- Entrada sintética: `SendInput` en `backend/actions/desktop_input.py`, `backend/workspaces/manager.py` y `backend/workspaces/focus_guard.py`.
- PowerShell con `-EncodedCommand` en siete módulos: `backend/demonstration.py`, `backend/actions/uia_resident_pool.py`, `backend/actions/windows_automation.py`, `backend/actions/desktop.py`, `backend/connect/subscriptions.py`, `backend/speech/windows_tts.py` y su prueba.
- Captura de pantalla, micrófono y dictado.
- Un proceso hijo empaquetado con PyInstaller (`axx-backend.exe`, consola, sin UPX según `axx-backend.spec`).
- Servidor local en `127.0.0.1`, archivos cifrados con DPAPI en `%LOCALAPPDATA%\Axx`.
- Sin firma, sin editor identificado y con prevalencia cero.

## Lo que no se puede concluir

- Qué rasgo concreto dispara `Bearfoos.A!ml`.
- Que la detección sea errónea. Solo el análisis de Microsoft lo decide.
- Que el marcador de tres bytes sea la causa. Es un dato reproducible que se ofrece a Microsoft, no un diagnóstico.

## Qué reduce el riesgo sin evadir nada

1. Enviar a Microsoft cada versión detectada, como dice [ENVIO-MICROSOFT](ENVIO-MICROSOFT.md). Un veredicto corrige esa muestra; cada compilación nueva tiene otro hash.
2. Firmar siempre con la misma identidad. Microsoft dice que la firma coherente con un certificado de una autoridad de confianza ayuda a sus analistas a identificar el origen y aplicar lo ya aprendido. Opciones y costes: [FIRMA-DE-CODIGO-OPCIONES](FIRMA-DE-CODIGO-OPCIONES.md).
3. Completar los metadatos de versión (`publisher`, `copyright`, `shortDescription` en `src-tauri/tauri.conf.json`). Es un cambio de configuración de la aplicación y queda fuera de este encargo; lo decide el hilo principal con el propietario.
4. Estudiar si los módulos que usan `-EncodedCommand` pueden pasar sus scripts como archivos empaquetados con `-File`. Es un cambio de código con pruebas propias; no se ha medido su efecto en Defender.

Quedan descartados: desactivar o pausar Defender, SENTINEL, Guardian, SmartScreen o Smart App Control; exclusiones; restaurar desde la cuarentena; quitar la marca de descarga; ofuscar, comprimir o cambiar bytes para cambiar el veredicto.

## Fuentes oficiales consultadas (21-12-2026)

- [Software developer FAQ, Microsoft Defender XDR](https://learn.microsoft.com/en-us/defender-xdr/developer-faq)
- [Submission guide](https://learn.microsoft.com/defender-xdr/submission-guide)
- [SmartScreen reputation for Windows app developers](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) (actualizada el 06-05-2026)
- [Malware naming](https://learn.microsoft.com/en-us/defender-xdr/malware-naming)
