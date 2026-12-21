# Enviar AXX a Microsoft: guía de envío

Estado: `NOT_SUBMITTED`. El envío exige los archivos originales, que solo existen en el equipo del propietario, y su sesión en el portal. Detalle técnico: [expediente 0.37.0](DEFENDER-20261218-MICROSOFT-SUBMISSION.md) y [expediente de análisis](PRESENCE-MICROSOFT-SUBMISSION.md).

## Pasos

1. Abre <https://www.microsoft.com/en-us/wdsi/filesubmission> e inicia sesión con tu cuenta de Microsoft.
2. Elige **Software developer** como tipo de remitente.
3. Producto: **Microsoft Defender Antivirus**. Los nombres de los campos pueden variar.
4. Archivo: `C:\Users\luigi\Desktop\axx2-freefall-parity\build\security-20261218\samples\Axx-0.37.0-release.exe`.
5. Clasificación: elige la opción de detección **incorrecta** solo si esa es tu declaración como autor. El expediente pide el análisis y no afirma el resultado.
6. Nombre de la detección: `Trojan:Win32/Bearfoos.A!ml`. Versión de definiciones: `1.467.57.0`.
7. Pega el texto de abajo y envía.
8. Guarda el **Submission ID** y anótalo al final de este documento.

Comprueba antes el archivo; el resultado debe ser `83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212`:

```powershell
Get-FileHash "C:\Users\luigi\Desktop\axx2-freefall-parity\build\security-20261218\samples\Axx-0.37.0-release.exe"
```

No restaures nada de la cuarentena, no desactives Defender y no añadas exclusiones para enviarlo. El ZIP preparado incluye rutas y el nombre del equipo en sus informes; envíalo solo si Microsoft pide más material.

## Texto para pegar

> AXX is a Windows desktop assistant that I develop (Rust/Tauri, WebView2, NSIS installer, Python backend packaged with PyInstaller). Defender detected my own unsigned Axx.exe as Trojan:Win32/Bearfoos.A!ml (ThreatID 2147731250), security intelligence 1.467.57.0, on 2026-12-18. Please analyze it and correct the detection if it is wrong; if it is right, please tell me which behavior triggers it so I can remove it.
>
> Attached: Axx.exe 0.37.0 as built, SHA-256 83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212. The detected installed copy has SHA-256 D213F79DD84C13C3B23DC3530D46C0B94C5F7F0AE19EDB6A344B7BF1FCA56551. It differs only by the three-byte marker that the Tauri NSIS bundler writes (BUNDLE_TYPE_VAR_UNK to BUNDLE_TYPE_VAR_NSS). It was quarantined and I have not restored it.
>
> At the user's request the program sends keyboard and mouse input, identifies windows, captures the screen, uses the microphone for voice commands, runs its local backend on 127.0.0.1, and starts bundled helper processes. Starting with Windows and phone access through Tailscale are optional and controlled by the user. It installs no Windows service. Source: https://github.com/luigilaxmaster-coder/AXX, commit 3ed3cc2633d7a11e0a2a25bdd830d68960b6ad50.

## Qué resuelve y qué no

- Un veredicto favorable corrige la detección de esa muestra. Cada compilación nueva tiene otro hash y puede volver a ser evaluada.
- El aviso azul «Windows protegió su PC» es SmartScreen, no Defender: depende de la firma y la reputación del archivo, y este envío no lo elimina.
- La medida duradera es firmar AXX con un certificado Authenticode. Requiere identidad verificada y un gasto que decide el propietario.

## Registro

| Fecha | Submission ID | Muestra | Respuesta |
| --- | --- | --- | --- |
| Pendiente | | | |
