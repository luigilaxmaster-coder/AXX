# Lyric Motion Engine (LME) v1 — kinetic typography for the synchronized lyric

Where it lives: `mobile/js/lyric-motion.js` (engine, pure and testable in node), `mobile/js/lyric-studio.js` (Canvas 2D stage and **Motion Studio**), opened from the **Letra** card of the phone board ("Motion Studio"). With no live lyric it plays a built-in demo song (original text), so every style can be tried without the PC or an account. Tests: `mobile/tests/test-lyric-motion.cjs`, `WidgetsUI.test_motion_studio_*`.

## What was audited first
- The lyric chain already existed: the PC's bounded LRCLIB service → `GET /v1/lyrics` (0.23.15) → the phone's `lyr` state and the native widget. Timing is **line-synchronized** (LINE_EXACT); there is no word or syllable timing in that source.
- The position is `position + elapsed × rate`, already anchored on the phone (no cross-device clocks). The engine reuses that and adds its own `PlaybackClock`.
- Constraint that decides the design: an Android home-screen widget cannot animate and receives no per-frame updates. So the full engine runs on the **active surface** (the app) and the widget keeps its own static, honest rendering (current line with context). Nothing pretends otherwise.
- Baseline before changes: widget structure tests, phone UI tests and the paired gate passed (see the 0.23.15 notes).

## Architecture (as built)
`lyric track + clock → timeline (tokens) → director (style per phrase) → layout (candidate search + packer) → plan (layout after each word) → sceneAt(t) → Canvas stage`
- **Playback clock** (`PlaybackClock`): `anchor + (now − anchorAt) × rate`, frozen when paused; a drift under 600 ms is absorbed over 400 ms, a larger jump (seek, pause/resume) snaps. Invalid updates are ignored.
- **Timeline** (`buildTrack`): invalid timestamps (negative, NaN, out of order, empty text) are dropped, never guessed. Line-timed sources are `LINE_EXACT`; inner word times are **estimated by syllables and punctuation and labelled `ESTIMATED`**, or switched off (every word shares the line start). The renderer never claims exact word timing.
- **Layout** (`layoutWords`): per phrase, a deterministic candidate search (seeded by song, phrase, style, word count) over a max-rects packer, with real measured text boxes, rotations of 0°/±90°, size tiers by word importance, a safe margin, and a score of coverage, spread, balance, hierarchy, reading order and **continuity with the previous layout**. The same input gives the same composition; a different seed gives another. No two boxes overlap and all stay in the region (224 layouts over 4 viewport sizes and awkward words are asserted).
- **Motion** (`spring`, `sceneAt`): the damped spring `m·x″ + c·x′ + k(x − xt) = 0` in **closed form** (under-, critically and over-damped), so any frame is evaluated directly from a timestamp: a seek rebuilds the scene with no replay (asserted: any order of timestamps gives the same scenes). Heavier (larger) words get more mass and settle more slowly. For k=180, c=14, m=1 the overshoot is exp(−πζ/√(1−ζ²)) = **14.6 %** (an early design mock-up said 14.3 %; the test pins the exact formula).
- **Styles (v2, 16, each a program of its own)**: no longer variations of one centred stack. Each has its own layout, entry choreography, typography effects and structural decoration:
  | Style | Identity |
  |---|---|
  | Architectural (flagship) | rectangle packing with 0°/±90° turns, size tiers, upper-case heavy blocks, the active big word knocked out of an accent block, hairlines and a phrase index |
  | Typo Stack | words enter upright, turn and stack; heavy condensed capitals, an accent bar that grows |
  | Word Cascade | staircase; sung words fall back to outline, a dashed line threads the path |
  | Beat Impact | one slammed word (scale 1.7→1 spring, short shake, accent flash), older words in outline |
  | Typographic Echo | expanding outline waves behind the word |
  | Minimal Cinematic | letterbox bars, hairline weight, wide tracking, a progress line |
  | Swiss Grid | flush-left ragged-right in a grid column, hierarchy by size, rules and a large phrase numeral |
  | Brutalist Blocks | every word justified to full width as a block, alternate knock-outs, frame, hard cut |
  | Karaoke Fill | the phrase in outline from the start; each word fills left→right by its (estimated) timing |
  | Elastic | per-character squash/stretch springs; vowels stretch on long words |
  | Fragment & Assemble | per-grapheme scatter that assembles and disperses at the end of the phrase |
  | Orbital Flow | earlier words orbit the active one on ellipses (speed falls with radius) |
  | Ribbon Flow | characters set along a curved ribbon that scrolls |
  | Liquid Lyrics | travelling sine ripple that calms after the word lands |
  | Chromatic Split | RGB-separated layers that settle |
  | Oversized | words wider than the screen; the camera pans across them |
  Typography effects supported by the stage: case, tracking, weight, outline, wipe, knocked-out block, per-character transforms, wave, chromatic split, text on a curve. Decoration: rules, bars, frames, dashed polylines, ellipses, curves, flash, ghost numerals. Heavy upper-cased styles are measured with their real metrics so no two boxes overlap.
