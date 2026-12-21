# PROJECT VERTEX / SKYLINE — índice de implementación

Estado operativo canónico: [PROJECT_INFINITY](PROJECT_INFINITY.md). Este índice solo registra los incrementos VERTEX (refinamiento de producto) y la continuación SKYLINE sobre la misma rama; no reemplaza OMEGA, APEX ni sus matrices.

- Rama: `claude/axx-vertex`, base `332cfb4f` (OMEGA local más reciente, por delante del remoto `63ad1ac5`).
- Worktree: `C:/Users/luigi/Desktop/axx2/.claude/worktrees/axx-product-refinement-277992`.
- Coordinación: Codex trabaja en paralelo en `C:/Users/luigi/.codex/worktrees/axx-0371-package/axx2` (`codex/axx-apex-phase2-closure`, último commit visto `2e10ed69`). Tiene cambios sin commit en el catálogo, LIVE y `provider_settings.py`/`server.py`. Este incremento no edita el catálogo ni los archivos LIVE de Codex. La integración debe hacerse por merge, revisando los hunks de `provider_settings.py`/`server.py`.
- Defender (lectura 2026-12-20): servicio y antivirus activos, `RealTimeProtectionEnabled=True`. Microsoft/Bearfoos sigue sin veredicto documentado: no se instala, ejecuta ni publica ninguna candidata.

## Cambios (fuente)

| Commit | Área | Qué cambia |
| --- | --- | --- |
| `e59b2b58` | BYOK sin tope local | `pay_as_you_go` solo elimina el tope local de AXX si existe una autorización del propietario ligada a la identidad de la conexión (endpoint, ruta, revisión de credencial; no el modelo). Sin autorización, o con una obsoleta, vuelve a `fixed_budget`. Cuotas del proveedor, 429, concurrencia, dedupe, ledger y `auto_purchase_credits=false` intactos. `spend_budget.set_budget_mode` es el único escritor. La UI de Proveedores pide la autorización una vez por identidad. |
| `8d541595` | Tema, Inteligencia, Música | Paleta «Obsidian» neutra como predeterminada (las paletas guardadas no cambian); en claro, grupos y campos derivan hacia blanco. Inteligencia: la causa del gris turbio era `--surface-2` indefinido; ahora usa roles del tema, superficie sólida sin blur y textos breves. Música: fuentes con etiqueta visible e icono propio, error una sola vez con el siguiente paso, medidor vacío oculto y texto del minirreproductor aclarado. |
| `17453e60` | Spaces | Portal reorganizado con los mismos endpoints: resumen real, «Nuevo Space», barra de búsqueda/filtros/orden, tarjetas con estado, fijados, panel del Space (reanudar/pausar, actividad, fijar, duplicar, archivar con confirmación de irreversibilidad), compositor de misión con acción principal (Ctrl+Intro), controles y detalles técnicos plegados, misiones con estado en español. |

## Evidencia

| Comprobación | Nivel | Resultado |
| --- | --- | --- |
| Presupuesto/proveedores/Magic Pen OMNI/router (10 módulos, `-W error`) | UNIT | 64 passed, 13 subtests — `build/vertex/byok-regressions.log` |
| 36 superficies, claro/oscuro, 1366×768, movimiento reducido | BROWSER_FIXTURE | 0 errores de página, 0 peticiones externas, antes/después en `build/vertex/{before,after}-{dark,light}/` |
| Contraste de roles de texto Obsidian | SOURCE | ≥4.5:1 en todas las combinaciones medidas (mínimo 4.53) |
| Spaces/Acts UI (1440/390 × claro/oscuro) | BROWSER_FIXTURE | PASS 4/4: búsqueda, foco, filtros y reintento — `build/vertex/spaces/` |
| PROJECT SIMPLICITY hub | BROWSER_FIXTURE | PASS |
| Baseline de diseño + contrato Companion (`check_contract`) | SOURCE | OK; ningún hash protegido modificado |
| `test-system-music.cjs` | BROWSER_FIXTURE | PASS |
| `test-interface-theme.cjs` | BROWSER_FIXTURE | Aserciones funcionales PASS; falla un timeout de captura en la línea 204, que **también falla en HEAD** (entorno headless, previo) |
| `test-native-music.cjs` | BROWSER_FIXTURE | Falla «control visible sin scroll», **también en HEAD** (previo, no corregido aquí) |
| `test-native-music-windows.cjs` | NATIVE | BLOCKED: requiere `media_probe.exe` sin compilar |

