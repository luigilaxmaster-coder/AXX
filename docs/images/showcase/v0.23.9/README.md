# Axx 0.23.9 — English product gallery

Ten 1600 × 1000 PNG presentation scenes, captured on November 29, 2026. They show the original Axx character and existing application components alongside English editorial headings. The complete product reference is [FEATURES.md](../../../FEATURES.md).

## Sources and scope

Components come from `1.AXX/Axx.html` and its existing modules. Original character artwork: `docs/images/logo.png`; no replacement mascot or generated character is used. The SQLite repair originates in revision `92dacf9c0a6c360ecb24bfd2cb0b2d4c45a0357b`. The 0.23.9 source adds identity-preserving docking and reviewed project tools; its compiled source is identified by the release build receipt.

The capture uses isolated Chromium without a personal profile. Native services are replaced by local presentation fixtures, outbound requests are blocked, and labels are translated within the documentation scene. Whole-application panels are framed from their actual DOM and styles in a script-free presentation page; this framing is not a new shipped layout. No existing screenshot receives pixel edits.

Project paths, the Python document, unsent draft and browser media metadata are authored examples. The Magic Pen diagram is explicitly a documentation example: no desktop capture or model analysis occurs. AI connections and Acts are unconfigured. These scenes do not send messages, access user projects, play media, pair devices, call models or control the desktop.

**Documentation previews are not native acceptance evidence.** They do not establish authentication, usage allowance, physical sound output, external-agent delivery or tool execution. The application may retain different UI language labels. Build, native, installed and provider acceptance are recorded separately in the [release notes](../../../releases/0.23.9.md).

## Gallery

| Image | Component / presentation |
| --- | --- |
| [01-hero.png](01-hero.png) | Original character artwork and compact notch. |
| [02-notch.png](02-notch.png) | Expanded Home, navigation and quick actions. |
| [03-agents.png](03-agents.png) | Provider, example project/conversation and unsent draft. |
| [04-music.png](04-music.png) | System-player controls with example browser metadata. |
| [05-personalization.png](05-personalization.png) | Size presets, dimensions and display settings. |
| [06-tools.png](06-tools.png) | Full application catalog, showing the creation category. |
| [07-code-studio.png](07-code-studio.png) | Monaco editor, Python example, file explorer and Act controls. |
| [08-magic-pen.png](08-magic-pen.png) | Selection/ink toolbar and an authored diagram. |
| [09-connections.png](09-connections.png) | Connection settings without a personal account or key. |
| [10-character.png](10-character.png) | Character form library and appearance controls. |

The [manifest](manifest.json) records byte counts and SHA-256 hashes for every PNG. These hashes do not replace release receipts.

## Reproduce

From the repository root, with Playwright and Chromium available:

```powershell
New-Item -ItemType Directory -Force build/notch-docking-0.23.9
node docs/images/showcase/v0.23.9/capture.cjs
```

The generator starts an ephemeral local server, renders the scenes, writes images/manifest and closes Chromium/server. It first uses the available `playwright` package, then the local Codex runtime package if present. Set `AXX_PLAYWRIGHT_PACKAGE` to an absolute `package.json` path for another package location. A running installed Axx instance is unnecessary. Font and Chromium versions can affect hashes.

The non-personal `Axx.FEATURES` inventory is also exported to the ignored `build/notch-docking-0.23.9` directory. User history, credentials and account identifiers are never exported.