- **Adaptive Style Director** (`direct`): picks a style per phrase from facts in the lyric (word count, duration, preceding gap, repetition, capitals, `?` and `!`): short lines are accents (Beat Impact, Oversized), capitals and returning choruses are Brutalist, questions Elastic, exclamations Chromatic, long held lines Liquid; the dominant style (Architectural, Swiss, Typo Stack, Minimal, Cascade, Karaoke) changes only after two phrases of evidence unless a long gap starts a new section, so it does not flicker. A repeated line is composed **identically** every time it returns (the seed comes from its text): a signature chorus. It uses no BPM or audio analysis (none is available from the source) and invents none.
- **Palettes**: monochrome, midnight, cream editorial, coral, acid green; every palette is asserted ≥ 7:1 for the active word and ≥ 4.5:1 for body text; changes glide.
- **Motion Studio**: style (or Adaptive), motion intensity 0–100, transition speed, palette, density, typeface, weight, rotations, echoes, per-word timing estimate, reduce motion (system / always / never), 30 or 60 fps. Settings persist; presets can be saved, loaded, duplicated, deleted, exported and imported through a **versioned schema** that rejects unknown versions, wrong types and out-of-range values.
- **Accessibility**: the canvas is `aria-hidden`; the lyric is also published as plain text in a polite log once per line; echo layers carry no text for screen readers; reduced motion (system setting or Studio switch) removes turns, springs and echoes.

## Not built in this pass (stated, not simulated)
Spatial 3D (real depth, perspective, extrusion), particles, cover-art palette extraction (the source does not provide art), musical features (BPM/energy) and a Musical Features Provider, word- or syllable-exact sources (TTML/Enhanced LRC), the extra styles Magnetic, Gravity, Infinite Zoom, Variable Font Morph, Negative Space; a native renderer of the animated composition for the widget; lock-screen and floating surfaces; Motion DNA, Smart Camera, Spatial Parallax, Style Designer.

## Compatibility matrix
| Surface | State |
|---|---|
| Phone app (Capacitor WebView), Canvas 2D | Full engine and Motion Studio |
| Android home-screen widget | Static line view (existing); the kinetic composition is not rendered natively |
| Desktop Notch | Unchanged (its own lyric view) |
| iOS, lock screen, floating overlay | Not applicable / not implemented |

## Performance (measured, and its limit)
Headless Chromium with a software canvas at 390×844: **0.13 ms average, 0.8 ms worst per frame** over 91 frames of the Architectural/Echo styles (`build/lyric-motion/performance.json`, written by the browser test). Layouts for a phrase are computed once per (track, size, look) and cached; the frame loop does no network, no layout and no measurement beyond cache hits. **Not measured**: a real mid-range phone, GPU, thermal or battery behaviour, so no 60/120 fps claim is made for hardware.

## Evidence
`build/lyric-motion/*.png` (six styles × three timestamps) are written by the browser test from the real canvas. Recorded video was not produced.

## Estilo, paleta y tipografía: se eligen solo en la app (Android 0.2.27)
- **Dónde se cambia:** únicamente en el **Motion Studio** de la app (botón en la tarjeta «Letra»). Toca el lienzo o «Siguiente estilo» para recorrer Adaptativo → Architectural → Typo Stack → Word Cascade → Beat Impact → Echo → Minimal; el selector, la paleta y la tipografía también están ahí. El widget **no tiene** ningún control de estilo.
- **Cómo lo aplica el widget:** un widget no puede animarse, pero sí dibujar el **cartel de la frase actual**. La app calcula con el mismo motor la composición final de cada frase (el estilo que elegiste, o el que el director elige frase a frase) y se la entrega al widget con la paleta y la tipografía; el widget la dibuja y la cambia al avanzar la canción. Los datos se validan (colores, rangos, solo giros de 0°/±90°, solo los estilos del motor) y viven en almacenamiento privado; apagar las letras los borra.
- **Límite honesto:** el cartel de una canción lo calcula la app, así que existe cuando la app ha recibido esa letra al menos una vez. Si la canción cambia con la app cerrada, el widget muestra su vista de líneas normal, ya con tu paleta y tu tipografía, hasta que abras la app. Con «reducir movimiento» activado en el Studio, el widget también usa la vista de líneas.

