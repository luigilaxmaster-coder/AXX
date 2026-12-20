# PROJECT APEX — PHASE II
## Functional Closure, Premium Experience & Skydive Parity

### 1. MISIÓN

Continúa PROJECT APEX desde el estado real de OMEGA.

Checkpoint conocido:

codex/axx-omega-final-convergence@7a9b624ca51ad3b228df8f69104ec8f04bda4c86

Conservar:

- 3f550350: mejora del catálogo.
- 7a9b624c: documentación y evidencia.
- Integración OMEGA.
- Correcciones GLM y DeepSeek.
- Handoff SENTINEL.

Ejecutar fetch y verificar avances posteriores.

Utilizar PROJECT-APEX.md y PROJECT_INFINITY.md como contexto canónico.

No repetir auditorías generales ni reescribir componentes que ya funcionan.

El objetivo es mejorar todos los apartados visual y funcionalmente, aplicando una experiencia minimalista inspirada en Apple HIG y conservando Obsidian.

### 2. REGLA PRINCIPAL

Cada superficie debe cumplir:

- Diseño coherente.
- Navegación comprensible.
- Controles funcionales.
- Estado verdadero.
- Persistencia correcta.
- Recuperación de errores.
- Accesibilidad.
- Rendimiento.
- Evidencia verificable.

No implementar interfaces independientes del producto.

No crear botones decorativos.

No inventar APIs.

No simular funcionalidades en producción.

### 3. CATÁLOGO: DISPONIBILIDAD REAL

Revisar renderLibrary y el registro de las 47 funciones.

Conservar la propiedad f.availability y conectarla con el estado efectivo del entorno.

Cada función debe tener una clasificación consistente:

- Disponible.
- Requiere conexión.
- Requiere configuración.
- Requiere permiso.
- Disponible únicamente en Windows.
- Disponible únicamente en navegador.
- No disponible temporalmente.

No mostrar etiquetas innecesarias cuando la función esté lista.

Mostrar una explicación breve cuando exista un requisito real.

Reutilizar readiness y capacidades existentes.

No realizar 47 peticiones HTTP independientes al abrir el catálogo.

Implementar actualización agrupada, caché y deduplicación utilizando infraestructura existente.

Cada tarjeta debe abrir su destino real o presentar una explicación accionable.

### 4. VALIDACIÓN DE LAS 47 FUNCIONES

Construir una prueba parametrizada a partir del registro real del catálogo.

Para cada función verificar:

- ID.
- Título.
- Categoría.
- Ruta.
- Controlador.
- Dependencia.
- Disponibilidad.
- Destino.
- Estado de navegación.
- Ausencia de excepciones.

Después de pulsar:

Comprobar que se abre la superficie esperada o se presenta un bloqueo legítimo.

No aceptar simplemente la ausencia de error JavaScript como evidencia funcional.

Separar pruebas de navegación, contrato backend, efecto real y aceptación nativa.

Para funciones como Converter, mostrar únicamente capacidades disponibles. Las funciones pendientes deben identificarse como tales.

### 5. BÚSQUEDA Y CATEGORÍAS

Ampliar el índice existente con:

- f.title.
- LABELS.
- Descripción.
- Categoría.
- Alias legítimos.
- Disponibilidad.
- Palabras relevantes.

Normalizar acentos, mayúsculas y espacios.

Ejemplos:

«Conversación» encuentra Live.

«Taller de texto» encuentra su función canónica.

«Preparar imágenes» encuentra el convertidor correspondiente.

«Espacio orgánico» encuentra su destino real.

No crear sinónimos que conduzcan a acciones diferentes.

Definir semántica consistente:

La búsqueda se aplica dentro de la categoría seleccionada.

Todo permite buscar globalmente.

El cambio de categoría conserva el texto de búsqueda y actualiza los resultados.

Ajustar aria-labelledby, aria-label y anuncios de resultados.

Validar Escape, borrado, navegación por teclado y foco.

### 6. ORGANIZACIÓN VISUAL DEL CATÁLOGO

Mantener los cuatro filtros:

Todo.

Crear.

Organizar.

Asistencia.

En Todo, organizar funciones por grupos existentes, con encabezados discretos.

Favorecer una secuencia útil y comprensible, no el orden accidental del registro.

Evitar repetir una función en múltiples grupos sin necesidad.

Mantener favoritos en una sección compacta.

No ampliar el contenido de cada tarjeta.

Mostrar:

- Icono.
- Nombre.
- Descripción de una línea cuando aporte valor.
- Requisito breve cuando corresponda.
- Favorito.
- Navegación.

