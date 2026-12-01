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
- **Styles** (registry `STYLES`): Architectural (flagship), Typo Stack, Word Cascade, Beat Impact, Typographic Echo, Minimal Cinematic.
- **Adaptive Style Director** (`direct`): picks a style per phrase from facts in the lyric (word count, duration, preceding gap): a one-word hit is a one-shot accent, a style changes only after two phrases of evidence unless a long gap starts a new section, so it does not flicker. It uses no BPM or audio analysis (none is available from the source) and invents none.
- **Palettes**: monochrome, midnight, cream editorial, coral, acid green; every palette is asserted ≥ 7:1 for the active word and ≥ 4.5:1 for body text; changes glide.
- **Motion Studio**: style (or Adaptive), motion intensity 0–100, transition speed, palette, density, typeface, weight, rotations, echoes, per-word timing estimate, reduce motion (system / always / never), 30 or 60 fps. Settings persist; presets can be saved, loaded, duplicated, deleted, exported and imported through a **versioned schema** that rejects unknown versions, wrong types and out-of-range values.
- **Accessibility**: the canvas is `aria-hidden`; the lyric is also published as plain text in a polite log once per line; echo layers carry no text for screen readers; reduced motion (system setting or Studio switch) removes turns, springs and echoes.

## Not built in this pass (stated, not simulated)
Orbital Flow, Elastic, Oversized, Liquid (shaders), Spatial 3D, Fragment & Assemble, Emotional and the eight extra styles; particles and 3D effects; cover-art palette extraction (not provided by the source); musical features (BPM/energy) and the Musical Features Provider; word- or syllable-exact sources (TTML/Enhanced LRC); a native snapshot renderer of the kinetic composition for the widget; lock-screen and floating surfaces; Motion DNA, Smart Camera, Spatial Parallax, Style Designer. The architecture (style registry, source interface, plan/scene separation) is where they plug in.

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
