# G1: primer incremento sobre EventHub

Registro del incremento 01. El estado vigente, incluidas migraciones y referencias
de memoria, está en [Incremento 02](INCREMENT-02-CONTEXT-CONTINUITY.md).

## Comportamiento

`backend/agents/events.py` conserva las tablas y el envelope existentes.

- Igual `event_id` retenido y contenido saneado: devuelve recibo original, con
  secuencia/timestamp, sin avanzar contador.
- Distinto contenido, conversación, run, agente o tipo: error
  `RuntimeEventValidationError`, código textual `EVENT_ID_CONFLICT`.
- Comparación de JSON canónico tras redacción: orden de claves indiferente;
  booleanos distintos de enteros. Diferencias eliminadas por redacción no se
  conservan ni distinguen eventos; no se guardan hashes de secretos.
- `BEGIN IMMEDIATE` antes de leer contador serializa hubs/procesos independientes.
- Evento y contador se confirman juntos. Crash anterior al commit no consume
  secuencia; commit seguido de ACK perdido permite repetir ID sin duplicar.
- Replay une cursor, watermark y filas en una transacción de lectura. Cursores
  desconocidos/adelantados, poda y huecos requieren snapshot. Ese snapshot es
  metadata del journal existente, no un World Model reconstruido.
- Poda monotónica, acotada al final del stream; conserva contador al vaciar filas.
- Conversaciones de 160 caracteres generan IDs válidos usando un prefijo SHA-256
  solo cuando el formato anterior excedería 160 caracteres.
- Un ID explícito que ocupa el siguiente ID generado no bloquea el stream:
  el evento local recibe un UUID opaco sin modificar el evento anterior.
- Validación previa a escritura: JSON finito, 48 propiedades raíz, profundidad 32,
  4096 nodos y máximo 256 KiB UTF-8 canónico. Timestamp con hora y offset.

## Reproducir

```powershell
python -m unittest backend.tests.test_omnis_events -q
python -m unittest backend.tests.test_multiagent_orchestration backend.tests.test_task_graph_and_superpowers backend.tests.test_phase13_routines_governor_remote_and_http -q
python docs/omnis/validate_package.py
python scripts/validate_companion.py --output build/omnis/companion-validation.json
```

Suite nueva integrada en `version-consistency.yml`: reapertura, conflicto de
scope, redacción, tres procesos escritores, cuatro hubs, muerte abrupta antes y
después de commit, rollback, cursores y límites. Prueba de replay/poda concurrente
con WAL de ensayo; no cambia journal_mode del runtime del usuario.

## Operación y rollback

Sin nuevos servicios, hilos, permisos o dependencias. Límites internos, sin
configuración por contenido observado. Conflictos/validación no muestran payload;
errores SQLite se propagan. Sin nuevos logs privados ni reintentos de efectos.

No cambia esquema SQLite ni forma de `RuntimeEvent v1`. Código anterior puede
leer las tablas; conservar base y recibos. No borrar datos ni restaurar un estado
antiguo como mecanismo de rollback del código.

## Pendientes

**G1 no está completo**: faltan contexto/proyecciones con generación, olvido
transitivo y crash journal→proyección. La deduplicación termina al podar el evento;
antes de conectar replay externo debe resolverse esa ventana con retención y
olvido. Idempotencia del evento no prueba idempotencia de una herramienta.

Replay/flight recorder aún leen todo el historial retenido. Añadir paginación y
memoria antes de Sentinel o flujos externos frecuentes. No se han activado esas
fuentes. Efectos `unknown` siguen bajo la autoridad del ejecutor.
