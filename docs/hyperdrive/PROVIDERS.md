# Enrutamiento y comprobación de modelos

Revisión del 14 de diciembre de 2026. Las familias publicadas orientan qué medir. Su acceso, coste, velocidad y rendimiento en este PC requieren evidencia por cuenta y tarea.

| Origen | Candidatos y límites |
| --- | --- |
| [OpenAI](https://developers.openai.com/api/docs/models) | GPT-6.3 Astra para razonamiento complejo, GPT-6.1 Terra para entrada visual y GPT-6 Luna para volumen. Verificar el contrato de [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) del modelo concreto. |
| [Anthropic](https://platform.claude.com/docs/en/models/overview) | Comparar Haiku 5.5 en extracción y clasificación, Sonnet 5.5 en tareas mixtas y Opus 5.5 o Fable 5.2 en razonamiento prolongado. [El esfuerzo](https://platform.claude.com/docs/en/build-with-claude/effort) depende de la versión. |
| [Gemini](https://ai.google.dev/gemini-api/docs/models) | Evaluar Carbon y Neon para tareas complejas según las modalidades disponibles en la [interfaz compatible](https://ai.google.dev/gemini-api/docs/openai). Se conserva el identificador elegido, incluso si el proveedor lo ha retirado. |
| [Ollama local](https://docs.ollama.com/api/openai-compatibility) y [Cloud](https://docs.ollama.com/cloud/models) | Un servidor en loopback puede retransmitir peticiones remotas. Los identificadores terminados en `:cloud` o `-cloud`, las rutas proxy, los perfiles cloud y metadatos de modelo remoto no cuentan como ejecución local directa. |
| AXX Connect | Conserva su vía y selección explícitas en `backend/agents/act_inference.py`. Una suscripción no concede crédito a otro proveedor. |
| Otros compatibles | La elegibilidad depende del contrato efectivo, las modalidades, las cuotas y la evidencia de coste del destino. Las pasarelas conservan verificación y límite de intentos. |

## Decisión automática

`automatic_free` exige coste gratuito confirmado y descarta perfiles facturables. Comprueba identidad autorizada para contexto sensible, herramientas, visión, tareas, ventana de contexto, límite de intentos y cuotas. La clasificación ocurre después de esas comprobaciones locales. La reserva atómica y el control de destino siguen vigentes al despachar. Nexus ignora autorizaciones de pago incrustadas en el contexto de planificación.

- La calidad procede de resultados de ejecución asociados al recibo. Se necesitan cinco resultados por perfil y tarea para aplicar su tasa. Los fallos mayoritarios tienen prioridad sobre la velocidad. La confirmación humana se conserva por separado.
- Se considera degradado el transporte con menos de la mitad de respuestas válidas entre al menos tres intentos comparables. Se conservan las últimas 24 observaciones por perfil, tarea y carga. Se consultan las de las últimas 24 horas. Una nueva credencial, modelo o servidor cambia la identidad.
- En igualdad de calidad y salud se aplica prioridad de tarea y preferencia por ejecución local directa. Cuando compiten modelos locales de Ollama en el mismo servidor, se consulta la residencia con un presupuesto agregado de 150 ms para evitar intercambios. Después se compara la mediana de inferencia si cada candidato empatado acumula al menos tres respuestas válidas. El empate restante respeta el orden configurado.
- `route.stage_telemetry.automatic_selection` explica la decisión antes de la petición. `workload` combina imagen (1), herramientas (2) y máximo solicitado superior a 512 tokens (4). Se guardan identificadores derivados, clase de carga, tarea, tiempo y éxito de transporte en SQLite. La tabla de rendimiento no contiene mensajes, imágenes ni credenciales.
- Las declaraciones del operador y del endpoint siguen siendo necesarias. No se ha comprobado el saldo de cuentas ni se garantiza la ubicación física de un proxy. Una prueba de catálogo o un HTTP 200 no valida una respuesta de tarea.

## Reproducción

Desde la raíz del repositorio en Windows, con Python 3.12 y con Ollama y los pesos de `llama3.2:1b` ya instalados para el último comando.

```powershell
python -m unittest discover -s backend/inference/tests -t .
python -m unittest backend.tests.test_nexus_holdout_generalization backend.tests.test_action_learning backend.tests.test_router_diagnostics
python -m backend.inference.tests.live_ollama
```

La prueba local crea un servidor temporal sin nube, verifica el digest del manifiesto, usa `InferenceAdapter` y sus workers, exige el modelo exacto y una sola llamada por solicitud y cierra el proceso. Usa entradas sintéticas y una base temporal. No cambia preferencias ni descarga pesos.

El ensayo inicial dio cinco aciertos en seis solicitudes. La traducción devolvió la primera letra en minúscula y el validador exigía mayúscula. Se hizo explícito ese requisito en la versión 3 de la consigna de traducción. Se mantuvieron el validador estricto y las versiones de las demás tareas. En la repetición se comprobaron cuatro respuestas de chat a la misma pregunta, una extracción y una traducción. Las seis pasaron. El primer chat tardó 5734 ms de extremo a extremo, incluidos 2234 ms de carga. Los chats posteriores tardaron 2859, 2235 y 2109 ms. El último vio tres muestras anteriores de chat y una mediana de inferencia de 1516 ms. Las otras tareas comenzaron con cero muestras.

Estos datos pertenecen a un solo modelo local y tres consignas distintas. No prueban calidad general, rendimiento de voz, herramientas nativas, visión, acceso remoto ni una ventaja comparativa. No se enviaron consultas de evaluación a proveedores de pago.
