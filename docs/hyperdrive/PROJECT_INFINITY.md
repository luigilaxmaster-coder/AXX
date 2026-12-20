# PROJECT INFINITY — estado OMEGA / APEX canónico

Este es el único estado operativo actual. La convergencia OMEGA y su delta aceptado se conservan; APEX continúa desde `4fa8d206` sin repetir sus auditorías ni promover evidencia histórica a aceptación nueva.

- Rama: `codex/axx-omega-final-convergence`.
- Worktree: `C:/Users/luigi/.codex/worktrees/axx-omega-final-convergence/axx2`.
- HEAD de implementación APEX: `e3b8d4eb` (los commits documentales posteriores conservan este checkpoint). Catálogo: `3f550350`; SENTINEL: `b3b4cdb4`; handoff rev2 conservado en `bf78bbc6`. Localizar entrega exacta con `git log -6 --oneline` y `build/omega-final/apex-delivery.json`; `delta-delivery.json` corresponde al cierre OMEGA anterior.
- Estado: APEX conservado y candidata personal 0.37.1 en preparación; instalación registrada todavía 0.37.0. Android mantiene su versión independiente. La validación APEX anterior es histórica; el recibo nuevo requiere fuentes estables.
- VERTEX/SKYLINE (2026-12-20, rama `claude/axx-vertex` sobre `332cfb4f`): autorización explícita por conexión para BYOK sin tope local, paleta Obsidian predeterminada, Inteligencia, Música y Spaces reorganizados. Solo fuente y fixtures; sin build, instalación ni inferencias. Índice y bloqueos en [PROJECT-VERTEX](PROJECT-VERTEX.md). Defender en tiempo real: activo en la lectura de 2026-12-20.

## PHASE II activa — fuente y pruebas aisladas

- Directiva del propietario: [PROJECT-APEX-PHASE-II](PROJECT-APEX-PHASE-II.md). Prima la orden nueva de no reinstalar/publicar ni ejecutar candidatos cuestionados. Preparación binaria detenida; no hay nueva instalación ni build de backend exitoso. Mantener Defender activo; la última lectura real fue protección en tiempo real desactivada por el usuario.
- OpenCode aportó `63ad1ac5`, integrado en la rama y remoto: catálogo y controles LIVE con recibos propios. Su evidencia válida se conserva; no prueba aún la semántica completa PHASE II. Continúan pendientes búsqueda dentro de categoría sin borrar texto, disponibilidad efectiva agrupada, clics reales de los 47 destinos, fencing de captura y reconexión/autoridad.
- P0 identificados en el delta: tipado de capture, autorización por ventana/exclusiones, captura en vuelo frente a revocación y cola Native tras revocar. Corrección aislada en `codex/axx-apex-capture-closure`, worktree `C:/Users/luigi/.codex/worktrees/axx-apex-capture/axx2`, sin captura física ni proveedor.
- Entorno de 117 paquetes ya verificado permanece disponible para pruebas de fuente. Los requisitos y el manifiesto usan LF explícito para que hashes y estado Git sean portables entre worktrees Windows. Normalización sin cambios de versiones; mismo lock SHA256 `da1b912676c0205bc84be635495cd948d7ded3ea92c775bca28cef65937e8329`.
- Próximo lote: cerrar los P0 y el catálogo en fuentes estables, luego regresiones afectadas y un único Companion integrado. No recompilar mientras cambian las fuentes. Preservar avatar/radial, R01–R89/FF01–FF30, consentimiento, Vault y reserva AX Connect 30%.

## Actualización personal 0.37.1 — en preparación

- El usuario reiteró «pero actualiza mi version» y «y que funcione». Se prepara una candidata nueva desde fuentes corregidas, sin publicar/main ni restaurar o ejecutar artefactos 0.37.0 cuestionados. Esto no es un veredicto de Microsoft ni consentimiento audiovisual/presupuestario.
- Entorno aislado `build/update-0371-env`: 117 distribuciones instaladas con hashes, lock completo `requirements-windows-cp312.lock.txt`, manifiesto e informe; verificación de inventario y `pip check` PASS. NTgCalls 3.0.6 resuelve la ausencia de rueda Windows 3.0.5. Pyaes 1.6.1 admite únicamente el archivo oficial exacto revisado; setuptools 81 fijado. 12 pruebas helper, 33 de entrega y 25 funcionales PASS.
- El modo AnalysisBuild ahora omite también `cargo test` del worker y registra el skip; solo compila. Prueba de comandos reales con Cargo simulado verifica modo análisis, modo normal y fallo cerrado. No se transforma un recibo de análisis en recibo instalable.
- OpenCode continúa editando el catálogo en el worktree principal (confirmado por el usuario). Sus cambios no se revierten ni se incorporan sin cierre/verificación. El backend se prepara en worktree separado `C:/Users/luigi/.codex/worktrees/axx-0371-package/axx2`; allí no debe editarse el catálogo en paralelo.
- El usuario desactivó la protección en tiempo real durante esta preparación; lectura actual: servicio y antivirus activos, `RealTimeProtectionEnabled=false`. No se cambió Defender desde herramientas. La ejecución/prueba nativa e instalación permanecen bloqueadas hasta protección activa y análisis de los artefactos nuevos. No exclusiones ni restauración de cuarentena.
- Evidencia de este incremento: `build/release-0.37.1-personal/` y `build/update-0371-*`. Companion iniciado antes del cierre de OpenCode detectó cambios durante validación: recibo inválido, a regenerar una sola vez sobre la fuente final.

