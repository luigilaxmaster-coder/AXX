# PROJECT DIVE — recuperación LIVE para Skydive / Freefall

**Fuente:** 0.39.1 en codex/axx-dive-integration, fix de salida en `999f43e0` sobre la integración 50d0112a. El build/instalador final se generó desde `31ec3d54` con árbol limpio; no se editó el checkout raíz ni los worktrees fuente Claude 0.40.
**Build:** PASS, 7/7 pasos. Instalador NSIS SHA-256 `ED9EB3919BE289715CB6C25837D1A07D511BB4AC71524FE2299D7C135402F597`.
**Companion:** PASS final, 303 inputs: 16 contract, 156 backend (1 skipped), 90 browser, 8 selector.
**Swarm:** 20 especialistas profesionales en cuatro teams; 19 misiones implementaron, probaron, midieron o integraron; una hizo auditoría read-only. Ver DIVE-SWARM-ROSTER.md.
**Instalación:** Windows 0.39.1 PASS desde el instalador verificado; runtime iniciado, backend autenticado por host y HTTP no autenticado 401. Cierre visible del build nuevo sin aceptar: CUA resolvió el clic sobre Chrome. No se terminó el PID 2772.
**Gates abiertos:** Ollama Cloud chat HTTP 401; no interferencia nativa INCONCLUSIVE; validación visual de salida y aceptación física de voz/acciones/concurrencia/recuperación pendientes. Defender activo, cero amenazas AXX activas, 14 detecciones históricas y revisión Microsoft NOT_VERIFIED. El PID 28320 de 0.30.1 se terminó con autorización. Android 0.2.37/code 58 debug está instalado y MainActivity quedó foreground/focused; pairing y aceptación física de funciones siguen pendientes.

## Contrato de producto

- Audio incremental alimenta detección de turnos e interrupciones; solo intenciones resueltas y autorizadas ejecutan acciones.
- REFLEX local resuelve acciones inmediatas sin esperar modelo. Ollama Cloud es principal para intención, conversación y herramientas; 401/403 bloquea sin fallback automático a AX Connect, Gemini o modelos locales.
- Grounding usa destinos observados con identidad de ventana/proceso/instancia. UIA, DOM y visión se eligen según disponibilidad; un dispatch no se presenta como efecto verificado.
- Guardian y ActionExecutor aplican alcance, revocación, cancelación, recibos y comprobación posterior.
- Acts y Spaces conservan actor, contexto, grants, lease y fencing. Cursor virtual requiere correlación con un evento real y no acredita movimiento físico.
- Nexus solo aprende candidatos con efecto verificado; promoción requiere permiso/revalidación y rollback preserva evidencia.
- Defender permanece activo; AX Connect reserva 30 %; compras automáticas desactivadas; sin modelos pesados generativos locales.

## Rutas principales

| Intención | Ruta | Límite |
|---|---|---|
| Abre Spotify | REFLEX + inventario de aplicaciones | AppID/nombre único observado; sin texto de shell |
| Baja un chin | REFLEX + contexto de ventana | Destino observado y vigente |
| ¿Qué estoy viendo? | UIA, DOM u Ollama Vision | Visión no inventa controles |
| Pulsa ese botón | Grounding + ActionExecutor | Identidad, permiso, dispatch y postcondición |
| Explícame este documento | Ollama Cloud | Contexto del documento autorizado |
| Diseña una pieza 3D | Magic Pen + modelo apropiado | Preserva UI 3D, escena y datos existentes |
| Programa esta aplicación | FORGE + Space | Grant, contexto y lease exactos |
| Revisa el trabajo de FORGE | SENTINEL | Verificación separada |
| Detente / No, haz otra cosa | Control local + nueva intención | Corrección y emergencia no se confunden con backchannel |

## Implementación

- LIVE registra reflex_resolution_ms y barge_in_signal_ms. Correcciones explícitas parciales cancelan temprano; backchannels ambiguos no cancelan.
- TTS cancel limpia solo el lease/pendientes del stream cancelado; PCM tardío no se filtra a la respuesta nueva.
- Inventario: cache miss/stale no bloquea conversación; refresh deduplicado en background. Aplicaciones desconocidas requieren coincidencia única por nombre normalizado o AppID observado.
- Windows: cerrar ventana exige process-start token observado y usa WM_CLOSE. Ctrl+W solo aplica a browser allowlisted con identidad revalidada antes de cada cierre. Antigravity, Codex y Claude Code resuelven aliases a AppID observado.
- Apps 0.40: controles nombrados con acción y readback, estado de checkbox, escritura/append verificada y Enter solo para envío explícito.
- Sistema 0.40: volumen/brillo exactos, radios, lock, energía, Settings y varias pestañas. Las acciones sensibles y radios-off requieren aprobación explícita del propietario también en misiones/model-origin/unrestricted contexts.
- Notch Música: el pill del home se oculta mientras el composer de chat está abierto y vuelve al cerrar chat.
- Mic readiness requiere etiqueta de dispositivo activa; AEC sola no basta.
- Guardian preserva scope confiable/revocación; Acts/Spaces se atan a grants/leases y LiveSession continúa acotada a conversación mientras no tenga IDs de Act/Space.
- Cursor virtual exige event ID correlacionado; Space además exige sesión, run, fencing y lease READY.
- Nexus/Action Learning exigen efecto verificado, revalidación aprobada y rollback con CAS/evidencia.

## Referencias y patrones

Las referencias se usaron para comparar arquitectura. Sus cifras no son evidencia de AXX.

