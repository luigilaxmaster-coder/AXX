# Protected UI Baseline Proposals (`mobile/design-baseline.json`)

This document specifies proposed Apple-inspired refinements for the 10 hash-protected UI surfaces governed by `mobile/design-baseline.json`. **None of the protected files below were modified** during M5 so companion compatibility validation remains strictly clean (`0` modified protected hashes). Applying any item below requires explicit user authorization, regression review, and coordinated `mobile/design-baseline.json` hash maintenance.

## Protected Inventory & Proposals

1. **`1.AXX/Axx.html#inline-styles`**
   - *Proposal*: Harmonize primary composer corner squircle radius (`18px`) and subtle top-hairline separator with `--nx-card-border` / `--nx-card-top` tokens used across Settings/Studios.
   - *Contrast/Layout Guarantee*: Maintain existing `--ink`/`--surface` ratio (>= 4.5:1 text, >= 3:1 controls) and `prefers-reduced-motion` zero-transform clamp.

2. **`1.AXX/scripts/chat-workspace.css`**
   - *Proposal*: Add subtle grouped card spacing (`gap: 10px`) for multi-thread Nexus mission cards, pinned Plan Revision badges (`v1..vn`), and crisp focus-visible outline tokens matching `#panel` studios.

3. **`1.AXX/scripts/interface-theme.css`**
   - *Proposal*: Introduce standardized `--axx-glass-top`, `--axx-focus-ring`, and runtime state border tints (`listening`, `thinking`, `executing`, `awaiting_approval`, `error`) inherited uniformly by dark/light themes without shifting baseline text luminance.

4. **`1.AXX/scripts/transfer.css`**
   - *Proposal*: Align file dropzone dashed rim and transfer progress pill height with `.notch-progress-track` (`3px`, rounded capsule) and clamp long filenames with `overflow-wrap: anywhere` on viewports `<= 420px`.

5. **`mobile/client.html#home`**
   - *Proposal*: Surface a compact non-intrusive Nexus Mission status pill (read-only state badge) in the home header alongside existing quick actions without altering primary hierarchy or button hit targets (`>= 44px`).

6. **`mobile/css/live-client.css`**
   - *Proposal*: Refine mobile optical glass sheet cards (`backdrop-filter: blur(22px) saturate(160%)`), safe-area bottom insets (`env(safe-area-inset-bottom)`), and explicit `prefers-reduced-motion` transition suppression.

7. **`mobile/css/remote-control.css`**
   - *Proposal*: Standardize keypad/media button active scale compression (`0.975`) and 3:1 border clarity against dark OLED substrates.

8. **`mobile/js/display.js`**
   - *Proposal*: Emit `data-nexus-state` (`idle | listening | thinking | executing | approval | error`) on the display container so CSS state transitions react cleanly to live runtime transitions.

9. **`mobile/js/avatar-renderer.js`**
   - *Proposal*: Modulate emissive rim intensity and subtle harmonic breath amplitude proportionally to `data-nexus-state` (calm ambient pulse in `idle`, focused cyan glint in `thinking`, warm amber pulse in `awaiting_approval`) while strictly respecting reduced-motion settings and maintaining `liveAfterDispose: 0`.

10. **`mobile/android/app/src/main/res/values/styles.xml`**
    - *Proposal*: Synchronize edge-to-edge status/navigation bar translucent surface attributes with dark Obsidian palette tokens for Android 14+ displays (pending physical device QA before activation).
