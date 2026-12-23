# Películas de Axx

Dieciséis cortos narrados y protagonizados por Axx: once en español y cinco en inglés. El personaje es el renderizador real de `1.AXX/Axx.html`, los paneles son capturas de la interfaz real con datos de ejemplo, y la voz es una de las voces locales de Axx. La música y los efectos están sintetizados por código: no hay audio de terceros.

| Película | Trata de |
| --- | --- |
| `01-axx` | Presentación del personaje y del producto |
| `02-magic-pen` | Preguntar señalando |
| `03-voz` | Dictar, leer y traducir |
| `04-acts` | Un equipo de agentes con tu aprobación |
| `05-tuyo` | Formas, colores y presencia |
| `06-un-dia` | Todo Axx, del amanecer a la noche |
| `07-despertar` | Ciencia ficción: una máquina aprende a escuchar |
| `08-abismo` | Bajo el mar: las notas que nadie recuerda |
| `09-lluvia` | Neón y lluvia: veinticinco minutos de calma |
| `10-forja` | Fuego y metal: código, conversor y limpieza de texto |
| `11-la-puerta` | Desierto: pedir permiso antes de actuar |
| `12-the-signal` | Noche polar: dictado y lectura en voz alta (inglés) |
| `13-the-first-question` | Cueva pintada: Magic Pen (inglés) |
| `14-the-crew` | Un atraco: equipo de agentes con aprobación (inglés) |
| `15-twenty-four` | Pasarela: las 24 formas y 9 paletas (inglés) |
| `16-anywhere` | Carretera nocturna: el PC desde el teléfono (inglés) |

Desde la 07, cada película tiene su propio mundo, escrito como sombreador en su archivo de `films/`, la voz `moss:axx-dante` y subtítulos en la banda inferior. La interfaz de Axx está en español, así que las películas en inglés no la muestran, salvo las pantallas del teléfono, que sí están en inglés. Las tarjetas y notificaciones dibujadas son ilustraciones. El renderizador WebGL del producto solo dibuja las formas 0-11; `engine/server.cjs` añade al plató las formas 12-23 a partir de las fórmulas de la malla de la app.

Son piezas editoriales. Los tiempos, las respuestas y los movimientos están dirigidos; no son una grabación ni prueban el funcionamiento de una instalación.

## Reconstruir

Requiere Node, Python con NumPy y Pillow, FFmpeg y la voz local de Axx.

```sh
node docs/film/engine/plates.cjs            # captura la interfaz
python docs/film/engine/voz.py 07-despertar # graba y elige las tomas (desde la 07)
python docs/film/engine/audio.py 07-despertar --env # voz y subtítulos para la imagen
sh docs/film/engine/cola.sh 01-axx          # imagen, sonido y mezcla
python docs/film/engine/comprobar.py 01-axx # revisa la entrega
```

Imágenes del README principal, con los paneles rotulados en inglés por `en.json`:

```sh
export AXX_LANG=en
node docs/film/engine/plates.cjs docs/film/build/plates-en uso       # paneles en uso
node docs/film/engine/plates.cjs docs/film/build/plates-en personalize,ai,acts,chat
python docs/film/engine/visuales.py                                  # portada, tarjetas y guías
python docs/film/engine/visuales.py film 12-the-signal               # avance y copia 720p de una película
```

Si una captura falla, repítela sola: `plates.cjs <carpeta> uso 0/1 catalogo`.

`salida/` y `build/` no se versionan; las copias 720p de las películas en inglés sí están en `docs/media/films/`. La narración usa voces personalizadas privadas. El propietario confirmó el 22 de diciembre de 2026 que tiene permiso para publicar la voz Axx Dante (películas 07 a 16). Las muestras de voz no se publican. Las películas 01 a 06 usan otra voz, sin confirmar.

La dirección toma ideas de [cinetic](https://github.com/Leonxlnx/cinetic); no se copió código de ese proyecto.
