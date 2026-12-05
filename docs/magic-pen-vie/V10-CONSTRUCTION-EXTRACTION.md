# Extracción constructiva de V10

Estado de desarrollo en `codex/magic-pen-vie`. La PC V10 se construyó con `assemble_gaming_pc_v9`, que incluye un diseño fijo de componentes y posiciones. Su baseline conserva los defectos previos y no acredita generación abierta.

| Capacidad V10 | Fuente y dependencia | Aplicación general y estado |
| --- | --- | --- |
| Marco perforado, tornillos, aspas curvadas instanciadas y buje | `v9_surface_modeling.build_aerodynamic_fan_v9`; `v8_primitives`, `g_blade` | `aerodynamic_rotor_assembly` en el registro compartido. Nueve objetos, parámetros de tamaño, profundidad y aspas. Anclajes declarados; ejes de animación requieren configuración explícita. |
| Pistas y huecos de revolución | `geometry_intelligence.gen_bearing`; operaciones de revolución | `bearing_assembly` amplía la pieza en dos pistas, bolas instanciadas y dos aros de jaula. Parámetros y límites validados. Contacto y tolerancias sin certificar. |
| Tornillería y componentes repetidos | `v8_primitives.screw_field`, `smd_field` | `fastener_field` y `smd_field` ya se compilan a través del registro. |
| Conductos trenzados | `v8_primitives.braided_cable` | `braided_route` reutilizable con un número acotado de hebras. |
| Paneles perforados | `geometry_intelligence.gen_perforated_plate` y perfil de extrusión | `perforated_plate` parametrizable, con patrón de perforaciones y persistencia candidata. |
| Radiador con aletas, tanques y conexiones | `v9_gaming_pc_engine`, funciones de V7/V9 | `finned_heat_exchanger_assembly` compone estructura, colectores, puertos y aletas instanciadas. Los puertos son geométricos; no se certifica el flujo. |
| Estructura de gabinete | `v7_feature_library.build_chassis_assembly`, `v9_gaming_pc_engine` | Existen perfiles, paneles, perforaciones y carcasas genéricas. El ensamblador completo todavía usa posiciones específicas de PC. |
| Región electrónica | `v7_feature_library`, `v9_gaming_pc_engine`, `spatial-scene.js` | Existen placa y campos SMD. La distribución completa sigue ligada al diseño ATX; la serigrafía es un acabado del renderer. |
| Funciones CAD y FeatureGraph | `feature_graph.py`, worker CAD | Disponibles por rutas separadas. La ruta normal VIE todavía no construye un FeatureGraph completo de forma automática. |

## Integración y evidencias

Los skills se invocan mediante `feature` en una respuesta estructurada. El compilador valida parámetros y expande geometría local; los IDs se reservan para cada conjunto. Los candidatos se guardan con parámetros y procedencia, sin aprobación automática. La generación por subsistemas conserva el origen validado y vuelve a validarlo al reanudar. La caché posterior se invalida si cambia un predecesor; el montaje solo atribuye un skill cuando su geometría se conserva.

Dos solicitudes reales de Ollama produjeron escenas utilizando habilidades compuestas:

- `omni-recovery/universal-bearing-gearbox-v2.json`: rodamiento de cinco piezas y dos piezas adicionales, estado `PARTIAL`. La respuesta original requería normalizar el cierre de un contorno antes de renderizar; la derivada `bearing-canonicalized.json` conserva la generación original por referencia. El soporte oculta el rodamiento en la vista general.
- `omni-recovery/universal-rotor-generated.json`: rotor y conducto, diez objetos, estado `PARTIAL`. `universal-rotor-generated.glb` se validó y las capturas multivista están en `build/magic-pen-vie/`. El conducto se intersecta visualmente con el marco, por lo que no se ha aprobado el ensamblaje.

Una generación real mediante ChatGPT creó una receta candidata de rodamiento. En un almacén aislado, una generación posterior de Ollama consultó esa candidata y produjo otra variante con parámetros distintos. La instrucción indicó explícitamente la familia y los nuevos parámetros: demuestra consulta y reconstrucción entre proveedores bajo guía, no selección autónoma ni conexiones mecánicas verificadas. La carcasa oculta el rodamiento en la vista resultante.

Una solicitud de microscopio sin nombrar habilidades produjo una escena reconocible pero geométricamente elemental, también `PARTIAL`. Es una prueba de desarrollo, no una evaluación ciega aprobada.

