# Recuperación funcional de Axx — 21 de diciembre de 2026

Solicitud: revisar cada función y reparar AX Connect, Chat, Magic Pen y LIVE, conservando apariencia, datos, credenciales y enlace del teléfono.

## Base identificada

Instalación 0.37.1 desde `7462e926`; su recibo confirma arranque, no aceptación funcional completa. Recuperación desde `8993e4df`, en el worktree separado `codex/axx-functional-recovery`. Las otras ramas y sus cambios se conservan.

## Defectos y correcciones

1. AX Connect usa 0.160.0 mediante `AXX_CODEX_PATH`: seis modelos. El runtime oficial 0.179.0-alpha.5.1 ya instalado devuelve nueve, incluidos GPT-6.3 Astra y GPT-6.2 Astra/Sol. Se admite esa versión exacta, conservando 0.160.0; no se admiten versiones futuras arbitrarias.
2. El catálogo se cargaba una sola vez. Ahora se renueva con paginación acotada y control de concurrencia. Un fallo conserva la última lista completa e informa el error, sin cambiar el modelo elegido ni acreditar acceso a inferencia.
3. Magic Pen omitía el esquema estricto para modelos Connect con aptitud 2D. Las solicitudes reales fallaban con `A strict output schema is required.` Se reproduce generación y edición mediante el servicio y se proporciona el esquema correspondiente, sin alterar sus resultados de aptitud ni presentar 2D como 3D.
4. LIVE tenía Native seleccionado y deshabilitado, pero lo clasificaba como advertencia opcional. Ahora es un problema del motor seleccionado y no anuncia preparación completa. No habilita Gemini, compras, permisos ni cambios de proveedor automáticamente.
5. Los seguimientos de voz de LIVE forzaban la recomendación Hybrid/Ollama aunque el usuario hubiera seleccionado ChatGPT manualmente en ese chat. Ahora conservan el transporte personal de Connect, sus comprobaciones de cuenta/cuota y su modelo de voz. La política automática y el proveedor principal se conservan. Si Native comunica fallback Hybrid, el cliente muestra el modo que realmente continúa sin reescribir el perfil guardado.
6. Un guardado diferido del chat podía ejecutarse durante la lectura que adopta un contexto rotado por cambios de perfil o grupo. Se cancela ese temporizador antes de la lectura y se reprograma el borrador cuando la identidad sigue vigente. La regresión usa HTTP y SQLite reales, demora la lectura más que el guardado y comprueba el borrador, el contexto nuevo y la ausencia de errores adicionales. Los resultados del contexto anterior siguen siendo rechazados.
7. Las consultas `platform.system/release/machine` de Python entraban en WMI desde huellas de memoria, telemetría y preparación de LIVE. Una batería local excedió 300 segundos; el diagnóstico mostró la espera en `_wmi_query` durante el aprendizaje. Los recorridos de Axx usan ahora una instantánea inmutable y cacheada obtenida mediante API locales de Windows, sin WMI ni subprocesos. Se conservan etiquetas de versión, arquitectura y formato de huella. Las lecturas desconocidas permanecen desconocidas; no se borran ni migran recetas o ajustes.

## Evidencia

