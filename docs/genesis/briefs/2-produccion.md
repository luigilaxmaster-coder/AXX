PROJECT GENESIS, misión 2: producir y mejorar el tráiler oficial de AXX a partir de la preproducción que ya está en este espacio (guion.md, ritmo.json, storyboard.md, estilo.json, musica_plan.md, seleccion.json, plan_produccion.json, formas/). entrada/estado.md manda: nada no comprobado aparece en pantalla.

RESULTADO: final/trailer.mp4, 1920x1080, 30 fps, 60-75 s, H.264 yuv420p, AAC estéreo 48 kHz a unos -14 LUFS con pico real por debajo de -1 dBTP. Debe verse como un estreno de producto de primer nivel.

LISTÓN VISUAL (SENTINEL rechaza si falla alguno):
- Primer plano con impacto en los 3 primeros segundos: una forma 3D real grande, en movimiento, bien iluminada. Nada de fundidos lentos sobre negro ni logotipo al principio.
- Las formas giran con secuencias de act_forms (frames 60-90, size 1024 o más) y ocupan pantalla; nunca iconos pequeños sueltos en un fondo vacío.
- El producto real aparece varias veces, con capturas nítidas de capture_axx (1920x1080 o 2560x1440) mostradas con cámara: encuadres cerrados, acercamientos y desplazamientos sobre lo importante, no la ventana entera quieta.
- Tipografía Segoe UI Variable Display, grande (rótulos de 90 px o más), alineada a una retícula, máximo 7 palabras, siempre legible sobre el fondo y en pantalla al menos 1,2 s.
- Movimiento continuo con curvas suaves; ningún plano congelado más de 1 s salvo el cierre. Los cortes caen en el compás de ritmo.json.
- Paleta de identidad.md. Sin partículas decorativas, neón ni efectos gratuitos.
- Cierre: el avatar de AXX, el nombre AXX y una frase corta; 3 s estables.

CÓMO TRABAJAR:
- Una tarea por bloque del guion (FORGE, PRISM y OPERATOR en paralelo). Cada bloque es una página planos/<id>.html con window.seek(t) determinista y su vídeo planos/<id>.mp4 a 1920x1080 y 30 fps con la duración exacta de ritmo.json.
- Para usar vídeo o secuencias en una página: extrae fotogramas con ffmpeg a JPG o PNG numerados, precárgalos (seek puede ser async y esperar a img.decode()) y dibújalos en un canvas. No uses la etiqueta video.
- Antes de dar por bueno un plano, míralo con look en principio, mitad y final, y corrige lo que falle: texto cortado, solapes, márgenes, bordes, zonas vacías o saltos.
- PULSE compone musica/trailer.wav completo con la biblioteca estándar de Python (síntesis propia por capas: graves, pads, pulso, percusión, golpes y subidas), con forma dramática y los golpes en los cortes; evita sonidos agrios o desafinados, y añade reverberación y ligera saturación con ffmpeg. Mídelo.
- FLOW monta los planos en orden, añade la música y normaliza. Conserva cada versión: versiones/trailer_v1.mp4, trailer_v2.mp4… y copia la aprobada a final/trailer.mp4.
- Hay al menos tres ciclos de revisión del vídeo completo. En cada ciclo SENTINEL mide el archivo, mira fotogramas cada pocos segundos (extráelos con ffmpeg a revision/v<n>/), puntúa la rúbrica de 100 puntos en revision/v<n>.json y lista defectos concretos con segundo exacto y cómo corregirlos. En las dos primeras versiones siempre hay algo que mejorar: SENTINEL debe rechazarlas con sus defectos más importantes. Solo aprueba con 90 o más y sin defectos graves.
- Máximo cinco montajes completos.


DIRECCIÓN DE MOVIMIENTO: el propietario pide usar las guías de entrada/cinetic/. Empieza por entrada/cinetic/ORIGEN.md, que dice qué guía lee cada Act, y aplica sus criterios (cambio visible en los dos primeros segundos, una sola línea de lectura, un objeto que conduce cada transición, revisión del pasaje más débil). Este encargo y entrada/estado.md mandan sobre las guías.