## Incremento APEX — 2026-12-19

- El alcance visual confirmado es el catálogo ampliado de seis puntos. Se conservan avatar Obsidian, radial, tentáculos y las demás vistas. 47 entradas del registro real, nombres/descripciones legibles, búsqueda y filtros; 360/390/412 CSS px en claro/oscuro y escritorio. Favoritos persistentes sin reinsertar los eliminados, errores de escritura sin falsa confirmación y arrastre sin salto al soltar.
- Evidencia: 16 combinaciones de catálogo, 12 pruebas de interacción, 4 de recursos gráficos y paridad de Design Studio en navegador. [Registro APEX](PROJECT-APEX.md) y [recibo visual](evidence/apex-catalog/receipt.json). El DPR es emulado; no sustituye DPI de Windows ni validación telefónica.
- SENTINEL rev2 aplicado: dependencias, Tokio, exclusiones y gate de lock/venv/hashes integrado con los recibos de build/publicación. 19 pruebas focalizadas y 33 de contrato de entrega pasan. El lock Windows completo, bundle, CSP y otros gates de distribución permanecen pendientes, detallados en APEX. No se compiló ningún binario ni se ejecutó candidata cuestionada; el gate Companion extrae el renderer compartido como parte de su validación de fuente.
- Recibo Companion final PASS con hashes coincidentes: 16 contrato, 155 backend (1 skip), 90 navegador y 8 selector; 268 aprobadas y una exclusión. `build/omega-final/companion-apex-final.json`, copia conservada en [evidencia APEX](evidence/companion-apex-source.json). El recibo anterior fallido/obsoleto queda como historia, sin reutilizar su estado. No APK ni aceptación física nueva.
- R01–R89, FF01–FF30 y los arreglos OMEGA de Native/Hybrid, routing, consentimiento y presupuesto permanecen conservados. Sus resultados anteriores no se vuelven a etiquetar con el HEAD nuevo. Sin inferencias facturables ni cambios de perfil, Vault o reserva AX Connect 30%.

## Delta cerrado

1. **PERSONAL:** el preflight valida identidad `personal`/`owner`, revisión positiva, reglas y alcance con los validadores del broker, exclusiones de credenciales, vigencia y aceptación registrada. Conserva SAVED pendiente, ACTIVE aceptado o PAUSED histórico según corresponda. Reserva 30% y compras automáticas desactivadas son obligatorias. La lectura real observó ACTIVE, revisión 1 y política válida: el gate pasó a READY sin escribir la base ni conceder permisos. Esto no acredita por sí solo un grant de ejecución o consentimiento auditado independientemente.
2. **Medidor Native:** reservas y checkpoints acumulativos transaccionales en el SQLite existente; reserva antes de crear el transporte, migración concurrente atómica y rollback íntegro. El bloqueo contable persiste tras reinicio, incluso cuando falla la escritura del propio flag: la propiedad persistida de reservas detecta dueños muertos o desconocidos. Un commit con confirmación perdida se deduplica. Cierre limpio liquida la estimación observada; deuda incierta se conserva hasta reconciliación explícita, sin reset automático. Los importes son estimaciones locales, no consumo oficial. Hybrid conserva su independencia.
3. **Sockets:** los dos WinError10038 se reprodujeron en fixtures SSE por el orden LIFO de `addCleanup`, no en el producto. La limpieza ahora ejecuta shutdown → join → comprobación del hilo → server_close. Cuatro pruebas pasan con warnings como errores; evidencia en `build/omega-final/delta-socket-warnings.log`.
4. **Routing efectivo:** ONE TOUCH utiliza los modelos guardados por sesión. DeepSeek Flash es el predeterminado rápido; MiMo Pro, el complejo; Gemini Live 1 usa minimal; REFLEX conserva R0 sin inferencia; Ollama Cloud sigue como motor operativo y Laya es opcional. El seguimiento Hybrid lleva la ruta al envío real del turno sin cambiar preferencias del chat. El seguimiento Hybrid rechaza conexiones candidatas o sin capacidad suficiente. No hubo nuevas inferencias facturables.
5. **ONE TOUCH:** reapertura de setup completo y uso de credencial Vault existente comprobados con transporte inerte, sin repetir configuración ni escribir secretos. Se reserva antes del transporte y se impide el doble inicio concurrente. Native conserva las barreras de consentimiento audiovisual y presupuesto autorizado; sin ellas permanece Hybrid.