- AX Connect: 97 pruebas de contrato, una omitida explícitamente; consulta real a GPT-6.2 Sol completada con el texto esperado.
- Magic Pen, planes, aptitud y OMNI: 108 pruebas aprobadas. La regresión nueva falla antes del parche y completa generación/edición después. Dos hilos HTTP de fixtures emitieron WinError 10038 al cerrar; no se ocultan ni se presentan como evidencia nativa.
- LIVE, Magic Pen básico, HTTP y convertidor: 62 pruebas aprobadas.
- Chat, comandos, grabación, memoria, Code Studio y aplicaciones: 111 pruebas unittest aprobadas. Spaces: diez pruebas pytest aprobadas.
- Chat: nueve comprobaciones de interacción en navegador, sin errores de página.
- Chat y grupos: diez comprobaciones HTTP/SQLite y navegador, incluida la carrera de perfil con lectura demorada y conservación del borrador.
- Identidad de Windows, LIVE y memoria procedimental: 24 pruebas aprobadas. La prueba de regresión hace fallar las consultas dependientes de WMI y comprueba identidad, versión real del sistema, huella, caché, telemetría y preparación de LIVE. Una consulta real desde la fuente tardó 16 ms; no es medición de arranque de la aplicación instalada. El timeout de la batería extensa no se atribuye íntegramente a WMI.
- Companion: 90 pruebas de navegador y la matriz de 120 combinaciones de pantalla aprobadas localmente. El gate integrado conserva un recibo separado que debe coincidir con la fuente final.
- Contratos de Magic Pen: apertura, herramientas, edición, presentación 3D, exportación, cancelación, guía, historial, accesibilidad y liberación de recursos aprobados con frontera nativa simulada. Se informa progreso por comprobación; no sustituye aceptación nativa.
- LIVE/Connect: cuatro regresiones de navegador con IPC y audio inertes comprueban la prioridad manual, la conservación de Hybrid y del modelo guardado, el bloqueo automático y el estado real del fallback.
- Catálogo: 48 de 48 accesos abiertos en procesos/navegadores nuevos con IPC inerte. Descripción, destino y alcance por función: `build/functional/features/`. Prueba navegación, no efectos de herramientas.
- Proveedor real y entradas sintéticas: Magic Pen completó un diagrama 2D y una escena 3D de un cubo, con documento persistido y hash. No acredita objetos no vistos, calidad profesional, render nativo ni aprobación humana.
- Instalación 0.37.1: doce consultas de estado respondieron. Piper produjo un WAV sintético y Whisper lo transcribió; sin micrófono, reproducción física ni descarga de modelos.
- Nuevo runtime: telemetría real y modelo exacto verificados; ningún efecto observado en los canarios externos. `unified_exec` ignora su override y existen flags retirados con booleanos heredados; no se presentan como controles desactivados. La cobertura finita no demuestra aislamiento completo del sistema de archivos.
- La prueba antigua de Sentinel buscaba el inspector sustituido por el panel agrupado de permisos. El contrato vigente comprueba apertura por teclado, ausencia de autorización implícita, pausa/reanudación, revocación, aislamiento por conversación, evidencia de respuesta y seis combinaciones de tamaño/tema. El contrato del panel de autorización existente también se incorpora a CI y al inventario de entradas del recibo Companion; no se modifican estilos ni controles del producto para satisfacer la prueba histórica.
- Piper: una ejecución conjunta no completó la preparación dentro de los 20 segundos del caso de prueba. La repetición del mismo caso, sin alterar su límite, aprobó en 16,238 segundos; una sonda separada produjo WAV válido en 24,39 segundos totales. No se declara corregido un defecto de Piper ni se oculta el fallo inicial; no hubo micrófono, reproducción física o descarga de voces.
- La batería extendida de planificación completó sus 168 casos localmente en 479,679 segundos. Los grupos de memoria y documentos que agotaron el límite local de 300 segundos completaron 109 y 162 casos respectivamente en CI sobre la misma producción. Los resultados locales iniciales se conservan como TIMEOUT.

## Reproducir

```powershell
python scripts/diagnose-functional-runtime.py
python scripts/audit-feature-launchers.py
python scripts/verify-installed-speech-loopback.py
python -m unittest backend.connect.tests.test_model_catalog backend.tests.test_magic_pen_connect_2d -v
```

Los navegadores admiten AXX_TEST_CHROMIUM apuntando al Chromium instalado. Las sondas de inferencia requieren modelo/ejecutable explícitos y guardan hashes de fuente con estado aislado.

Para seleccionar conscientemente el ejecutable oficial ya instalado se usa `scripts/select-axx-connect-runtime.py --executable RUTA --output RECIBO`. Copia y verifica los bytes en almacenamiento local de Axx, conserva la selección anterior en el recibo y no cambia el entorno global ni las credenciales. El backend 0.37.2 lee esa selección; el backend anterior permanece intacto hasta actualizar la aplicación.

## Entrega y límites

La fuente no modifica la instalación ni el runtime elegido por su entorno. La entrega necesita versión nueva, build/instalación verificados, gate Companion final y aceptación nativa. El catálogo importado incluye miles de comandos documentales; su presencia no los hace ejecutables.

El expediente `docs/security/PRESENCE-MICROSOFT-SUBMISSION.md` mantiene el veredicto `UNRESOLVED` y condiciona instalación y aceptación instalada a la respuesta oficial. Cero amenazas activas en el preflight no resuelve ese expediente. La primera compilación de esta recuperación ya ejecutó las comprobaciones empaquetadas del backend antes de revisar esa condición; no se presenta como una candidata que nunca se ejecutó. Las siguientes operaciones nativas requieren resolver la condición con el propietario.

No se declara funcionalidad física por un estado ready, una tarjeta abierta, un test aislado o un recibo de arranque. Instalación, publicación, micrófono/altavoz, teléfono, servicios externos y calidad profesional se registran por separado.

## Convergencia con SKYLINE (21 de diciembre de 2026)

Esta rama y `codex/axx-skyline-final` repararon AX Connect por separado. En la fuente integrada rige lo siguiente, que sustituye los puntos 1 y 2 y la nota de selección de runtime:

- Una sola matriz, `VERIFIED_CODEX_VERSIONS` (0.178.0 y 0.160.0). Las versiones alpha no se admiten; una selección guardada que apunte a una se ignora y Axx elige la verificada más nueva instalada, en lugar de dejar Connect inutilizable. Los bytes alterados siguen siendo un error explícito.
- Un solo catálogo: todas las páginas, publicación atómica, renovación a los 5 minutos (1 minuto tras un fallo), sin lecturas duplicadas y sin mezclar cuentas. Una respuesta vacía es `MODEL_CATALOG_EMPTY`, no un catálogo válido.
- La interfaz explica primero un catálogo vacío o sin actualizar.
- La versión de escritorio permanece en 0.37.1: el avance a 0.37.2 corresponde a la compilación, verificación y publicación completas de `docs/RELEASING.md`.
