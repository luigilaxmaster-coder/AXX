# Aceptación acotada de recuperación e integración

Fuente congelada: `c70cadc81c5a0e1e9c401757d5bf767e2f66637c`, rama
`codex/axx-omnis`. Binario debug aislado SHA256
`8b96f181f2cb00abc17f5dd5c01c78c600d878107f5fb8a2bbc631af48fb3953`.
Backend de fuentes mediante AXX_DEV_SOURCE_BACKEND; **no es el backend congelado
de un instalador**. Versiones de la rama: Windows 0.23.10, Android 0.2.15/code 36.
La instalación estable no se reemplazó ni se publicó ningún artefacto.

## Recibos finales

Ruta privada relativa: `build/omnis/increment-04/`. `current-acceptance.json`
enlaza digest de cada recibo, revisión y binario. Los tres recibos nativos
enumerados abajo se cotejaron con todos sus fingerprints: **cero drift**.

| Evidencia | Resultado | Qué demuestra |
|---|---|---|
| native-c70cadc-final.json | PASS_NATIVE_I04_PARTIAL | CUA read, ventana real movida, overlay nativo, postcondición UIA persistida, ACT local y un efecto tipado pendiente |
| native-c70cadc-restart.json | PASS_NATIVE_DURABLE_RESTART | Nueva instancia del mismo binario, objetivo/archivos releídos, watch restaurado, recibos de comandos intactos y Sentinel sin autorización al reiniciar |
| native-c70cadc-reflex.json | PASS_NATIVE_REFLEX_LATENCY | Ventana WPF propia con avisos de accesibilidad explícitos, 40 consultas calientes y 32 concurrentes, cero llamadas al modelo |
| companion-4d4a4bd-final.json | PASS | 15 contratos, extracción renderer, 119 backend (una omisión), 60 navegador y ocho selector; 198 fingerprints vigentes |
| omnis-integrated-final.log | 136 aprobadas | Regresión OMNIS después de las correcciones de captura compartida/guía |
| inference-final-regression.log | 166 aprobadas | Inferencia sobre los archivos de inferencia ya estabilizados; no son 166 proveedores reales |
| requirements-guide-repair-tests.log | 58 ejecutadas, una omitida | Criterios, leases Windows, prefijo borrado, handoff bloqueado antes de transmitir, guía invalidada vs revocación |
| shared-observation-invalidation-tests.log | 30 aprobadas | Observación compartida invalidada, cancelación, sesión conservada y permisos intactos |
| dependencies-final/source.cdx.json | Inventario incompleto | 601 componentes, schema CycloneDX 1.6 validado, tres metadatos de licencia pendientes, pins Python instalados coincidentes |

Los conteos se solapan: **no sumarlos como casos únicos**. Los recibos
`companion-requirements-final.json` y `companion-integrated-acceptance.json`
conservan sus fallos por cambios de fuente durante la corrección nativa, aunque
sus grupos de tests terminaron sin fallos. Solo el recibo final de la tabla fue
validado después contra los 198 inputs actuales.

La guía final siguió el movimiento sin reinicio manual. El Invoke se entregó
una vez y conserva su journal `unknown`; una lectura nueva probó la postcondición
del GuidePlan, no reconcilió ese journal ni repitió el clic. El plan de aceptación
es un fixture escrito, no generación de una guía por un modelo. El ACT local
recibió ACK real y solo se ejecutó el sufijo original; los hallazgos desaparecieron
al satisfacer los criterios. No prueba transferencia de ownership de un worktree.

Se mantienen los FAIL anteriores de guía y sus operaciones. Las capturas del
harness corresponden al host propio; no se guardaron pantallas arbitrarias.

## Rendimiento de la fuente final

Durante el ensayo corrían validaciones de fuentes/navegador en paralelo; no hay
un control experimental que atribuya todas las diferencias a un solo cambio.

| Medida | Muestras | P50 / P95 / P99 |
|---|---:|---|
| Pregunta REFLEX caliente por IPC | 40 | 219,234 / 1547,467 / 2013,899 ms |
| Cuatro preguntas concurrentes por lote | 32 | 333 / 1802,2 / 1825,6 ms |
| Fuente inicial lista | 1 | 4376,896 ms; no distribución establecida |
| Cambio hasta escena estable | 1 | 3599,467 ms; no distribución establecida |

