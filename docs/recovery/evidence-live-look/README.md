# AXX LIVE and "AXX speaking" — visual redesign review (2026-12-22)

Owner request: redesign the AXX LIVE panel on the right and how AXX looks while it talks, in an Apple-like style.
That request is the authorization for this visual change. No protected baseline file was edited
(`mobile/design-baseline.json` list): the work is in `freefall-live.css`, the LIVE/Acts/Sentinel scripts,
`axx-icons.js` and the script part of `Axx.html` (not its inline styles).

## What changed

| Surface | Before | After |
|---|---|---|
| LIVE panel | 10 outlined pills in one wall; state as a bordered chip; send as a separate pill | Words first (19 px transcript); five round tonal keys with icon + label (Micrófono, Silenciar respuesta, Compartir ventana, Interrumpir in accent, Terminar in danger tone); one field with the send key inside; quiet chips for Modo, Pausar, Permisos, Tomar control, Ajustes rápidos, Configuración inicial |
| Status chip | "AXX LIVE · Escuchando" shown under the open panel (duplicate) | Shown only while the panel is hidden, to reopen it |
| Permissions button | "Perfil · P6 I2" | "Permisos"; preset codes moved to the tooltip |
| Reading card | small caps "LECTURA / AXX", 13 px text | "AXX está leyendo", 16 px text, tonal round open key, Detener in danger tone |
| Speaking pill | teal box with outlined button | same translucent material as the panel, tonal Detener |
| Chat while an Act answers | "〔ARCHIVE〕 París, mi loco." plus the line "Respuesta completada por mimo-v2.6-flash." | "París, mi loco."; the Act name moves to the message header, the model stays in its header slot; the redundant status line is cleared (partial-output warning kept) |
| Read aloud | the reader also spoke the tag ("ARCHIVE …") | the tag still picks the Act voice but is not spoken |
| Assistance bar | "Asistencia · Auto Window", "Live Context", "Computer Use" | "Asistencia", "Viendo la pantalla", "Control activo" |

IDs, action handlers, runtime text updates (`syncHud`), `/v1` routes and the speaker tag in stored message text are unchanged.

Two layered `!important` rules from other modules (the global finish sheen and the `#panel` 15 px field size) are
neutralised with inline `!important` only on the round LIVE keys and the mode picker; the circle carries the sheen.

## Evidence (installed app 9eb9d7b5, worktree CSS/JS injected into the page only)

Same staged state for before/after (listening, one transcript, Hybrid detail):
`live-panel-{before,after}-{dark,light}.png`, `live-full-*.png`, `chat-{before,after}.png`.

Checks run on the source:

- `scripts/test-freefall-live-ui.py` PASS (now also checks the chip hides with the panel open and reopens it)
- `scripts/test-one-touch-live-ui.py` PASS
- `scripts/test-live-client-lifecycle.py` PASS
- `1.AXX/scripts/test-interface-theme.cjs` PASS (12 palettes, WCAG text/button contrast)
- `backend/tests/test_acts_ui.py`, `test_three_pillars_integration.py`, `test_acts_complete_handoff.py`: 11 passed

## Limits

- Screenshots are of injected source on the installed renderer, with a staged state; the real-session look is checked after install.
- Reduced motion: pulses are behind `prefers-reduced-motion:no-preference`; not captured.
- Compact width: the existing 560 px rule still applies; not captured in this review.
- The chat CSS hides message headers, so the Act name is visible in the composer ("Responde ARCHIVE") and to assistive tech, not as a header row.

## EVOLVE E1 · minimal HUD (2026-12-22)

`live-panel-after-*.png` now show the collapsed HUD (Micrófono, Interrumpir, Terminar, Más); `live-*-after-open-*.png` show «Más» opened with the secondary controls as tonal chips. Same staged state, dark and light. The first capture exposed a regression (Silenciar/Compartir kept their round-key order and squeezed the round row to 5 px); fixed by dropping those order rules, then recaptured. Checks: `test-one-touch-live-ui.py`, `test-freefall-live-ui.py`, `test-live-client-lifecycle.py` PASS; theme contrast test not rerun (only tokens already covered are used).
