PROJECT GENESIS, primer corte: montar YA un vídeo de 30 s de AXX para enseñárselo al propietario. Es una primera versión que después se mejora, pero debe verse cuidada. El guion ya está escrito (entrada/guion.md) y las formas 3D reales de los Acts están en entrada/formas/. entrada/estado.md manda: nada no comprobado aparece en pantalla. No escribas inventarios, informes ni planes: cada tarea entrega un archivo de vídeo, audio o imagen.

RESULTADO: final/primer_corte.mp4, 1920x1080, 30 fps, 30 s exactos, H.264 yuv420p, AAC estéreo 48 kHz a unos -14 LUFS con pico real por debajo de -1 dBTP.

LOS SEIS BLOQUES (30 s):
- b1, 3 s: la forma de AXX enorme (ocupa casi todo el alto), girando y acercándose desde el primer fotograma. Rótulo: "Pregúntale."
- b2, 5 s: captura real del Chat, se escribe una pregunta corta y llega la respuesta del modelo. Rótulo: "Responde desde la nube."
- b3, 6 s: captura real de Spaces con los doce Acts en sus tarjetas; la cámara recorre las tarjetas de cerca y se abre. Rótulo: "Crea un espacio."
- b4, 6 s: al menos seis formas de Acts, grandes y girando, que pasan una tras otra. Rótulo: "Un equipo de especialistas."
- b5, 4 s: dos capturas reales de herramientas, encuadradas de cerca (convertidor y calculadora con un resultado). Rótulo: "Convierte tus archivos."
- b6, 6 s: las formas se apartan, queda el avatar de AXX en el centro. Rótulo final: "AXX. En tu Windows."

TAREAS (nueve como máximo, en paralelo las que no dependan de otra):
1. YA HECHO, no lo repitas: formas/<nombre>/000.png a 059.png, una vuelta completa de axx, atlas, flow, ledger, muse, operator, chronos y forge.
2. OPERATOR: tomas/chat.mp4, tomas/spaces.mp4, tomas/convertidor.mp4 y tomas/calculadora.mp4 con capture_axx. Spaces se graba a 1920x1080 con scale 1.5, espera 3 s después de abrir para que se dibujen las formas. Los demás apartados abren una ventana estrecha arriba a la izquierda: grábalos con width 1080, height 1620 y scale 1.8 para que la ventana llene la imagen. En el Chat: open chat, espera, escribe "¿En qué me puedes ayudar hoy?", Enter y espera 4 s; en la calculadora pulsa Calcular para que salga el resultado. Mira una vez cada toma con look y entrega.
3. FORGE: planos/b1.mp4, planos/b4.mp4 y planos/b6.mp4 (no dependen de nadie: empieza ya).
4. PRISM: planos/b2.mp4, planos/b3.mp4 y planos/b5.mp4 (depende de 2).
5. PULSE: ya hay un musica/corte.wav de 30 s; mídelo, corrige solo lo que suene mal y entrega. Debe ser: 30 s, estéreo 48 kHz, con la biblioteca estándar de Python: graves, pads cálidos, pulso y golpes en los segundos 3, 8, 14, 20 y 24, y un final que resuelve. Afinado y limpio, nada agrio.
6. FLOW: une b1 a b6 en orden con la música en final/primer_corte.mp4 y comprueba duración, tamaño y sonido (depende de 3, 4 y 5).
7. SENTINEL: mira un fotograma cada 2 segundos de final/primer_corte.mp4, mide el sonido y escribe revision/corte.json con puntuación y defectos con su segundo. Rechaza solo si hay texto cortado, planos vacíos, imagen rota o falta sonido (depende de 6).
8. ATLAS (dueño del espacio, tarea final obligatoria en el plan): comprueba que final/primer_corte.mp4 existe y escribe final/entrega.md con duración, bloques y defectos pendientes (depende de 7).

CÓMO SE HACEN LOS PLANOS:
- Cada plano es una página planos/<id>.html con window.seek(t) determinista, y su vídeo se hace con el render de la herramienta a 1920x1080 y 30 fps con la duración exacta.
- Para usar una toma dentro de una página: extrae fotogramas JPG numerados con ffmpeg, precárgalos con img.decode() y dibújalos en un canvas. No uses la etiqueta video.
- Fondo #101114, texto #F3F4F6, tipografía Segoe UI Variable Display de 110 px o más, un solo rótulo por plano, en una línea, en la zona inferior o a un lado, sin tapar nada importante, visible al menos 1,5 s.
- Las capturas estrechas van a un lado, altas y de cerca, con esquinas redondeadas y sombra suave, y el rótulo en el otro lado. Siempre con un movimiento de cámara lento y continuo; nunca una ventana quieta en medio de un fondo vacío.
- Las formas son PNG transparentes: ponles detrás una luz suave del color de esa forma para que no se pierdan sobre el fondo oscuro.
- Mira cada plano una vez con look (principio, mitad y final), corrige lo que falle y entrega. Escribe tus archivos en los primeros pasos: tienes 40 pasos y si se acaban sin archivo la tarea falla.
