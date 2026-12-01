# Hallazgos de requisitos y continuidad protegida

Referencia de entrada `ff53672`, precedida por `37b293f` y `a01fd38`.
Se conserva todo G0–G12. No hay cambio de versión, instalación o publicación.

## Implementación conectada

`requirement_findings.py` proyecta TaskGraph y los resultados del verificador
independiente original. No crea otro registro de misiones, memoria o ejecutor.
El audit HTTP existente entrega los hallazgos; ACTs Studio los muestra dentro de
“Requisitos y continuidad”. Los watches los incluyen en su evento incremental
solo cuando cambia el fingerprint. El contexto autorizado de misiones puede
incluir identificador, requisito, categoría, prioridad y autoridad, sin bytes de
artefactos ni nuevos permisos de envío.

Cada hallazgo incluye identidad estable ligada a misión/goal hash/requisito,
versión del grafo, procedencia, digest del registro de lectura, reason code,
productores/estados, prioridad, impacto y continuación revisable. El digest del
registro no se presenta como hash del contenido de un archivo. Los outcomes del
verificador ahora conservan versiones reales de salidas (SHA256, tamaño, inode,
device y mtime), además de las entradas existentes.

| Categoría | Significado y respuesta |
|---|---|
| pending_requirement | Pendiente normal; revisar checkpoint original |
| in_progress_requirement | Propietario activo; esperar su resultado/verificador |
| owner_reconciliation_required | Operación incierta/interrumpida; observar propietario y journal |
| reported_completion_gap | Tarea reportada como completada cuyo requisito no se satisface ahora |
| verification_unavailable | Verificación indeterminada; restaurar evidencia independiente |
| artifact_conflict | Archivo existente diferente; no sobrescribir |
| unmapped_original_requirement | Requisito original sin productor tipado; revisar asociación |
| interrupted_requirement | Productor fallido/bloqueado; revisar causa y checkpoint |

No se infiere abandono por silencio, antigüedad o opinión de un modelo. Una misión
cancelada no genera propuestas de reactivación; la UI informa la cancelación.
Una tarea satisfecha deja de generar un hallazgo. Persisten las generaciones y
los controles de olvido/admisión originales.

## Corrección de una brecha de continuidad

Antes podía desaparecer el archivo de un prefijo confirmado y seguir ofreciéndose
ejecutar el sufijo. Ahora:

1. El audit identifica `reported_completion_gap` por lectura real del workspace.
2. Preparación y reanudación bloquean el efecto; el handoff también se bloquea
   antes de consumir transporte/inferencia.
3. El prefijo original permanece confirmado en su journal, sin repetición ni
   sobrescritura. Reparar su artefacto necesita revisión explícita.
4. Durante cada efecto pendiente se mantienen las leases Windows existentes
   sobre versiones de entradas y salidas confirmadas. Un editor concurrente no
   puede cambiar esos bytes dentro de la sección protegida.
5. Después de cada efecto se reabre y verifica su criterio original antes de
   completar el nodo e incorporar sus salidas al prefijo protegido.

El límite existente de 100 versiones por lease se mantiene: no se amplía para
eludir un bloqueo de una misión grande. Fuera de Windows no se finge una lease
equivalente. No se añade ejecución arbitraria ni una ruta automática de reparación.

Pruebas: `requirement-prefix-lease-tests.log` 43 ejecutadas, una omitida;
`requirements-guide-repair-tests.log` 58 ejecutadas, una omitida. Incluyen archivos
reales en workspace desechable, bloqueo de edición concurrente, prefijo borrado,
ningún efecto adicional y ningún envío al receptor con evidencia inválida.
`omnis-requirements-regression.log`: 134 aprobadas antes del último arreglo de guía.

## Regresión nativa detectada y corrección

El binario aislado SHA256 `fa6b6a12596cd3da8b0f4cfe819166f7077a43e03dd6fc29d05a691fd1ab0940`
mostró overlay y observación CUA, pero `native-requirements-integrated.json` falló
esperando la postcondición. El foco regresó y el Invoke se entregó una sola vez;
su journal conserva `unknown`. No se repite ese clic ni se convierte en éxito.

La invalidación de una lectura por un evento se confundía con revocación de su
autorización. Se introduce `SOURCE_OBSERVATION_INVALIDATED`, separado de
`SOURCE_CONTEXT_STALE`. LiveGuide conserva la sesión para el primero y la UI
repite hasta tres lecturas acotadas, ocultando el señalamiento mientras tanto.
Una revocación real sigue retirando la sesión. Las lecturas repetidas no ejecutan
input. La prueba negativa comprueba ambas ramas sin relajar frescura.

El harness puede registrar stacks privados sin variables mediante sitecustomize
en su runtime aislado; no cambia el backend estable. Captura el estado de guía
antes de cerrar WebView al fallar. Consultar el recibo nativo posterior y su hash
antes de aceptar el arreglo; una prueba focal no acredita su funcionamiento visual.

Aceptación posterior: `native-c70cadc-final.json` pasó la ventana movida sin reinicio
manual, postcondición persistida y handoff ACT local. `native-c70cadc-restart.json`
pasó el reinicio sin efectos repetidos. La ruta de observación compartida también
necesitó distinguir lectura invalidada de fuente no disponible; se agregó su prueba
concurrente. Detalle y hashes en RECOVERY-ACCEPTANCE-20261201.md.

## Límites y trabajo vigente

Este avance cubre requisitos tipados existentes (tres tipos, máximo ocho criterios
por objetivo), no extracción general de instrucciones, código TODO, todas las
pruebas de software o todas las conversaciones de proveedores. No acredita un
Autopilot general, M15, SOURCE_PLANNING_READY, aprendizaje canary, agentes externos
restantes, Android físico o las ocho horas. Sigue siendo una implementación parcial
del alcance de Forgotten Work Intelligence/Guardian, conectada a servicios reales.

`companion-recovery-final.json` aprobó la fuente de eventos anterior: 15 contratos,
119 backend (una omitida), 60 navegador y ocho selector. El recibo posterior
`companion-requirements-final.json` conserva el fallo por drift debido al arreglo
nativo realizado durante sus pruebas; los cuatro grupos terminaron sin fallos.
`companion-integrated-acceptance.json` repite las verificaciones de las fuentes
corregidas. Comprobar resultado y fingerprints antes de instalar o publicar;
no fusionar recibos antiguos.