La observación inicial tardó 3872,432 ms. Dentro del worker, árbol UIA
370,606 ms y captura 342,977 ms: inicio/IPC/compilación del worker continúa siendo
un cuello de botella medido. Las preguntas simples no consumieron inferencia;
no equivale a acelerar razonamiento general, voz o primer token del proveedor.
La mejora comparada de captura combinada anterior se conserva en su informe,
sin presentarla como distribución actual ni ocultar colas P95/P99 más lentas.

Los eventos solo invalidan; el contenido procede de la observación autorizada.
El WPF ordinario no emitió avisos en el primer ensayo. El ensayo final usa una
fuente que llama NotifyWinEvent y acredita el recorrido real de Windows, no
cobertura natural de todas las apps. Se conserva el sondeo acotado.

## Android físico: cambio de disponibilidad

Al final apareció un Samsung SM-A217M, Android 12/API 31. Su paquete instalado
era **0.2.30-companion/code 51**, posterior al código móvil de esta rama.
`android-installed-readonly.json` registra APK instalado SHA256
`ad2d8742ef7c44dac62fba192978e086c8978d945deb5b36caf7f55838c33d87`.
No se verifica aquí la firma de ese APK ni su correspondencia con la rama.

Se abrió la app existente y su WebView real: idioma español, canvas presente,
perfil enlazado. Un GET /v1/status por el transporte nativo devolvió PC_TIMEOUT.
La dirección configurada coincide con este PC; el puerto configurado no tenía
listener. Axx Connect estable devolvió AXX_CONNECT_ERROR. Eso acredita un bloqueo
del recorrido instalado, no una regresión de la API del candidato aislado.

No se instalaron APKs, degradó, borró datos, cambió pairing/certificado/destinatario,
solicitó inferencia ni ejerció input remoto. Se volvió al launcher original y se
retiró solo el forwarding ADB creado para esta comprobación. El candidato de esta
rama **no tiene aceptación física Android**. Reconciliar primero la versión
móvil posterior y el gateway instalado, sin sustituir su perfil ni aplicar el
APK antiguo para forzar la prueba.

## Proveedores, estrés y alcance que sigue abierto

El handoff Codex real, el handoff Claude Console y el estrés de mil efectos /
treinta minutos conservan los recibos de sus revisiones originales, detallados
en [recuperación](RECOVERY-20261201.md) y [proveedores](RECOVERY-PERFORMANCE-PROVIDERS-20261201.md).
No se reetiquetan como aceptación de todo el candidato final. Ollama Cloud recibió
401; outbox y reserva original permanecen intactos, sin reenvío o cambio de cuenta.
Coste Claude calculado con usage/tarifas: 0,003456 USD; reserva Ollama 0,000413 USD.
No se consultaron saldos ni se certificó una factura.

Ningún gate G0–G12 se cierra globalmente. Siguen pendientes:

- Percepción semántica general, UIA/DOM por eventos naturales, OCR selectivo,
  regiones, streaming/primer token y reducción del overhead de worker.
- CUA con efectos y matriz amplia de aplicaciones/modos; scroll, menús, DPI
  mixto, grounding y todas las modalidades Magic Pen.
- Guardian general de software, Forgotten Work más allá de criterios tipados,
  conectores restantes y handoff mutable entre proveedores/worktrees.
- Autopilot general, M15, SOURCE_PLANNING_READY y aprendizaje/canary/self-development
  completos. Flags OMNIS OFF por defecto y barreras originales conservadas.
- Fallo intermitente anterior en retorno de foco, regresión Code Studio/local
  previa, ocho horas de host completo, Android del candidato y aceptación integral.
- SBOM del instalador/transitivas completas, candidato congelado, backup/rollback
  de entrega, instalación y publicación autorizadas.

La ejecución del servidor Ollama durante los ensayos no constituye una prueba
residente de AXX de ocho horas. Los procesos de aceptación y su limpieza deben
conciliarse por identidad; no detener procesos ajenos ni borrar sus datos.

Limpieza final: `owned-process-cleanup.json` acredita el cierre del servidor Ollama
creado para los ensayos y su runner (aprox. 1344 MiB RSS antes de detenerlo), con
cero clientes conectados e identidad/PID comprobados. No se detuvo AXX estable,
borraron modelos/datos ni quedaron procesos de los hosts/CUA de aceptación.
