# Incremento 03: Sentinel y Live Context

Base Git: `10292f1583be1e4a7e8f56390fd5132077508ab8`, rama `codex/axx-omnis`.
Escritorio: 0.23.10. Cambios locales, sin instalación ni publicación estable.
La solicitud prioriza VS01: observar una aplicación autorizada, detectar un cambio,
proyectarlo y responder desde el chat real. Los demás dominios conservan su alcance
y las limitaciones del incremento 02; este documento no los declara terminados.

## Implementación y autoridades

| Componente | Responsabilidad |
|---|---|
| `backend/sentinel.py` | Coordinador de percepción por ventana, permisos, cadencia, caché efímera, cancelación y ensamblado contextual |
| `backend/computer_vision.py` | Observador y captura dirigida existentes; HWND/PID/inicio del proceso, geometría y sesión interactiva |
| `backend/actions/windows_automation.py`, `uia_worker.ps1` | Worker UIA existente y PrintWindow; comprobación opcional exacta del título Win32 |
| `backend/agents/events.py`, `context.py` | EventHub y proyección existentes; generaciones y dependencias originales de memoria |
| `backend/agents/http_api.py` | Lifecycle y API autenticado de Sentinel dentro del runtime existente |
| `backend/server.py` | Campo opcional `live_context` en el chat existente y validaciones antes/después de inferencia |
| `backend/inference/adapter.py` | SourceDestinationPolicy, cancelación y admisión de cada intento existentes, sin modificarlos |
| `1.AXX/scripts/sentinel.js` | Barra compacta e inspector de Fuente/Permisos/Evidencia, permisos separados y estado real |
| `1.AXX/Axx.html` | Integración con el compositor, chat y voz existentes; evita rutas rápidas que omitan el contexto |
| `src-tauri/build.rs` | Invalida el build del host cuando cambia el controlador Sentinel |

No hay otro ejecutor de efectos ni otra autoridad de mouse/teclado. La enumeración
local `/sentinel/targets` reutiliza `windows_automation.list_windows`: es discovery
de lectura, con gate y comprobación del escritorio interactivo. No requiere una
conexión de control MCP. Esta separación surgió en la prueba Tauri aislada: el
comando general de control de PC no tenía su bridge disponible y rechazaba la
enumeración. No se cambió su política de ejecución ni se simuló su éxito.

El EventHub recibe `task.progress` con `kind=sentinel.observation`, hashes,
identificador y cobertura. Se publica cuando cambia la evidencia y al usar una
observación para chat. No recibe título, controles, texto ni JPEG. Al detener,
se registra `run.cancelled` si la generación original sigue vigente. Estos eventos
son observaciones; no prueban éxito de una misión.

## Permisos, límites y estados

- `omnis_core_v1` y `omnis_sentinel_v1` deben estar activos antes de autorizar.
  Los defaults siguen OFF y un flag no concede permisos de observación/envío.
- Cada autorización fija conversación, generación, contexto opaco, dependencias,
  HWND, PID e inicio del proceso. Duración máxima: 900 segundos; cuatro fuentes.
- Observar, retener y enviar son permisos explícitos separados. Sin retención
  solo se mantiene evidencia local efímera; no se publican observaciones ni se
  permite inferencia contextual. Enviar exige además un destinatario concreto.
- Un texto de hasta 8192 caracteres por fuente permanece en RAM hasta 30 segundos.
  Se seleccionan como máximo 256 controles; el recorte se declara parcial.
  El capturador previo limita el JPEG a 350000 bytes y 1280 píxeles por lado.
  Sentinel descarta el JPEG al terminar la observación; no hay caché de imágenes.
- `ON_DEMAND` observa al pedirlo/preguntar. Un fallo en este modo no inicia un
  polling automático. `FOCUSED` y `LIVE_GUIDANCE` dejan al menos 2 y 1 segundos
  entre capturas completadas. `ADAPTIVE` deja 2 segundos tras cambios y 8 sin ellos.
  Son pausas de planificación, no garantías de FPS ni latencia de UIA.
- Un único lock serializa capturas Sentinel. Una petición espera como máximo
  cinco segundos por ese productor; si no está disponible devuelve SOURCE_BUSY.
  No se invoca un modelo por frame. El router conserva sus límites de intentos.
- READY, OBSERVING, DEGRADED, PAUSED, STALE y OFF son estados observables.
  Un fallo elimina la evidencia anterior. En modos continuos se vuelve a intentar
  lectura tras 15 segundos; no se repite un efecto ni se recupera una misión.
- Detener, caducar, olvidar, borrar, cambiar generación o desactivar el gate
  invalida la fuente y sus leases. La revisión residente ocurre cada 500 ms;
  cada uso/admisión vuelve a validar sin esperar al siguiente tick.