## Que el estilo llegue solo al widget (Android 0.2.28)
Problema encontrado: la app solo pedía la letra si la tarjeta «Letra» estaba en el tablero, y el teléfono ignoraba en silencio el estilo si su interruptor nativo de letras estaba apagado aunque el de la app estuviera encendido. Ahora: la letra se pide siempre que las letras están activadas; al arrancar la app se reconcilian los dos interruptores; abrir el Studio reenvía el estilo guardado; el widget responde si lo aplicó y el Studio lo dice («estilo aplicado a 1 widget», «no hay ningún widget Axx · Letra en tu pantalla de inicio», «las letras están desactivadas», «paleta y tipografía aplicadas; el cartel llega cuando suene una canción con letra»). El cartel del widget lleva ahora las marcas de cada estilo (mayúsculas, contorno, bloque recortado, filetes, barras y marcos), validadas en el teléfono.


## Automático y fluido (Android 0.2.29)
- **Se abre sola.** Con las letras activadas, cuando empieza a sonar una canción con letra sincronizada y la app está delante, la letra animada se abre a pantalla completa («modo en vivo», con los ajustes plegados en «Ajustes de la letra animada»). Una vez por canción: si la cierras, no vuelve a abrirse para esa canción; una canción nueva la abre otra vez; pausada no se abre; nunca encima de otro diálogo abierto. Se desactiva en «Tus widgets» → «Abrir la letra animada sola cuando suene una canción».
- **Reloj suave.** La posición sale de un `PlaybackClock` alimentado por cada respuesta de la PC con la latencia sumada: una deriva pequeña se absorbe en 0,7 s (sin saltos de línea), un seek o una pausa se aplican al instante. Hay una **compensación de tiempo** de −500 a +500 ms (se guarda en el preset).
- **Sin tirones.** El motor planifica cada frase bajo demanda y precalcula las siguientes en tiempo ocioso (`warm`); abrir una canción de 240 líneas no planifica nada por adelantado (solo las 3 frases del cursor). Medido en node sobre una canción de 6 minutos: coste medio por fotograma 0,003–0,03 ms; el peor tirón fue de 11 ms (planificar una frase adaptativa en frío), que el precálculo oculta. En el navegador de pruebas (sin GPU): 0,29 ms de media, 2,8 ms el peor.
- **Gobernador de calidad.** Si los fotogramas se encarecen (media > 9 ms), el escenario retira primero lo más caro (ondas, separación de color, ecos) y luego baja a 30 fps; recupera solo cuando vuelve la calma. El estado se muestra en el Studio («Calidad automática: alta / media / ahorro»).
- **El widget retoma solo.** La cadena de repintado del widget usa alarmas que no despiertan el móvil: con la pantalla apagada se reprograma a 60 s y, al encenderla, se dispara sola (sin tocar nada); recoge canciones nuevas en unos segundos.
- **Límite:** con la app cerrada el widget no recibe el cartel de estilo de una canción nueva (lo calcula la app); hasta abrirla muestra la vista de líneas con tu paleta y tipografía.

## Sincronía y aspecto (Android 0.2.30)

- **Por qué el widget iba tarde.** Android no entrega ninguna alarma antes de 5 s desde que se programa (`min_futurity=5 s` en `dumpsys alarm`), tampoco las exactas, y un verso cambia cada 2–4 s: la cadena de repintado, hecha solo con alarmas, llegaba 6 s o más tarde. Medido en el teléfono con una canción de prueba: 6,5 s de retraso por verso.
- **Qué hace ahora.** Con el teléfono despierto, el paso preciso es un temporizador dentro del proceso (`Handler`); la alarma inexacta y sin despertar sigue siendo solo el latido que reanuda la cadena si el proceso muere o la pantalla estuvo apagada. Sin permisos nuevos. Medido en el teléfono (prueba `lyricChainRepaintsRightWhenEachLineStarts`): el widget se repinta unos 60 ms después del inicio de cada verso.
- **Adelanto.** El widget y el escenario muestran cada frase 0,25 s / 0,14 s antes de cantarse: una letra que aparece un poco antes se percibe sincronizada, una que aparece después se percibe tarde. El ajuste «Compensación de tiempo» se suma a eso.
- **Ancla.** La posición que llega del PC se ancla a mitad del viaje de ida y vuelta, no al instante de la respuesta, y la petición periódica corre en otro hilo para que una red lenta no retrase los repintados.
- **Aspecto.** Fondo con dos campos de color que se desplazan despacio y viñeta (también en el póster del widget), la palabra que se canta brilla y pasa del blanco al acento, tres paletas nuevas (`aurora` por defecto en instalaciones nuevas, `sunset`, `neon`) y un segundo color de acento en las demás.
