# PROJECT INFINITY — checkpoint vigente AXX 0.40.0

Fuente integrada en `claude/axx-vertex` y `codex/axx-skyline-final`. Niveles de evidencia: SOURCE, UNIT, FIXTURE, BROWSER_FIXTURE, PROVIDER_REAL, NATIVE, INSTALLED, PHYSICAL. UNKNOWN o BLOCKED nunca es PASS.

## Instalación vigente (2026-12-30)

| Elemento | Valor |
|---|---|
| Fuente | `2bf02fe8960a1670cbda9f36a5755e11192169bc` |
| Instalador | `555B42D349FE611FCAE90850F25448F3BA2EF41C184C7C5D5747704DA04BEFDC` |
| `Axx.exe` instalado | `d21f10f2d72dac0e0e4d00920099b63bc6b6db53814c1b12a80c955739246024` |
| `axx-backend.exe` instalado | `03a3e879edc91498cdfa6ddce946972c14ecda86bb299743a9d9162036662d8d` |
| Archivos instalados = compilados | PASS |
| Defender | activo, tiempo real, firmas 1.469.46.0, sin amenazas nuevas en el instalador |
| Companion | `validate_companion.py` PASS sobre esta fuente |

## Latencia de LIVE instalado

Voz sintética por un micrófono simulado, PC libre y altavoces a cero. Segundos desde que termina la frase. La frase puente no cuenta como respuesta.

| Etapa | n | p50 | p95 | máximo |
|---|---|---|---|---|
| Texto reconocido | 10 | 1,00 | 1,88 | 1,88 |
| Frase puente | 8 | 1,73 | 2,77 | 2,77 |
| Primera respuesta útil | 10 | 3,08 | 5,06 | 5,06 |

Con tan pocas muestras el p99 es el máximo. Compilaciones `99c5f595` y `757889ca`; entre ellas no cambia la conversación.

Desde el texto reconocido hasta el efecto comprobado: abrir Calculadora 1,5 y 2,7 s; pulsar un botón tras el «sí» 1,2–1,4 s (4 veces); cerrar Calculadora 0,4 y 0,5 s.

## Matriz

En `2bf02fe8` se repitieron en la app instalada las filas que lo citan, Spaces y el estado de AX Connect. La consola se comprobó en `80adb5e8`; las demás filas PASS_REAL vienen de `99c5f595` y `757889ca` y no se han repetido. Los 51 accesos abren sin errores; abrir no cuenta como función probada. El detalle por acceso está en `docs/recovery/PRODUCT_FUNCTION_MATRIX.json`.

| Función | Estado | Evidencia |
|---|---|---|
| Botón AXX LIVE con los ajustes del propietario | PASS_REAL | escucha a los 1,2 s; avisa de que Gemini está bloqueado y sigue en Hybrid; 3/3 frases; se apaga con el mismo botón |
| LIVE Hybrid con Ollama Cloud | PASS_REAL | grabación de 13 frases, 13 cumplidas; voz sintética por micrófono simulado |
| REFLEX | PASS_REAL | abrir y cerrar Calculadora, comprobado |
| Computer Use con permiso por paso | PASS_REAL | 5 × 3 = pulsado y comprobado, cursor de AXX en cada clic |
| Interrumpir con otra pregunta | PASS_REAL | «No, mejor dime cuál es la capital de Francia» |
| Cancelar | PASS_REAL | tres seguidas, 25–30 ms; la pregunta siguiente contestó en 3,4 s |
| Ajustes tras reiniciar | PASS_REAL | modo, perfil PERSONAL y conexiones conservados |
| Spaces: abrir con un toque, escritorio de los Acts, sumar un especialista arrastrando, soltar un archivo de Windows, elegir archivos, abrir un archivo y su carpeta, consola | PASS_REAL | ratón real en la app instalada; cada efecto leído después en el servicio o en el disco |
| Spaces: crear, ordenar, fijar, misión, pausar, tomar control, corregir, cancelar, repetir, duplicar, archivar | PASS_FIXTURE | `scripts/test-spaces-real.py`, 48/48; servicio real, respuestas del modelo escritas de antemano |
| Consola del Notch, PowerShell y CMD | PASS_REAL | acceso directo a la vista; las dos contestaron |
| Consola propia de los Acts, OpenCode, otros modelos y MCP en una misión | NOT_TESTED | sin probar con un modelo real; el propietario activa el permiso |
| AX Connect | PARTIAL | sesión iniciada, catálogo vigente con 9 modelos; inferencia no probada para no gastar la reserva |
| Gemini Native | BLOCKED | `METER_UNAVAILABLE`: retención de gasto que cierra el propietario |
| Micrófono y altavoces reales | PARTIAL | 17/18 frases en silencio; 5–6/12 hablando encima de AXX |
| Conversación larga, arranque frío y carga con Acts en esta compilación | NOT_TESTED | medidos solo en compilaciones anteriores o sin medir |
| Tomar el control con el ratón real | NOT_TESTED | solo pruebas UNIT |
| Orden escrita a LIVE, sin modelo | PASS_REAL | `2bf02fe8`: abrir y cerrar la Calculadora, comprobado, 0 llamadas a modelo; la respuesta a «qué hora es» no se leyó |
| Notch: hora y cuentas dichas con palabras | PASS_REAL | `2bf02fe8`: «125 por 4» = 500, «15 por ciento de 200» = 30 |
| Cuadernos con el Notch acoplado, Alcance, convertidor, imágenes, texto, notas, tareas, cronómetro, temporizador, calculadora | PASS_REAL | `2bf02fe8`: efecto leído después de cada acción |
| Code Studio: abrir proyecto, pruebas, Git | PASS_REAL | `2bf02fe8` |
| Magic Pen: capturar, dibujar, deshacer, rehacer | PASS_REAL | `2bf02fe8`, 0 consultas al modelo |
| Magic Pen: análisis y dibujo con modelo | NOT_TESTED | gastaría la conexión del propietario |
| Música, Telegram, Companion | PARTIAL | `2bf02fe8`: estado real a la vista; sin música sonando, mensajes ni teléfono |
| Dictado, voces, lector, traductor | NOT_TESTED | necesitan sonido, micrófono o modelo |

## Otras medidas

| Comprobación | Nivel | Resultado |
|---|---|---|
| Reconocimiento, 72 frases cortas con tres voces sintéticas | FIXTURE | exactas 15 → 51; p50 ≈ 950 ms |
| Ruido tomado como voz | FIXTURE | 78/78 rechazados; 0/288 frases perdidas |
| `gemma4:31b` conversación | PROVIDER_REAL | 24/24; p50/p95/p99 1610/2657/2781 ms |
| `deepseek-v4.1-flash` pasos con herramientas | PROVIDER_REAL | 30/32; 1797/3093/7234 ms |
| `glm-5.3-flash` pasos con herramientas | PROVIDER_REAL | 13/24, no elegido |
| Afirmar algo que no hizo, contrato real del chat | PROVIDER_REAL | 0 de 24 |
| Decir la hora cuando la recibe | PROVIDER_REAL | 12/12 |
| Carga en reposo | INSTALLED | 16,6 → 11,2 peticiones/s; vista web 63 % → 27 % de un núcleo |
| Editor de código | SOURCE | Monaco 0.57.0 (MIT) desde npm, compilado desde fuente, integridad fijada en el lock; `npm audit` 0. DOMPurify 3.5.0; existe 3.5.2, no introducida |

## Límites conocidos

- Hablar encima de la voz de AXX: la cancelación de eco apaga el principio de la frase. Con altavoces reales se reconocieron 5–6 de 12.
- Se quitó el filtro de ruido del navegador en LIVE porque dañaba las frases cortas (11/18 con él, 17/18 sin él). El dictado lo conserva.
- Con audio muy dañado el reconocedor puede devolver un ejemplo de su propia guía. Una segunda lectura lo reducía, pero perdía órdenes reales como «Para»; se retiró.
- Un botón fuera de la pantalla no se pulsa: AXX pide mover la ventana.
- Con el chat en «Preguntar», AXX pide un sí por cada botón. Es la autorización de entrada existente; la elige el propietario.
- Ollama `axxx3` responde HTTP 401 y LIVE la salta. Requiere reconexión del propietario.
- Gemini Native bloqueado por una retención de gasto sin cerrar; la libera el propietario en LIVE → «Volver a usar Gemini».
- Fallos anteriores a esta versión: `scripts/test-computer-use.cjs`, `1.AXX/scripts/test-task-memory.cjs`, `test_ambiguous_background_windows_are_not_focused`.
- Defender activo no equivale a un veredicto de Microsoft: 14 detecciones históricas, 0 activas, revisión `NOT_VERIFIED`.
- Sin publicar descarga, sin tocar `main` y sin cambio de versión de Android.

## Registro histórico ULTRA CONVERGENCE 0.39.1 — conservado

Este checkpoint consolida el ecosistema universal y extensible sobre `codex/axx-ultra-convergence` (worktree aislado `C:/Users/luigi/.codex/worktrees/axx-ultra-convergence/axx2`, base `882a6cd3` de `codex/axx-dive-integration`). Conserva los registros históricos DIVE y SKYLINE debajo sin modificar `main` ni los demás worktrees.

- Índice operativo, arquitectura, matriz G0–G11 y handoff para Claudia: [PROJECT ULTRA CONVERGENCE](PROJECT-ULTRA-CONVERGENCE.md).
- Convergencia real mediante `UniversalConvergenceHub` (`backend/convergence/`) sin duplicar almacenes SQLite ni orquestadores: registro universal de capacidades y artefactos, SDK evolutivo de 10 hooks con aislamiento `python -I`, 6 perfiles de selección (`private_local` añadido), ledger multi-unidad (`auto_purchase_credits=False`, reserva AX Connect 30%), Universal Voice Engine (`mcp_per_frame=False`), MCP resources/prompts/cancel, importador OpenAPI 3.0/3.1 SSRF-safe, puente A2A en `TaskGraph`, pipeline creativo real de 11 etapas, hub 3D/CAD/BIM con barrera de precisión, biblioteca universal de activos, herramientas de ingeniería deterministas, `ObsidianKnowledgeVault` (separado de `CredentialVault`), `EXTENDED_SOURCE_KINDS` + `revoke_source()` en `KnowledgeFabricIndex`, resolución dinámica para 12 Acts, plantillas de Space, despacho LIVE no bloqueante y Centro Universal Apple-inspired (`1.AXX/scripts/universal-connections.{css,js}`).
- Verificación final: **291 passed, 7 subtests passed** (198.09 s), `UNIVERSAL_CONNECTIONS_UI_PASS`, `release.py check` PASS (v0.39.1), Companion **PASS** (`build/ultra-convergence/companion-validation.json`: contrato 16, renderer_build, backend 156 [1 skip], navegador 90, selector de archivos 8). `mobile/design-baseline.json` y los archivos protegidos permanecen intactos.
- Pendientes heredados/externos: reautenticación Ollama Cloud (`axxx3`, 401 en chat), credenciales/OAuth para proveedores externos y compilación/instalación nativa Windows + voz física.

## Registro histórico DIVE 0.39.1 — conservado

Fuente: codex/axx-dive-integration; fix de salida `999f43e0` sobre la base integrada 50d0112a, desde 3dcf546f. Build/instalador final verificados desde `31ec3d54`; handoff actualizado y rama empujada a `origin`.

