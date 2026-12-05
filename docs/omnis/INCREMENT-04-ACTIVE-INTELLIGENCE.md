# Incremento 04 — integración operativa

Continuación de recuperación: [rendimiento y proveedores](RECOVERY-PERFORMANCE-PROVIDERS-20261201.md),
[WinEvents](WINDOW-EVENTS-20261201.md) y [Guardian/continuidad protegida](REQUIREMENT-INTELLIGENCE-20261201.md).

Checkpoint de partida: `5781836` sobre `codex/axx-omnis`. Desarrollo aislado,
sin cambio de versión, instalación estable o publicación. Este documento es un
registro de continuidad; sus resultados deben contrastarse con los fingerprints
del candidato final. Ningún gate G0–G12 se cierra por este registro.

## Código integrado

- `backend/agents/scene.py`: escena efímera y acotada a 128 nodos / 64 KiB,
  procedencia, controles, relaciones geométricas, cambios semánticos, indicadores
  literales de error y resolución que se abstiene ante ambigüedad/cobertura parcial.
  Un documento deducido del título sigue siendo una inferencia sin verificar.
- `backend/sentinel.py`: contexto de escena en el chat existente, reutilización
  de evidencia reciente y captura compartida para lecturas simultáneas de la misma
  fuente. Observación, retención, envío y envío de misiones tienen permisos separados.
- `backend/agents/intelligence.py`: auditoría independiente de criterios originales
  con `goal_criteria`, selección persistente de misiones, TTL de 24 h, generación
  original y eliminación al olvidar. Máximo 32 selecciones; una auditoría global
  cada dos segundos y al menos diez segundos entre lecturas de una misma misión.
  No se realizan inferencias durante la supervisión determinista.
- Continuidad: revisión del checkpoint y comandos originales; ejecución únicamente
  de productores tipados cuyo comando y parámetros coinciden con el requisito.
  Conserva prefijo verificado, presupuesto, identidad de operación y barreras
  frente a cancelación, recursos activos, cambios de objetivo y efectos desconocidos.
  El recibo de un comando se relee; el objetivo requiere otra lectura de artefactos.
- Handoff: utiliza `_infer_act`, el modelo exacto del perfil ACT y el outbox existente
  `act_team_run_receipts`. Un ACK perdido bloquea el reenvío con otro identificador.
  La respuesta del modelo no puede añadir herramientas, requisitos ni comandos.
  La continuación ejecutable sigue limitada a los productores tipados originales.
- Los equipos conservan hasta 16.000 caracteres del objetivo original, en lugar
  del recorte anterior de 500. `goal_criteria` es opcional y validado. La respuesta
  de un equipo distingue ejecución del flujo de verificación del objetivo completo.
- `backend/agents/live_guide.py`: reutiliza GuidePlan y Sentinel. Resuelve otra vez
  el objetivo y verifica cada postcondición con una observación posterior distinta.
  Overlay Tauri sin input, coordenadas resueltas en backend, TTL de 600 ms y vigilancia
  nativa de ventana/foco cada 100 ms. No acredita seguimiento continuo de scroll,
  menús externos, DPI mixto o superficies visuales sin accesibilidad.
- Capability Workshop: fallo y corrección con recibos reales → incidente sin causa
  inventada → candidato no aprobado. Champion–Challenger para transformaciones puras
  con oráculos suministrados, al menos tres casos nuevos y mismo contrato/objetivo.
  Guarda resultados en Workshop; no activa, instala ni modifica verificadores.
- Integración existente: revisión de requisitos/continuidad en el flujo ACT,
  comparación en Workshop, estado real de Sentinel en Notch y DTO móvil del chat
  compartido. La nueva ruta móvil es de lectura; aprobación/ejecución siguen en PC.

## CUA: fuente y binario verificables

Auditoría inicial de fuente `fb285dd8f4d04432eb69f93fc67713e5dfd40353`.
Driver oficial 0.70.2: tag `cua-driver-rs-v0.70.2`, fuente de release
`fda4b45cea904416843d65266e83f82dcabd43ce`. Son revisiones distintas y no se
presentan como equivalentes. La compilación local falló por ausencia de bibliotecas
MSVC Spectre. No se desactivó esa mitigación. Se descargó el binario oficial de la
misma versión, cotejando tamaño y SHA-256 publicado por GitHub:

`dcb1c91ec9bd246c18b4037a1c918cee0538b69bff224d85703c82e5f89d3222`

