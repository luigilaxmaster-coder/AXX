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

## Requiere al propietario

- **Conexión «AXX Ultra Geometry» (Ollama Cloud):** estaba en `pay_as_you_go` sin autorización registrada, así que ahora mantiene el tope local hasta que la autorices. Dónde: Proveedores → AXX Ultra Geometry → Guardar → confirmar «Sin tope local». Qué habilita: la ruta cloud de Magic Pen OMNI sin presupuesto interno. Mientras tanto, OMNI usa Codex si está verificado.
- **Defender/Microsoft:** veredicto pendiente para cualquier instalación o candidata nativa.

## Pendiente (no verificado o no hecho en este incremento)

Reorganización visual del resto de superficies (Ajustes completos, Chat, Acts, catálogo cuando Codex lo libere, Code Studio, Widgets), modos de inteligencia en una sola vista, SKYLINE (sesión multimodal unificada, equipos de Acts y handoff, ejecución de Spaces con CUA), aceptación WebView2/DPI física, voz humana/AEC y Companion físico. R01–R89 y FF01–FF30 conservan su clasificación; esta evidencia de fuente no los promueve.
