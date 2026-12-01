# 07 | UX, personaje, Notch y móvil

## Diseño orgánico integrado
El avatar real seleccionado conserva forma, material, paleta, animación y tamaño. Usar adaptador de estados sobre la animación existente; no crear personaje genérico. Estado visual debe representar evidencia real: idle, observing, reasoning, working, verifying, blocked, needs_attention, learning, paused. Prioridad: revocación/pausa > decisión/error > actividad > reposo. Actividad del sensor visible y discreta incluso si otras animaciones están desactivadas; no ocultar indicador de captura. Reducir movimiento según accesibilidad. Animación nunca concede permisos ni simula progreso.

## Superficies
- Compact: icono/estado de Sentinel, tarea principal, estado de agente; control de pausa global accesible. Si no hay porcentaje real, mostrar pasos verificados/total conocido o indeterminado.
- Peek: contexto actual con timestamp y cobertura, último evento de misión, siguiente paso y decisión pendiente; abrir detalle sin robar foco innecesariamente.
- Expanded: centro de misiones con objetivo, requisitos, agentes, cambios, evidencias, continuidad y aprendizaje. Filtros por proyecto y fuente, no volcar historial global. Mostrar diferencias entre reportado/verificado/indeterminado. Botones reales: pausar, revisar, reanudar con permiso, detener, abrir evidencia, preparar handoff, revocar.
- Magic Pen: spotlight, flechas, tentáculos visuales y etiqueta; overlay click-through, ubicación validada, sin capturar su propia UI. El personaje se orienta al objetivo sin modificar personalización permanente.
- Settings: Sentinel off / bajo demanda / adaptativo / intensivo; fuentes, exclusiones, retención, envío, perfiles de iniciativa y presupuesto independientes. Mostrar status y motivo de capacidades no disponibles. Cambios de permisos auditables.

## Conversación contextual
Al recibir «¿qué está pasando?» resolver referencia actual y preguntar solo si bloqueo. Respuesta breve con evidencia y frescura: «Codex reportó fin a las 10:20; prueba X sigue pendiente. Vi la ventana a las 10:21; cobertura parcial». Si solicita «continúa», preparar misión exacta y distinguir aprobación de efecto. Voz mantiene canal/dictado actual, no convertir micrófono en escucha continua por activar pantalla. No abrir chat o mover foco inesperadamente. Probar navegación teclado, lectores, contraste, zoom, DPI, ventana pequeña, tema y modo reducido.

## Móvil
Reutilizar backend/mobile, gateway TLS/pairing, memoria por ámbito y propietario PC. Exponer proyección de misiones y agente con cursor y cobertura; no enviar frames salvo sesión independiente autorizada. Aprobación remota se liga a dispositivo, operación, revision/digest, alcance y memoria. Pérdida ACK: consulta ID original; no reenviar. La revocación y pausa desde PC/móvil invalidan futuras admisiones. Si desconectado, mostrar última actualización y datos stale, no simular progreso. Acciones offline permanecen borrador, no ejecución implícita al reconectar. Android requiere su propio build, firma y aceptación física, no hereda certificación Windows.

## Multidispositivo futuro
No hacer del relay de CUA un requisito. Cada host AXX tiene identidad, pairing y scopes propios, recursos, versión de capacidades y leases. No replicar memoria a todos los hosts por defecto. Usar conexión autenticada y cifrada, sin puertos públicos de control. Un coordinador no toma propiedad de una tarea remota incierta hasta reconciliarla. Probar latencia, pérdida de paquetes y host desconectado. FSL y servicios alojados requieren revisión jurídica y de seguridad antes de distribución.
