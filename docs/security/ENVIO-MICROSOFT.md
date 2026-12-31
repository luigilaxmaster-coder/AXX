# Enviar AXX a Microsoft: guía de envío

Estado: muestra 0.37.0 `SUBMITTED` el 21-12-2026, en análisis (ver registro). La 0.37.2 no se ha enviado. El envío lo haces tú con tu cuenta de Microsoft; nadie más puede ni debe hacerlo. Por qué ocurre la detección: [DEFENDER-SMARTSCREEN-ANALISIS](DEFENDER-SMARTSCREEN-ANALISIS.md). Expedientes previos: [0.37.0](DEFENDER-20261218-MICROSOFT-SUBMISSION.md), [0.36.0](MICROSOFT-SUBMISSION-0.36.0.md).

## Qué enviar

- **Si Defender detecta la versión nueva** (0.37.2 o posterior): genera su paquete con el script de abajo y envía su `Axx.exe`.
- **Si la versión nueva no se detecta**: no hay nada que pedir para ella. Puedes enviar igualmente la muestra 0.37.0 que sigue en tu equipo (sección final).
- **SmartScreen**: no se envía. Microsoft dice que en equipos de consumo no existe ese trámite y que la reputación se acumula con el tiempo y con la firma.

Una muestra por envío. El portal admite hasta **50 MB** por archivo: `Axx.exe` (unos 18 MB) y `axx-backend.exe` (unos 48 MB) caben; el instalador (unos 580 MB) y `ai-memory.exe` (58 MB) no. Envía primero `Axx.exe`, que es el archivo detectado.

## 1. Preparar el paquete (en tu PC, solo lectura)

Desde la copia de la rama donde se compiló la candidata:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\security\prepare-microsoft-submission.ps1
```

El script toma el `build\pc-*\build-result.json` más reciente, comprueba cada archivo contra su recibo, copia las muestras que caben en `build\microsoft-submission\<versión>-<commit>\samples\` y vuelve a calcular sus hashes. No cambia Defender ni sube nada. Termina con `PASS` (código 0) o `PARTIAL` (código 2, falta alguna muestra; mira `MANIFEST.json`).

En esa carpeta quedan:

- `FORM-VALUES-es.txt`: lo que va en cada campo.
- `SUBMISSION-TEXT-en.txt`: el texto para pegar.
- `SHA256SUMS.txt` y `MANIFEST.json`: hashes, firmas, estado de Defender y detecciones, con tu usuario, rutas y nombre del equipo sustituidos.

Comprueba el archivo justo antes de subirlo; el hash debe coincidir con `SHA256SUMS.txt`:

```powershell
Get-FileHash "build\microsoft-submission\<versión>-<commit>\samples\Axx-<versión>.exe"
```

## 2. Enviar con tu sesión

1. Abre <https://www.microsoft.com/en-us/wdsi/filesubmission> y pulsa **Sign in** con tu cuenta de Microsoft. Es opcional para el portal, pero sin sesión no podrás seguir el caso ni recibir el formulario de disputa.
2. Tipo de remitente: **Software developer**.
3. Producto: **Microsoft Defender Antivirus (Windows 10 and Windows 11)**.
4. Rellena los campos con asterisco con `FORM-VALUES-es.txt`. Si pide organización afectada y número de equipos, pon `AXX` y `1`.
5. Archivo: `samples\Axx-<versión>.exe` de la carpeta del paquete. Nunca uno de la cuarentena.
6. Nombre de la detección y versión de definiciones: las de `FORM-VALUES-es.txt`.
7. Qué crees que es el archivo: elige la opción de archivo limpio detectado por error solo si esa es tu declaración como autor. El texto pide el análisis y no afirma el resultado.
8. Prioridad: **Low** o **Medium**. **High** es para emergencias.
9. Información adicional: pega `SUBMISSION-TEXT-en.txt`.
10. Resuelve la verificación humana y lee las condiciones de datos; aceptarlas es decisión tuya.
11. Envía y apunta el **Submission ID** en el registro de abajo.

Sigue el caso en <https://www.microsoft.com/wdsi/submissionhistory>: pasa de *Submitted* a *In progress* y a *Closed*. Si no estás de acuerdo con el resultado final, usa el formulario de contacto para desarrolladores que aparece con el resultado.

Si el navegador no deja adjuntar el archivo, el portal acepta ZIP cifrado con la contraseña `infected`. Créalo solo a partir de la copia de `samples\` que el script verificó.

## 3. Después

- Copia la carpeta `repo-evidence\` del paquete a `evidence/security/microsoft-<versión>-<commit>/` y súbela al repositorio. No contiene ejecutables ni datos personales; revísala antes igualmente.
- Anota el veredicto en el registro. Uno favorable corrige esa muestra; cada compilación nueva tiene otro hash y puede volver a evaluarse.

No restaures nada de la cuarentena, no desactives ni pauses Defender, SENTINEL, Guardian, SmartScreen o Smart App Control, no añadas exclusiones y no quites la marca de descarga de ningún archivo.

## Muestra 0.37.0 pendiente

La muestra detectada el 18-12-2026 sigue preparada. Mismos pasos de la sección 2, con estos valores:

- Archivo: `C:\Users\luigi\Desktop\axx2-freefall-parity\build\security-20261218\samples\Axx-0.37.0-release.exe`, SHA-256 `83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212`.
- Detección: `Trojan:Win32/Bearfoos.A!ml`. Definiciones: `1.467.57.0`.
- Texto para pegar:

> AXX is a Windows desktop assistant that I develop (Rust/Tauri, WebView2, NSIS installer, Python backend packaged with PyInstaller). Defender detected my own unsigned Axx.exe as Trojan:Win32/Bearfoos.A!ml (ThreatID 2147731250), security intelligence 1.467.57.0, on 2026-12-18. Please analyze it and correct the detection if it is wrong; if it is right, please tell me which behavior triggers it so I can remove it.
>
> Attached: Axx.exe 0.37.0 as built, SHA-256 83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212. The detected installed copy has SHA-256 D213F79DD84C13C3B23DC3530D46C0B94C5F7F0AE19EDB6A344B7BF1FCA56551. It differs only by the three-byte marker that the Tauri NSIS bundler writes (BUNDLE_TYPE_VAR_UNK to BUNDLE_TYPE_VAR_NSS). It was quarantined and I have not restored it.
>
> At the user's request the program sends keyboard and mouse input, identifies windows, captures the screen, uses the microphone for voice commands, runs its local backend on 127.0.0.1, and starts bundled helper processes. Starting with Windows and phone access through Tailscale are optional and controlled by the user. It installs no Windows service. Source: https://github.com/luigilaxmaster-coder/AXX, commit 3ed3cc2633d7a11e0a2a25bdd830d68960b6ad50.

El ZIP preparado aquella vez incluye rutas y el nombre del equipo en sus informes; envíalo solo si Microsoft pide más material.

## Firma

La medida duradera para que cada versión no empiece de cero es firmar siempre con la misma identidad. Opciones y costes: [FIRMA-DE-CODIGO-OPCIONES](FIRMA-DE-CODIGO-OPCIONES.md).

## Registro

| Fecha | Submission ID | Muestra | Respuesta |
| --- | --- | --- | --- |
| 2026-12-21 17:06 (UTC-04:00) | `5675f4a2-9074-4a2c-b91d-5ddcd35a59a1` | `Axx-0.37.0-release.exe`, SHA-256 `83C3F29D…`; opinión declarada: detección incorrecta | En curso (*In progress*), sin comentario del analista |