Capturas conservadas: [Inteligencia antes](evidence/vertex/before-ai-light.png) / [después](evidence/vertex/after-ai-light.png), [Música antes](evidence/vertex/before-music-dark.png) / [después](evidence/vertex/after-music-dark.png), [Chat antes](evidence/vertex/before-chat-dark.png) / [después](evidence/vertex/after-chat-dark.png), [Spaces antes](evidence/vertex/before-spaces-dark.png) / [después](evidence/vertex/after-spaces-dark.png) / [390 px](evidence/vertex/after-spaces-390.png). Son del renderer real con la frontera nativa simulada; el DPR emulado no equivale a DPI físico.

## Incremento 2 — delegación multi-Act, harnesses y merge Codex

- `09516594`: integra `d3a2e60a` + `2e10ed69` de Codex (toma de control explícita y señalamiento ligado a UIA fresco) con merge revisado. Solapamiento solo en `server.py`, sin conflicto. 47 pruebas afectadas PASS.
- `3b469963`: una orden como «Pon a FORGE a programar X, a PRISM a revisar Y y a SENTINEL a verificarlo» crea un equipo de misión persistente. Su grafo da a cada Act su instrucción: los productores no dependen entre sí, los revisores van tras los productores y la verificación al final. Se ejecuta por el pipeline real `/teams/run` (TaskGraph, recibos idempotentes, handoffs, cancelación). La orden puede llegar por `compose` o por el chat. 6 pruebas nuevas, con modelo falso y pipeline real; 22 de regresión de syndicate/equipos.
- `f5b991b9`: el fixture de Música respondía `Axx.html` a toda URL ajena a `/scripts/`, así que el CSS nunca cargaba y los SVG sin tamaño empujaban el botón de reproducción ~900 px fuera del panel. Ahora usa `rendererPath`. Aserción intacta: PASS.
- Tema de interfaz, causa raíz: `OrganicTendrils.render` (`Axx.html:4142`) limpia en cada frame dos canvas de 1440×900 aunque no haya tentáculos, y la captura pasa de 5 s aislada a 23–30 s en el flujo completo. La corrección (no repintar un lienzo ya vacío) está en `Axx.html`, propiedad temporal de Codex, y queda para después del merge. El test no se modifica.
- Música Windows: `media_probe.exe` sale de código propio, `src-tauri/examples/media_probe.rs`, con `cargo build --example media_probe`. No se compila ni ejecuta porque controla sesiones multimedia reales del propietario. Aceptación nativa: BLOCKED.
- Defecto previo detectado: `test_team_flow_ui` falla igual en HEAD; el arrastre desde el puerto de salida no crea conexiones en el lienzo de equipos. Pendiente.

## Incremento 3 — Spaces, Acts y rendimiento

- `012b73e3`: `test_team_flow_ui` vuelve a pasar. Había dos defectos reales: el lienzo de equipos quedaba recortado bajo el editor, de modo que soltar una conexión caía en `<body>`; y `load()` borraba el resultado de aprobar o ejecutar una rutina.
- `749d1194`: «Hibernar» en un paso. `listing()` expone una ocupación derivada (navegador, escritorio, misiones activas) con las mismas consultas que los guardas. El portal libera con las operaciones aprobadas existentes y suspende. Prueba nueva: guarda, reinicio, reanudación y registro sin el campo derivado.
- `8e3c130c`: «Conversar con <ACT>» desde el Space vincula el chat a ese Act mediante `chooseForChat`; sus misiones siguen corriendo. El harness lo pulsa y lo verifica.
- `1649e1f4`: el etiquetado accesible reescaneaba todo el documento en cada tick. Ocupación del hilo principal en reposo: 23,75 % → 19,72 % (BROWSER_FIXTURE, CDP, `evidence/vertex/renderer-idle-{before,after}.json`), sin controles sin nombre. Nuevo `scripts/measure-renderer-idle.py`.

## Incremento 4 — Inteligencia, Smart Intake y Acts