Las pruebas dirigidas demuestran la ejecución en la ruta real, no una selección autónoma para objetos inéditos ni equivalencia profesional con V10. No se ha demostrado aún un grafo constructivo recursivo general, aceptación visual o mecánica, ni reutilización en la aplicación después de un reinicio nativo.

## Recuperación y enrutamiento posterior

La respuesta original de Ollama se conserva y vuelve a validar con siete objetos; no se necesitó otra inferencia para recuperarla. Las capturas y el GLB derivados no acreditan contactos, tolerancias ni calidad profesional. La captura llamada `bearing-canonicalized-exploded.png` sigue mostrando la carcasa cerrada y no demuestra un despiece útil. El contorno admite cierre explícito repetido, conserva orientación y concavidad, y rechaza segmentos casi nulos o cruces en vez de repararlos silenciosamente. La trazabilidad detallada de esta normalización, la validación CAD y los huecos entre perfiles siguen pendientes. La auditoría procedural del ejemplo CSG registra 28 aristas abiertas, por lo que no prueba un sólido CAD cerrado.

La ruta existente de construcción por subsistemas también se selecciona para instrucciones breves que piden componentes, estructura interna o funcionamiento, sin elegir piezas por nombre de objeto. Esto puede requerir más llamadas, tiempo y consumo que la generación en una sola etapa; continúa sujeto a los límites y autorizaciones del proveedor. Es una heurística de intención, no un detector completo de complejidad, y la selección automática de habilidades no está demostrada por esta modificación.

## Compilación compuesta: incremento experimental

El validador de la ruta VIE acepta ahora un árbol `construction` con grupos, habilidades registradas y geometrías declarativas existentes. Los marcos se componen jerárquicamente, las piezas se expanden a objetos normales y se aplican los presupuestos existentes. El árbol tiene límites explícitos de profundidad, nodos, salidas y rango de IDs, y no ejecuta código del modelo. La trazabilidad de habilidades compiladas se comprueba frente a cambios del montaje final. Todavía no se conserva el árbol completo como receta editable al reabrir el SceneDocument; tampoco se resuelven automáticamente conexiones, simulación o características faltantes.

La prueba controlada `build/magic-pen-vie/composite-control/comparison.json` reutiliza la misma escena real y los parámetros de su receta candidata de Ollama. El segundo caso envuelve el rodamiento ya expandido en un grupo constructivo, sin inferencia adicional. La salida visual es igual: siete objetos y los mismos campos de render; ambos GLB tienen SHA-256 `405eb2cb9c99aca28307ac39f92444c909b91c34db81e74cf41c99bb380f6607`. Es evidencia de compatibilidad de composición, no de mejora causal de detalle. La captura continúa ocultando el rodamiento. Por ello las generaciones pagadas posteriores y la aprobación del preset permanecen pendientes.

## Enriquecimiento experimental de pistas

Una regla acotada añade canales curvos aproximados a las dos pistas emitidas por `bearing_assembly`; se ejecuta solo si el objeto constructivo selecciona explícitamente `enrichment: functional`. Comprueba los parámetros y el perfil original, preserva las otras piezas y conserva el resultado anterior si no puede aplicar la modificación. La traza registra IDs y hashes anteriores y posteriores, y se incorpora al recibo sellado de la ruta de servicio. No modifica el preset ni activa enriquecimiento globalmente.

La comparación C reutiliza la misma escena y parámetros del caso B, sin inferencia. Las macros del anillo aislado muestran el canal, y la geometría cambia únicamente en `o1` y `o2`; la escena conserva siete objetos. Las capturas y GLB se encuentran en `build/magic-pen-vie/semantic-enrichment-evidence.html`. Los perfiles son ilustrativos: el contacto, las holguras, la topología CAD y las prestaciones no se han verificado. La carcasa todavía oculta el conjunto. El árbol enriquecido completo no se conserva todavía como receta editable y no hay reglas equivalentes verificadas para carcasas o intercambiadores; las pruebas de generalización, generaciones nuevas y aceptación nativa siguen pendientes.

Una auditoría BVH de las mallas compiladas detectó seis pares de objetos con intersecciones de superficies en la escena completa, incluyendo la carcasa y el eje. Son candidatos a investigar, no una clasificación automática de colisiones inválidas ni evidencia de que el ensamblaje esté libre de ellas. El resultado se conserva en `composite-control/enriched-bvh-audit.json`.
