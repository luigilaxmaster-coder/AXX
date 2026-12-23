# README media provenance

This registry identifies media files and their scope. A UI image alone does not establish native execution, connectivity or physical acceptance.

## Current presentation — Axx 0.30.0

The main README uses 24 looping WebP files in [`docs/images/readme`](../readme/), made on December 22, 2026.

| Files | Contents |
| --- | --- |
| `hero`, `forms` | The character with the tool catalog; the 24 forms, from images shipped with the Android app. |
| `card-*` (6) | One feature per card. |
| `guide-*` (11) | Real panels in three marked areas or steps, and what each one is for. |
| `film-*` (5) | Silent three-shot previews of the English films in [`docs/media/films`](../../media/films/). |

**Panels.** [`plates.cjs`](../../film/engine/plates.cjs) captures the real `1.AXX/Axx.html` interface in isolated Chromium: no profile, no account, no outbound network, example data. The product interface is in Spanish; [`en.json`](../../film/en.json) supplies the English labels while each picture is taken. The phone shows the mobile pairing, trackpad and keyboard screens before authorization.

**Added for explanation.** The highlights, ink, question bubble, example chart, scenery and light are drawn in [`readme.js`](../../film/films/readme.js). The dictation text is typed by the capture script, not recognized speech. The character is the product's own renderer.

**Films.** 1280 × 720 copies with sound, about 30 seconds each. Scenes, timing and answers are directed. The narrator is a private local voice, Axx Dante. The project owner confirmed on December 22, 2026 that they have permission to publish it in these films. The voice sample itself is not included. Music and effects are synthesized by code.

None of these files shows native execution, timing or a working connection. Rebuild steps are in the [film README](../../film/README.md).

## Earlier presentation — Axx 0.23.9

Ten English scenes in isolated Chromium with example data. [Gallery, capture method and SHA-256 manifest](v0.23.9/README.md).

## Earlier presentation — Axx 0.22.23

Five compositions captured on October 29, 2026 cover the character, tools, API connections, Magic Pen and appearance. They use the frontend in isolated Chromium with editorial framing. They do not show native sessions or personal data.

[Files, method, scope and hashes](v0.22.23/README.md).

## Native Windows candidate captures — 0.22.12

Captured on October 27, 2026 from the installed executable's WebView during Magic Pen acceptance, then copied without retouching and with hashes preserved. These are WebView captures, not full desktop captures; transparency appears black. Later Magic Pen acceptance for 0.22.14 is recorded in its [release notes](../../releases/0.22.14.md).

| File | Scope |
| --- | --- |
| [magic-pen-native-response-0.22.12.png](magic-pen-native-response-0.22.12.png) | Real provider summary of a disposable window containing public text MAGIC PEN 4279 and a blue shape; WebView only. |
| [magic-pen-native-toolbar-0.22.12.png](magic-pen-native-toolbar-0.22.12.png) | Installed compact toolbar with six controls. |
| [magic-pen-native-tools-0.22.12.png](magic-pen-native-tools-0.22.12.png) | Secondary menu from the same candidate. |

The capture-history view is not published because it contains a personal desktop capture. Selected files contain no personal conversations, paths, credentials or voice samples. They do not prove acoustic output or broader desktop control.

## Earlier Chromium presentation gallery

Captured on October 22, 2026 from revision `9a9d05d`.

| File | Source | Method / scope |
| --- | --- | --- |
| [desktop-orbit.png](desktop-orbit.png) | `1.AXX/Axx.html` | Existing character and circular menu; 500 × 500 CSS pixels at 2× scale, with fixture-supplied host geometry. |
| [mobile-pairing.png](mobile-pairing.png) | `mobile/client.html` and operational scripts | Dialog before a link is entered; native fixture reports an unpaired device. |
| [mobile-trackpad.png](mobile-trackpad.png) | `mobile/js/remote-control.js` | Remote-control surface before PC authorization. |
| [mobile-keyboard.png](mobile-keyboard.png) | `mobile/js/remote-control.js` | Text/shortcut controls before PC authorization. |

Mobile views use the operational `mobile/www` bundle at 412 × 780 CSS pixels and 2× scale, rather than the historical prototype. No active pairing codes, personal conversations or credentials are included, and no real PC input was injected. Character/interface pixels come from existing components without generation or retouching.

## Reused historical images

| File | Git record | Available scope |
| --- | --- | --- |
| [axx-dock.png](../axx-dock.png) | `a97ce1f`, October 21, 2026 | Historical conversation image. Capture method is undocumented here; it is not evidence of the current installed executable. |
| [axx-settings.png](../axx-settings.png) | `a97ce1f`, October 21, 2026 | Historical tools/connections image. It does not prove authentication, inference or completed operations. |

## Existing presentation video

[axx-presentation.mp4](../../media/axx-presentation.mp4) and its [poster](../axx-video-preview.jpg) were refreshed on October 27, 2026. The video combines the three native 0.22.12 captures above, with external titles, framing and fades. No new interactions or desktop captures were added. The poster is the frame at second 2; original PNGs remain untouched.

All 450 decoded frames were checked: 1280 × 720 resolution, 15-second duration, no audio. MP4 SHA-256: `2169646f59d9b3e55dd34e7f222c14fcc02e03d485aae2ab04346cbbd72f0589`.

Titles identify version and presentation scope. This video does not establish new gestures, task latency, speech playback or 0.22.14 acceptance. It replaced the ten-second conceptual video with audio introduced by `d81e595` on October 21.

## Updating media

Record source revision, capture method and scope when replacing media. Distinguish browser scenes from installed Windows captures and retain acceptance limitations. Never publish personal data, reference voices, keys, tokens or private runtime state.

These images do not certify Android permissions, remote control or voice. Executed and pending checks are described in [mobile verification](../../mobile/PAIRING-VERIFICATION.md), [Magic Pen](../../MAGIC-PEN-DESKTOP.md) and [MOSS voice](../../voice/xxx-default.md).