`cua_reader.py` usa `Transport` del MCP host existente. Fija protocolo, versión,
schema y hashes del Driver/helper/DLL. Proceso efímero y política CUA por PID/HWND:
solo `get_window_state`, árbol acotado, sin screenshots MCP, archivos de salida,
sesiones arbitrarias, herramientas de input, overlay CUA o telemetría.

El schema remoto incluye un patrón para sesiones; el catálogo MCP genérico de AXX
mantiene su rechazo de expresiones regulares remotas. El adaptador especializado
compara el fingerprint completo y envía únicamente argumentos locales fijos.
No se relaja el validador genérico ni se activa el catálogo bruto en CommandService.
La imagen autorizada sigue la captura nativa de AXX y se descarta tras calcular hash.

Configurar explícitamente `AXX_CUA_DRIVER_PATH` en el proceso aislado y habilitar
`omnis_cua_read_v1` permite seleccionar la ruta. No hay fallback de CUA a otro
observador. La ruta mutante CUA permanece pendiente del broker y aceptación real.

Fuentes primarias: [release oficial](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.70.2),
[fuente fijada](https://github.com/trycua/cua/tree/fda4b45cea904416843d65266e83f82dcabd43ce/libs/cua-driver).

## Evidencia en curso

- `build/omnis/increment-04/integration-tests.log`: 172 pruebas aprobadas en 168,667 s;
  ejecución anterior a los últimos cambios de CUA/escenas. Requiere repetición final.
- `native-check.log`: `cargo check --locked` aprobado.
- `native-build.log`: build Tauri de desarrollo aislado aprobado.
- `native-host.json`: FAIL por carrera `SOURCE_BUSY`, conservado como evidencia.
- `native-host-fixed.json`: PASS_NATIVE_HOST_VS01 después de captura compartida,
  7.203 ms de detección, 28.844 ms del turno completo, modelo local existente
  `llama3.2:1b`. No es latencia p95, instalación o aceptación general de G2.
- `cua-release/mcp-catalog.json`: negociación MCP real 2025-06-18, Driver 0.70.2,
  una herramienta anunciada bajo política de lectura.
- `cua-release/controlled-read.json`: UIA real de ventana WPF desechable; distingue
  elementos accionables de observaciones de texto. No acredita mutación CUA.
- `native-guide-act-4.json`: PASS_NATIVE_I04_PARTIAL. CUA, Tauri/IPC, ventana WPF,
  overlay visible, movimiento sin reinicio manual, postcondición UIA persistida y
  handoff a ACT local real; un único entregable pendiente ejecutado. El prefijo
  original se conserva. No acredita conectores externos ni transferencia de worktree.
  El Invoke permanece `unknown` cuando su journal solo prueba entrega; la guía
  usa una lectura independiente y no repite ese efecto.
- `checkpoint-integrated.log`: 57 pruebas aprobadas; `mcp-regression.log`: cinco.
  El test TLS móvil consulta el chat compartido real y rechaza otro chat y revocación.
- Se corrigió el arranque MCP desde el directorio privado de datos del host:
  el worker Python de desarrollo resuelve la raíz del código explícitamente.
- `source-checkpoint-tests.log`: 60 pruebas aprobadas en 42,434 s.
- `magic-pen-regression-2.log`: regresión Playwright de Magic Pen aprobada,
  incluyendo guía, postcondiciones, WebGL, exportación, cancelación y layouts.
  Captura/inferencia de ese harness son fixtures; no sustituye la prueba nativa.
  Dependencia de pruebas aislada `playwright@1.64.1` en `build/omnis/increment-04/node-tools`;
  se utiliza Chromium ya instalado, sin cambiar dependencias productivas.

Los recibos conservados no sustituyen la comprobación final de fingerprints ni
la regresión completa del candidato siguiente.

## Pendientes que conservan alcance

Validación final de fuente/compatibilidad; aceptación vertical de guía/ACT/handoff;
conectores externos reales; otros verificadores tipados; DOM/OCR/grounding visual;
automatización CUA mutante y Ghost Mode; continuidad de worktrees externos;
anticipación M15 y `SOURCE_PLANNING_READY`; aprendizaje de estrategias generales,
canary y self-development; avatar/voz/Notch completos; Android físico; ocho horas,
treinta minutos concurrentes, mil operaciones y distribución G12.

Flags nuevos OFF por defecto: `omnis_active_v1`, `omnis_cua_read_v1`. Se mantienen
los gates previos y `SOURCE_PLANNING_READY=False`. Para rollback operativo detener
las fuentes, revocar selecciones y desactivar flags; conservar journals de efectos.
Para rollback de código usar los checkpoints locales sobre una copia limpia,
sin restaurar ni borrar datos, pairing, credenciales o cambios ajenos.