- `ec350d70`: modos Automático y Económico sobre el perfil existente. `effective_preference()` es el único resolvedor: Automático eleva planificación, código, reparación, razonamiento, análisis y visión al orden de máxima calidad, y mantiene el resto en rápido. Los perfiles nuevos usan Automático; las preferencias guardadas no se reescriben. Corrección real: sin un modelo principal explícito, Máxima y Automático empezaban por el modelo flash guardado en la conexión. 4 pruebas nuevas; 33 directas y 76 de routing indirecto PASS.
- `25fddc12`: Smart Intake. Los archivos soltados en el Notch ofrecen Añadir al Space (intake con SHA-256), Resumir o Analizar (preparan la misión sin lanzarla) y Crear Space. Nunca se ejecutan. Probado en el harness.
- `0b3334fb`: las tarjetas de Acts muestran identidad, estado y dos acciones (Usar en el chat, Personalizar). El resto queda en «Más», con `aria-expanded`.
- Hallazgo SENTINEL: el Monaco generado en el checkout principal (`C:/Users/luigi/Desktop/axx2`, rama de otro agente) incluye DOMPurify **3.4.15**, mientras el lockfile fija **3.5.0**. Su `node_modules` tiene 3.4.18. `prepare-monaco.cjs` rechaza un sanitizador obsoleto, así que cualquier candidata debe regenerar el bundle tras `npm ci`. En este worktree, el bundle (en `.gitignore`) no existe y `test_acts_ui` / `test_acts_complete_handoff` fallan al cargar Code Studio, también en HEAD. BLOCKED hasta autorizar `npm ci`.

## Incremento 5 — superficies fuera de `Axx.html`

- `6445d02c`: las tarjetas de Spaces de navegador con sesión vinculada muestran la última captura real (`browser-preview`, caché de 30 s). Las demás no muestran imagen. Harness: miniatura presente, ausente en LIGHT y caché reutilizada.
- `fa5c73e6`: el chat mostraba el mismo estado de asistencia inactiva en tres franjas. La de Computer Use solo aparece con la asistencia activa; la barra Sentinel conserva estado y controles, con un texto más breve. Nota: `sentinel.js` forma parte de los inputs Companion; antes de publicar hay que regenerar el recibo `validate_companion`.
- `9fb9e925`: Computer Use con lenguaje llano, sin la lista REFLEX/OMNIS. La privacidad y la parada siguen completas en su sección plegada.
- `188fd162`: Convertidor con un solo título; «Operación» queda desactivado con un marcador hasta que la inspección ofrece operaciones reales.
- Magic Pen vacío en el harness: es `PREVIEW_HOST_ONLY`. En la app real abre su superposición; no es un defecto.
- Regresión consolidada: 173 PASS, 29 subtests (`build/vertex/consolidated-regression.log`).

## Incremento 6 — catálogo real y preferencias del propietario

- Catálogo oficial consultado con las credenciales ya autorizadas en Vault (solo lectura, sin inferencia ni secretos en logs; `evidence/vertex/catalog-check-20261220.json`). Ollama Cloud ofrece `deepseek-v4.1-flash`, `mimo-v2.6-pro`, `mimo-v2.6-flash`, `kimi-k2.7-code`, `deepseek-v4-pro:0813`, `glm-5.4` y `kimi-k3.1-pro`, entre 27. Gemini lista `gemini-live-1`, `gemini-live-duplex-1`, `gemini-3.8-live`, `gemini-4-live` y `gemini-3.1-flash-live-preview`.
- `35c1de84`: Rápido empieza por DeepSeek Flash y Máxima por MiMo Pro, como pidió el propietario. Los identificadores exactos van antes que sus variantes etiquetadas. 105 pruebas de routing PASS.
- Native Live mantiene `gemini-live-1`, validado y presente. `gemini-3.8-live` y `gemini-4-live` existen, pero adoptarlos exige una comparación real con consentimiento audiovisual y coste: NOT_VERIFIED, sin migración automática.
- Routing por Act: los 24 modelos declarados (principal y secundario de los 12 Acts) existen en el catálogo.

- Recibo Companion regenerado sobre la fuente VERTEX actual: **PASS**. Incluye 16 pruebas de contrato, 155 de backend (1 omitida), 90 de navegador y 8 del selector (`evidence/vertex/companion-validation-vertex.json`). Las entradas, incluido `sentinel.js`, no cambiaron durante la ejecución. Sigue sin APK ni validación física. Tras el merge con Codex habrá que regenerarlo otra vez.

- `0474aef6`: el Inicio del Notch no permitía iniciar Live. Ahora el primer acceso es Live (`Axx.freefallLive.toggle()`, la misma entrada que el chat), con estado real y desactivado si no hay API. Seis destinos en dos filas de tres. El harness Obsidian verifica la llamada y las 5 suites del Notch pasan. El recibo Companion sigue siendo válido: `notch-ui.js` no forma parte de sus entradas.

## Incremento 7 — lote de Codex terminado e integrado