- El build final de 0.39.1 pasó 7/7 pasos con árbol limpio; instalador SHA-256 `ED9EB3919BE289715CB6C25837D1A07D511BB4AC71524FE2299D7C135402F597`.
- Companion final PASS: 303 inputs y cuatro pasos (16 contrato, 156 backend/1 omitida, 90 browser, 8 selector).
- Deltas actuales de Claude 0.40 se usaron como source of truth y sus árboles permanecen intactos: system HEAD 5748e05a25aa071abc27949dfbd131dcd94f93e2; apps HEAD c74bb590590374ee4d6842e7ad867f919a28b64d.
- Ollama Cloud catálogo HTTP 200/30 modelos; chat HTTP 401 en tres solicitudes, cero casos evaluados. No se escogió modelo ni cambió fallback.
- No interferencia nativa INCONCLUSIVE: foco 0, puntero 214 y LastInputInfo 214 en receipt anterior a integrar 0.40. Requiere corrida atribuible.
- El usuario autorizó terminar AXX 0.30.1 tras fallar “Salir de Axx” desde bandeja y Ajustes. PID 28320 y sus hijos terminaron; la verificación encontró cero procesos Axx. Después se instaló 0.39.1; PID 2772 sigue activo. CUA no validó el botón de salida porque sus coordenadas cayeron sobre Chrome; no se terminó el PID nuevo.
- Recibos finales: `build/dive/release-final-999f43e0/build-result.json`, `installed-runtime.json`, `installed-files.json`, `security-preflight.json` y `build/dive/final-999f43e0/companion-validation.json`.
- Defender permanece activo; amenazas AXX activas 0, detecciones históricas 14, revisión Microsoft NOT_VERIFIED. Esta evidencia no borra detecciones históricas ni establece seguridad.
- Android nuevo dispositivo: build debug 0.2.37/code 58 PASS; 23 unit tests, lint, firma histórica y hash APK PASS; instalación PASS y MainActivity foreground/focused. Sin captura visual, pairing ni pruebas físicas de voz/acciones/concurrencia. Receipt: build/dive/android-new-device/.
- El usuario pidió 20 subagentes profesionales que trabajen. Se registran 20 especialistas en cuatro teams; una misión read-only de auditoría y 19 misiones de implementación, pruebas, benchmark o entrega: DIVE-SWARM-ROSTER.md.
- La salida de bandeja y Ajustes usa `request_application_exit` y evita esperar por la consulta del monitor; las posiciones siguen guardándose con debounce y en el cierre normal. Prueba Rust: 35 passed, 0 failed, 2 ignored.
- Checkpoint, evidencia y siguiente acción exacta: DIVE-CLAUDIA-HANDOFF.md. Diseño y límites de producto: PROJECT-DIVE.md.

## Registro histórico SKYLINE — no operativo para DIVE

El contenido que sigue es un registro histórico de SKYLINE. El checkpoint operativo de esta recuperación es DIVE 0.39.1, descrito arriba; los estados y pruebas históricos de OMEGA, APEX y VERTEX no representan aceptación de DIVE.

- Rama: `codex/axx-skyline-final`.
- Worktree activo: `C:/Users/luigi/Desktop/axx2/.claude/worktrees/axx-product-refinement-277992` (rama `claude/axx-vertex`, avanzada por fast-forward sobre `78b8da20`; el lote se publica también en `codex/axx-skyline-final`). El worktree Codex `C:/Users/luigi/.codex/worktrees/axx-skyline-final/axx2` se conserva intacto; su trabajo sin commit se recuperó byte a byte en este lote.
- Base reconciliada: `8eec0b67`. `6deb7151` ya contiene `d3a2e60a`, `2e10ed69` y el lote APEX de Codex mediante `5a866568`. La convergencia registra además el snapshot Codex `b140d86d` sin duplicar su contenido.
- Los cuatro archivos locales de Claude se conservaron byte a byte en `0de0bfcf`; el worktree Claude original permanece intacto. Hashes de recuperación: `build/skyline/claude-local-snapshot.json`.
- Versión de fuente 0.37.1; ninguna nueva instalación, publicación, APK ni modificación de main. Consultar `git log -5 --oneline` y `git status --short` para el incremento activo.
- Defender: lectura real en esta recuperación `AMServiceEnabled=True`, `AntivirusEnabled=True`, `RealTimeProtectionEnabled=True`. Bearfoos/Microsoft sigue sin resolución documentada; no ejecutar candidatos cuestionados ni restaurar cuarentena.

## Incremento activo y evidencia

- Npm regenerado mediante `npm ci --ignore-scripts --no-audit --no-fund`, nueve paquetes. Monaco 0.57.0 generado desde fuente con DOMPurify 3.5.0; no se copió un bundle antiguo ni se construyó una candidata nativa.
- Tres fallos de Monaco/LSP/Code Studio/guía: regresión focalizada **3 PASS**, `build/skyline/monaco-regressions.log`.
- Cinco fallos adicionales de G1: **5 PASS y 12 subtests**, `build/skyline/g1-failures-focused.log`. Se corrigió un defecto real: el catálogo acotado de planificación descartaba la capacidad recién activada para el mismo objetivo. Ahora prioriza solamente esa revisión/digest activos; no concede permisos ni cambia aprobaciones. Fixtures actualizados a los contratos reales: raíces confiables, doce generadores y veintiséis herramientas OMNIS; validación VIE por capacidades declarativas.
- Grabación: propietario nativo de controles preservado; MIME real en el harness y pausa/reanudación desde avatar para una grabación ya autorizada, con deduplicación. **PASS BROWSER_FIXTURE**, `build/skyline/native-capture-fixture.log`. Música: **PASS BROWSER_FIXTURE**, `native-music-fixture.log`. No son aceptación nativa de AXX.
- Spaces 2.0 evoluciona sobre `6deb7151`: respuestas cercadas por selección y apertura; caché de previews descartada al cerrar; ninguna recuperación tardía reinicia el polling. Spaces es el acceso 48 del catálogo existente, no un router nuevo. En Design Lab el DOM original es inerte: sin peticiones, sin polling y sin acciones de pestaña, misión, permisos ni servicios externos. Las preferencias de ventana y componente se conservan al reabrir y en un renderer nuevo; el avatar queda intacto. Harness final **PASS** a 320, 390 y 1366 px, claro y oscuro, en `build/skyline/spaces-studio/receipt.json`. Launchers del catálogo: **48 PASS**.
- Rendimiento (BROWSER_FIXTURE, Chromium headless con GL por software, 1366×768): hilo principal en reposo 23,52 → 11,59 %; tras recorrer 42 superficies, 21,35 → 11,91 %; ~60 FPS. Datos en `build/skyline/renderer-{baseline,candidate,final}.json`. Delta posterior: Música no reescribe su vista oculta en cada tick si no suena; los eventos de Música siguen sincronizando. Ese delta solo elimina trabajo y no se volvió a medir. CPU total, GPU física y DPI real no se infieren de estos datos.
- Defecto real corregido: si `/chat/conversations` devolvía `null` (backend todavía no listo), `chatWorkspace.chats` lanzaba una excepción y abortaba la inicialización del Notch (`Axx.notch` quedaba sin definir). Ahora la respuesta se valida en el límite y se conserva el último listado válido. Chat workspace, grupos y navegación del Notch: **PASS**.
- Spaces Live/Focus: cursores de los Acts desde `/cursors/frames`, limitados a `space:<id>` y a fotogramas con evento de herramienta correlado (I-10); sin evento no se muestran. Vista previa real del escritorio vinculado (`desktop-preview`, PNG); un escritorio sin vincular no dibuja una pantalla falsa. Conversación con el equipo en curso mediante `run-correct` protegido, con confirmación `corrected`. Harness: **PASS** en 320/390/1366 px, claro y oscuro.
- Acts: «Pon a FORGE a trabajar en el código, a PRISM en el diseño y a SENTINEL a verificarlo, mientras seguimos hablando» mezclaba la cláusula de PRISM con la de FORGE. Ahora una cláusula sin verbo reutiliza el anterior: FORGE y PRISM producen en paralelo y SENTINEL verifica a ambos mediante el equipo TaskGraph existente. Prueba de regresión con la frase literal; 7 pruebas de delegación y 34 relacionadas **PASS**.
- Ajustes: el atajo de invocación sale del acelerador que registra el host nativo (`Alt+Shift+A` → «Alt + Mayús + A»). Ajustes, Ayuda, el aviso al ocultar y el botón de restaurar ya no se contradicen; antes la Ayuda y el aviso decían «Ctrl + Alt + Espacio». La fila «Iniciar con Windows» se oculta, porque el host no implementa `set_autostart` y estaba siempre deshabilitada. Harness phase7: los 5 fallos previos eran rutas obsoletas (controles detrás de «Avanzado» y `cu-start`, eliminado en 17795957); ahora **34 PASS**. Captura: `build/skyline/settings-after-1440x900.png`.
- SKYLINE/Live (FF23): las ventanas de gestores de contraseñas y autenticadores ya no pueden ser objetivo de captura ni de acciones; antes solo lo eran KeePass y 1Password. Regresión Live sin cambios: backend **264 PASS**, UI freefall/lifecycle/manual-control/one-touch **PASS** (BROWSER_FIXTURE).
- Spaces/recuperación: si el backend se reiniciaba con una misión en curso, el Space quedaba en «Por verificar» para siempre, sin poder lanzar otra misión ni suspenderse. El motor dejaba la fila en `running`, aunque su hilo ya no existía. Ahora, al arrancar, el motor marca esas misiones `interrupted` y Spaces las trata como finales (`INTERRUPTED`); un despacho que nunca recibió identidad también se libera. Nunca se repite nada. La UI ya no oculta las misiones `INTERRUPTED`/`BLOCKED`/`BLOCKED_PROVIDER_QUOTA` (antes caían fuera de todas las columnas). Pruebas: `test_restart_releases_space_whose_mission_died_with_the_process`; batería de misiones/Spaces/Acts **426 PASS / 8 SKIP**; UI Spaces 14/14 PASS. El fallo de `test_acts_complete_handoff` era de entorno: Monaco es un vendor ignorado por git y faltaba en este worktree.
- Inteligencia (verificación sobre la configuración instalada, sin inferencia ni secretos): chat → Ollama Cloud `axx1.1` con DeepSeek Flash, y MiMo Pro como siguiente; código → MiMo Pro; R0 REFLEX sin modelo; reserva AX Connect 30 % y `auto_purchase_credits=false` en la matriz. Native Live (Gemini) está desactivado (`NATIVE_DISABLED`) y Hybrid es el predeterminado; activarlo es decisión del propietario. **Defecto corregido:** R2 «Razonamiento» corría con DeepSeek Flash aunque el proveedor lista MiMo Pro (`provider_matrix.json`: `candidate mimo-v2.6-pro`, `model deepseek-v4.1-flash:1214`). La matriz Live exigía que un perfil guardado declarase el modelo, mientras `intelligence_profile` ya acepta el catálogo curado de la clave Ollama Cloud. Ahora un modelo del catálogo cuenta solo si `/v1/models` lo lista, y nunca hereda visión ni herramientas. Prueba `test_reasoning_route_uses_listed_catalogue_model_of_the_ollama_cloud_key`; regresión Live + inteligencia **273 PASS**. App instalada sin cambiar (SOURCE).
- Rediseño · Ayuda («Controles y alcance»): pasa de nueve párrafos seguidos a una lista agrupada de atajos (acción a la izquierda, teclas en chips a la derecha, filas de 44 px). El atajo de invocación es el nativo real (`Axx.invokeLabel`), y las explicaciones completas se pliegan en «Cómo funciona» con el desplegable `.p7-more` existente. Estilo en `phase7-ui.css`; `interface-theme.css`, protegido por el baseline, sin tocar. Capturas: `build/skyline/help-before-1440x900.png`, `help-after-1440x900.png` y `help-after-light-1440x900.png` (BROWSER_FIXTURE). phase7 34 PASS y lanzadores del catálogo PASS. Falta la aprobación visual del propietario.
- Rediseño · Computer Use: el estado aparecía tres veces («Sin autorizar», el encabezado «Estado» y «Asistencia desactivada») y además había una introducción que repetía la línea de alcance. Ahora la tarjeta de estado lo dice una vez, el resumen solo aparece con la asistencia activa y la acción principal se llama «Autorizar en Inteligencia». Los IDs y el comportamiento no cambian. Capturas: `build/skyline/computeruse-before-1440x900.png` y `computeruse-after-1440x900.png`; phase7 34 PASS. `scripts/test-computer-use.cjs` está **obsoleto desde 17795957**: busca `#cu-scope-window`, eliminado al unificar Computer Use, y su stub no define `Axx.isNative` (que `send` usa desde b39ae805). Hay que reescribirlo contra el diseño actual; no se ha tocado.
- Rediseño · Temporizador: se quita el bloque de marketing («TIEMPO · A TU RITMO / Haz espacio para lo importante. / Una cuenta clara…»), y en reposo la línea «Próxima duración: 25:00», que repetía la esfera, queda vacía y oculta. Así los controles de duración quedan a la vista sin desplazar. El bloque de Captura (`#view-screen .s19-lead`) se conserva porque `native-capture.js` lo reescribe. Capturas: `build/skyline/timer-before-1440x900.png` y `timer-after-1440x900.png`. phase7 PASS; lanzadores del catálogo PASS en dos ejecuciones seguidas (una ejecución anterior agotó los 10 s del cargador; probado aparte, el renderer carga en 1 s y sin errores).
- Rediseño · Archivos («Leer páginas y aplicaciones»): el cuadro del contenido observado se mostraba como un campo vacío con borde antes de leer nada; ahora aparece solo cuando hay contenido, y lo mismo con los enlaces. La introducción pasa de dos frases a una y conserva «Nunca lee contraseñas». La carpeta local queda en su propia fila, con la etiqueta encima. Capturas: `build/skyline/files-before-1440x900.png` y `files-after-1440x900.png`. `test-window-content.cjs` PASS; phase7 PASS.
- Actividad: «Marcar avisos como leídos» aparecía aunque no hubiera avisos que marcar; ahora solo se muestra con avisos sin leer.
- Rediseño · Tareas, Calculadora y Avisos: cada descripción pasa a una línea y conserva su garantía (sin cuentas ni sincronización oculta; nunca ejecuta código; los avisos no interrumpen ni abren ventanas por sí solos). phase7 PASS; `test-simplicity-ui.py` PASS.
- Rediseño · Cronómetro: el pliegue «⚙️ Exportar registro» (un único botón CSV) aparecía sin vueltas que exportar; ahora solo se muestra con vueltas, y el texto vacío pierde la frase de relleno. Probado en navegador: oculto sin vueltas, visible tras una vuelta real, oculto tras un reinicio confirmado. Capturas `build/skyline/stopwatch-before|after-1440x900.png`. phase7 PASS. `test-quick-reply.cjs` fallaba igual en el baseline: buscaba la primera línea antigua de `tap()`, que 5c95e8b3 cambió al añadir la guarda del grabador. Ahora localiza `tap()` por su cuerpo, conserva la aserción de cierre del quick reply y pasa (QUICK_REPLY_…_PASS). `test-internal-actions.cjs` no puede ejecutarse aquí: requiere el paquete npm `playwright`, que no está instalado (BLOCKED, no PASS).
- Rediseño · Convertidor: la introducción queda en «Los originales no se tocan.» y los límites en «Hasta 10 archivos · 30 MB cada uno · 60 MB por lote.». Capturas `build/skyline/converter-before|after-1440x900.png`.
- Radial de accesos (modo navegador / no residente): defecto visible. Temporizador, Chat y Convertidor quedaban apilados en la esquina superior izquierda (0,0) porque `radialLauncherLayout` tiene cinco ángulos y la lista por defecto (más Transfer, que añade `transfer.js`) tiene ocho.
  - Ahora un acceso sin hueco se oculta en vez de quedar en la esquina.
  - El modo residente nativo, el de la app instalada, ya colocaba los ocho en círculo y no cambia: verificado con los mismos ocho accesos, en las mismas posiciones y ninguno oculto.
  - Primero se probó limitar la lista a cinco y se descartó, porque quitaba tres accesos de la app nativa sin autorización.
  - Capturas: `ring-browser-before|after-1440x900.png` (navegador) y `ring-before-1440x900.png` / `ring-after-native-1440x900.png` (nativo, idénticas).
  - Pruebas:
    - `test-converter-ui.py` fallaba en el baseline por el solape; con la corrección llegó a otro defecto de la prueba: el Convertidor es solo de escritorio desde 63ad1ac5 y la prueba simulaba el host nativo después de seleccionarlo. Ahora fija el Convertidor como acceso y simula el host antes de abrirlo, y pasa el flujo completo.
    - `test-tools-interaction.cjs` pasaba el cursor sobre Chat en la esquina; ahora usa Música, que está en el anillo, y pasa.
    - `test-transfer-ui.py`, phase7 y los lanzadores del catálogo pasan.
  - Bloqueadas: `test-magic-pen.cjs` y `test-internal-actions.cjs` requieren el paquete npm `playwright` (BLOCKED).
