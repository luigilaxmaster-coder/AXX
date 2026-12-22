# PROJECT RESTORE: estado, causas y aceptación

Actualizado el 22 de diciembre de 2026. Rama `claude/awesome-noether-yjnto2`, basada en `codex/axx-skyline-final@df3eaf0b` con `codex/axx-functional-recovery@67ef4bd1` (PR #11) integrada.

Este documento reúne el registro de causas, el mapa de integración, la aceptación y la preparación de entrega. El detalle por función sigue en [PROJECT_INFINITY](../hyperdrive/PROJECT_INFINITY.md) y en [la recuperación funcional](FUNCTIONAL-RECOVERY-20261221.md).

## Conclusión

Las correcciones existen en el código y **la aplicación instalada no las contiene**. El siguiente paso que cambia lo que ve el propietario es compilar e instalar una candidata, no añadir funciones.

## Identidad (G0)

| Elemento | Valor | Fuente |
| --- | --- | --- |
| Commit de referencia `95c27153` | Superado; SKYLINE está en `df3eaf0b` | Git |
| Instalación | 0.37.1. El encargo indica `7462e926`; el checkpoint de SKYLINE indica `95c27153` | Sin resolver: requiere leer el recibo en el equipo |
| `main` y `release.json` | 0.30.0, última versión publicada | Git y GitHub |
| Codex CLI | 0.160.0 entrega 6 modelos; 0.178.0 entrega 9 | Medido por SKYLINE en el equipo del propietario |

## Causas raíz

| Id | Síntoma | Causa | Estado |
| --- | --- | --- | --- |
| RC-01 | AX Connect con modelos antiguos o ausentes | El catálogo depende de la versión del cliente y Axx exigía 0.160.0 | Corregido en fuente |
| RC-02 | Dos reparaciones incompatibles de AX Connect | SKYLINE y PR #11 trabajaron en paralelo, con dos matrices de versiones y dos catálogos | Unificado aquí |
| RC-03 | Sesión «autenticada» sin modelos ni explicación | El backend informaba `catalog_state` y `catalog_error`; la interfaz no los leía | Corregido aquí |
| RC-04 | Una respuesta vacía quedaba como catálogo no disponible sin motivo | No se trataba como fallo | Corregido aquí: `MODEL_CATALOG_EMPTY` |
| RC-05 | Los modelos nuevos no aparecían hasta reiniciar | Un catálogo válido no se renovaba | Corregido aquí: 5 minutos |
| RC-06 | Connect inutilizable tras elegir una versión que otra compilación no admite | La selección guardada se trataba como error fatal | Corregido aquí: se ignora y se elige una verificada |
| RC-07 | El backend no arranca si falta `win32com` | `find_spec('win32com.client')` lanza excepción cuando falta el paquete padre | Corregido aquí. El instalador incluye el paquete, así que no explica el fallo del propietario |
| RC-08 | SKYLINE sin validación de escritorio en CI | Dos versiones exactas de Pillow incompatibles detenían la instalación | Corregido por PR #11, integrado aquí |
| RC-09 | Regresiones de interfaz invisibles | Decenas de pruebas de interfaz nunca se ejecutaban en CI | Las que pasan se añaden al CI de Windows |
| RC-10 | Otro proveedor respondía sin que Axx lo dijera | El backend informaba el cambio y su motivo; la interfaz no los leía | Corregido aquí: aviso con ambos proveedores y el motivo |
| RC-11 | Tras renovar una clave de Ollama rechazada, los Acts seguían sin poder usarla | El motor bloqueaba la conexión por nombre hasta reiniciar | Corregido aquí: el bloqueo se vincula a la clave |
| RC-12 | Si una clave caducaba durante el uso, los Acts fallaban aunque hubiera otra conexión de Ollama Cloud válida | La conexión elegida no se volvía a comprobar | Corregido aquí: pasa a la otra conexión dentro del mismo presupuesto |
| RC-13 | Una misión fallida mostraba códigos como `ollama_cloud_unavailable` | El código interno llegaba sin traducir | Corregido aquí: causa y dónde resolverla |
| RC-14 | Los Spaces no mostraban los archivos entregados por sus Acts | El motor entrega un diccionario y Spaces solo aceptaba una lista | Corregido aquí: solo archivos existentes dentro del Space |
| RC-15 | Sin sesión, si falta `codex.exe` o su versión no está admitida (p. ej. 0.179.0, estable desde el 17 de diciembre), la tarjeta solo decía «Motor: disconnected» | La interfaz no leía `error` y el backend no daba un diagnóstico | Corregido (PR #12): `diagnostic` con el paso siguiente y versión de Codex en la tarjeta; prueba sin catálogo desactivada |
| RC-16 | `default_model: gpt-6.1-sol` sin catálogo | Valor fijo de reserva | Corregido (PR #12): el que marca el runtime, o `null` |
| RC-17 | El worker de herramientas de proyecto lanzaba Codex sin admitir la versión | Usaba `discover_codex()` | Corregido (PR #12): `select_codex()` |
| RC-18 | Respuesta vacía cuando un modelo de razonamiento agota un objetivo adaptativo (visión 512, herramientas 256) en rutas automáticas | El router descartaba la respuesta `length` sin ampliar el presupuesto | Corregido (PR #12): un reintento contado con `max(4×, 4096)` bajo los techos; nunca amplía un `max_tokens` explícito. Magic Pen ya tenía su propio reintento por `finish_reason=length`; LIVE queda cubierto por RC-19 |
| RC-19 | LIVE (R2, MiMo) podía responder vacío: el razonador fija 512 tokens (384 en R1) y un modelo de razonamiento los gasta pensando | `backend/live/unified.py` fallaba con el primer `length`, sin el reintento que sí tiene Magic Pen | Corregido (PR #12, PASS_FIXTURE): un único reintento enrutado con 4096 (R2) o 2048 (R1/R3); el router lo admite y cuenta como otra llamada. Otros errores, como un 402, no reintentan. Falta confirmarlo con LIVE real en el PC |

RC-15 a RC-19 se numeraban RC-10 a RC-14 antes de integrar las causas del PR #13 del 22 de diciembre; los mensajes de commit anteriores conservan la numeración antigua.

## Contrato y transporte de Codex reales (PR #12)

- `scripts/restore/check-codex-app-server-contract.py --codex <codex>` compara las llamadas de AX Connect con el esquema que publica el binario (`generate-json-schema --experimental`): 14 métodos con sus parámetros, 7 respuestas, 6 notificaciones. PASS en 0.160.0, 0.178.0 y 0.179.0.
- `scripts/restore/axx-connect-transport-smoke.py --codex <codex.exe>` ejecuta `CodexProvider.status()` real sin turno ni cuota: 0.160.0 lista 8 modelos y 0.178.0 12 (catálogo sin sesión, no habilitación de la cuenta); 0.179.0 se rechaza por no verificada.
- Recibos en `evidence/restore/g1/` (Linux, sin sesión). En Windows, `scripts/restore/run-g1-windows.ps1` repite ambos y lee la identidad instalada, solo lectura; deja los recibos en `build/restore/g1/`.
- Matriz por función de PROJECT RESTORE: [RESTORE_FUNCTION_MATRIX.json](RESTORE_FUNCTION_MATRIX.json). La de efectos de controles del PR #13 es [PRODUCT_FUNCTION_MATRIX.json](PRODUCT_FUNCTION_MATRIX.json).

## Pruebas ejecutadas en Linux

Nivel `PASS_FIXTURE`: navegador real con IPC simulado, o backend sin Windows. No acreditan la aplicación instalada.

- AX Connect en la página completa: aprobada, incluida la comprobación nueva de catálogo vacío, sin actualizar y al día.
- Contrato completo del escritorio (`test-desktop-frontend.cjs`): aprobado tras actualizar una expectativa que `b39ae805` cambió deliberadamente.
- Arrastre y persistencia de paneles: aprobado, ahora con los scripts y estilos reales.
- Efecto de los controles: 48 accesos en la interfaz completa conectada al backend real con un perfil vacío, sin controles muertos ni errores de página. Resultado por función, exclusiones y límites en [PRODUCT_FUNCTION_MATRIX](PRODUCT_FUNCTION_MATRIX.json).
- Recuperación ante fallos (flujo 7): 503, 429, 401, conexión cortada y respuesta vacía. En los cinco casos respondió la conexión de reserva con el contexto intacto.
- Misión de un Act en un Space (parte del flujo 3): termina, escribe el informe y lo muestra. Proveedor simulado.
- Python fuera de CI: 326 archivos. Aprueban 241 (227 en la primera pasada y 14 al instalar dependencias); 71 no aprueban en este entorno y 14 no contienen casos de pytest. Muchos requieren Windows, DPAPI, CAD o tkinter; la causa no se ha determinado archivo por archivo. Dos agotaron el tiempo y no se compararon.
- Comparación con la base: los fallos coinciden, salvo `test_child_crash_is_not_clean_exit`. En Linux, `platform.processor()` usa el `subprocess` que esa prueba simula; la ruta de Windows no lo usa. Resultado completo en `restore-sweep-20261221.json`.
- Conciliación (sección 9 de la Fase II): los 475 archivos de prueba tienen un estado y su evidencia; 0 sin clasificar, 0 fallos reales pendientes, una carrera real corregida en `backend/sentinel.py`. Detalle en `TEST-RECONCILIATION-20261221.md`; pasada de Windows con `scripts/restore/run-test-reconcile-windows.ps1`.

Obsoleta: `scripts/test-computer-use.cjs` busca el selector de ventana que Auto Window sustituyó en `17795957`. Sin sustituir.

Por revisar: `test-notch-phase2.cjs` mide 3 píxeles de desbordamiento en la vista `orbit`. Puede deberse a las fuentes de Linux; confirmar en Windows.

## Gates

| Gate | Estado | Falta |
| --- | --- | --- |
| G0 | PARTIAL | Leer el recibo de la instalación |
| G1 | PARTIAL | Repetir AX Connect real sobre la fuente unificada y sobre la candidata instalada |
| G2 | PARTIAL | Renovar la clave de `axxx3`; decidir Gemini Native |
| G3 | PARTIAL | Micrófono, ASR y voz reales; Magic Pen con ratón real |
| G4 | PARTIAL | Acts y Autopilot con modelo real sobre la candidata |
| G5 | PARTIAL | Controles comprobados en `PASS_FIXTURE`; faltan los efectos nativos en la aplicación instalada |
| G6 | PARTIAL | Flujos 5, 6 y 7 en `PASS_FIXTURE`, 3 parcial; 1, 2 y 4 requieren Windows. Ninguno en el equipo |
| G7 | NOT_STARTED | Condicionado por el encargo a una base estable |
| G8 | NOT_TESTED | Medición de FPS, RAM, CPU y GPU en el equipo |
| G9 | BLOCKED | Compilación e instalación de la 0.37.2 en el PC del propietario |
| G10 | BLOCKED | Autorización del propietario y respuesta de Microsoft |

## Procedimiento en Windows

1. Desde un checkout limpio de esta rama: `python scripts/release.py check`.
2. `npm install -g @openai/codex@0.178.0` si no está instalada.
3. `python scripts/verify-axx-connect-isolation.py --help` y sigue su preparación con `gpt-6.3-astra`. Consume cuota.
4. `python scripts/diagnose-functional-runtime.py` contra la instalación actual, para conservar el estado previo.
   Además, `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore\run-g1-windows.ps1 -Python <python.exe>` (solo lectura; sin turno ni cuota) y devuelve `build\restore\g1\g1-summary.json` saneado en `evidence\restore\g1\windows\`.
5. `python scripts/validate_companion.py --output build/companion-validation.json`.
6. `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\actualizar-mi-pc.ps1`: compila la 0.37.2, guarda respaldo, instala y verifica. El propietario autorizó el 21-12-2026 la instalación solo en su PC, sin esperar el veredicto de Microsoft; no autorizó publicarla. `-Restaurar` recupera el programa anterior. Probado con PowerShell 7 en Linux y herramientas simuladas; falta su primera ejecución real en Windows.
7. Repite el paso 4 y recorre los siete flujos. Anota cada resultado como `PASS_REAL`, `FAIL` o `BLOCKED`.

## Dive: estado real (trazado el 21 de diciembre)

- **No existe una superficie Dive.** Ningún archivo de `1.AXX` define una vista, un acceso del radial ni una acción del Notch llamada Dive. Fuera de una frase descriptiva en `simplicity.js` de la rama LUNA, no hay referencias en la interfaz.
- **El indicador `features.dive` del perfil LIVE (`backend/live/service.py`) no lo lee ningún código.** Está activado, pero no cambia nada.
- **Lo que sí existe** son patrones adaptados de proyectos externos y repartidos dentro de Computer Use, LIVE y Spaces (V0.31.0 GATE 3):
  - OpenSky: rutas rápidas sin inferencia (`actions/fast_path.py`) y señalado (`actions/smart_pointing.py`, `live/protocol.py`).
  - SpaceDive: detención con Escape, ratón o teclado (`agents/hyperdrive_session.py`), estabilización (`computer_vision.py`) y filtrado UIA (`sentinel.py`).
  - DeskDive: captura nativa GDI (`actions/native_capture.py`), verificación previa y posterior (`actions/verification_engine.py`) y motor local (`actions/local_motor.py`).
  - Cua Driver y Window Spaces (`workspaces/window_spaces.py`).
- **Mediciones previas:** Dive A/B, con rutas rápidas de 0 llamadas y captura nativa unas 40 veces más rápida que UIA (0.33.0).
- **Intención del propietario:** SKYLINE §9 llama a esto «experiencia propia de Skydive», es decir, LIVE conversacional con control del escritorio, integrado con Acts, Spaces y Magic Pen.
- **Confirmado por el propietario el 21 de diciembre y construido (`1.AXX/scripts/live/dive.js`, `dive.css`); prueba `scripts/restore/test-dive.cjs`. El acceso 49 del catálogo; `test-apex-catalog.py` espera ahora 49. Nivel PASS_FIXTURE: falta probarlo en la app instalada con LIVE real. Diseño:** convertir Dive en el modo visible de esa capa existente, sin crear un motor nuevo:
  - un acceso en el radial y el Notch que entra en el modo escritorio de LIVE (`freefall-live.js`) y gobierna el indicador `features.dive`;
  - una capa que muestra lo que AXX percibe (ventana, elementos UIA y destino del señalado) y la acción en curso;
  - salida con Escape mediante la detención de `hyperdrive_session`;
  - envío del contexto a Acts, Spaces o Magic Pen por los comandos tipados existentes.
- **Estado del traspaso (commit posterior a d2bc71ec):** Dive sale antes de abrir el destino para que su capa no aparezca en la captura. Chat recibe la misma conversación de LIVE. Magic Pen recibe el último señalado verificado de LIVE por su evento existente `axx-magic-pen-point`, solo si sigue dentro de su caducidad (`expires_at_ms`, 10 s como máximo) cuando Magic Pen ya capturó la pantalla; si caducó, no se envía nada. Spaces solo se abre: no tiene una API para adjuntar una ventana o una observación, así que no recibe contexto (PARTIAL). Acts todavía no tiene traspaso.
- **Sonido:** al entrar y salir, Dive emite `dive-in` y `dive-out` por el gancho `axx-sound-cue` del motor central de sonido (PR #15). Sin motor, el evento no hace nada.

## Handoff automatizado para OpenCode (instalación privada en el PC del propietario)

`scripts/restore/opencode-private-update.ps1` envuelve `scripts/actualizar-mi-pc.ps1` sin cambiarlo. Nunca publica releases ni sube instaladores, no eleva permisos y no toca Defender, SENTINEL ni Guardian.

1. `-Mode Check`: trae la rama, fija el commit, prepara un worktree limpio aparte (`Desktop\axx-restore-build`, nunca los checkouts existentes) y ejecuta los requisitos y la comprobación de Defender. No compila.
2. `-Mode Install -ExpectedCommit <sha del PR>`: hace un diagnóstico de solo lectura de la app instalada, luego compila, respalda, instala y verifica con `actualizar-mi-pc.ps1`, y repite el diagnóstico. Si la instalación falla, restaura automáticamente el programa anterior.
3. `-WithInference`: añade la verificación real de proveedores, que consume cuota. Por defecto está desactivado.
   `-WithSuites`: ejecuta en Windows, sin llamadas a modelos, las suites de Acts, Spaces, LIVE, AX Connect e inferencia y los contratos de Node (`scripts/restore/run-windows-suites.py`). Guarda solo los conteos y los identificadores de las pruebas que fallan.
4. `-PublishEvidence`: sube solo los resúmenes JSON saneados a la rama `opencode/restore-evidence-<sha>`. Los registros, instaladores, datos y respaldos no salen del PC.
5. `-Mode Rollback [-RestoreData]`: restaura el programa anterior. Con `-RestoreData` también restaura las carpetas de datos respaldadas, pero antes guarda el estado actual en `Axx-respaldo\antes-de-restaurar-*` para que la restauración también se pueda deshacer.

El commit que se fija es siempre el que figura en el PR. Si la rama ya avanzó, no se compila nada.

## Bloqueos

- Microsoft: el envío está preparado en [ENVIO-MICROSOFT](../security/ENVIO-MICROSOFT.md). Las muestras y la sesión están en el equipo del propietario.

## G4: Acts y Spaces (21 de diciembre)

En el entorno de Linux, 158 pruebas de Acts y Spaces pasan, 50 fallan y 4 archivos no cargan porque falta Playwright. 35 de los fallos son el mismo rechazo: «La capacidad de creación de artefactos no está disponible». Ese rechazo viene de `artifact_compensation.native_available()`, que exige `kernel32` de Windows; otros tres fallos son el mismo bloqueo en planes aprendidos que escriben un archivo. Por eso no se pueden juzgar aquí: quedan NOT_TESTED hasta que `opencode-private-update.ps1 -WithSuites` los ejecute en el PC.