| Proyecto | Patrón considerado |
|---|---|
| [Freefall](https://github.com/walidboulanouar/freefall) | Separación de audio, loop de turnos y marcas de latencia |
| [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) | Audio incremental, salida parcial y concurrencia |
| [DeskDive](https://github.com/lymvista/DeskDive) | Runtime ligero separado de permisos y verificación |
| [OpenSky](https://github.com/saadkamal/opensky) | Proveedores intercambiables y medición por tarea/modelo/condición |
| [SpaceDive](https://github.com/abuzar0013/spacedive) | Percepción, accesibilidad y takeover |
| [OpenSkydive](https://github.com/approximatelabs/OpenSkydive) | Planner separado del controlador motor |
| [CUA](https://github.com/trycua/cua) | Drivers y entorno separados; adaptador externo CUA no aceptado en AXX |
| [Microsoft UFO](https://github.com/microsoft/UFO) | Herramientas estructuradas y orquestación asíncrona |
| [LiveKit Agents](https://github.com/livekit/agents) | STT, turnos, LLM y TTS como etapas intercambiables |
| [Laya](https://github.com/NandhaKishorM/laya) | Decisiones tipadas con abstención; no ejecuta acciones por sí sola |

## Validaciones y evidencia

| Evidencia | Resultado |
|---|---|
| Apps 0.40 | 113 tests + 1.657 subtests PASS |
| Controles/sistema 0.40 | 166 tests + 1.791 subtests PASS, solapa pruebas de apps |
| Companion previo | `build/dive/final-50d0112a/companion-validation.json`; 302 inputs | PASS histórico; superseded por cambios posteriores |
| Música Notch | test-notch-ui.cjs PASS source/browser |
| Cursor virtual | test-virtual-cursors.cjs PASS source/browser, no movimiento físico |
| TTS cancelación | test-custom-speech-cancel-race.cjs y test-custom-speech.cjs PASS source/browser, no acústica |
| Rust desktop exit delta | `cargo test --release --locked --manifest-path src-tauri\Cargo.toml --lib`: 35 passed, 0 failed, 2 ignored |
| LIVE benchmark | 30 × 12 casos, 7/7 robustness; source/fixture |
| Ollama Cloud | GET catálogo 200/30 modelos; 3 chat POST 401, cero casos |
| No interferencia nativa | INCONCLUSIVE, última receipt: foco 0, puntero 214, LastInputInfo 214; corrida anterior a integración 0.40 |
| Build Windows 0.39.1 | `build/dive/release-final-999f43e0/build-result.json`; source `31ec3d54` | PASS, árbol limpio, siete pasos exit 0; instalador SHA-256 `ED9EB3919BE289715CB6C25837D1A07D511BB4AC71524FE2299D7C135402F597` |
| Companion final | `build/dive/final-999f43e0/companion-validation.json`; 303 inputs | PASS: 16 contrato, 156 backend (1 omitida), 90 browser, 8 selector |
| Windows instalado | `build/dive/release-final-999f43e0/installed-runtime.json` y `installed-files.json` | PASS: 0.39.1 iniciada; hash instalado `95876316288441ADD94594C0A22A7CAEF9B8455488B662DA94103C86B43960F5`; backend autenticado por host; HTTP sin token 401 |
| Salida visible | CUA sobre el runtime instalado | BLOCKED: el driver dirige el clic a Chrome; no se ejecutó acción ni se terminó PID 2772 |
| Android nuevo dispositivo | APK debug 0.2.37/code 58; recibos en build/dive/android-new-device/ | tests/lint/hash/firma/install PASS; Activity foreground/focus PASS. Sin captura visual, pairing, micrófono, acciones ni concurrencia |
| Publicación Windows 0.39.1 | No publicada | Instalación local PASS; publicación bloqueada por Ollama 401, Defender/Microsoft NOT_VERIFIED y aceptación instalada/física incompleta |

### Latencias nativas por etapa

Windows 11 / Python 3.12.10. Cache/UIA n=30; Get-StartApps/PowerShell n=10. p99 con menos de 100 muestras es diagnóstico de cola.

| Etapa | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|
| Inventario cache hit | 0.001 | 0.002 | 0.005 |
| Get-StartApps fresco | 1071.975 | 1127.518 | 1127.518 |
| Proceso PowerShell fijo | 181.264 | 201.178 | 201.178 |
| UIA inspect warm | 111.319 | 139.500 | 146.016 |
| UIA inicial incluido startup | 1000.640 | — | — |

LIVE source/fixture para open_app Hybrid, n=30: p50/p95/p99 7.786/13.471/14.520 ms. No mide ASR, red/modelo, sistema físico, acción completa ni primera voz. Ningún objetivo de producto (<100 ms feedback, <50 ms REFLEX, <150 ms barge-in, <500 ms acción simple, <1.5 s primera voz) está aceptado físicamente.

## Riesgos y siguientes pasos

1. El propietario reautentica Ollama Cloud desde Ajustes; después ejecutar la arena autorizada. Si sigue 401, detener y conservar routing.
2. Repetir no interferencia con atribución del input; el resultado presente es inconclusive y anterior a los deltas 0.40.
3. Resolver el destino CUA y aceptar visualmente la salida de 0.39.1; coordinar aceptación física instalada de voz, acciones, concurrencia y recuperación. Defender está activo, pero Microsoft aún no verificó las detecciones históricas.
4. No publicar hasta que Ollama Cloud, seguridad y aceptación nativa/física tengan evidencia suficiente. El build local, Companion y runtime instalado no sustituyen esos gates.
5. Claudia no repite pruebas ni build ya respaldados; ver DIVE-CLAUDIA-HANDOFF.md y DIVE-SWARM-ROSTER.md.