- G3.1 · Cursores virtuales de Spaces vinculados a telemetría real:
  - Defecto encontrado: un clic de un Act en el escritorio de un Space emitía su frame con `workspace_id='local'`, así que Spaces Studio (que filtra por `space:<id>`) nunca lo mostraba. Además la capa global `virtual-cursors.js` dibujaba ese clic del invitado sobre la ventana de AXX en el host, y como todos los frames son `tool.dispatched`, nunca expiraban. Una captura intermedia lo mostró: círculos «FORGE · click» y «PRISM · click» sobre el host y la vista del escritorio cortada por abajo.
  - `ActionExecutor` resuelve la sesión de `desktop_space_control` con `DesktopSpaces.cursor_binding`: `workspace_id='space:<id>'`, Act propietario, `observation_id`=`frame_sha256` observado, generación=`fencing_token` y superficie 1024×768. Una sesión desconocida o un resultado no verificado no producen cursor.
  - `VirtualCursorTelemetryService.emit_cursor_frame` acepta `surface_width/height` validados (ambos, enteros positivos, coordenadas dentro de la superficie).
  - Spaces Studio en vivo dibuja la marca sobre la vista real en porcentaje del píxel del invitado (independiente de DPI y escala), solo de la generación de arrendamiento vigente y durante 60 s; el marco toma la proporción real de la imagen y ya no se corta.
  - Capa del host: excluye frames `space:*`, retira un cursor sin frame nuevo tras 12 s y convierte coordenadas físicas de `desktop`/`window` (worker UIA per-monitor DPI aware) a píxeles CSS dividiendo por DPR, como ya hacía con `screen`.
  - Pruebas: `test_background_workspaces.py` (+2: validación de superficie; el ejecutor vincula el clic al Space con generación y observación; sesión desconocida y fallo no dibujan) 6 PASS; suites de escritorio, misión, CUA, Act computer y G3 47 PASS / 3 skip; `test-spaces-studio-ui.py` PASS con marca en 50 %/25 %, descarte de frame obsoleto y de generación anterior, y cero cursores del Space en la capa del host; `presence_036` 16/16; phase7 PASS.
  - `presence_036` fallaba en el baseline: buscaba «sin coincidencias», texto que a4ff8197 reemplazó por «No hay Spaces con estos filtros…». La UI sí mostraba el estado vacío; la comprobación ahora busca el elemento `.axx-space-empty`.
  - Evidencia: `build/skyline/spaces-ui/live-desktop-cursor-1366.png` (BROWSER_FIXTURE con un cuadro de prueba 1024×768 dibujado; la diana está en 512,192). NATIVE no verificado: falta una sesión WSL de escritorio real con un clic aprobado.
- G3.3 · Conversar con el equipo del Space sin alterar su misión:
  - Antes, cada mensaje del Enfoque iba a `run-correct` y cambiaba la misión activa.
  - Ahora, «Preguntar» (también Ctrl + Intro) es una conversación con el Act responsable por `/axx-api/chat` con `act_id`, sin `axx_tools` ni `tools`, así que no ejecuta nada. Viaja con el Space como datos etiquetados: misión en curso, misiones recientes, especialistas y recursos. El hilo se conserva por Space mientras dura la sesión.
  - «Corregir misión» es una acción explícita aparte y solo aparece con una misión en curso. «Iniciar misión» sigue siendo la única orden de ejecución.
  - Prueba `test-spaces-studio-ui.py`, BROWSER_FIXTURE, PASS en todos los temas y anchos. Comprueba que la pregunta lleva `act_id` y el contexto real, no lleva herramientas y no produce ningún `run-correct`; que la respuesta aparece en el hilo; y que la corrección llega al endpoint fenced. Captura `build/skyline/spaces-ui/focus-conversation-1366.png`.
  - Sin verificar en NATIVE: una respuesta real del modelo del Act con ese contexto.
- G3.5 · Mission Flow con el TaskGraph real:
  - Antes, el TaskGraph solo se guardaba al terminar la misión. Mientras trabajaba, la tarjeta mostraba el estado y la lista del equipo, pero no las dependencias.
  - `MissionEngine._store_plan` persiste el equipo y el TaskGraph en cuanto se generan, solo si la misión sigue abierta.
  - `SpacesService._mission_graph` devuelve en el detalle del Space los nodos reales: dueño, objetivo y `depends_on`, sin aristas hacia nodos inexistentes. El estado de cada nodo sale de los eventos `act.started|completed|failed`. Un nodo detrás de un fallo queda bloqueado, igual que en el planificador. `team_ids` cae en `selected_acts` cuando el equipo no es una lista.
  - La tarjeta en curso dibuja el plan por pasos, con los nodos paralelos en la misma fila, su dueño, su estado y «tras X» o «espera a X». Una misión sin grafo no dibuja nada.
  - Defecto corregido al mirar la captura: una misión en curso ofrecía «Reanudar», que no hacía nada. El backend mantiene RUNNING con `control_request='pause'`, así que el botón alterna Pausar/Reanudar según esa solicitud y el estado muestra «Pausa solicitada».
  - Pruebas:
    - `test_spaces_service.py`: +1 prueba (orden arbitrario, propagación del bloqueo, arista desconocida, estados en curso). Con `test_space_mission_context.py`, 16 PASS.
    - Suites de misión y delegación: 32 PASS.
    - `test-spaces-studio-ui.py`: PASS, con las filas del plan y la alternancia Pausar/Reanudar.
    - phase7: PASS.
  - Captura: `build/skyline/spaces-ui/flow-dark-1366.png` (BROWSER_FIXTURE).
- G3.4 · Refresco adaptativo de Spaces:
  - Antes, la recarga era fija cada 5 s y la vista del entorno solo se refrescaba cada 30 s.
  - Ahora `refreshDelay()` usa 2 s en En vivo con misión activa o cursores, 4 s en En vivo sin trabajo y 6 s en otras vistas. Con un backend lento estira el intervalo a 3× el tiempo de carga, hasta 15 s. Con la ventana oculta no hay recarga.
  - La vista del Space seleccionado en En vivo se renueva cada 3 s; el resto de miniaturas, cada 30 s.
  - Prueba: `test-spaces-studio-ui.py` PASS con los retardos `[2000, 6000, 12000, 15000]`.
