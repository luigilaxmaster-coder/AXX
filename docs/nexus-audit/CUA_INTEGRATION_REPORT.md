# Cua Driver · Decisión de integración

La recuperación del código encontró el observador opcional existente `backend/agents/cua_reader.py`, integrado con Sentinel y la selección de motor en `sentinel.js`. Usa Driver 0.70.2, revisión `fda4b45cea904416843d65266e83f82dcabd43ce`, hashes de tres binarios y esquema MCP fijado. Su política permite lectura acotada de una ventana y comprueba identidad y geometría. Diez pruebas locales de CAD y CUA pasaron en `build/nexus-gpt62/cad-cua-current.log`.

La decisión del observador es ADAPTED. Los efectos de CUA y Bench continúan como evaluación de referencia. `cua_effects.py` tiene pruebas de contrato y requiere consumidor productivo verificado. El ensayo local preserva el flag opcional y la elección explícita de ejecutable.

Referencia primaria a la revisión registrada en [upstream lock](./GENESIS_UPSTREAM_LOCK.json). Cua aporta contratos de observación y drivers para entornos de uso de computadora. Los términos y plataformas dependen del componente concreto. [Proyecto upstream](https://github.com/trycua/cua/tree/80ad95ff29567a2669006f2e8ac374b70ea2514d)

AXX conserva Windows UIA y Sentinel para observación, Guardian y leases para permisos, CommandService y ActionExecutor para efectos, y TaskGraph y EventHub para continuidad y recibos. La comparación local disponible corresponde al backend y al cliente existentes. El driver externo permanece en evaluación de referencia. No hay recibo de ejecución, latencia ni aislamiento de Cua Driver dentro de Nexus.

Criterio para elegir un adaptador. Requerir identidad de ventana, PID y generación, token de elemento, límites actuales, DPI y modo autorizado. Verificar un control nativo de ensayo con observación anterior y posterior. Rechazar tokens caducados, no escalar foco automáticamente y preservar el mismo ID de operación. La reversión debe poder quitar el adaptador conservando Sentinel y sus recibos.