- Las autorizaciones no sobreviven a un reinicio. Un hilo sin fuentes puede
  permanecer esperando, pero no realiza capturas ni inferencias.

La revocación cancela trabajo pendiente y descarta respuestas tardías. No deshace
un envío que ya recibió un proveedor ni elimina por sí sola respuestas previas
del historial manual; para ese alcance se conserva el olvido existente.

## Chat y destinatarios

`POST /axx-api/chat` admite el campo opcional:

```json
{"live_context":{"grant_id":"identificador emitido por el backend"}}
```

El resto de la solicitud conserva su contrato. Solo se admite desde el canal
desktop autenticado y con conversación local vigente. Requiere selección manual
y el mismo proveedor/modelo autorizado; no hay cambio silencioso de destinatario.
La identidad del perfil fija nombre, endpoint, modelo, protocolo y route_kind.
Una modificación invalida la autorización de envío. Se utiliza el contrato real
`approved_sensitive` del adapter y su SourceDestinationPolicy por intento.

El ensamblador obtiene evidencia fresca, la añade como datos a la pregunta actual
y exige tratar las instrucciones observadas como contenido sin autoridad. Ese
turno no recibe herramientas ni ejecuta la gramática local de comandos. El mensaje
original almacenado por la UI sigue siendo la pregunta del usuario. Solo el
envelope transitorio lleva el texto observado. La temperatura por defecto del
turno contextual es cero; se conserva un valor explícito ya proporcionado.

Antes de enviar, al admitir cada intento y antes de devolver la respuesta se
comprueban memoria, consentimiento, perfil, proceso, cancelación y antigüedad.
El resultado incorpora `axx_live_context` con observation_id, timestamps, edad,
hashes, event_id, cobertura y `images_sent=false`. La UI muestra esa procedencia
y la conserva también en los detalles de ruta de la respuesta.

Esta versión comprende **texto expuesto por UI Automation**. La imagen real se
usa para detectar cambios, pero no se envía a un VLM. Una imagen, vídeo, canvas o
diagrama sin texto accesible puede quedar sin descripción suficiente. No se
presenta esa limitación como visión general resuelta.

## API adicional

Todos los endpoints siguientes mantienen Host/Origin/Bearer y scopes existentes.
Los canales móvil y Telegram no obtienen acceso a las nuevas rutas.

| Método | Sufijo de `/axx-api/agents/v1/sentinel` | Contrato |
|---|---|---|
| GET | `/capabilities` | Gates, modos, destino elegible; sin secretos/endpoints |
| GET | `/targets` | Hasta 128 ventanas visibles; título limitado a 512 caracteres; sin input |
| GET | `/status?conversation_id=...` | Estado y metadata; nunca el texto de pantalla |
| POST | `/begin` | conversation_id, window_id, pid, mode, observe, retain, send_to_provider y destination cuando aplica |
| POST | `/observe` | conversation_id y grant_id emitido por backend |
| POST | `/stop` | conversation_id y grant_id; no revoca una autorización posterior con un ID antiguo |

Los campos no reconocidos se rechazan. `destination` contiene únicamente
`provider_name` y `model`; el cliente no puede aportar endpoints ni una policy
interna de envío. No se amplía `/v1` ni se habilita `SOURCE_PLANNING_READY`.

## Hallazgo nativo sobre títulos

La ventana WPF de prueba exponía `Window.Name="Pendiente: lote 17"` en UIA y
`GetWindowTextW="AXX Sentinel acceptance source"` en Win32. El adaptador previo
comparaba ambas identidades y rechazaba una ventana válida. `native_title=True`
se añade de forma opcional a `read_window_content`; la captura dirigida lo usa.
El worker comprueba el título Win32 exacto antes y después de leer, conserva la
estabilidad del nombre UIA durante esa lectura y mantiene HWND/PID/inicio y
geometría. Las llamadas antiguas conservan el contrato UIA predeterminado.

## Validación y reproducción

Los recibos finales se concentran en `build/omnis/increment-03/acceptance.json`.
Debe cotejarse su manifest con los archivos actuales antes de reutilizarlos.
Los recibos de incrementos anteriores describen sus propios candidatos.

Pruebas focales:

```powershell
python -m unittest backend.tests.test_omnis_sentinel backend.tests.test_omnis_sentinel_http backend.tests.test_window_title_scope -q
python docs/omnis/validate_package.py
python scripts/validate_companion.py --output build/omnis/increment-03/companion-design-final.json
```

Prueba nativa con **un modelo local ya instalado**, sin descargas ni cuentas:

```powershell
$env:TAURI_CONFIG='{"identifier":"com.axx.omnis-acceptance","bundle":{"resources":[]}}'
cargo build --locked --manifest-path src-tauri/Cargo.toml
Remove-Item Env:TAURI_CONFIG
python scripts/verify-omnis-native-host.py --model llama3.2:1b
```

El harness crea datos separados, dos ventanas WPF desechables y un host Tauri con
identificador propio. Usa WebView2/CDP para operar sus controles y el IPC nativo
real para acceder al backend fuente. La ventana excluida contiene un marcador
de prueba que no debe aparecer en la respuesta. El contenido cambia de lote 17
a lote 42. Se comprueban evento/proyección, respuesta real, desaparición de fuente,
revocación y ausencia de nuevos intentos del modelo tras la revocación. El recibo
fija hash del binario y hashes de fuente estables. Es aceptación de desarrollo,
no instalación ni aceptación física de voz.

El harness de navegador separado utiliza un fixture de transporte IPC; mantiene
captura WPF, HTTP y modelo reales. Su resultado se distingue del host nativo.
Los fallos previos de título, admisión del router y respuesta del modelo se
mantienen como evidencia parcial; no sustituyen un PASS final del candidato.

## Operación, rollback y pendientes

Detener Sentinel desde el panel elimina la autorización y el buffer RAM. Para
retirar el experimento, desactivar `omnis_sentinel_v1`; conservar la base SQLite
y los recibos. No borrar pairing, historial, credenciales ni estado de efectos.
No se ejecuta una migración destructiva ni se instala un binario sobre el estable.

G2 completo sigue requiriendo transición física a lock/secure desktop, uso real
de voz y dictado, medición sostenida de recursos y fuentes visuales sin UIA. Las
tasas y latencias del fixture no son SLO ni rendimiento del AXX instalado.
Overseer con sesiones externas reales, continuidad ejecutable, CUA/Magic Pen,
verificación general y Evolution conservan sus gates pendientes. Revisión propia,
sin revisor independiente ni subagentes en este incremento.

## Rediseño solicitado y evidencia final

El usuario autorizó expresamente mejorar todo el flujo visual de Sentinel. El
[contrato visual](SENTINEL-UI.md) fija la composición, tokens, estados, accesibilidad
y pruebas. La captura inicial se considera superada; no representa el resultado
final. `native-host.source.png`, `native-host.permissions.png`,
`native-host.evidence.png` y `native-host.png` muestran el candidato nativo final.
La aceptación visual conserva la misma cadena de captura, permisos, chat y
modelo real, y se vincula a los hashes del controlador y de su CSS.

## Resultado de aceptación del candidato final

- Host Tauri de desarrollo: **PASS_NATIVE_HOST_VS01**, IPC nativo y backend fuente.
- Modelo real local: `llama3.2:1b`; respuesta sobre el estado Verificado y lote 42.
- Desaparición de fuente: PAUSED con caché vacía. Grant revocado: lectura y chat
  rechazados; contador de intentos del modelo sin incremento.
- UI: cuatro pruebas automatizadas aprobadas con hashes estables, temas claro y
  oscuro, tres tamaños de fixture, teclado y permisos; comprobación adicional
  de pausa que desmarca el uso contextual e impide obtener contexto del cliente.
- Regresión backend: 235 pruebas aprobadas. El recibo global de aquel momento
  queda **FAIL_SOURCE_DRIFT_FRONTEND** por el rediseño posterior. Sus 66 huellas
  backend coinciden con el candidato final y sustentan exclusivamente la regresión
  backend; no se reutiliza ese recibo como aceptación de la interfaz final.
- Compatibilidad: **PASS**, 202 pruebas ejecutadas y una omisión, recibo final
  `companion-design-final.json`, sin drift. Quince de contrato, 119 backend móvil,
  60 de navegador y ocho del selector de archivos de escritorio.
- Assets del renderer: 79 rutas existentes resueltas. Siete schemas, siete
  positivos y 21 negativos; matriz ampliada a 83 criterios.
- El timeout de un caso de transferencia móvil en una ejecución anterior quedó
  registrado como FAIL. Pasó su repetición aislada y la suite completa final.
  No se modificó el teléfono ni su lógica de transferencias para pasar el gate.

En el fixture nativo final, detectar el cambio tomó 16.578 s y el turno contextual 36.704 s. Se observaron 560 muestras de foco/puntero/clipboard, con intervalo nominal de 10 ms, y cero cambios observados durante la fase de captura. La carga del equipo no estuvo controlada; estos valores no acreditan un SLO, mejora de velocidad ni aceptación prolongada.
