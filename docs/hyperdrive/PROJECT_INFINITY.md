# PROJECT INFINITY — estado OMEGA canónico

Este es el único estado operativo actual. La convergencia aceptada parte de `ca6032157fb85ee9b940d7d23de378abb272afb7`; el cierre delta conserva sus funcionalidades, ajustes y evidencia válida.

- Rama: `codex/axx-omega-final-convergence`.
- Worktree: `C:/Users/luigi/.codex/worktrees/axx-omega-final-convergence/axx2`.
- HEAD de implementación verificado: `4b133bfe` (el commit documental posterior incorpora este checkpoint). Localizar entrega exacta con `git log -6 --oneline` y `build/omega-final/delta-delivery.json`.
- Estado: cierre de defectos de fuente verificado; aceptación instalada y física pendiente. Desktop sigue en 0.37.0; Android mantiene su versión independiente.

## Delta cerrado

1. **PERSONAL:** el preflight valida identidad `personal`/`owner`, revisión positiva, reglas y alcance con los validadores del broker, exclusiones de credenciales, vigencia y aceptación registrada. Conserva SAVED pendiente, ACTIVE aceptado o PAUSED histórico según corresponda. Reserva 30% y compras automáticas desactivadas son obligatorias. La lectura real observó ACTIVE, revisión 1 y política válida: el gate pasó a READY sin escribir la base ni conceder permisos. Esto no acredita por sí solo un grant de ejecución o consentimiento auditado independientemente.
2. **Medidor Native:** reservas y checkpoints acumulativos transaccionales en el SQLite existente; reserva antes de crear el transporte, migración concurrente atómica y rollback íntegro. El bloqueo contable persiste tras reinicio, incluso cuando falla la escritura del propio flag: la propiedad persistida de reservas detecta dueños muertos o desconocidos. Un commit con confirmación perdida se deduplica. Cierre limpio liquida la estimación observada; deuda incierta se conserva hasta reconciliación explícita, sin reset automático. Los importes son estimaciones locales, no consumo oficial. Hybrid conserva su independencia.
3. **Sockets:** los dos WinError10038 se reprodujeron en fixtures SSE por el orden LIFO de `addCleanup`, no en el producto. La limpieza ahora ejecuta shutdown → join → comprobación del hilo → server_close. Cuatro pruebas pasan con warnings como errores; evidencia en `build/omega-final/delta-socket-warnings.log`.
4. **Routing efectivo:** ONE TOUCH utiliza los modelos guardados por sesión. DeepSeek Flash es el predeterminado rápido; MiMo Pro, el complejo; Gemini Live 1 usa minimal; REFLEX conserva R0 sin inferencia; Ollama Cloud sigue como motor operativo y Laya es opcional. El seguimiento Hybrid lleva la ruta al envío real del turno sin cambiar preferencias del chat. El seguimiento Hybrid rechaza conexiones candidatas o sin capacidad suficiente. No hubo nuevas inferencias facturables.
5. **ONE TOUCH:** reapertura de setup completo y uso de credencial Vault existente comprobados con transporte inerte, sin repetir configuración ni escribir secretos. Se reserva antes del transporte y se impide el doble inicio concurrente. Native conserva las barreras de consentimiento audiovisual y presupuesto autorizado; sin ellas permanece Hybrid.

## Validación y recibos

- Regresión afectada: **175 passed, 135 subtests**, con `-W error`; `build/omega-final/delta-regressions-final.log`.
- UI LIVE: envío de ruta, preferencias globales preservadas, falta de modelo bloqueada y AudioWorklet real en dispositivo falso; 0 errores de página. `build/omega-final/delta-routing-ui.log`.
- ONE TOUCH UI: 54 peticiones fixture, 0 errores de página; `build/omega-final/delta-one-touch-ui.log`.
- Companion regenerado por el cambio funcional de `Axx.html`: contrato 15; backend 155 (1 skip); navegador 90; selector 8. Recibo `build/omega-final/companion-delta.json`, validado contra los inputs actuales. No hubo APK, instalación ni validación telefónica nueva.
- OMEGA V de este cierre: manifiesto y recibos bajo `build/omega-final/delta-*`. La entrega exacta, hashes, pruebas y estado remoto están en `delta-delivery.json`. La matriz [R01–R89](PRESENCE-ACCEPTANCE.csv) conserva sus estados; [FF01–FF30](FREEFALL-PARITY.md) conserva su clasificación. Un PASS de fixture nunca se convierte en aceptación nativa o física.
- Las capturas y pruebas visuales previas de Spaces/Acts se conservan: `build/spaces-acts-ui/after-receipt.json`, fuente `a4ff8197`. Este delta cambia comportamiento de envío; no renueva hashes de diseño ni pretende acreditar otro rediseño visual.

## Bloqueos restantes

- Defender Bearfoos sigue sin resolución: [expediente Microsoft](../security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md). Firma sola no acredita seguridad. Sin exclusiones, restauraciones, reinstalación ni ejecución de candidatos cuestionados.
- Tras la resolución legítima: candidata segura y aceptación instalada, voz/AEC/barge-in humanos, Companion físico y FF30 de ocho horas. Las pruebas de fuente no sustituyen esas evidencias.
- No recompilar, instalar, publicar ni modificar main en este cierre. Sin compras, modelos pesados locales ni cambios del perfil real.

## Continuación y trazabilidad

El próximo paso externo es resolver el incidente Defender. Antes de usar recibos, verificar HEAD y sus hashes; si cambian inputs, regenerar solamente la evidencia invalidada. El agregador `scripts/omega_v5_acceptance.py` recibe un manifiesto de la revisión exacta y una ruta de salida nueva; `--require-complete` mantiene el fallo mientras falten gates de producto.

Historial íntegro: [snapshot anterior al delta](PROJECT_INFINITY_HISTORY-20261218.md), blob original de `ca603215:docs/hyperdrive/PROJECT_INFINITY.md`, SHA-256 `9ab0987ee6748914f59b4e386916712d3c06bc534f5e74b6c1a400d4e6acb98c`. Sus estados Current State, afirmaciones de entregas y pasajes con pérdida previa de caracteres son históricos. Se preservaron literalmente; este estado operativo usa UTF-8 válido y no reconstruye información perdida por conjetura.

Referencias vigentes: [PRESENCE](PROJECT_PRESENCE.md), [Native Intelligence](NATIVE-INTELLIGENCE.md), [ONE TOUCH](ONE-TOUCH-LIVE.md), [rescate](RESCUE-2026-12-18.md), [handoff GLM](GLM-CONSOLIDATION-HANDOFF.md), [Infinity OMNIS](../omnis/PROJECT-INFINITY.md). Las actualizaciones de rescate y el expediente Defender prevalecen sobre afirmaciones antiguas de disponibilidad o instalación.
