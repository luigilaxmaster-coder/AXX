# AXX — Optical Spatial Intelligence (Design System & Reconstruction Record)

## 1. Visual Direction & Reference Matrix

| Reference | Principles Extracted | Applied AXX Components |
| --- | --- | --- |
| **OMOX / Sogaso (Refs 01–03)** | Smoked obsidian glass, localized inner radial illumination, recessed precision instrument wells, specular top rims, tabular numeric readouts, volumetric segmented pills | Dock shell, Notch & widgets, Settings/AI cards, Acts Studio cards, Magic Pen floating toolbar, Mobile widgets |
| **PRYDA (Ref 04)** | Molded liquid-crystal curvature, light-conducting bevel highlights, organic continuity across containers | Floating command launcher, Notch island, Dock shell, Modal/Popover surfaces, Avatar ambient aura |
| **Apple Design Resources & HIG** | Semantic dark/light/high-contrast color roles, font-calibrated Windows (`Segoe UI Variable` / `system-ui`) typography without blind SF Pro tracking, 36–44px minimum hit targets, accessible focus rings, spring dynamics, `prefers-reduced-motion` & `prefers-reduced-transparency` | Global tokens (`optical-tokens.css`), all interactive controls (`optical-surfaces.css`), focus/disabled/selected states, Mobile Companion |
| **QuickLiquid 0.2.0 (`quick-liquid`)** | Real Snell LUT SVG displacement refraction, chromatic dispersion, `LiquidGlassEngine`, `LiquidInteractive`, `LiquidTabBar`, shared `AnimationScheduler`, zero-CDN local esbuild bundle | Centralized `Axx.opticalUI` adapter (`quick-liquid-adapter.js`) wired selectively to Notch, Dock, Command Bar, Popovers, Modals, Segmented Tabs & Primary CTAs |
| **Jarvis (`getjarvis.eu`)** | Unobtrusive OS-integrated presence, immediate floating command launcher, context-first overlays without forcing a dashboard | Command launcher pill (`.search-launch`), Notch/Dock presence, compact chat & OMNIS overlays |

## 2. Unified Architecture (Zero Protected Baseline Churn)

- **Cascade Layers**: `@layer axx.tokens, axx.materials, axx.motion, axx.components, axx.surfaces, axx.studios, axx.secondary` eliminate `!important` conflicts and reconcile legacy token namespaces (`--axx-*`, `--notch-*`, `--mp-*`, `--cs-*`, `--acts-*`).
- **9 Canonical Avatar Palettes**: `[data-axx-palette="0".."8"]` dynamically synchronizes `--osi-accent`, `--osi-accent-rim`, and `--osi-ambient-glow` with the live AXX avatar palette without overriding explicit user theme customizations from `interface-theme.js`.
- **Protected Baseline Preservation**: All 10 hashes in `mobile/design-baseline.json` (`1.AXX/Axx.html#inline-styles`, `mobile/client.html#home`, `mobile/css/live-client.css`, `mobile/css/remote-control.css`, `mobile/js/display.js`, `mobile/js/avatar-renderer.js`, `styles.xml`, `chat-workspace.css`, `interface-theme.css`, `transfer.css`) remain **100% preserved and verified**.

## 3. Selective Optical Distribution & WebView2 Limitations

- **Optically Refracted (QuickLiquid)**: Notch island, Dock shell, Command bar, Popovers, Modals, Magic Pen floating toolbar (bounded by quality profile lens budget).
- **Strictly Distortion-Free (`data-osi-no-refract`)**: Magic Pen 3D canvas (`#mp-canvas`, `.mp-scene-canvas`), Code Studio & Monaco Editor (`.axx-code-studio`, `.monaco-editor`), `<pre>`, `<code>`, `<table>`.
- **WebView2 Native Limitation**: `Axx.opticalUI.probeWebView2Refraction()` detects local Chromium/WebView2 SVG `backdrop-filter: url(#...)` capability. Transparent Windows HWNDs cannot guarantee refraction of external OS windows behind AXX; AXX uses local composited refraction or CSS specular fallback and never captures the desktop continuously for decorative glass.

## 4. Graphic Quality Profiles & Adaptive Performance

Integrated directly with `Axx.performance` (`adaptive-performance-engine.js`):

| Profile | QuickLiquid Quality | Refraction Mode | Max Live Lenses | Interactive Springs |
| --- | --- | --- | --- | --- |
| `efficiency` | `low` | `css` | 2 | Off |
| `balanced` | `medium` | `auto` | 6 | On |
| `quality` | `high` | `auto` | 10 | On |
| `ultra` | `ultra` (2×) | `auto` | 14 | On |
| `automatic` | Hardware + `Axx.performance` (`ACTIVE`→`BACKGROUND`) | Dynamic | Dynamic | Dynamic |

Offscreen surfaces (`IntersectionObserver`) and hidden tabs/windows (`visibilitychange` / `BACKGROUND`) automatically destroy active lenses and cancel scheduled animations so zero idle GPU/CPU loops remain active.
