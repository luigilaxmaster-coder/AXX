# Hyperdrive en Windows

## Punto de partida

Rama `codex/axx-hyperdrive`. El 14 de diciembre de 2026, el binario instalado y `origin/main` coincidían en 0.24.6. El candidato local `e59f36b` contiene `93b4dd7`, `f366402`, `e992bf5`, `ec459ef` y `91208d0`. Se recuperó por avance rápido en un árbol separado. No se importaron los cambios sin confirmar del árbol de Magic Pen. Las pruebas de Genesis pertenecen a otra revisión.

## Comprobaciones

Los registros privados se guardan en `build/hyperdrive`. Las pruebas previas de Computer Use abarcaron 55 casos, 54 aprobados y uno nativo omitido. Las ocho regresiones nuevas de ActComputer fallaron en el código anterior. Tras los cambios pasaron los 15 casos del bucle y cinco de anticipación HTTP. El ensayo de Windows pulsó un botón en una aplicación temporal mediante UIA y entrada nativa con un modelo programado.

```powershell
python -m unittest backend.tests.test_act_computer backend.tests.test_anticipation_http
# Mueve el ratón sobre una ventana temporal propia. Ejecutar con el escritorio libre.
$env:AXX_REAL_COMPUTER='1'
python -m unittest backend.tests.test_act_computer.ActComputerNativeTests
Remove-Item Env:AXX_REAL_COMPUTER
```

## Continuidad del 15 de diciembre

Estado local en `build/hyperdrive/state.json`. El registro de pruebas distingue ejecuciones previas de los controles sobre la revisión para entrega.

- PASS en Windows, 200 casos del bloque integrado con ventanas temporales, UIA, entrada, Magic Pen, TLS y equipos. PASS en 81 de continuidad y 50 de control móvil y OMNIS en ejecuciones solapadas. No sumar los grupos.
- PASS en 176 pruebas del router y 32 de consumidores. Ollama local pasó seis solicitudes de la revisión 3. NOT_VERIFIED para otros modelos reales.
- PASS en 122 de 123 pruebas de anticipación, voz y permisos. Una omitida. PASS en navegador con micrófono sintético, Notch y Connect. La traducción conserva el ámbito de memoria separado del hilo temporal de inferencia.
- PASS en 20 escrituras con comprobación local, 20 cancelaciones y 20 consultas tras reabrir el diario. Ejecutar `python scripts/benchmark-hyperdrive.py` sobre la revisión cerrada.
- La recuperación de tareas sigue usando TaskGraph, el registro de operaciones y la barrera de olvido. No repetir efectos inciertos ni iniciar la prueba de ocho horas aplazada.

## REFLEX y control del Act

- PASS en 52 pruebas de control, observación, interfaz y ejecución, incluidas dos con entrada real en ventanas Win32 temporales. La solicitud de botón exacto funcionó sin inferencia. La prueba de duplicación entre lectura y envío usa una ventana simulada.
- Las secuencias locales admiten hasta cinco pasos con condición visible. Ejemplo para una ventana autorizada con permiso UIA y límite de dos pasos o superior, `Pulsa «Siguiente» hasta ver «Revisar» y pulsa «Revisar» hasta ver «Listo»`.
- Connect notifica la llegada de recibos. Los consumidores esperan el estado persistido sin reintentar el efecto. Se mantiene el identificador de operación si se alcanza el límite de espera.
- BLOCKED la primera validación Companion por cambios en el código durante las pruebas. Repetir sobre la revisión de entrega.

## Trabajo abierto

- Verificar en conjunto el enrutamiento local, la voz, las interrupciones, la percepción, la guía y la continuidad móvil.
- Medir ejecución y recursos, revisar acceso a datos y regresiones. Una respuesta del modelo, una diferencia visual o una prueba simulada no acreditan el objetivo.
- La aprobación visual de OMNI Professional, la validación física de Android y el micrófono siguen pendientes. Mantener inactivo el candidato OMNI.
- Antes de entregar, repetir validación Companion, compilación, pruebas nativas e instalación verificadas y comprobar el hash publicado según `docs/RELEASING.md`.
