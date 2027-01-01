# Handoff para OpenCode: evidencias para Microsoft

Objetivo: en el PC Windows del propietario, generar el paquete de evidencias de la candidata compilada y devolver al repositorio la parte sin binarios. El envío a Microsoft lo hace el propietario; OpenCode no envía nada, no inicia sesión en el portal y no acepta condiciones.

Límites: no desactives ni pauses Defender, SENTINEL, Guardian, SmartScreen ni Smart App Control; no añadas exclusiones; no restaures la cuarentena; no quites marcas de descarga; no subas muestras a ningún sitio. Commits con la identidad Git del propietario, sin `Co-authored-by` ni atribución a IA.

## 1. Recuperar y verificar

```powershell
git fetch origin claude/project-thread-a9q3kq
git switch --detach origin/claude/project-thread-a9q3kq   # o la rama de recuperación, si ya se fusionó
git status --porcelain            # debe salir vacío
git rev-parse HEAD
python -m unittest discover -s scripts -p test_microsoft_submission_pack.py -v
python -m unittest discover -s scripts -p test_windows_security_preflight.py -v
```

En Windows las pruebas funcionales se ejecutan con sustitutos inertes de los cmdlets de Defender; no leen ni cambian el Defender real. Todas deben pasar. Si alguna falla, para y devuelve la salida.

## 2. Generar el paquete

Requiere una candidata ya compilada por `scripts\actualizar-mi-pc.ps1` (crea `build\pc-<versión>-<commit>\build-result.json`).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\security\prepare-microsoft-submission.ps1
$LASTEXITCODE
```

- `0` = `PASS`: todos los artefactos coinciden con su recibo y las muestras que caben en 50 MB están copiadas y verificadas.
- `2` = `PARTIAL`: falta alguna; `MANIFEST.json` dice cuál y por qué (`MISSING`, `UNREADABLE`, `COPY_BLOCKED`, `RECEIPT_MISMATCH`). Si Defender bloqueó un archivo, eso es evidencia: no lo sortees.
- `1` = error del script: devuelve la salida completa.

Solo con permiso expreso del propietario: `-IncludeInstalledHost` añade una copia del `Axx.exe` instalado. Leerlo puede provocar una detección nueva.

## 3. Devolver resultados

```powershell
$pack = Get-ChildItem build\microsoft-submission -Directory | Sort-Object LastWriteTime | Select-Object -Last 1
$dest = "evidence\security\microsoft-$($pack.Name)"
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item "$($pack.FullName)\repo-evidence\*" $dest
git add $dest
git commit -m "evidence(security): Microsoft submission pack for $($pack.Name)"
git push origin HEAD:claude/project-thread-a9q3kq
```

Antes del commit, abre `MANIFEST.json` y confirma que no aparecen tu usuario, el nombre del equipo ni rutas personales; el script los sustituye por `<user>`, `<pc>`, `%LOCALAPPDATA%`, `%USERPROFILE%` y `<repo>`. Nunca añadas `samples\` ni ningún `.exe` (`.gitignore` ya los excluye).

## 4. Avisar al propietario

Dile la carpeta del paquete, el resultado (`PASS` o `PARTIAL`) y si hay una detección de AXX registrada. Los pasos del envío están en [ENVIO-MICROSOFT](ENVIO-MICROSOFT.md), sección 2.