- G4 · Asignar especialistas por texto o voz:
  - «Asigna a SCOUT al Space de …», escrito o dictado, se resuelve en `CommandService.resolve` como el comando tipado `axx.spaces.members.add` ({act, space}).
  - Lo ejecuta `ActionExecutor` con `SpaceMembersTool`, que reutiliza `SpacesService.members`: el mismo fence de revisión, la misma validación de ACTS y la regla del responsable que arrastrar un Act.
  - Busca el Space por id o por un nombre único y nunca elige entre varios. Repetir la orden es idempotente. La verificación lee los miembros del Space después de asignar.
  - No concede herramientas ni permisos; solo decide a quién se enruta el trabajo del Space.
  - Defecto aparte: `test_command_library::pre_dispatch_rejection` fallaba de forma intermitente también en el baseline. `operations()` ordenaba solo por `created_at` y dos operaciones del mismo instante salían en orden arbitrario. Se añadió `rowid DESC` como desempate: 12 de 12 PASS.
  - Pruebas:
    - `test_spaces_service.py`: +1 prueba de extremo a extremo. Comprueba que texto y voz resuelven igual, la ejecución verificada, la idempotencia, que un Space desconocido se rechaza y que un Act desconocido no se resuelve a este comando.
    - Suites de comandos, Spaces y espacios de trabajo: 121 PASS / 84 subtests.
    - Registros y contratos: 37 PASS.
  - Sin probar en NATIVE: el dictado real desde LIVE.
- G6 · Menos texto en Imágenes, Sonido, Dictado/Conversar por voz, Lector, Transcripción, Capacidades, Espacio de trabajo e Inteligencia:
  - Los paneles se eligieron midiendo las palabras de cada vista.
  - Cada descripción queda en una línea y conserva sus garantías: la imagen no sale del equipo; el dictado solo con autorización, nunca en contraseñas, y el reconocimiento del navegador puede enviar audio a su proveedor; la transcripción no identifica hablantes y nada va al modelo sin Preparar consulta y Enviar; el lector no lee otras pestañas.
  - Texto visible medido (caracteres): Dictado 423→274, Lector 381→203, Transcripción 395→221, Sonido 803→707, Imágenes 92→71, Capacidades 1185→1099.
  - Inteligencia repetía «Inteligencia y asistencia» como título de la ventana y otra vez en la primera tarjeta; se quitó el duplicado y el hub conserva su `aria-label`.
  - Capturas: `build/skyline/g6-before|g6-after/*.png` (BROWSER_FIXTURE, host nativo simulado).
  - Pruebas: phase7, lanzadores del catálogo, `test-sound-runtime`, `test-dictation-runtime` y `test-simplicity-ui` PASS. Esta última esperaba el título duplicado; ahora espera el hub por su etiqueta. `test-file-transcription.cjs` queda BLOCKED (falta el paquete npm `playwright`).
- G7 · Escenario integrado de aceptación (`backend/tests/test_g7_acceptance_scenario.py`, UNIT/integración con los servicios reales):
  - Un mismo Space recorre la jornada completa: creación idempotente, asignación de SCOUT por voz (CommandService → ActionExecutor), recurso con hash, misión con corrección, pausa y reanudación, rechazo de hibernar con la misión activa, caída y reinicio, finalización, hibernación y despertar, y traspaso verificado del recurso.
  - Cada efecto se cuenta en el límite del motor de misiones: repetir la petición, reiniciar o repetir la asignación nunca lanza una segunda misión ni repite un control.
  - Tras un reinicio, la ejecución queda UNCERTAIN y no se declara viva: no admite controles ni una misión nueva hasta que el motor informe el resultado. Con el motor real, la misión cuyo hilo murió con el proceso vuelve como `interrupted`; el Space la concilia como INTERRUPTED y vuelve a aceptar trabajo.
  - La primera versión de la prueba esperaba RUNNING después del reinicio. El código conserva UNCERTAIN a propósito (`bind_missions`), así que se corrigió la expectativa, no el producto.
  - Resultado: 2 PASS, estable en 3 repeticiones. Suites vecinas (Spaces, contexto de misión, delegación): 24 PASS.
  - Sin probar en NATIVE: la caída real del proceso instalado y la conversación con un modelo durante la misión.
- G5 · Autorización P0–P6 e iniciativa I0–I4, exhaustivas (`backend/tests/test_authorization_exhaustive.py`, 205 PASS):
  - Cada nivel P0–P6 se cruza con cada clase de efecto: la decisión coincide con la matriz declarada.
  - Ningún nivel superior concede menos que uno inferior, y ningún efecto irreversible se ejecuta sin preguntar.
  - Las anulaciones (hard deny, pausa, revocación, expiración) ganan en cada celda, y sin objetivo estructurado ningún efecto se permite, ni en P6.
  - Cada nivel P0–P6 se cruza con cada iniciativa I0–I4: la iniciativa solo restringe. Nunca cambia el nivel de la sesión ni permite actuar en P0–P2.
  - Las mutaciones de prueba se detectan: abrir una compra en P3 o quitar la barrera de P0–P2 en el gobernador hace fallar las pruebas.
  - Sin defectos de producto encontrados. R30/R31 siguen PARTIAL hasta verificarlos en la app instalada.
- Punto 7 · Contraste, responsive, DPI, CPU/RAM y liberación (BROWSER_FIXTURE y UNIT, candidato frente a baseline e7b29f4d):
  - `presence_036_responsive_audit.py` (4 clases de ventana: 1024×768 al 100 %, 1366×768 al 125 %, 1920×1080 al 150 % y 1536×816 al 200 %; temas y vistas críticas). Candidato y baseline dan PASS idéntico: 296 filas, 0 fallos de contraste WCAG, 0 controles sin nombre accesible, 0 desbordes. Informes en `build/skyline/RESPONSIVE_AUDIT.head.json` y `.base-e7b29f4d.json`.
  - Coste de Spaces Studio medido con CDP, 30 s a 1366×768, dos ejecuciones por versión (`build/skyline/perf-spaces-head-vs-base.txt`):
    - CPU de tareas: cerrado 7,7 s frente a 7,6 s; Resumen 4,0–4,2 s frente a 4,0–4,1 s; En vivo 3,9–4,0 s frente a 4,0–4,2 s. Dentro del ruido entre ejecuciones.
    - Heap final: 9–15 MB en ambas versiones, sin crecimiento sostenido.
    - En vivo, el candidato añade unas 36 peticiones en 30 s (≈1,2/s): es el refresco adaptativo deliberado (detalle, cursores y miniatura).
  - Liberación de procesos ASR y MOSS: `test_asr_idle_release`, `test_presence_independent_asr` y `test_presence_independent_moss`, 17 PASS.
  - Observación sin cambio: con Spaces cerrado hay unas 17 llamadas por segundo a `backendRequest`, igual en el baseline. Proceden de sondeos deliberados documentados en el código: la cola de UI de AX Connect y los eventos del avatar remoto cada 300 ms, más los estados móviles. Reducirlos afectaría la latencia de AX Connect y del teléfono, así que no se tocan sin medirlo en NATIVE.
  - La CPU absoluta procede de Chromium headless con WebGL por software, no de la GPU del equipo. CPU, RAM y latencia NATIVE quedan pendientes de una instalación autorizada.
- G6 (2.º lote) · Menos texto en Experiencia, Voces, Traducción, Morph UI, Avisos, Capacidades e Inteligencia:
  - Once descripciones en una línea, con sus límites intactos: cerrar menús no cancela la tarea; una voz ausente nunca se sustituye; nada va a otro proveedor sin tu acción; las personalidades de ficción solo hablan, nunca ejecutan, y tu voz tiene prioridad; las ventanas auxiliares son del navegador, no nativas.
  - Texto visible (caracteres): Experiencia 280→243, Voces 399→341, Traducción 191→133, Morph UI 296→183, Avisos 114→86. Capturas en `build/skyline/g6b-before|g6b-after`.
  - phase7 y la auditoría responsive (296 filas, 0 fallos) PASS.
  - Defecto del arnés encontrado y corregido: la puerta de lanzadores del catálogo fallaba de forma intermitente al cargar el renderer. Causa medida: al fallar, el documento estaba completo pero algunos scripts devolvían `ERR_CONNECTION_REFUSED` y faltaba `Axx.interfaceTheme`. El servidor estático de la prueba usaba la cola de escucha por defecto de Python (5) y Windows rechazaba conexiones cuando el renderer pide unos 100 scripts a la vez. No afecta a la app, que carga sus recursos con Tauri. Se amplió la cola a 128 en `test-apex-catalog.py` y `verify-personalization.py`: antes 3 de 8 PASS, después 5 de 5 PASS; personalización PASS.
  - Otros 11 scripts de prueba usan el mismo servidor por defecto y quedan expuestos al mismo fallo intermitente.
  - Punto 5 · Enrutado de inteligencia en código: el perfil prefiere DeepSeek Flash para tareas rápidas y MiMo Pro para razonamiento complejo; reserva del 30 % y `auto_purchase_credits=false`. Seis suites (inteligencia, LIVE, Native, OMEGA, One Touch, Simplicity): 69 PASS. La llamada real con la clave del Vault queda pendiente de NATIVE.
- Observación nativa de la 0.37.1 instalada: al pulsar «Mostrar AXX Notch» aparecen sus controles reales (expandir, superficie ampliada, desacoplar a avatar 3D). La captura en segundo plano de la ventana transparente sale negra, así que la apariencia sigue NOT_VERIFIED hasta la revisión del propietario.
- Instalación 0.37.1 (2026-12-20), autorizada por el propietario («actualiza mi axx»):
  - Build desde `7462e926` con el árbol limpio y entorno Python nuevo instalado del lock con hashes (117 paquetes; verificación PASS).
  - Para llegar a ese build hubo que corregir dos cosas:
    - Cinco `requirements-*.txt` del worktree conservaban CRLF de un checkout anterior a `434504ae`. El contenido era idéntico a git, así que se restauraron.
    - El check del convertidor de `build-windows.ps1` (b3b4cdb4) no sobrevivía al quoting de Windows PowerShell 5.1. Corregido en `7462e926`; `scripts/test_release.py` 33 PASS.
    - El worker de dictado necesita `-WorkerTargetDirectory C:\axt\dict` por MAX_PATH; con ese directorio su `cargo test` pasa (2 PASS).
  - Defender, con la protección activa:
    - Preflight antes del build y del instalador: 0 amenazas AXX activas.
    - Escaneo `MpCmdRun -ScanType 3 -DisableRemediation` del instalador, Axx.exe, axx-backend.exe, axx-dictation-asr.exe y `dist/axx-backend`: sin amenazas. Los hashes coinciden con el recibo.
    - Sin detecciones nuevas tras la instalación.
  - Instalador `Axx_0.37.1_x64-setup.exe` (sha256 4FFB12A0…CC98), exit 0.
  - `installed-files.json` PASS: Axx.exe instalado 2d3b25e4… y 36 avisos de licencia.
  - `installed-runtime.json`: INSTALLED_RUNTIME_STARTED. La ventana nativa es visible y el backend responde.
  - Recibos en `build/release-current/` (no versionados).
  - Pendiente:
    - Aceptación visual nativa del propietario.
    - Publicación en GitHub: requiere `main` y autorización expresa; la descarga pública sigue en 0.30.0.
    - Android sin cambios.

