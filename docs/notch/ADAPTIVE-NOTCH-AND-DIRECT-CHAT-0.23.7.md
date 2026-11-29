# Notch adaptable y chat directo · 0.23.7

## Uso

En Ajustes del notch, **Tamaño** ofrece Mini, Compacto, Equilibrado y Amplio. La escala del panel admite 60–125%; la barra compacta permite ancho automático o 184–440 px y altura automática o 28–52 px. La altura máxima del panel es automática o 240–800 px. Son píxeles lógicos: se ajustan al área útil de cada pantalla. Las vistas rápidas y expandidas redistribuyen su contenido; el texto no se reduce por debajo de su tamaño normal y el contenido largo conserva desplazamiento vertical.

**Permanencia** permite siempre visible, atenuar u ocultar al quedar inactivo. El retardo se elige en el mismo apartado. La ocultación elimina los controles de las regiones interactivas y deja únicamente un área de recuperación de 56×10 px en el borde, representada por una línea fina. Acercar el cursor o pulsar Alt+Mayús+N revela el notch antes de alternar su presentación. No se oculta durante escritura, foco de teclado, configuración, aprobaciones, errores que requieren atención, arrastre o una ventana de trabajo abierta. Las actualizaciones de música y progreso no cuentan como interacción.

El selector de **Pantalla**, en Tamaño, enumera los monitores conectados. También se puede arrastrar horizontalmente la cabecera y soltar sobre otra pantalla. Con AXX enfocado, Alt+Mayús+Izquierda/Derecha recorre la lista. Se recuerda la selección y se conserva al alternar notch/avatar. Si desaparece un monitor, actualiza la lista y elige uno disponible. El destino se calcula con sus dimensiones, origen físico y DPI; Windows reconcilia el tamaño después del cambio de escala.

## Chat y sincronización

El compositor utiliza el lifecycle durable de Connect existente, sin otro ejecutor paralelo. Cada envío queda vinculado al proveedor, proyecto y conversación seleccionados. Ante desconexión posterior a la admisión, se consulta el mismo `request_id`; no se vuelve a enviar automáticamente. Los borradores se conservan por proveedor y los fallos se muestran junto al cuadro de texto.

- **Codex:** app-server de la CLI compatible, conversaciones existentes y reanudación del mismo ID. El descubrimiento admite la ubicación npm habitual incluso si el lanzador no hereda PATH. Una ruta explícita configurada sigue siendo autoritativa.
- **Claude Code:** transporte CLI existente y autenticación del propio cliente; se conserva la conversación confirmada.
- **Antigravity:** cliente oficial `agy`, ACP stdio, `session/list`, `session/resume` y `session/prompt`. Solo se ofrecen proyectos locales existentes y sesiones confirmadas. Los mensajes ACP están limitados a 2 MiB, la respuesta a 512 KiB y la cola a 256 mensajes. Cancelación y plazos cierran únicamente el proceso de transporte propio. Las solicitudes de permisos del agente no reciben nuevas autorizaciones automáticas; las capacidades cliente no habilitadas se rechazan.

La integración no importa tokens del IDE, no modifica facturación ni cambia silenciosamente el modelo de la conversación. La disponibilidad de chat y la disponibilidad de cuotas son comprobaciones distintas. No se prometen saldos cuando el cliente no los expone.

Referencia del proveedor: [ACP y CLI oficial](https://antigravity.google/docs/cli/reference), [conversaciones](https://antigravity.google/docs/cli/conversations/) y [uso sin interfaz](https://antigravity.google/docs/cli/headless/). La integración fue ensayada con `agy` 1.5.19.

La música continúa utilizando `NativeMusic`/`MediaHub16`: los botones del notch y el controlador independiente operan sobre la misma sesión del equipo. Se ocultan los antiguos rótulos visuales del avatar mientras está acoplado; no se eliminan tareas ni datos. Las preferencias nuevas son aditivas y forman parte de los perfiles y la exportación existentes. El muñeco, el renderer 3D y la identidad del usuario se conservan.

## Evidencia y límites

`test-notch-personalization.cjs` cubre 40 combinaciones de escala/sección, barra mínima, temporizador real, recuperación, regiones de paso del ratón, escritura protegida y geometría de monitores con origen negativo. `verify-notch-adaptive-native.cjs`, integrado en `verify-system-music-native.cjs`, ensaya el ejecutable Windows/WebView2 en los monitores presentes y envíos reales desde la UI a conversaciones propias de los tres proveedores. La instalación normal se comprueba separadamente mediante `install-verified-windows.ps1`; Companion mantiene el contrato compartido y el baseline protegido.

Los recibos, capturas, sesiones y perfiles se guardan únicamente en `build/notch-adaptive-0.23.7`. Una prueba automatizada con WebView2 no certifica arrastre físico con ratón, salida acústica de altavoces ni todas las aplicaciones multimedia. No se afirma instalación Android ni soporte de pantallas no ensayadas. Las notas históricas inferiores de la matriz conservan sus límites originales.
