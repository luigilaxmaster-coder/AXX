# PROJECT RESONANCE · handoff para Windows (OpenCode)

Rama: `claude/project-thread-8f3j37` (PR borrador hacia `claude/axx-project-restore-u6yrr5`).
Alcance: identidad sonora. No cambia versión, proveedores, AX Connect ni instaladores.
Distribución: solo para la PC del propietario. No publicar nada.

## Qué cambió

| Pieza | Archivo | Estado |
|---|---|---|
| Síntesis modal estéreo, 4 paletas, 37 señales en una tonalidad común | `1.AXX/scripts/axx-resonance.js` | Implementado y probado en Node |
| AudioManager: paleta, caché LRU (48), pre-calentado en reposo, libera el dispositivo de audio tras 30 s de silencio | `1.AXX/Axx.html` (clase `AudioManager`) | Implementado y probado en Node con un AudioContext falso |
| Preset "Identidad sonora" en Sonido (Design Studio), guardado en `companion.prefs.soundPalette` | `1.AXX/Axx.html` | Implementado; falta revisión visual y escucha |
| Notch usa el motor central (antes ignoraba consentimiento, silencio y captura) | `1.AXX/scripts/notch/notch-ui.js` | Implementado; falta prueba nativa |
| Eventos reales conectados | LIVE (`axx-live-started/stopped`), transferencia verificada, Space confirmado, presencia de Acts, Magic Pen (abrir, salir, respuesta), reconexión de red, ocultar avatar | Implementado; falta prueba nativa |
| Dive | Señales `dive-in`/`dive-out` al cambiar la clase `axx-dive-active` que ya pone `live/dive.js`; la señal de LIVE no se repite al entrar por Dive | Implementado; falta prueba nativa |
| Contrato para otros módulos | `window.dispatchEvent(new CustomEvent('axx-sound-cue', {detail: {event: 'space-enter'}}))` | Disponible |

Eventos y señales: `activate→call`, `deactivate→sleep`, `notch-open/close`, `pen-open/close/result`,
`live-start/end`, `dive-in/out`, `space-enter`, `act-start/done`, `task-start→processing`,
`task-done→success`, `confirm`, `error`, `notification`, `interaction→click`, `reconnect`,
`transfer-complete`. Lista completa en `CUES` y `ALIASES` de `axx-resonance.js`.

## Pasos en la PC (PowerShell, desde la raíz del repositorio)

```powershell
git fetch origin claude/project-thread-8f3j37
git switch claude/project-thread-8f3j37
git status --short                     # debe estar limpio
node 1.AXX/scripts/test-resonance.cjs  # 12 comprobaciones, exit 0
node scripts/restore/test-dive.cjs
node 1.AXX/scripts/test-static-assets.cjs
$env:AXX_TEST_CHROMIUM = "<ruta a chrome.exe o msedge.exe>"
node 1.AXX/scripts/test-sound-runtime.cjs   # Web Audio real; incluye la comprobación nueva de paleta
node 1.AXX/scripts/render-resonance-wavs.cjs # escribe build/resonance-wavs/<paleta>/*.wav
```

Guardar las salidas en `evidence/restore/resonance/` (solo texto y `manifest.json`; los WAV
se regeneran y no hace falta subirlos).

La compilación, los hashes, el respaldo, la instalación y el rollback siguen el handoff general de
PROJECT RESTORE (`docs/recovery/PROJECT_RESTORE.md`). Esta rama no añade pasos de instalación.

## Lo que necesita los oídos del propietario

1. Abrir `build/resonance-wavs/obsidian/` y escuchar en orden: `call`, `sleep`, `click`,
   `notch-open`, `notch-close`, `success`, `error`, `notification`, `live-start`, `dive-in`, `dive-out`.
   Repetir con `crystal`, `soft` y `tactile`.
2. En AXX: Sonido → Activar sonidos → cambiar "Identidad sonora" y pulsar las muestras.
3. Recorrido real: invocar y ocultar el avatar; abrir y cerrar el Notch; abrir Magic Pen, preguntar
   y salir; iniciar y detener LIVE; entrar y salir de Dive (Escape); abrir un Space; lanzar un Act hasta que termine; recibir un archivo
   del teléfono; desconectar y reconectar la red.
4. Comprobar que nada suena con el perfil Silencioso, con "Silenciar toda la salida", mientras
   se dicta o con LIVE escuchando, y que la voz de AXX baja los efectos.

Anotar por señal: agradable / molesta / demasiado alta / demasiado larga / no se distingue.

## Medición de reposo (no inventar cifras)

Con sonidos activados y AXX en reposo:

```powershell
# Antes de esta rama y con esta rama, misma sesión de Windows, 2 minutos en reposo cada una.
Get-Counter '\Process(audiodg)\% Processor Time','\Process(axx*)\% Processor Time' -SampleInterval 5 -MaxSamples 24
```

Esperado: tras 30 s sin sonidos, el contexto de efectos queda `suspended`
(`Axx.companion.audio.diagnostics().autoSuspended === true` en la consola de diagnóstico) y el
primer sonido siguiente se reproduce sin fallar. Si el primer sonido tras el reposo se pierde o
llega tarde, registrar el caso: el arreglo es subir `idleSuspendMs` o desactivar la liberación.

## Rollback

```powershell
git revert --no-edit <commits de esta rama>
```

Las preferencias guardadas siguen siendo válidas: `soundPalette` desconocido se ignora y vuelve a
Obsidiana; el decodificador anterior simplemente no lo lee.

## Límites conocidos

- Sin navegador en el entorno de desarrollo: las pruebas de Playwright existentes no se pudieron
  ejecutar aquí (fallan igual en la base por la ruta `USERPROFILE`/Playwright de Windows).
- Sin escucha humana todavía. Las métricas de PCM (pico, continua, saltos, determinismo) no
  sustituyen la escucha.
- La revisión visual del selector nuevo en Sonido no se capturó; usa las clases existentes
  (`setting`, `select`) sin CSS nuevo.