- **PROJECT RESTORE (2026-12-21), diagnóstico sobre la app instalada.** Instalada 0.37.1 desde `95c27153` (instalador exit 0, archivos PASS, runtime INSTALLED_RUNTIME_STARTED, Defender 14→14 sin detecciones nuevas; carpeta instalada escaneada limpia). Pruebas reales lanzando el Axx.exe instalado con el gancho `AXX_OWNER_SESSION_FILE` y CDP de WebView2, con los datos reales del propietario; ningún secreto leído ni impreso.
  - **AX Connect, causa raíz:** el pin exacto `codex-cli 0.160.0` (variable de usuario `AXX_CODEX_PATH`) recibe un catálogo antiguo; `model/list` se sirve por versión del cliente. Medido por JSON-RPC real: 0.160.0 → 6 modelos (gpt-6.1-*); 0.178.0 y 0.179-alpha → 9 (gpt-6.3-astra, gpt-6.2-astra, gpt-6.2-sol…). `initialize`, `config/read`, `account/read`, `model/list` idénticos en las tres. Corrección: matriz `VERIFIED_CODEX_VERSIONS = ('0.178.0','0.160.0')`, se elige la más nueva verificada instalada (versión leída del binario; alpha nunca), `status()` informa la versión cargada, catálogo con paginación y estados `fresh/stale/unavailable` + `catalog_error`; un fallo conserva la última lista válida solo para la misma cuenta; cambio de cuenta o reconexión la vuelve a leer (máximo una consulta por minuto si falla). **PASS_REAL (fuente):** `CodexProvider` canónico eligió 0.178.0 y completó un turno real en gpt-6.3-astra ("OK", 15,4 s). Antes del reinicio de ventana el mismo turno devolvió `LIMIT_REACHED` correctamente: Plus al 100 % en 5 h (reinicio 01:39), 63 % semanal; sin créditos alternativos. Aún no instalado.
  - **Chat: PASS_REAL instalado.** Mensaje real por el compositor (`#chat-send`) del Axx instalado → Ollama Cloud `axx1.1` / deepseek-v4.1-flash:1214 → respuesta renderizada en 6,7 s, sin errores de consola. Proveedores observados: Ollama Cloud `axxx3` devuelve 402 (pago requerido) y Gemini `axx55` (gemini-3.6-flash) 404; Gemini Live deshabilitado.
  - **Magic Pen:** se abre sobre el escritorio en estado de selección sin errores (instalado). Defecto corregido: `feature-readiness` declaraba "No se encontró Three.js" en toda build empaquetada porque buscaba un archivo que vive dentro de Axx.exe; en la app instalada Three.js r162 carga (200, 678 KB) y WebGL2 está disponible. Creación con captura/selección real: NOT_TESTED (requiere entrada de ratón real).
  - Pruebas: `backend/connect/tests` + readiness + Magic Pen HTTP **195 PASS, 1 SKIP, 1 FAIL preexistente** (`test_act_inference_has_its_own_response_contract_and_no_tools` también falla en HEAD sin cambios: su respuesta de cuotas no trae ventanas y la reserva del 30 % bloquea, comportamiento correcto). Nuevas: catálogo paginado, stale por cuenta, throttle, selección de versión. LIVE, Acts y funciones locales: NOT_TESTED en este lote.
  - **Acts, misión real en el backend instalado (2026-12-21):** "Lee notas.txt y resúmelo" → ATLAS planificó con Ollama Cloud deepseek-v4.1-flash (1 llamada, 0,0018 USD) y asignó ARCHIVE; la misión terminó `completed` pero ARCHIVE escribió un registro vacío ("0 handoffs") sin leer el archivo: **FAIL_REAL**. Causa: ARCHIVE solo archiva resultados previos y los Acts consultivos no recibían el contenido del espacio. Corrección: ARCHIVE sin trabajo previo responde la tarea; los Acts consultivos adjuntan como datos los archivos de texto que la tarea nombra, solo dentro del espacio (sin rutas fuera, enlaces ni >64 KB). Pruebas: nuevas 2 + `test_competitive_capabilities` **12 PASS** (fixture); verificación real pendiente de instalar la candidata.
  - **Proveedores, sondeo mínimo real:** Gemini `axx55`/gemini-3.6-flash responde `AXX_API_OK` (el 404 anterior ya no se reproduce; el modelo existe en su catálogo). Ollama Cloud `AXX Ultra Geometry` OK. `axxx3` devuelve **401 unauthorized**: su clave guardada no es válida; requiere que el propietario la renueve (no se tocó). La ruta R2 todavía lo lista como proveedor alternativo.
  - **LIVE (backend instalado):** sesión creada, turno de texto entendido y planificado en un solo modelo (R1 deepseek-v4.1-flash:1214, `reflex_priority`) y entregado como `followup_requested` al renderer, que responde por la ruta de Chat ya verificada. Voz (micrófono, ASR faster-whisper-base, TTS) y Gemini Native: NOT_TESTED, requieren al propietario; Gemini Live está deshabilitado en su perfil.
  - **`database is locked`:** 127 apariciones en 591 arranques del backend desde octubre, en 28 arranques y casi siempre en los primeros cientos de líneas (anticipation, identity_sync, chat purge); la sesión actual no las presenta y 12 sondeos de escritura `BEGIN IMMEDIATE` sobre `state.db` (WAL) quedaron libres. Contención intermitente de arranque; sin causa única demostrada.
  - **Canario de aislamiento AX Connect sobre 0.178.0: PASS_REAL (cobertura finita).** El script usa ahora el mismo resolvedor de producción (`select_codex`). Primera ejecución: el harness se detuvo antes del turno (`HARNESS_FEATURE_CONTROL_UNVERIFIED`) porque 0.178.0 informa `realtime_conversation` con `stage: removed` (el flag dejó de existir y siempre lee activo; 0.160.0 no lo tenía). Se admite solo ese flag retirado y solo con `stage == 'removed'`, con una aserción de que `ALLOWED_RPC` no contiene métodos realtime; cualquier otro flag activo sigue fallando. Segunda ejecución: turno real en gpt-6.3-astra (modelo exacto verificado, 18,3 s), la herramienta Axx `axx_system_telemetry` pasó por CommandService/ActionExecutor con postcondiciones, 0 aprobaciones aceptadas, ningún marcador de shell/MCP/lectura/imagen, nonce no leído, fixtures intactos. Evidencia local en `evidence/axx-connect/isolation-prepared-27dce69c8726/` (ignorada por git).
  - **Spaces: PASS_REAL instalado.** Lista (15 espacios), creación `RESTORE prueba` (LIGHT, ATLAS) y ciclo PAUSED→READY→SUSPENDED→READY→ARCHIVED persistido con revisión 1→6 releída tras cada paso; reanudar un archivado se rechaza ("Archived space cannot be resumed"). El espacio de prueba queda archivado.
  - **Companion:** `validate_companion.py` **PASS** sobre `838fdce6` (recibo `build/companion-validation.json`; validación física aparte, no ejecutada). Defender: protección en tiempo real activa, firmas al día, 14 registros históricos del 18-12 y ninguno nuevo.
## RESTORE · Spaces, Notch y funciones locales (2026-12-21)

Nada de esta sección está instalado: la aplicación instalada sigue siendo 0.37.1@95c27153.

| Función | Estado | Evidencia |
|---|---|---|
| Formas de los Acts en Spaces y Acts | PASS_FIXTURE + vista previa con los Acts reales del propietario | Causa: en modo Notch `tendrilsBlocked()` borraba todos los renderizadores, no solo el avatar flotante. `test_act_avatar_lifecycle.py`, `test-spaces-studio-ui.py` |
| Spaces dentro del Notch | PASS_FIXTURE (1440 y 390 px) | Una sola vista: Acts por su forma, el elegido animado, equipo, misión y plan. `test-spaces-acts-ui.cjs`, `test-spaces-portal.py`, 7 suites `test-notch-*` |
| Cursor al escribir una misión en el Notch | Corregido, PASS_FIXTURE | Cada actividad reconstruía el panel y quitaba el foco |
| Space «Trabajando» con la misión terminada | FAIL_REAL instalado → corregido en fuente | `listing()` no conciliaba misiones; `test_spaces_service.py` |
| Abrir aplicación por comando | FAIL_REAL instalado (Bloc de notas, 25 s) → corregido en fuente | Coherente con entrada física durante la comprobación; además un lanzamiento sin verificar bloqueaba la aplicación para siempre. `test_presence_chrome.py`, `test_unified_execution.py`. Calculadora: PASS_REAL (0,2–1,1 s) |
| Grabación de pantalla, transcripción local, voz, conversor, música, Code Studio (abrir, LSP, Git) | PASS_REAL instalado | Sondas de sesión del propietario |
| Code Studio «Ejecutar pruebas Python» | PASS_REAL en el backend compilado (5e351718) | 1 prueba ejecutada, salida 0 |
| Design Studio | PASS_FIXTURE sobre el backend compilado | 60 opciones de 6 pestañas guardan y persisten. «Intensidad de aura» no actuaba con cuatro de los seis bordes del Notch: corregido en fuente |
| Control de ventanas (leer, escribir, pulsar, cerrar) | FAIL_REAL en el backend compilado → PASS_REAL en fuente | Las aplicaciones clásicas de Windows se veían como paneles sin nombre porque el lector no registraba los proveedores de accesibilidad. Texto escrito y botón pulsado en una ventana propia; el archivo resultante coincide y la contraseña no se filtra |
| Lista de acciones `/axx-api/actions` (PC y teléfono) | FAIL → corregido en fuente (88 herramientas) | `space_members_add` no declaraba versión y rompía la respuesta completa; 95c27153 (instalada) contiene el mismo código |
| Computer Use con un Act | PASS_REAL en fuente (modelo guionizado) | `AXX_REAL_COMPUTER=1`: ventana, lectura, captura y clic reales, efecto comprobado |
| OCR de escritorio y señalamiento visual | FAIL_REAL → OCR PASS_REAL en fuente; señalamiento PASS_FIXTURE | El borde translúcido de Windows 11 cambia 1–2 niveles y la lectura se descartaba. Se admite hasta 3/255; un cambio visible se sigue rechazando |
| Guía visual, Excel, Word, PowerPoint, navegador, catálogo de aplicaciones | PASS_REAL en fuente | Baterías nativas `AXX_REAL_GUIDE`, `AXX_RUN_OFFICE_FIXTURE`, `AXX_TEST_BROWSER_NATIVE`, `AXX_RUN_BROWSER_FIXTURE`, `AXX_RUN_UIA_FIXTURE` |
| Reconocimiento de voz local | PARTIAL | 6 de 7: con voz sintética transcribió «inglese» por «inglés». Micrófono real sin probar |
| OMNIS Autopilot | FAIL (desconectado) → corregido en fuente; PASS_FIXTURE | Se creaba la misión y nadie la ejecutaba. Ahora corre en un Space con un equipo de Acts, admite pausa, continuación y cancelación, y no se repite sin que el propietario la reanude. Falta una ejecución con modelo real |
| OMNIS Guardian, relevo entre Acts, tiers, evolución | PASS_REAL en fuente (HTTP) | Un recurso ocupado por otro Act respondía 500; ahora 409 con el motivo |
| TaskGraph y herramientas de los Acts | PASS_REAL con Ollama Cloud | Misión GENESIS 1: capturas, formas, documentos y tres narrativas producidas por los Acts; en pausa por el límite diario |
| Teléfono por Tailscale · Gemini Native Live · conexión Ollama `axxx3` | BLOCKED | Requieren al propietario: iniciar sesión, autorizar uso, renovar clave |

Fallos previos no causados por este cambio: 3 en `backend/actions/tests/test_windows_automation.py` y `test_provider_capability::test_act_inference_has_its_own_response_contract_and_no_tools`.

## INSTALLED · 0.37.1 @7332fef6 (2026-12-21 18:41)

