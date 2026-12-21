PROJECT GENESIS, misión 1: preproducción del tráiler oficial de AXX. Vosotros decidís la creatividad; aquí solo hay hechos, límites y entregables.

OBJETIVO DEL TRÁILER (se rueda en la misión 2): 60-75 s, 16:9, para alguien que no conoce AXX. Debe parecer un estreno de producto de primer nivel: gancho en 3 s, una idea clara, producto real en pantalla, música original y un cierre memorable. Público: personas que trabajan en Windows. Idioma en pantalla: español, frases muy cortas.

ENTRADAS: entrada/estado.md (qué función está comprobada y cuál no; manda sobre todo lo demás), entrada/producto.md (documentación), entrada/apartados.json (nombres exactos de los apartados que OPERATOR puede abrir), entrada/identidad.md (marca).

LÍMITES: no anunciar nada que no esté comprobado en estado.md; no inventar cifras, clientes, premios ni opiniones; no usar vídeo, música, logotipos ni textos ajenos; sin precios ni fechas; no publicar. La investigación de vídeos externos queda PENDIENTE porque la búsqueda web aún no está disponible en esta instalación: no la simuléis ni citéis vídeos; dejadlo escrito como pendiente.

ENTREGABLES (en la raíz del espacio):
1. inventario.json (OPERATOR): graba con capture_axx tomas cortas de prueba (3-5 s) de al menos 6 apartados distintos y clasifica cada función como VERIFIED, PARTIAL, BLOCKED, FAILED o NOT_AVAILABLE según lo que se ve de verdad con look. Guarda las tomas en pruebas/. Anota qué apartados se ven mejor para cine y qué pasos exactos (steps) los muestran.
2. formas/ (PRISM): las 13 formas reales con act_forms (size 1024, frames 1), y revisión de cuáles son más potentes en primer plano.
3. narrativas.md (MUSE): tres propuestas de verdad distintas (premisa, arco, gancho, cierre, riesgo). LEDGER las puntúa en seleccion.json con la rúbrica: gancho 15, visual 15, ritmo 10, narrativa 10, retención 10, originalidad 10, funciones 10, música 10, marca 5, técnica 5, con motivos, y elige una.
4. guion.md (MUSE): guion final con cada plano, texto exacto en pantalla (máximo 7 palabras por rótulo) y la función comprobada que lo respalda. Incluye tres aperturas alternativas.
5. ritmo.json (CHRONOS): tempo, compases y lista de planos con id, inicio, fin y cortes en el compás, sin huecos ni solapes, comprobado con Python.
6. storyboard.md y estilo.json (PRISM): para cada plano, composición, movimiento de cámara, tipo (captura real, forma 3D, tipografía, combinado), colores exactos, tipografía y curvas de movimiento.
7. musica_plan.md (PULSE): concepto sonoro, tonalidad, instrumentos sintetizados y golpes sincronizados con ritmo.json.
8. plan_produccion.json (ATLAS): tareas de rodaje, animación, música y montaje para la misión 2, con el archivo que produce cada una.
9. SENTINEL revisa coherencia entre guion, ritmo, storyboard y estado.md; rechaza si algún rótulo promete algo no comprobado, si los tiempos no cuadran o si la propuesta es genérica.


DIRECCIÓN DE MOVIMIENTO: el propietario pide usar las guías de entrada/cinetic/. Empieza por entrada/cinetic/ORIGEN.md, que dice qué guía lee cada Act, y aplica sus criterios (cambio visible en los dos primeros segundos, una sola línea de lectura, un objeto que conduce cada transición, revisión del pasaje más débil). Este encargo y entrada/estado.md mandan sobre las guías.