Usar componentes y tokens existentes.

Conservar tema claro y oscuro.

### 7. FAVORITOS

Preservar todas las selecciones guardadas.

Incluida:

- Selección vacía.
- Configuración personalizada.
- Radial legado de ocho accesos.

Mantener límite de cinco para nuevas adiciones según el contrato actual.

No modificar automáticamente favoritos legados.

Corregir mensajes contradictorios.

Ejemplo:

«Has alcanzado el límite de nuevos favoritos».

Cuando existan ocho accesos legados, no mostrar «Hay cinco accesos».

Mantener foco después de marcar o desmarcar.

Comprobar sincronización, persistencia y recuperación tras fallo de almacenamiento.

### 8. PROTECCIÓN DEL AVATAR Y RADIAL

No modificar la geometría del avatar como efecto secundario de mejorar el catálogo.

Preservar:

- #flow-fan.
- Radial.
- Tentáculos.
- Renderer.
- Anclajes.
- Configuración.
- Temas.
- Hit testing.

Validar antes y después:

Bounding boxes.

Transformaciones.

Posiciones.

Estados.

Número de nodos relevantes.

Persistencia.

Ausencia de cambios involuntarios.

No modificar interface-theme.css si la corrección puede mantenerse en feature-catalog.css o los componentes adecuados.

### 9. RESPONSIVE Y ACCESIBILIDAD

Añadir cobertura de:

320×568.

360×800.

390×844.

412×915.

1024×768.

1366×768.

1536×864.

Temas claro y oscuro.

DPI emulado 100–200%.

Movimiento reducido.

Fallback sin .native.axx-resident.

Comprobar que los estilos no dependan exclusivamente de una clase nativa.

Texto normal con contraste mínimo 4.5:1.

Iconos y estados de foco según criterios aplicables de contraste no textual, incluyendo 3:1.

Objetivos interactivos cómodos.

No ocultar funciones mediante overflow.

### 10. LIVE — ENTRADA DE TEXTO

Implementar un composer compacto dentro del HUD LIVE.

Debe permitir escribir mientras existe una sesión audiovisual.

Reutilizar send_text y los contratos existentes.

No crear un chat independiente.

Cada entrada debe conservar:

- Sesión.
- Contexto.
- Identidad.
- Revisión de intención.
- Orden.
- Autorización.
- Presupuesto.
- Cancelación.

Soportar Native y Hybrid.

Permitir enviar una pregunta, corrección o instrucción escrita sin reiniciar la conversación.

No convertir el texto en audio sintético innecesariamente.

Mantener historial y resultados consistentes con Chat.

Validar envío concurrente con voz, cancelación y corrección.

### 11. LIVE — DETENER COMPARTICIÓN REAL

El control «Dejar de compartir» debe detener efectivamente el flujo visual.

No basta con cambiar el icono.

Al desactivar pantalla:

- Revocar el alcance de captura de la sesión cuando corresponda.
- Detener adquisición.
- Cancelar tareas periódicas de captura.
- Invalidar frames pendientes.
- Eliminar buffers visuales no necesarios.
- Detener transmisión al proveedor.
- Invalidar observaciones que ya no estén autorizadas.
- Mostrar estado efectivo.
- Impedir nuevas capturas sin autorización.

Distinguir captura puntual de captura continua.

Validar llamadas directas al backend.

perceive(capture=true) debe pasar por autorización server-side.

El renderer no constituye una frontera de seguridad.

Probar revocación durante captura, cola pendiente y reconexión.

### 12. LIVE — SILENCIO GLOBAL

Unificar el control de silencio para:

- Gemini Native.
- MOSS.
- Piper.
- Audio local.
- Colas de reproducción.

Distinguir:

Silenciar micrófono.

Silenciar respuestas.

Interrumpir respuesta.

Detener sesión.

Silenciar respuestas debe detener la reproducción audible inmediatamente y gestionar correctamente audio pendiente.

Si el transporte Native permite cancelar o detener generación de audio, utilizar su mecanismo oficial cuando corresponda.

Si no existe esa capacidad, documentar si el audio puede continuar generándose y facturándose.

No permitir reproducción tardía después de activar silencio.

No bloquear conversación mediante texto.

No perder configuración de voz.

### 13. LIVE — CONTROL MANUAL Y TAKEOVER

Integrar el takeover existente de Spaces/Guardian dentro de LIVE.

El propietario debe poder recuperar el control del escritorio mediante una acción clara.

Al activar control manual:

- Suspender nuevas acciones incompatibles.
- Revocar o suspender leases según contrato.
- Cancelar operaciones pendientes que todavía no produzcan efectos.
- Invalidar planes obsoletos.
- Reconciliar acciones cuyo resultado sea incierto.
- Conservar resultados ya verificados.
- Mantener conversación cuando sea compatible.

No reanudar automáticamente acciones ambiguas.

El usuario debe ver quién controla el escritorio:

Usuario.

AXX.

Act autorizado.

Esperando aprobación.

No crear otro sistema de autoridad.

### 14. LIVE — ANOTACIONES MAGIC PEN

Integrar las anotaciones del escritorio con Magic Pen y OMNIS.

Capacidades:

- Señalar elementos.
- Resaltar controles.
- Dibujar líneas.
- Mostrar flechas.
- Delimitar regiones.
- Guiar procedimientos.
- Mostrar anotaciones temporales.

Reutilizar el overlay existente cuando sea viable.

Cada anotación debe asociarse a:

- Session ID.
- Observation ID.
- Window ID.
- Coordenadas.
- Monitor.
- DPI.
- Tiempo de vida.
- Revisión de intención.

Eliminar anotaciones obsoletas al cambiar la ventana, cancelar, finalizar LIVE o revocar acceso.

Asegurar transparencia al input cuando corresponda.

No mostrar objetivos inventados.

No implementar un segundo Magic Pen.

### 15. LIVE — RECONEXIÓN AUTOMÁTICA

Corregir lifecycle del WebSocket cliente.

Diseñar una reconexión controlada con:

- Backoff exponencial acotado.
- Jitter.
- Timeout.
- Número máximo de intentos.
- Detección de conexión degradada.
- Cancelación al cerrar LIVE.
- Renovación de autenticación mediante mecanismos existentes.
- Deduplicación de solicitudes.
- Session generation.
- Reconciliación de estado.

No repetir acciones al reconectar.

No reenviar automáticamente audio o comandos obsoletos.

No restaurar captura revocada.

Mantener Hybrid como alternativa independiente cuando esté autorizado.

No iniciar una sesión Native facturable nueva sin respetar presupuesto y consentimiento.

Mostrar estados comprensibles:

Reconectando.

Modo alternativo.

Conexión recuperada.

Necesita atención.

### 16. LIVE — CONTRATO DE PERCEPCIÓN

Auditar perceive(capture=true) y rutas relacionadas.

Verificar:

- Autenticación.
- Identidad.
- Autoridad efectiva.
- Consentimiento audiovisual.
- Alcance de captura.
- Ventana permitida.
- Exclusiones.
- Revocación.
- Estado de sesión.
- Generación.
- Destino autorizado.
- Presupuesto.

Las llamadas HTTP, IPC y WebSocket deben compartir las mismas restricciones.

No confiar en indicadores visuales del frontend.

Probar intentos con autorización ausente, vencida, revocada y fuera de alcance.

Impedir bypass entre Native, Hybrid y herramientas directas.

### 17. MEJORA DEL HUD

Aplicar lenguaje Obsidian existente.

Mantener:

- Avatar protagonista.
- Estado breve.
- Micrófono.
- Pantalla.
- Voz.
- Control manual.
- Composer compacto.
- Acción actual.
- Detener LIVE.

Los ajustes avanzados permanecen accesibles mediante una expansión.

No convertir HUD en un dashboard técnico.

Evitar exceso de texto.

Mantener contraste, foco y targets accesibles.

Cada indicador debe leer un estado real.

### 18. RESTO DE LOS APARTADOS

Aplicar el mismo ciclo de mejora a todas las superficies restantes de PROJECT APEX:

Inicio.

Chat.

Inteligencia.

Proveedores.

Acts.

Spaces.

Misiones.

Magic Pen.

Code Studio.

Notch.

Radial.

Avatar.

Design Studio.

Música.

Widgets.

Voz.

Dictado.

Grabación.

Conversión.

Dispositivos.

Companion.

Autonomía.

Memoria.

Economía.

Seguridad.

Diagnóstico.

Para cada apartado:

Identificar defectos concretos.

Verificar contratos.

Corregir funcionalidad.

Simplificar navegación.

Reducir texto.

Aplicar componentes comunes.

Mejorar estados vacíos y errores.

Validar persistencia.

Capturar antes y después.

Ejecutar regresiones afectadas.

No crear otro diseño aislado.

### 19. SEGURIDAD SENTINEL

Verificar qué remediaciones están integradas realmente.

Handoff:

audit/axx-sentinel-codex-handoff@6ecdec33

Utilizar el parche rev2.

Objetivos conocidos:

Pillow 13.0.0.

pypdf 6.21.4.

cryptography 50.0.0.

Tokio 1.54.1.

Confirmar compatibilidad y avisos vigentes.

Completar lockfiles, procedencia, CSP, IPC, licencias, recursos vendor y distribución reproducible.

Preservar componentes legítimos.

Resolver autorización de redistribución de procedure-library.zip antes de publicación.

No repetir verificaciones válidas de hashes.

### 20. PRUEBAS FOCALIZADAS

Ampliar:

scripts/test-apex-catalog.py

Cubrir las 47 rutas, categorías, alias, disponibilidad, fallback, accesibilidad y preservación del radial.

Reutilizar los runners existentes.

Comprobar intérprete correcto según extensión y documentación.

No ejecutar archivos .py mediante Node.

Validar cuando correspondan:

- test-tools-interaction.cjs.
- test-magic-pen.cjs.
- test-converter-ui.py.
- test-interface-theme.cjs.
- test-graphics-perf.cjs.
- phase7-ui-harness.cjs.
- test-freefall-live-ui.py.
- test-one-touch-live-ui.py.
- Tests backend de Native, Hybrid, autorización, percepción y WebSocket.

Confirmar nombres y argumentos reales.

Ejecutar pruebas únicamente sobre componentes afectados.

Regenerar validate_companion.py al cerrar el árbol correspondiente.

### 21. EVIDENCIA

Guardar:

- Capturas antes/después.
- Hashes de fuentes.
- Resultados.
- Errores.
- Entorno.
- Commit.
- Nivel de aceptación.

Diferenciar:

UNIT.

SOURCE.

BROWSER_FIXTURE.

PROVIDER_REAL.

NATIVE.

INSTALLED.

PHYSICAL.

No promover DPR emulado como DPI físico.

No promover navegación como ejecución real.

No promover audio sintético como conversación humana.

No actualizar baselines únicamente para ocultar regresiones.

### 22. EFICIENCIA DE CUOTA

Trabajar mediante deltas.

No releer el repositorio completo.

No repetir PROJECT OMEGA ni SENTINEL.

No generar planes extensos antes de cada modificación.

Razonamiento medio para trabajo ordinario.

Razonamiento alto exclusivamente para seguridad, concurrencia, lifecycle y errores complejos.

Agrupar tareas relacionadas.

Reutilizar componentes.

Ejecutar pruebas focalizadas.

No ejecutar inferencias facturables innecesarias.

Conservar checkpoint compacto al finalizar cada lote.

### 23. SEGURIDAD Y DISTRIBUCIÓN

Defender Bearfoos sigue pendiente de resolución conocida.

Microsoft ya recibió la solicitud.

No reinstalar candidatos cuestionados.

No desactivar Defender.

No crear exclusiones.

No restaurar cuarentena.

No alterar binarios para evadir detecciones.

No comprar créditos ni certificados.

No fabricar consentimiento.

Conservar reserva AX Connect 30%.

No publicar ni modificar main sin autorización.

La aceptación nativa y física permanece bloqueada hasta disponer de una candidata segura y autorizada.

### 24. ORDEN DE EJECUCIÓN

Lote A:

Cerrar catálogo, disponibilidad, búsqueda y pruebas de las 47 funciones.

Lote B:

Cerrar privacidad, captura, silencio y takeover de LIVE.

Lote C:

Entrada de texto, anotaciones y reconexión.

Lote D:

Remediaciones SENTINEL pendientes.

Lote E:

Aplicar el sistema visual y funcional al resto de apartados.

Lote F:

Regresiones agrupadas, accesibilidad, rendimiento y evidencia.

Lote G:

Checkpoint, commit y push.

No detener trabajos independientes por bloqueos externos.

### 25. ENTREGA

Actualizar PROJECT-APEX.md.

Mantener PROJECT_INFINITY.md como checkpoint operativo.

Conservar R01–R89, FF01–FF30 y OMEGA V.

Entregar cambios reales, no propuestas.

Registrar:

- Apartados mejorados.
- Defectos corregidos.
- Pruebas.
- Evidencia.
- Bloqueos.
- Commit.
- Push.
- Próxima acción.

La calidad de AXX debe evaluarse por lo que el usuario puede hacer realmente, no por cuántas tarjetas aparecen en pantalla.

Comienza inmediatamente con los defectos P0. Continúa hasta completar todos los trabajos independientes posibles sin agotar innecesariamente la cuota.