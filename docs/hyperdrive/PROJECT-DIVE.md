# PROJECT DIVE — recuperación LIVE para Skydive / Freefall

**Fuente:** 0.39.1 en codex/axx-dive-integration, fix de salida en commit 999f43e0 sobre la integración 50d0112a. Rama aislada desde 3dcf546f; no se editó el checkout raíz ni los worktrees fuente Claude 0.40.
**Build:** el build de 50d0112a fue PASS pero quedó superseded por el fix de salida. Rebuild limpio requerido para 999f43e0.
**Companion:** PASS previo con 302 inputs para 50d0112a; receipt nuevo de 999f43e0 pendiente.
**Swarm:** 20 especialistas profesionales en cuatro teams; 19 misiones implementaron, probaron, midieron o integraron; una hizo auditoría read-only. Ver DIVE-SWARM-ROSTER.md.
**Gates abiertos:** Ollama Cloud chat HTTP 401; no interferencia nativa INCONCLUSIVE; rebuild/Companion e instalación Windows pendientes. PID 28320 de 0.30.1 fue terminado con autorización; comprobación posterior: cero Axx.exe. Android 0.2.37/code 58 local debug instalado y MainActivity foreground/focused; pairing y aceptación física de funciones siguen pendientes.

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
| Companion | 16 contrato, 156 backend (1 skipped), 90 browser, 8 selector; receipt 302 inputs PASS |
| Música Notch | test-notch-ui.cjs PASS source/browser |
| Cursor virtual | test-virtual-cursors.cjs PASS source/browser, no movimiento físico |
| TTS cancelación | test-custom-speech-cancel-race.cjs y test-custom-speech.cjs PASS source/browser, no acústica |
| Rust desktop exit delta | `cargo test --release --locked --manifest-path src-tauri\Cargo.toml --lib`: 35 passed, 0 failed, 2 ignored |
| LIVE benchmark | 30 × 12 casos, 7/7 robustness; source/fixture |
| Ollama Cloud | GET catálogo 200/30 modelos; 3 chat POST 401, cero casos |
| No interferencia nativa | INCONCLUSIVE, última receipt: foco 0, puntero 214, LastInputInfo 214; corrida anterior a integración 0.40 |
| Build 0.39.1 anterior | PASS, source 50d0112a, siete pasos exit 0; superseded por el exit fix |
| Android nuevo dispositivo | APK debug 0.2.37/code 58; recibos en build/dive/android-new-device/ | tests/lint/hash/firma/install PASS; Activity foreground/focus PASS. Sin captura visual, pairing, micrófono, acciones ni concurrencia |
| Windows build/install/publicación | Rebuild/Companion/installer final pendientes | 0.30.1 terminó con autorización; 0.39.1 aún no instalada ni publicada |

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
3. Coordinar aceptación física instalada de voz, acciones, concurrencia y recuperación; verificar Defender antes de instalar.
4. Completar instalación/publicación solo con gates satisfechos y autorización del propietario. El build local y Companion no sustituyen esos gates.
5. Claudia no repite pruebas ni build ya respaldados; ver DIVE-CLAUDIA-HANDOFF.md y DIVE-SWARM-ROSTER.md.