El propietario pidió terminar el trabajo de Codex. Su worktree llevaba unas 8 h sin cambios (última edición a las 03:19) y no se modificó. Se tomó una instantánea de solo lectura de su diff sin commit: 13 archivos y 5 nuevos (`tracked.patch` SHA-256 `4b9c137a0fdfe295…`). Se aplicó con `git apply --3way` sobre VERTEX, sin conflictos, y se completó:

- CSP restrictiva en `tauri.conf.json`, que sustituye a `csp: null`, con excepciones y la limitación IPv6 documentadas en `docs/security/APEX-CSP.md`.
- Chat legacy loopback (`test_legacy_loopback_chat.py`): fixture corregido (`context_id` desde `get()`, `close()` en el gate simulado). Corrección de producto: `RequestError` se devolvía como 500 `STATE_UNAVAILABLE` y ahora es 400 `INVALID_REQUEST`. 9 PASS.
- Catálogo APEX (`test-apex-catalog.py`) **PASS completo**: 22 casos visuales, 47 accesos con destino real (`OPENED: 47`), fallback de navegador, disponibilidad e interacciones, 0 errores de página. Defectos de producto corregidos:
  - Tarjetas recortadas: el tema fuerza `overflow: hidden` y la rejilla de altura fija dejaba las filas en 96 px; ahora `grid-auto-rows: max-content`.
  - «Dictar donde escribes» no mostraba nada con el avatar aparcado: `home18-parked` ocultaba la barra de dictado activa.
  - «Aprende esto» declaraba `view: 'files'`, pero su destino real es `commands`.
  - Modo navegador: el `<body>` estático llevaba `native axx-resident` y el catálogo quedaba oculto fuera de Tauri; el guardián del `<head>` ya limpia esas clases.
  - El test conservaba una búsqueda de un paso anterior; se limpia antes de comprobar la disponibilidad global.
- LIVE: `test-live-client-lifecycle`, `test-live-manual-control-ui`, `test-freefall-live-ui` y `test-one-touch-live-ui` PASS. Este último estaba desactualizado respecto a `d3a2e60a` y `332cfb4f`: ahora verifica la toma y devolución de control confirmadas por el servidor y el audio nativo en la generación vigente.
- `test-renderer-csp`: BLOCKED por el Monaco generado (requiere `npm ci`).

## G1 — estabilización

- Fallo intermitente de ai-memory bajo concurrencia: dos causas reales, no «pasa aislado».
  1. La prueba de salida abrupta identificaba al hijo solo por PID (`tasklist`). Bajo carga, Windows reutiliza el PID y otro proceso parecía «sobrevivir». Ahora compara PID y hora de creación (`psutil`, fijado en el lock).
  2. La primera prueba mataba su `Popen` sin `wait()`. El objeto sin recoger emitía «still running» cuando el recolector lo liberaba durante la prueba siguiente. Ahora espera al proceso.
  Resultado: 5/5 seguidas y 6/6 simultáneas con `-W error`.
- Fixture ONE TOUCH: el stub de `/axx-api/live/control` reproduce campo por campo `{ok, result: handle_control(...), session: get_session(...)}` de `backend/live/http_api.py` y `service.py`.
- Arranque navegador/nativo: el guardián del `<head>` quita `native axx-resident` del `<body>` en el mismo microtask en que se inserta, antes del primer pintado, solo fuera de Tauri. En nativo no cambia nada.

### Cola post-merge en `Axx.html` (propiedad temporal de Codex)

Perfil de reposo sobre el tiempo ocupado: `interactiveRegions` (`Axx.html:18712`) 33 %, `sync` de Música (`:15106`) 24 %, `size` (`:16229`) 8 %. `OrganicTendrils.render` (`:4142`) limpia dos canvas de 1440×900 por frame sin tentáculos; es la causa del timeout del test de tema. El avatar sigue a 60 fps con `prefers-reduced-motion`. Las cuatro correcciones son locales y se aplicarán tras integrar el lote de Codex, con nueva medición.

## Matriz de aceptación Spaces/Acts (lista del propietario, 2026-12-20)

`build/vertex/spaces-acceptance.log`: 82 PASS en 15 módulos. Niveles: UNIT/FIXTURE salvo que se indique; nada es NATIVE ni PHYSICAL.