- Build receipt `build/release-current/build-result.json`: source 7332fef6, clean tree, 4 artifact hashes match; companion validation exit 0.
- Defender real-time protection on; MpCmdRun custom scan of installer, Axx.exe, `dist/axx-backend` and dictation worker: no threats; no exclusions, 0 detections in the last hour.
- `install-verified-windows.ps1`: `INSTALLED_RUNTIME_STARTED`, installer exit 0, installed-files PASS (Axx.exe differs from the release exe only by Tauri's 3-byte NSIS marker, as in earlier installs).
- PASS_REAL after install: Chat request through the installed backend, Ollama Cloud `deepseek-v4.1-flash`, answer «Tokio» in 5.8 s. Other functions not re-tested after this install: NOT_TESTED.
- Acts (cloud-only) produced the first 30 s trailer cut (`build/genesis-entrega/AXX-primer-corte-v1.mp4`, sha256 73c8805057f9…); four defects recorded by ATLAS in the same folder.
- Fixed while running the Acts: forgotten Space owner gets a closing task; a model stuck on one error hands over; folder listings, key names and scrolling in recordings; renders fail when a page image is missing.

### Matriz posinstalación (app instalada en modo prueba, CDP 9333, micrófono simulado con voz Piper)

| Función | Estado | Evidencia / causa |
|---|---|---|
| Chat · Ollama Cloud | PASS_REAL | «Tokio», 5.8 s, deepseek-v4.1-flash |
| AX Connect · sesión y catálogo | PASS_REAL | autenticado, 9 modelos reales, runtime 0.178.0 |
| AX Connect · turno | BLOCKED | cuota del plan: ventana de 5 h al 100 %, semanal al 99 %; AXX no usa créditos alternativos |
| Magic Pen · AX Connect | BLOCKED | misma cuota |
| Magic Pen · Ollama Cloud (AXX Ultra Geometry, gemma4:31b) | PASS_REAL | captura real; título y tres piezas leídos en 8.8 s; elección guardada del propietario intacta |
| LIVE · Hybrid (pregunta) | PASS_REAL | ASR local → «La capital de Francia es París», voz MOSS; barge-in cancela la tarea anterior |
| LIVE · orden de escritorio | FAIL → corregido en fuente | «La autorización cambió antes del despacho»: una receta reutilizada aportaba la memoria de otra conversación y la comprobación de despacho exigía también la propia; `CommandService` ahora la incluye (y la sigue verificando vigente) al validar |
| Chat · «Abre la calculadora de Windows.» | FAIL → corregido en fuente | el reconocedor no quitaba «de Windows»/«en mi PC» del nombre |
| LIVE · Native (Gemini) | BLOCKED | sin autorización del propietario para usar la clave |
| Herramientas locales (cronómetro, calculadora, texto, notas, tareas, imágenes, archivos, alcance, temporizador) | PASS_REAL | sonda `tools_real` |
| Traductor «Traductor de Axx» | FAIL → corregido en fuente | conexión solo-chat devolvía TASK_UNSUPPORTED; ahora traduce como turno de chat |
| Lector (voz MOSS) | PARTIAL → texto corregido | arranque en frío ~20 s mostraba «Solicitando la voz del sistema…»; en caliente 7.2 s |
| Acts / Spaces / TaskGraph | PASS_REAL | misión `mission-o2-8932f1a2c3df` produjo el primer corte del tráiler con Ollama Cloud |

Las correcciones «en fuente» llegan a la app con la próxima compilación e instalación verificadas.

### INSTALLED · 0.37.1 @f607379f (2026-12-21 21:18)

- Build: árbol limpio, 4 hashes coinciden; Defender activo, 5 escaneos sin amenazas, 0 detecciones; Companion PASS; `install-verified-windows.ps1` exit 0, installed-files PASS.
- PASS_REAL en la app instalada: LIVE Hybrid «abre la calculadora» → `axx.desktop.open_app` succeeded, postcondición verificada y Calculadora abierta; Chat «Abre la calculadora de Windows.» → abierta (5.6 s); «Traductor de Axx» traduce con la conexión solo-chat (9.2 s).
- Gemini Native: la clave ya está en Vault (conexión axx55); bloqueo real `NATIVE_DISABLED` en el perfil. Se activa en LIVE → Configuración inicial (decisión y presupuesto del propietario).
- Sondas: otra aplicación también escucha en 9333; las sondas pasaron al puerto 9341.
- Catálogo, 48 accesos abiertos uno a uno en la app instalada: 43 muestran su vista real con contenido y sin llamadas fallidas ni errores de consola. Los otros 5 no son vistas por diseño: «Enfocar ahora» arrancó un temporizador real de 25 min (cancelado tras la prueba), «Tour» inicia el recorrido guiado, «Estudio 3D» cambia al modo estudio (restaurado a presencia), Magic Pen es la capa de escritorio (PASS_REAL arriba) y Música vive en el dock/Notch: detecta la sesión de audio real y el Notch ofrece «Pausar» (PASS_REAL).
- REFLEX: PASS_REAL — «abre la calculadora» por voz se resolvió por `engine: reflex`, ruta R0, sin modelo.
- Dictado: BLOCKED por diseño — el panel de revisión exige marcar «Permitir dictado en esta sesión» (consentimiento del propietario); no se marcó por él.
- Code Studio: PASS_REAL abrir proyecto, leer archivo, LSP pylsp y diagnósticos. FAIL → corregido en fuente: «Estado Git» en una carpeta sin Git devolvía 500; ahora responde 400 con «Esta carpeta no es un repositorio Git…» (llega con la próxima instalación). «Ejecutar pruebas Python» pide confirmación del propietario; no se aceptó por él.
- NOT_TESTED: Companion físico, widgets.
- AX Connect (21:57): la ventana de 5 h se renovó (0 %), la semanal sigue al 99 % hasta su reinicio. `escalation_capacity` deja 1 % ≤ reserva 30 % → `protected`: el uso automático queda suspendido, correcto. No se gastó el 1 % restante en una prueba; el turno real se repite tras el reinicio semanal.
- OMNIS Autopilot: PASS_REAL en la app instalada — misión `restore-1797903540` → Space y run `mission-o2-2bb092674165`, `resumen.md` con tres frases correctas sobre AXX, completed en 280 s, 0,05 USD de Ollama Cloud.
- Requiere al propietario: activar Gemini Live (LIVE → Configuración inicial), consentir el dictado por sesión, conectar el teléfono para Companion, esperar el reinicio semanal de AX Connect y decidir el relanzamiento del tráiler v2.

## EVOLVE · LIVE mínimo y modelo elegible (2026-12-22, fuente)

- Índice: [PROJECT EVOLVE](PROJECT-EVOLVE.md). HUD mínimo con «Más», selector de modelo LIVE con mínimo recomendado (Ollama Cloud, API o local), elección manual sin cambio de proveedor, interrupción que cancela la respuesta en camino. UNIT + FIXTURE; instalación pendiente.
- Incidente Magic Pen (RESTORE): una prueba capturó la pantalla real en vez del fixture y se envió a Ollama Cloud; `pen_real.py` ahora aborta si la ventana del fixture no está delante. Se informó al propietario.

## RESTORE · re-prueba en la app instalada 3be48b81 (2026-12-22)

| Función | Estado | Evidencia |
|---|---|---|
| AX Connect: sesión, catálogo, ejecutor | PASS_REAL instalado | ChatGPT Plus autenticado; `catalog_state: fresh` con 9 modelos reales del runtime (por defecto gpt-6.3-astra); ejecutor conectado; sin diagnóstico |
| AX Connect: inferencia | BLOCKED (reserva) | Ventana semanal al 1 % (reinicio 26-12 20:55); la reserva del 30 % la protege. `ordinaryUsageAllowed=true` es el dato de OpenAI, no la decisión de AXX |
| Chat y LIVE por Ollama Cloud `axx1.1` | BLOCKED_EXTERNAL | Ollama Cloud responde HTTP 429 (8 intentos hoy de 1000; sin enfriamiento propio vigente). Es el límite mensual de la cuenta: «AXX Ultra Geometry» también responde 429 (sonda, abajo) |
| Mensaje de error del 429 | FAIL_REAL en 3be48b81 → PASS_REAL instalado en `645dda7a` | Se mostraba «cuota, cooldown o límite de intentos» del candidato siguiente en vez del 429 real. Ahora: «El proveedor limitó las peticiones de «axx1.1» (HTTP 429)…». Prueba de regresión falla sin el cambio y pasa con él; 99 pruebas de chat/router/Acts pasan. En la app instalada, un chat real muestra «Tu cuenta del proveedor alcanzó su límite de uso mensual (HTTP 429); afecta a todas sus conexiones…» |
| LIVE HUD, «Más», selector de modelo, Esc×2 | PASS_REAL instalado | [evidence-evolve](../recovery/evidence-evolve/README.md) |
| Catálogo, 48 accesos (regresión sobre 3be48b81) | PASS_REAL instalado | 41 abren su vista real con contenido, sin llamadas 5xx/fallidas ni errores de consola. 7 no son vistas por diseño: Alcance abre su bandeja (comprobada: «Todo, a tu alcance», pestañas, añadir archivos), Dictado su panel de consentimiento, el Tour el recorrido; Enfocar, Estudio 3D, Magic Pen y Música no se abrieron por tener efectos (sus PASS_REAL de 0.37.1@f607379f siguen vigentes) |
| Spaces: ciclo de vida (regresión sobre 3be48b81) | PASS_REAL instalado | «RESTORE regresión 22-12» (LIGHT, ATLAS): READY→PAUSED→READY→SUSPENDED→READY→ARCHIVED, revisión 1→6 releída; reanudar un archivado se rechaza (400) |
| Acts, equipos, OMNIS, supervisor, Nexus, gobernador, HYPERDRIVE, estado ambiental | PASS_REAL instalado (lectura) | 13 Acts, 11 equipos, 19 Spaces, 1 misión Autopilot; todos los endpoints responden 200; el estado ambiental incluye el nuevo campo `cursors` |
| Cursores de Acts sobre el escritorio | BLOCKED | Requiere una acción real aprobada por el propietario y un proveedor con cuota |
| Instalación `645dda7a` (0.37.1, sin publicar) | INSTALLED | Árbol limpio; hashes 4/4; Defender 4/4 sin amenazas, protección activa, 0 detecciones en 24 h; Companion PASS. Primer intento: salida 1 porque la sonda de pruebas reinició AXX durante la verificación. Segundo: archivos PASS e `INSTALLED_RUNTIME_STARTED`; `axx-backend.exe` coincide con la compilación (`ea871a83…`). El código de salida del segundo no se recogió: la consola que lo lanzó sigue esperando |
| REFLEX por voz sin cuota de proveedor (`645dda7a`) | PASS_REAL instalado | Micrófono simulado, «abre la calculadora» → ruta R0 sin modelo, `foreground_verified`, 6,2 s, respuesta hablada |
| LIVE: reabrir el micrófono | PASS_REAL instalado (micrófono simulado) | Pista cortada → «Abrir micrófono» → misma sesión y orden siguiente entendida. Micrófono físico: NOT_TESTED |
| Órdenes sobre Windows justo después de abrir AXX | FAIL_REAL en `645dda7a` → corregido en fuente | Tres órdenes seguidas fallaron durante ~45 s. WSL abre el puerto 4000 mucho antes de que la pasarela pueda atender (16:08:35 frente a 16:09:56 UTC) y AXX lo tomaba por lista. Ahora exige `/health` 200, espera hasta 150 s (antes 35 s; arranque frío medido ~100 s) y una orden cancelada no queda bloqueada. Arranque frío real con la fuente corregida: 24,9 s y `/health` 200. Sin instalar |
| LIVE dice «Te escucho por Native Live» con Native desactivado | FAIL_REAL en `645dda7a` → corregido en fuente | Al reabrir el micrófono se mostraba el modo elegido sin mirar la admisión (`allowed: false`). `test-one-touch-live-ui.py` falla sin el cambio. Sin instalar |
| Cronómetro, calculadora, texto, imágenes, ventanas abiertas, alcance, lector (`645dda7a`) | PASS_REAL instalado | «Ventanas abiertas» sale vacío si se pide con la pasarela aún arrancando (fila anterior); con ella lista, 8 ventanas. Temporizador: NOT_TESTED en esta instalación |

Sonda `/axx-api/providers/probe` (22-12): `axx1.1`/deepseek-v4.1-flash, `axx1.1`/gemma4:31b y «AXX Ultra Geometry»/gemma4:31b responden igual: HTTP 429 «reached your monthly usage limit». Es el límite mensual de la cuenta de Ollama Cloud, no de una conexión ni de AXX: cambiar a otra conexión Ollama no lo resuelve. Vías del propietario: esperar el reinicio mensual de Ollama, ampliar su plan (compra, decisión suya), esperar el reinicio semanal de AX Connect (26-12) o autorizar Gemini (`axx55`, clave en Vault) con su presupuesto. AXX no cambia de proveedor ni compra solo.

## RESTORE · versión unida 0.38.2 instalada (2026-12-22)

Une las ramas de RESTORE, Resonance, Sentinel, Microsoft, vídeos, Atmósfera/Nimbus y la edición de vídeo de Codex. Fuente `6832c50f`, subida a `claude/axx-vertex` y `codex/axx-skyline-final`; compilada desde `50e8bdca` (después solo cambian dos pruebas).

| Función | Estado | Evidencia |
|---|---|---|
| Suite de backend | 3.979 pasan, 14 fallan | 5 por pruebas desfasadas (corregidas), 4 por carga (pasan solas), 5 ya fallaban en `3b725948`: 3 de `test_windows_automation`, 2 de `test_ui_core_closures_real` |
| Instalación 0.38.2 | INSTALLED | Hashes 4/4; Defender 4/4 sin amenazas, protección activa, 0 detecciones en 24 h; Companion PASS; `providers.json` idéntico |
| Órdenes sobre Windows justo después de abrir AXX | PASS_REAL instalado | WSL parado 80 s: 14,1 s, 3,8 s y 1,3 s; antes fallaban tres seguidas |
| Chat | PASS_REAL instalado | Respuesta correcta en 11,1 s con mimo-v2.6-flash configurado |
| LIVE por voz (micrófono simulado) | PASS_REAL instalado | Orden por R0 verificada y pregunta por R1 respondida y hablada. Al reabrir el micrófono dice «Hybrid: Native Live no está disponible» y conserva la sesión. Micrófono físico: NOT_TESTED |
| Acts en Spaces con herramientas | PASS_REAL instalado | FORGE creó `notas.md` exacto en 15 s, 3 llamadas a mimo-v2.6-pro, 0,0008 USD estimados |
| Acts en Spaces sin herramientas | FAIL_REAL en 0.38.2 → corregido en fuente (0.38.3) | FORGE generaba `materials_app.py` para cualquier encargo y reintentaba con Kimi (0,0135 USD). `test_forge_without_tools.py` |
| Nombre del Act duplicado en el chat | FAIL_REAL en 0.38.2 → corregido en fuente (0.38.3) | El modelo repetía la etiqueta que ve en el historial |
| Atmósfera | PASS_REAL instalado (abre) | Panel con sus escenas, sin errores. No se lanzó ninguna escena sobre el escritorio |
| Avatar al desacoplar el Notch | PASS_REAL instalado | Tres ciclos acoplar/desacoplar por la API de la app: entero y nítido |
| Magic Pen | PARTIAL | Abre sin errores; no se repitió un dibujo real en esta versión |
| Varias ventanas con el mismo título | Decisión de diseño | `51e63f14` (18-12) trae al frente la primera ventana para que «abre Chrome» funcione con varias abiertas. `test_ambiguous_background_windows_are_not_focused` describe la regla anterior y sigue fallando; no se ha cambiado |

## RESTORE · 0.38.3 instalada y teléfono 0.2.37 (2026-12-22)

| Función | Estado | Evidencia |
|---|---|---|
| Instalación 0.38.3 | INSTALLED | Fuente `d449c66b`; hashes 4/4; Defender 4/4 sin amenazas y activo; Companion PASS; `INSTALLED_RUNTIME_STARTED` |
| Acts en Spaces sin herramientas | PASS_REAL instalado | FORGE creó el archivo pedido: 15 s, 1 llamada, 0,00009 USD |
| Ollama Cloud (Chat) | PASS_REAL instalado | «17 por 23» → 391; ruta registrada `axx1.1` / `mimo-v2.6-flash`; 17,8 s hasta ver la respuesta, 4,6 s de ellos en el modelo |
| REFLEX por voz (micrófono simulado) | PASS_REAL instalado | «abre la calculadora» → R0, sin modelo, `action_verified` en 8,3 s |
| Hybrid por voz (micrófono simulado) | PASS_REAL instalado | «capital de Francia» → R1 con `mimo-v2.6-flash`, respuesta hablada. Texto de la respuesta: no registrado por la sonda |
| Gemini Native | NOT_TESTED | `NATIVE_DISABLED`; lo activa el propietario porque gasta presupuesto |
| AX Connect: sesión y catálogo | PASS_REAL instalado | Autenticado, ejecutor listo, 9 modelos |
| AX Connect: Acts y uso automático | BLOCKED (reserva) | 1 % semanal hasta el 26-12, reserva del 30 % |
| Magic Pen: explicación y diagrama 2D | PASS_REAL instalado | Ventana de prueba propia; leyó «Circuito de riego 4827» y sus tres piezas (13 s) y dibujó un diagrama de 3 pasos (33 s). Salió por AX Connect `gpt-6.1-sol`, elegido a mano en Magic Pen: la reserva solo frena a los Acts, así que estas dos pruebas gastaron cuota semanal del propietario. 3D: NOT_TESTED |
| Catálogo, 50 accesos | PASS_REAL instalado (apertura) | 43 abren su vista sin errores. Alcance, Dictado y Música abren su panel; Magic Pen arriba; Enfocar arrancó y se canceló; Estudio 3D cambia de modo; «Las tres aperturas» muestra su tarjeta 1 / 3 |
| Acts Studio: «No se pudo cargar Acts» | FAIL_REAL → corregido en fuente (0.38.4) | Error falso: la carga del arranque fallaba y las siguientes, correctas, volvían a mostrar ese texto. `test-spaces-acts-ui.cjs` |
| Temporizador | PASS_REAL instalado | 3 s: `running` → `completed`, con aviso |
| «Conectar IA» y traductor con proveedor propio | FAIL_REAL → corregido en fuente (0.38.4) | Rechazaba `mimo-v2.6-flash`: el servidor solo anunciaba el modelo guardado en la conexión, no el elegido en Inteligencia. `test_the_owners_chosen_model_is_announced` |
| Ventanas abiertas con el avatar en el Notch | FAIL_REAL → corregido en fuente (0.38.4) | Ajustes desde la bandeja, voz o chat: la ventana se veía pero los clics la atravesaban. Arreglo probado en vivo en la app; `test-desktop-frontend.cjs` falla sin él |
| Teléfono (Samsung A21s) | PHYSICAL (instalación) | 0.2.37 (58) sobre la 0.2.36, datos conservados, «Sincronizado». Chat, voz y widgets en el teléfono: NOT_TESTED |
| Consumo de Ollama | Revisado | Las 446 llamadas de «AXX Ultra Geometry» del 22-12 son sobre todo de la misión FORJA (23:41–00:27), anterior al cambio a modelos baratos. Últimas 24 llamadas: ninguna a Kimi |

## RESTORE · 0.38.4 instalada (2026-12-22)

| Función | Estado | Evidencia |
|---|---|---|
| Instalación 0.38.4 | INSTALLED | Fuente `ae53b3f2`; hashes 4/4; Defender 4/4 sin amenazas y activo, 0 detecciones en 24 h; Companion PASS; `INSTALLED_RUNTIME_STARTED`; `providers.json` idéntico |
| Ventanas abiertas con el avatar en el Notch | PASS_REAL instalado | Notas y Alcance colocadas y con zona pulsable; al cerrarlas queda solo la del Notch. Zona comprobada en la app, sin clic físico de ratón |
| «Conectar IA» y traductor con proveedor propio | PASS_REAL instalado | Conecta; «El tanque azul está vacío.» → «The blue tank is empty.» con `mimo-v2.6-flash` |
| Acts Studio sin error falso | PASS_REAL instalado | 14 tarjetas, sin mensaje de error tras abrir AXX |
| Ctrl+Alt+Espacio | BLOCKED_EXTERNAL | Otro programa tiene la tecla (Windows 1409); AXX lo avisa y usa Alt+Mayús+A |

### Pruebas adicionales sobre la 0.38.4 instalada

| Función | Estado | Evidencia |
|---|---|---|
| Radial | PASS_REAL instalado | Chat, Archivos, Conectar IA, Todas las herramientas y Herramientas abren su destino |
| Design Lab | PASS_REAL instalado (apertura) | Abre con vista real y cierra sin cambiar preferencias. Aplicar un estilo: NOT_TESTED |
| Grabar pantalla, Espacio orgánico | PARTIAL | Vista y controles sin errores; no se grabó ni se creó un cuaderno |
| TaskGraph con dos Acts | PASS_REAL instalado | ATLAS planificó FORGE → SENTINEL (`depends_on`); archivo exacto y revisión «APROBADO»; 42 s, 0,0038 USD |
| OMNIS, supervisor, estado ambiental | PASS_REAL instalado (lectura) | HTTP 200 con datos |
| Computer Use: leer, escribir y pulsar | PASS nativo desde fuente | Ventana de prueba propia: `uia_value_readback`, botón pulsado y archivo escrito; un control inventado se rechaza. Por la app instalada exige aprobar la tarjeta: BLOCKED (propietario) |
| Repuesto de FORGE | FAIL_REAL → corregido en fuente (0.38.5) | Una respuesta vacía de MiMo Pro llamaba a Kimi; ahora `deepseek-v4.1-flash` |
| Modelo mostrado en Inteligencia | FAIL_REAL → corregido en fuente (0.38.5) | «Proveedor principal» mostraba deepseek mientras se usaba `mimo-v2.6-flash` |
| Dos pruebas UIA que fallaban | Corregidas | Ejecutan el camino de reserva que describen (`AXX_UIA_RESIDENT_POOL=0`), sin cambiar lo que exigen |

## RESTORE · 0.38.5 instalada (2026-12-22)

| Función | Estado | Evidencia |
|---|---|---|
| Instalación 0.38.5 | INSTALLED | Fuente `930791d6`; hashes 4/4; Defender 4/4 sin amenazas y activo; Companion PASS; `INSTALLED_RUNTIME_STARTED`; `providers.json` idéntico |
| Modelo mostrado en Inteligencia | PASS_REAL instalado | «axx1.1 · mimo-v2.6-flash» y «Lista · mimo-v2.6-flash» |
| Equipo FORGE → SENTINEL | PASS_REAL instalado | Archivo exacto, 96 s, ninguna llamada a Kimi. 0,0031 USD contabilizados; 9 intentos de SENTINEL no salieron de AXX (`upstream_attempted: false`, sin coste): una respuesta vacía pausó 30 s toda la conexión. Corregido en fuente, sin instalar: `test_h05_an_empty_reply_does_not_pause_the_connection_but_an_outage_does`. En esta misión FORGE no necesitó el repuesto: el cambio se comprueba con `test_syndicate_operational.py` |
| Chat y ventanas con el Notch | PASS_REAL instalado | 144 en 8 s; Notas pulsable con el avatar acoplado |

## Próxima acción exacta

1. Companion: **PASS, 268 pruebas + 1 SKIP** (16 + 155 + 90 + 8) sobre los inputs de `178de2de`; recibo en `build/companion-validation.json` (copia en `build/skyline/companion-178de2de.json`). Validación física: recibo aparte, no ejecutada. Regenerar solo si cambia un input del contrato. Regenerado sobre fae63a3f: **PASS** (16 + 155 + 90 + 8, 1 SKIP). De 298 entradas solo `backend/actions/uia_worker.ps1` difiere del commit, por la diferencia de finales de línea ya conocida. Validación física de Companion: no ejecutada.
2. Spaces: superponer cursores sobre el fotograma solo cuando el backend publique el espacio de coordenadas de la superficie; hasta entonces se listan sin dibujarlos. Integrar el visor/takeover del escritorio dentro del studio reutilizando `viewer-*`. Preservar el guard foreground de LiveGuide.
3. Reconciliar los dos fallos Win32 restantes con evidencia aislada; no marcar resuelto el timeout GDI ni la aceptación física sin ejecutarlos legítimamente.
4. CSP sobre Monaco regenerado; un único Companion sobre los inputs finales estables. Actualizar evidencia/matrices sin cambiar estados históricos por inferencia.
5. Commit/push por lotes a la rama SKYLINE; no force ni main. La recuperación ya está comprometida localmente; confirmar remoto al publicar cada lote de fuente.

## Límites vigentes

- Sin inferencias facturables nuevas, compras, modelos pesados ni cambios de perfil real/Vault. Ollama Cloud principal, DeepSeek Flash rápido, MiMo Pro complejo, Gemini Live 1 minimal y REFLEX determinista conservados. Laya opcional, AX Connect reserva 30 % y compras automáticas desactivadas.
- BYOK sin tope local conserva autorización por identidad de conexión/credencial; no elimina cuotas externas, ledger, concurrencia ni cancelación.
- La reorganización de las demás superficies, integración audiovisual y escenario integral SKYLINE no se declaran completos por recuperar código o pasar fixtures. Instalación, WebView2/DPI, voz humana/AEC, Companion físico y FF30 siguen siendo gates distintos.
- R01–R89 y FF01–FF30 conservan sus clasificaciones. El agregado OMEGA V no debe convertirse en PASS completo mientras falte aceptación obligatoria.

## Historial y referencias

El estado anterior íntegro se conserva en [historial al recuperar SKYLINE](PROJECT_INFINITY_HISTORY-SKYLINE-20261220.md), además del [historial OMEGA](PROJECT_INFINITY_HISTORY-20261218.md). Sus estados operativos son históricos; no sustituyen este checkpoint.

[EVOLVE](PROJECT-EVOLVE.md) · [VERTEX](PROJECT-VERTEX.md) · [APEX](PROJECT-APEX.md) · [APEX II](PROJECT-APEX-PHASE-II.md) · [PRESENCE](PROJECT_PRESENCE.md) · [FF01–FF30](FREEFALL-PARITY.md) · [R01–R89](PRESENCE-ACCEPTANCE.csv) · [aceptación](FINAL-ACCEPTANCE-PROCEDURE.md) · [SENTINEL](../security/SENTINEL-CODEX-HANDOFF.md) · [expediente Defender](../security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md).

## RESTORE · preparado para 0.38.6 (2026-12-22)

| Función | Estado | Evidencia y límite |
|---|---|---|
| Grabar pantalla | PASS_REAL instalado (0.38.5) | 41 fotogramas, 3,0 s, 500×234, solo mi ventana de prueba; clip borrado |
| Gemini Native en la app | FAIL_REAL → corregido en fuente | Admitido, pero `WEBSOCKETS_UNAVAILABLE`: el paquete no estaba en el lock ni en la compilación |
| Gemini bloqueado tras un corte | FAIL_REAL → corregido en fuente | El intento fallido dejó 0,50 USD apartados; al reiniciar, `METER_UNAVAILABLE` sin forma de cerrarlo. Se mantiene el bloqueo ante la duda y se añade una acción del propietario que cuenta la reserva entera como gastada |
| Tope diario de Gemini | INSTALLED (ajuste) | 20 USD al día por orden del propietario; 0,50 USD por sesión |
| Gemini Native desde fuente | PROVIDER_REAL | Conectó en 1,1 s, transcribió «¿Cuál es la capital de Francia?» y habló la respuesta ~1 s después; 0,002656 USD estimados. Solo audio, voz grabada |
| Control del PC por Chat | PASS_REAL instalado (0.38.5) | Ventana de prueba propia: tarjeta aprobada, botón pulsado, archivo escrito. Una pulsación por orden; con dos ventanas de igual título se niega y ahora lo explica |
| Dictado: reconocimiento | PASS_REAL instalado (0.38.5, micrófono simulado) | «El cardín necesita agua todos los días.» (dijo «jardín»), ASR local, `external_calls: 0`; «Colocar» lo escribió en el chat sin enviarlo |
| Dictado: permiso con el avatar en el Notch | FAIL_REAL → corregido en fuente | Panel con `visibility: hidden` si no hay hueco junto al chat, y botón recortado (400 px para 537). `test-desktop-frontend.cjs` falla sin el arreglo |
| Design Lab: aplicar un estilo | PASS_REAL instalado (0.38.5) | «Aurora Glass» se aplicó y se guardó; el estilo del propietario se restauró byte a byte |
| Design Lab: deshacer tras aplicar | FAIL_REAL → corregido en fuente | Cada apertura empezaba sin historial. Prueba con y sin el arreglo |
| Magic Pen 3D (Gemma 4) | FAIL_REAL → corregido en fuente | Falló en la etapa 4 («Extremo de conexión inexistente») por ignorar piezas de etapas previas. La misma respuesta real compone 23 piezas con el arreglo |
| Pausa de 30 s por respuesta vacía | FAIL_REAL → corregido en fuente | `d8657375` |
| `test-dictation-runtime.cjs` | PASS con un fallo intermitente | 1 fallo de 4 (espera de 15 s al recargar); no se investigó |

## RESTORE · 0.38.6 instalado y retestado (2026-12-22)

Instalado desde `39a3dfc9`; 4 de 4 hashes, Defender activo y sin detecciones. Los fallos nuevos se corrigen en 0.38.7.

| Función | Estado | Evidencia y límite |
|---|---|---|
| Gemini Native en la app | PASS_REAL instalado | Voz grabada, solo audio: conectó en ~1 s, abrió la calculadora con efecto verificado y respondió por voz; 0,019 USD |
| Gemini: primera acción | FAIL_REAL → corregido en fuente | `KeyError: 'application'`: la herramienta no declaraba el nombre de sus campos; el modelo reintentó y perdió 4–7 s |
| LIVE: texto de AXX como «Entendido» | FAIL_REAL → corregido en fuente | El evento traía `source: model` y la interfaz no lo miraba. `test-one-touch-live-ui.py` lo cubre |
| «Dar el gasto por hecho» | PASS_REAL instalado | Contó 0,50 USD y Gemini volvió a estar disponible |
| Dictado con el avatar en el Notch | PASS_REAL instalado (micrófono simulado) | Permiso visible y pulsado con clic real; transcripción local. Micrófono físico NOT_TESTED |
| Design Lab: deshacer tras reabrir | PASS_REAL instalado | Aplicado, cerrado, reabierto y deshecho; estilo del propietario conservado |
| Magic Pen 3D (Gemma 4) | FAIL_REAL → corregido en fuente | Falló en la etapa 4: tubos escritos como extrusión y `fluid_out`/`fluid_in` tomados como tipos distintos. Con el arreglo, 2 de 3 respuestas reales guardadas componen la pieza entera; la tercera recibe un motivo corregible |
| Tarjeta de Chat «en la ventana X» | FAIL_REAL → corregido en fuente | «Pulsa el botón … en la ventana …» no encontraba la ventana; «en …» sí |
| LIVE tras «Tomar control» | FAIL_REAL → corregido en fuente | Intento del propietario a las 22:22: cada reinicio recuperaba la sesión en control manual, que rechaza `audio.start` y las órdenes; el permiso seguía en pausa. `test-live-manual-control-ui.py` lo cubre |
| Primera orden al PC | FAIL_REAL (lenta) → corregido en fuente | De 5 a 10 s instalada; en fuente 19 s la primera y 0,01 s las siguientes: todo era abrir la conexión MCP |
| Micrófono físico en LIVE | PARTIAL real | Altavoz → micrófono del portátil, modo local: capturó y oyó la frase, pero escribió «A ver la calculadora» y no actuó; ruidos del cuarto ocuparon el reconocedor 7–27 s con el PC cargado |
| Magic Pen 3D en 0.38.6 | FAIL_REAL | 0 de 4 intentos reales terminaron en la app instalada. Fuente con Gemma real: 3 de 5 antes de quitar del aviso las piezas que la etapa no puede usar |
| `codex/axx-functional-recovery@6a692cd4` | Revisada, no integrada | Acts solo cloud, arranque de la pasarela y traducción ya están resueltos aquí por otra vía; integrarla duplicaría esas piezas. Sus metadatos de visión por modelo no aplican al Chat de escritorio, que no adjunta imágenes |
| `claude/axx-project-restore-u6yrr5@dbd2b2af` | Integrada | Sonido de Dive sin duplicar; `test-dive.cjs` PASS |


## DIVE · checkpoint operativo 2026-12-29

**Rama:** `codex/axx-dive-integration` · **HEAD/remote:** `87eb3fce400f549e79a7686755175fb147fda1df` · **versión fuente:** 0.39.1.

- Build exacto PASS (7/7; árbol limpio al compilar): `build/dive/release-final-87eb3fce/build-result.json`. NSIS: 507,338,498 bytes; SHA-256 `534ED297F5DE4A8321FA6E457B912CAE9C2BA3F4EF6A47E5E09F5EA6182BF826`.
- Companion exacto PASS: 303 inputs, contract 16, backend 156 (1 skip), browser 90, selector 8. Recibo `build/dive/final-87eb3fce/companion-validation.json`.
- Cambio de identidad de ventana: 42 tests PASS y 1 SKIP. Medición de fuente Windows, 30 muestras por app: AXX p50/p95/p99 6.430/8.415/9.043 ms; Calculator 9.237/15.140/16.922 ms. No equivale a timing de instalador, comparación antes/después ni prueba end-to-end. Véase `build/dive/final-87eb3fce/window-inventory-latency.json` y el gráfico en `docs/hyperdrive/evidence/DIVE-WINDOW-EVIDENCE-87EB3FCE.png`.
- Instalación del commit `87eb3fce` BLOQUEADA por proceso activo PID 2772. El instalador oficial rechazó continuar; no se forzó el cierre. El proceso observado pertenece a `C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe`; su instalación previa corresponde al commit `31ec3d54`, no al candidato nuevo.
- Defender: protección activa, 0 detecciones AXX activas, 14 históricas, revisión Microsoft NOT_VERIFIED. Ollama Cloud: catálogo 30 modelos HTTP 200; chat HTTP 401, cero evaluaciones. `adb devices -l` no mostró dispositivo. No publicación ni aceptación física nueva.
- Captura CUA enlazada al AX de AXX devolvió imagen de Chrome. No es evidencia de aceptación visual; corregir el mapeo antes de probar acciones visuales.

**Próxima acción:** cierre normal del PID 2772; si falla, obtener autorización explícita para terminar ese PID. Luego instalar el artefacto exacto con `scripts/install-verified-windows.ps1`, verificar hashes instalados y resolver la captura de ventana. No volver a compilar ni regenerar Companion si sus inputs no cambian. Después, reautenticar Ollama en AXX Settings y continuar el delta LIVE/Lite con métricas por etapa, baseline/candidato y aceptación física. Handoff operativo completo: [DIVE-CLAUDIA-HANDOFF.md](DIVE-CLAUDIA-HANDOFF.md).