## Validación y recibos OMEGA anteriores — conservados

- Regresión afectada: **175 passed, 135 subtests**, con `-W error`; `build/omega-final/delta-regressions-final.log`.
- UI LIVE: envío de ruta, preferencias globales preservadas, falta de modelo bloqueada y AudioWorklet real en dispositivo falso; 0 errores de página. `build/omega-final/delta-routing-ui.log`.
- ONE TOUCH UI: 54 peticiones fixture, 0 errores de página; `build/omega-final/delta-one-touch-ui.log`.
- Companion regenerado por el cambio funcional de `Axx.html`: contrato 15; backend 155 (1 skip); navegador 90; selector 8. Recibo `build/omega-final/companion-delta.json`, validado contra los inputs actuales. No hubo APK, instalación ni validación telefónica nueva.
- OMEGA V de este cierre: manifiesto y recibos bajo `build/omega-final/delta-*`. La entrega exacta, hashes, pruebas y estado remoto están en `delta-delivery.json`. La matriz [R01–R89](PRESENCE-ACCEPTANCE.csv) conserva sus estados; [FF01–FF30](FREEFALL-PARITY.md) conserva su clasificación. Un PASS de fixture nunca se convierte en aceptación nativa o física.
- Las capturas y pruebas visuales previas de Spaces/Acts se conservan: `build/spaces-acts-ui/after-receipt.json`, fuente `a4ff8197`. Este delta cambia comportamiento de envío; no renueva hashes de diseño ni pretende acreditar otro rediseño visual.

## Bloqueos restantes

- Defender Bearfoos sigue sin resolución: [expediente Microsoft](../security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md). Firma sola no acredita seguridad. Sin exclusiones, restauraciones, reinstalación ni ejecución de candidatos cuestionados.
- Tras la resolución legítima: candidata segura y aceptación instalada, voz/AEC/barge-in humanos, Companion físico y FF30 de ocho horas. Las pruebas de fuente no sustituyen esas evidencias.
- El cierre OMEGA/APEX anterior fue solo fuente. La solicitud posterior de actualización prepara 0.37.1; siguen prohibidos publicación/main, candidatos cuestionados, compras, modelos pesados y cambios del perfil real. Antes de ejecución e instalación nueva se exige protección activa y análisis de artefactos.

## Continuación y trazabilidad

La entrega exacta y su confirmación remota quedan en `build/omega-final/apex-delivery.json`; el agregado revisado usa `apex-input-final.json` y `apex-acceptance-v5.json`. OpenCode revisa en paralelo; sus hallazgos todavía no se han recibido. Integrar únicamente defectos concretos cuando lleguen, conservando esta evidencia. El próximo gate externo sigue siendo resolver Defender; los pendientes de distribución están detallados en APEX. Antes de usar recibos, verificar HEAD y sus hashes; si cambian inputs, regenerar solamente la evidencia invalidada. `scripts/omega_v5_acceptance.py --require-complete` conserva el exit 1 mientras falten gates de producto, aunque las regresiones de fuente pasen.

Historial íntegro: [snapshot anterior al delta](PROJECT_INFINITY_HISTORY-20261218.md), blob original de `ca603215:docs/hyperdrive/PROJECT_INFINITY.md`, SHA-256 `9ab0987ee6748914f59b4e386916712d3c06bc534f5e74b6c1a400d4e6acb98c`. Sus estados Current State, afirmaciones de entregas y pasajes con pérdida previa de caracteres son históricos. Se preservaron literalmente; este estado operativo usa UTF-8 válido y no reconstruye información perdida por conjetura.

Referencias vigentes: [PRESENCE](PROJECT_PRESENCE.md), [Native Intelligence](NATIVE-INTELLIGENCE.md), [ONE TOUCH](ONE-TOUCH-LIVE.md), [rescate](RESCUE-2026-12-18.md), [handoff GLM](GLM-CONSOLIDATION-HANDOFF.md), [Infinity OMNIS](../omnis/PROJECT-INFINITY.md). Las actualizaciones de rescate y el expediente Defender prevalecen sobre afirmaciones antiguas de disponibilidad o instalación.
