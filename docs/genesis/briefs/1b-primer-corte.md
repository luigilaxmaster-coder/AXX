PROJECT GENESIS, primer corte: montar YA un vídeo de 30 s de AXX para enseñárselo al propietario. Es una primera versión que después se mejora, pero debe verse cuidada. El guion ya está escrito (entrada/guion.md) y las formas 3D reales de los Acts están en entrada/formas/. entrada/estado.md manda: nada no comprobado aparece en pantalla. No escribas inventarios, informes ni planes: cada tarea entrega un archivo de vídeo, audio o imagen.

RESULTADO: final/primer_corte.mp4, 1920x1080, 30 fps, 30 s exactos, H.264 yuv420p, AAC estéreo 48 kHz a unos -14 LUFS con pico real por debajo de -1 dBTP.

LOS SEIS BLOQUES (30 s):
- b1, 3 s: la forma de AXX enorme (ocupa casi todo el alto), girando y acercándose desde el primer fotograma. Rótulo: "Pregúntale."
- b2, 5 s: captura real del Chat, se escribe una pregunta corta y llega la respuesta del modelo. Rótulo: "Responde desde la nube."
- b3, 6 s: captura real de Spaces con los doce Acts en sus tarjetas; la cámara recorre las tarjetas de cerca y se abre. Rótulo: "Crea un espacio."
- b4, 6 s: al menos seis formas de Acts, grandes y girando, que pasan una tras otra. Rótulo: "Un equipo de especialistas."
- b5, 4 s: dos capturas reales de herramientas, encuadradas de cerca (convertidor y calculadora con un resultado). Rótulo: "Convierte tus archivos."
- b6, 6 s: las formas se apartan, queda el avatar de AXX en el centro. Rótulo final: "AXX. En tu Windows."

TAREAS (exactamente estas cinco, cada plano es una tarea separada para que un fallo no arrastre a los demás):
Ya existen, están revisadas y no se repiten: formas/<nombre>/000.png a 059.png (una vuelta completa de axx, atlas, flow, ledger, muse, operator, chronos y forge); musica/corte.wav (30 s, aprobada); tomas/chat.mp4 (pregunta y respuesta real «Tokio»), tomas/spaces.mp4 (1920x1080, las formas de los doce Acts), tomas/calculadora.mp4 y tomas/convertidor.mp4. Planos ya hechos y aprobados: planos/b1.mp4, planos/b3.mp4 y planos/b6.mp4.
1. PRISM plano_b2: planos/b2.mp4 (5 s). La ventana del chat de tomas/chat.mp4 a la derecha, ocupando al menos el 75 % de la altura del cuadro, nítida, con la pregunta y la respuesta «Tokio» legibles; el rótulo «Responde desde la nube.» a la izquierda, sin tocar la ventana. Rehace el anterior, que salía diminuto y tapado.
2. PRISM plano_b4: planos/b4.mp4 (6 s, no depende de nadie).
3. FORGE plano_b5: planos/b5.mp4 (4 s, no depende de nadie): calculadora y convertidor grandes y legibles, con el resultado visible.
4. FLOW montaje: une b1 a b6 en orden con la música en final/primer_corte.mp4 y comprueba duración, tamaño y sonido (depende de b2, b4 y b5).
5. ATLAS cierre: mira con look final/primer_corte.mp4 y escribe final/entrega.md con duración, bloques y defectos pendientes (depende de montaje).

CÓMO SE HACEN LOS PLANOS:
- Cada plano es una página planos/<id>.html con window.seek(t) determinista, y su vídeo se hace con el render de la herramienta a 1920x1080 y 30 fps con la duración exacta.
- En las páginas, toda ruta empieza por /ws/ (la raíz del espacio): /ws/formas/axx/000.png, /ws/planos/chat_frames/001.jpg. Si el render dice que falta un archivo, corrige la ruta.
- Para usar una toma dentro de una página: extrae fotogramas JPG numerados con ffmpeg, precárgalos con img.decode() y dibújalos en un canvas. No uses la etiqueta video.
- Fondo #101114, texto #F3F4F6, tipografía Segoe UI Variable Display de 110 px o más, un solo rótulo por plano, en una línea, en la zona inferior o a un lado, sin tapar nada importante, visible al menos 1,5 s.
- Las capturas estrechas van a un lado, altas y de cerca, con esquinas redondeadas y sombra suave, y el rótulo en el otro lado. Siempre con un movimiento de cámara lento y continuo; nunca una ventana quieta en medio de un fondo vacío.
- Las formas son PNG transparentes: ponles detrás una luz suave del color de esa forma para que no se pierdan sobre el fondo oscuro.
- Mira cada plano una vez con look (principio, mitad y final), corrige lo que falle y entrega. Escribe tus archivos en los primeros pasos: tienes 40 pasos y si se acaban sin archivo la tarea falla.