| Punto | Estado | Evidencia |
| --- | --- | --- |
| Crear y recuperar un Space tras reiniciar | PASS (UNIT) | `persistent_spaces_and_handoff`, `create_idempotency` |
| Asignar una misión real a un Act | PASS (FIXTURE) | `test_act_delegation` (pipeline real, modelo falso), `test_space_mission_context` |
| Dos misiones independientes | PASS (UNIT) | `parallel_spaces_and_cooperative_controls`, productores paralelos en el grafo |
| Conversar mientras un Act trabaja | PARTIAL (FIXTURE) | En Enfoque, «Preguntar» es una conversación con el Act responsable sin herramientas y con el Space como datos; «Corregir misión» es aparte (`test-spaces-studio-ui.py`, G3.3). Sin respuesta real de modelo verificada; LIVE no bloqueante sigue pendiente |
| Preview del entorno real | PARTIAL | `test_space_resource_preview`, `viewer_*` con fuentes simuladas; sin captura nativa |
| Cursores de los Acts sobre el entorno | PASS (UNIT + FIXTURE) | Clic de escritorio del Space vinculado a `space:<id>`, Act, generación y `frame_sha256`; marca sobre la vista en % del invitado, sin fugas a la capa del host, retirada de cursores obsoletos (G3.1). Sin sesión WSL real |
| Mission Flow con dependencias reales | PASS (UNIT + FIXTURE) | TaskGraph persistido al generarse; nodos, dueños, `depends_on` y estados desde `act.*`; pasos paralelos (G3.5) |
| Refresco adaptativo de En vivo | PASS (FIXTURE) | 2 s con trabajo en curso, 4–6 s en reposo, hasta 15 s con backend lento; vista del Space seleccionado cada 3 s; nada mientras la ventana está oculta (G3.4) |
| Transferir archivos entre Spaces | PASS (UNIT) | `persistent_handoff_progress_and_idempotency`, transferencias por bloques |
| Detectar conflictos entre agentes | PASS (UNIT) | `pc02_monotonic_fencing_tokens…`, `revision_and_changed_source_rejected`, `human_takeover_blocks_agent_desktop_actions_at_dispatch` |
| Tomar control y devolverlo | PASS (UNIT) | `human_takeover_exclusive_token_and_generation`, `test_live_manual_control` |
| Cancelar sin efectos duplicados | PASS (UNIT) | `cancel_during_inference_never_applies_late_patch_or_runs_next_act`, `durable_retry_returns_original_result…` |
| Recuperarse de una desconexión | PASS (UNIT) | `viewer_disconnect_reconnect_and_browser_mode`, `cancelled_transfer_survives_restart_and_resumes_from_blocks` |
| Hibernar y liberar recursos | PASS (UNIT + FIXTURE) | `test_occupancy_matches_hibernation_guards`; «Hibernar» libera y suspende en un paso |
| Reanudar sin repetir acciones | PASS (UNIT) | `scheduler_…does_not_replay_a_completed_slot`, recibos idempotentes de equipo |
| Permisos y aislamiento efectivo | PARTIAL | Fencing/consentimiento en pruebas; aislamiento físico no verificado (Windows Home, sin VM) |
| CPU, RAM y latencia | PARTIAL (BROWSER_FIXTURE) | Reposo: 19,7 % de hilo ocupado, 60 fps, heap 6–7 MB estable tras 42 superficies. Sin medición nativa: la app instalada 0.37.0 está en cuarentena por Defender |
| Diseño claro, oscuro y responsive | PASS (FIXTURE) | 36 superficies × 2 temas, Spaces 1440/390; DPR emulado, no DPI físico |

## Requiere al propietario

- **Conexión «AXX Ultra Geometry» (Ollama Cloud):** estaba en `pay_as_you_go` sin autorización registrada, así que ahora mantiene el tope local hasta que la autorices. Dónde: Proveedores → AXX Ultra Geometry → Guardar → confirmar «Sin tope local». Qué habilita: la ruta cloud de Magic Pen OMNI sin presupuesto interno. Mientras tanto, OMNI usa Codex si está verificado.
- **Defender/Microsoft:** veredicto pendiente para cualquier instalación o candidata nativa.

## Pendiente (no verificado o no hecho en este incremento)

Reorganización visual del resto de superficies (Ajustes completos, Chat, Acts, catálogo cuando Codex lo libere, Code Studio, Widgets), modos de inteligencia en una sola vista, SKYLINE (sesión multimodal unificada, equipos de Acts y handoff, ejecución de Spaces con CUA), aceptación WebView2/DPI física, voz humana/AEC y Companion físico. R01–R89 y FF01–FF30 conservan su clasificación; esta evidencia de fuente no los promueve.
