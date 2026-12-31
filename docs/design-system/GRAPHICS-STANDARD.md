# AXX Graphics Standard 2.1 — Fluid Expressive

This is the permanent visual contract for every AXX desktop, Companion, and embedded surface. It governs appearance and interaction styling only; it does not authorize new product capabilities or changes to action behavior.

## 1. Art direction

AXX Fluid Expressive combines Material 3 Expressive's tonal hierarchy and stateful geometry with AXX's existing spatial character. ii-p3drovfx is the leading visual reference for its expressive surface logic, calm density, and coherent motion. Material 3 Expressive is the foundation; QuickLiquid is a selective material renderer for surfaces that benefit from real optical depth. It is never a default decoration.

Translate the references into AXX's established dark graphite and existing user-selected palette. Prefer mineral neutrals, quiet accents, clear semantic roles, and a small number of purposeful shapes. Preserve the original avatar, renderer, camera, scale, palette preferences, and spatial behavior. Do not replace the avatar with a placeholder or change its identity.

Use the upstream references for design principles only:

- ii-p3drovfx repository: https://github.com/P3DROVFX/ii-p3drovfx
- Material 3 Expressive notes: https://github.com/P3DROVFX/ii-p3drovfx/blob/dev/dots/.config/quickshell/ii/docs/design/material3-expressive.md
- Expressive settings patterns: https://github.com/P3DROVFX/ii-p3drovfx/blob/dev/dots/.config/quickshell/ii/docs/design/settings-expressive.md
- QuickLiquid: https://github.com/amarnath3003/quickLiquid
- Material 3 design guidance: https://m3.material.io/
- Apple Human Interface Guidelines: https://developer.apple.com/design/human-interface-guidelines/
- Linear interface refresh: https://linear.app/now/behind-the-latest-design-refresh
- Raycast product principles: https://www.raycast.com/blog/a-fresh-look-and-feel
- Shapr3D adaptive workspace: https://www.shapr3d.com/content-library/refreshing-the-shapr3d-user-interface
- Spline editor model: https://docs.spline.design/basics/what-is-spline

Apply references selectively: Apple informs control/content separation, legibility, and accessibility-aware materials; Linear and Raycast inform compact scan paths and restrained controls; Shapr3D informs direct manipulation and responsive workspace use; Spline informs clear property grouping for the real 3D preview. These are principles, not copied layouts or extra capabilities. OMOX/Sogaso and PRYDA remain secondary mood-board labels in `docs/design-system/recipes.v1.json`; that file does not define normative behavior, so do not infer product rules or unsupported materials from those names.

The ii-p3drovfx repository is GPL-3.0. Do not copy or port its code, QML, artwork, or bundled resources into AXX. Reimplement compatible visual principles using AXX's own MIT-compatible components and assets.

## 2. Visual language

- Build hierarchy with tonal surface roles, spacing, typography, and shape. Use fills before outlines; reserve a visible line for grouping, focus, or a meaningful boundary.
- Keep one primary accent family coherent across selected, active, focus, and expressive states. Preserve the user's existing color and theme preferences.
- Use Indigo/slate as the interface-theme fallback (`#b0baf0` dark accent); green is reserved for semantic success/status roles, never imposed as the global brand accent. Keep the existing 11 paired light/dark palettes and custom background, text, and icon colors. Changing one theme's accent must preserve the other theme's saved colors.
- Preserve semantic distinctions: accent is user-configurable; danger, warning, and success remain independent status roles. Custom colors must maintain at least 4.5:1 body and button-text contrast; do not recolor danger or success to match the accent.
- Use professional system typography, readable body size, tabular figures for real measurements, and monospace only for code or identifiers. Scale structure with window width; do not scale an entire interface as a workaround.
- Use geometry to communicate role and state. Keep component footprint stable when a selected shape changes. Rounded rectangles, circles, capsules, and organic forms must follow the existing AXX shape API.
- On the spatial radial, preserve the avatar renderer, orbit coordinates, stable action IDs, and hit targets. Idle tools use quiet tinted circles; hover, keyboard focus, and selection morph that same footprint toward a rounded square. Tint the real icon from the existing action tint, retain its accessible label, and remove the legacy glass ring.
- On Notch, treat the shell, controls, media float, and appearance studio as one existing surface system. Inherit the active Notch palette/material and interaction preferences; use tonal fills for grouping and reserve dividers for real content boundaries. Keep the detached media controller compact and scrollable within the real panel's owner layer.
- Use solid tonal surfaces for dense controls and long-form content. Use frosted or smoked surfaces sparingly. Use optical QuickLiquid only where real depth improves spatial understanding and the active performance profile permits it.
- Keep text crisp and surfaces calm. Remove redundant cards, nested borders, speculative dashboards, decorative metrics, badges that claim unverified state, gratuitous gradients, glow, blur, rotation, and motion.
- Movement is short, causal, physical, interruptible, and reversible. Respect Axx.motion, Axx.performance, and reduced-motion preferences. Never delay pointer tracking or block an action while an animation runs.
- Companion edge response uses the existing native resident geometry (`spaceLeft`, `spaceRight`, `spaceAbove`, `spaceBelow`) and renderer/motion authority. It is zero when reduced motion or static mode is active. Do not substitute browser viewport geometry when the native authority is available.

## 3. Canonical authorities

Extend these existing authorities. Do not add a parallel preference store, token system, renderer, settings page, or action executor.

| Concern | Authority | Required use |
| --- | --- | --- |
| Persisted visual preferences and history | `Axx.prefs` | Reuse `axx.prefs.v1`; validate values and preserve unknown domains/data. |
| Theme, accent, density, and appearance preview | `Axx.appearance` and existing `Axx.interfaceTheme` | Preview, commit, or cancel through their current interfaces. Keep interface-theme font and widget settings in their existing authority. |
| Component and surface tokens | `Axx.graphics` and the existing CSS layer stack | Apply bounded semantic values and retain reversible ownership. |
| Material and optical lifecycle | `Axx.materials` | One managed handle per real host; update and dispose through the manager. |
| Icon identity and safe SVG | `Axx.icons` | Keep `iconId` separate from `actionId`; sanitize imports and preserve action bindings. |
| Physical motion | `Axx.motion` / `Axx.motionStudio` | Keep transitions interruptible and honor performance/reduced-motion state. |
| Profile and inheritance | `Axx.contextualProfiles` | Resolve defaults → active profile → global settings → surface → component → accessibility/runtime constraints. |
| Resource budgets | `Axx.performance` | Honor the active quality profile; avoid idle render loops and unbounded handles. |

Use the existing `surfaces` branch of `Axx.prefs` for per-surface and component overrides. Component identifiers must be stable within their owning surface. Missing values inherit. A reset clears only the selected visual scope and does not alter unrelated settings, data, permissions, avatar configuration, or Companion pairing.

Keep the existing `axx.interface.theme` and `Axx.prefs.appearance.theme` aligned on startup and committed changes. Preview and cancel are transient; a theme-only preview must preserve each theme's own saved accent. Do not create a new appearance preference store to repair stale values.

Constrain the Design Lab's real preview panel with the existing `dl-preview-inert` class inside the `axx.base` layer so native fixed-window rules cannot escape the canvas. Remove that class on teardown and restore the panel's original parent, visibility, and geometry.

## 4. Product surfaces and interactions

Use the live feature registry (`Axx.FEATURES`) and its real `#view-*` elements as the surface inventory. A catalog entry may point to an existing view, but it must not manufacture a sample surface to make the catalog appear complete. When several feature IDs share a view, expose one surface entry and retain every existing route and action.

The expanded six-dot catalog (`data-flow-step="3"`, `#flow-library`) opens on all registered functions, with short descriptions, real availability/requirements, search across titles and aliases, and existing category filters that cover every registered function. Its owning stylesheet is `scripts/feature-catalog.css`; scope layout changes to this expanded state. At compact work areas use 12px gutters, one readable card column, complete labels, 44px targets and a two-by-two tab grid at the narrowest width (320px). Text contrast is at least 4.5:1 and non-text icons at least 3:1. Preserve the avatar, step-2 radial, tentacles and existing action IDs. Saved radial accesses, including an empty selection and legacy eight-access layouts, must survive restart without forced additions. New additions remain limited to five; legacy removals remain possible. Source/browser evidence and native acceptance remain separate; see the [APEX checkpoint](../hyperdrive/PROJECT-APEX.md).

The existing Design Lab must render the real AXX surface in its canvas, select actual DOM components directly, and expose the selected component's resolved properties. During editing, canvas interactions must be intercepted before product handlers so the preview cannot send messages, start tools, request permissions, change data, or execute actions. Surface navigation may call the existing navigation authority; it must not invoke a sample executor. Route wrappers must honor the transient `Axx.designLabPreview` flag to skip nonvisual loads, marking items read, live playback/docking, and opening operational overlays while preserving the real view. Restore the user's previous route, visibility, and panel ownership when the Lab closes.

Allow the supported visual settings at their appropriate scopes: icon, color, geometry, material, size, position, typography, illumination, and motion. Global settings use their current authorities; surface and component values inherit from those settings and persist in `Axx.prefs`. Keep icon identity distinct from the route/action it decorates.

At compact widths, keep every registered surface and existing Design Lab control reachable, including recipes, icon loading/import/export, comparison, history, and apply/cancel. Scrollable library and inspector regions are valid; functional controls must not disappear through responsive `display:none`. Keep the live canvas and inspector in distinct regions with independent scrolling. Show accessible component names in the inspector and retain stable selectors as metadata.

Voice surfaces (AXX LIVE panel, reading card, speaking pill, chat while AXX speaks) follow one pattern: a single translucent card, the words first, round tonal transport keys with short labels (Micrófono, Silenciar respuesta, Compartir ventana, Interrumpir, Terminar), and quiet tonal chips for everything else. Icons come from `Axx.icons` as CSS masks so runtime label text stays untouched. Technical identifiers (preset codes, model names, Auto Window, Live Context) live in tooltips or advanced settings, not in everyday labels. Review: `docs/recovery/evidence-live-look/README.md`.

Preserve all current features, action IDs, data, settings, API routes and payload meanings, avatar behavior, and Companion compatibility. `/v1` remains backward compatible. Do not disguise unavailable, sample, or estimated data as live product state.

## 5. Materials, layout, and accessibility

- Separate layout, input, optics, and content. Optical layers are decorative and never intercept input.
- Keep text and content controls on stable solid layers when blur or transparency would reduce legibility.
- Use the existing CSS cascade layers and canonical components. Do not add a broad unscoped skin that flattens feature-specific layouts.
- Keep the existing `interface-theme.css` token skin after `legacy-base.css` in `axx.base`; shared panel defaults must consume semantic roles so the active AXX theme reaches real surfaces. Feature-specific layouts stay in their owning CSS modules.
- Use native scrolling, keyboard operation, visible focus, accessible names, and minimum hit targets. Keep every existing feature reachable at narrow widths and with text scaling.
- Validate light and dark themes, reduced motion, long content, empty/error/loading states, nested scrolling, compact windows, and resize/DPI behavior where applicable.
- Fall back to tonal CSS when QuickLiquid is unavailable, constrained by Axx.performance, or cannot render a stable backdrop. Report optical status only from an actual handle/status value.

## 6. Evidence and acceptance

Before changing a surface, inspect its real code path and capture the current state. Use the same content, viewport, theme, and UI state for reference and result captures. Compare the result visually, correct defects, and capture again. A generated mock, fixture, or screenshot of the reference HTML is not a production screenshot.

Run existing regression checks for every touched authority and surface. Do not add unrelated tests. For a task that requests validation, record command, exit code, environment, commit, evidence path, and limitations. Mark each gate `PASS`, `FAIL`, `BLOCKED`, or `NOT_RUN`; missing evidence is never a pass. Never change protected baseline hashes to hide a difference. Complete the file-specific D-1 review only after functional and visual review.

GUI checks must verify that the canvas uses the production component, direct selection maps to a stable identifier, actions are inert in the preview, overrides persist at the requested scope, reset and undo work, icon import remains sanitized, and resource handles are disposed. A passing script does not establish visual quality by itself.

Theme checks assert that the requested theme applied before capture, exercise both themes and all existing palettes, verify text/button contrast, per-theme accent preservation, startup reconciliation, preview/cancel/apply, and reduced-motion edge response. A passing script does not establish visual quality by itself.

Native Windows/WebView2, DPI, transparency, Companion APK, installation, and physical acceptance require their own evidence. Chromium with a mocked Tauri bridge is browser evidence for the native code path, not native WebView2 evidence. Record its environment accurately and assert the active theme before capture. Browser-only evidence must not be described as native or physical acceptance. Do not build, install, publish, or push unless the current user request authorizes that delivery step.

## Scoped editing and acceptance in 0.24.2

1. Resolve the visible surface using the existing feature registry. Acts and Code Studio both live inside `view-agent`. Use their distinct logical scopes `view-acts` and `view-codestudio` and check which studio is live before changing it. Keep the original node, its focus semantics and event handlers. A design preview may select a control but must never invoke its production action.
2. Apply global defaults through the existing authorities. Inherit them when a surface key is absent and inherit the surface for missing component keys. Preserve zero, false and empty explicit values when the property's schema permits them. A reset deletes only its own key. Store portable customizations through `Axx.prefs`. Prefer a stable unique ID or existing semantic data attribute over a structural selector. Ignore stale selectors outside the active surface.
3. Scope each explicit CSS override to its property in `[data-axx-overrides~="…"]`. Keep the existing cascade order for `axx.overrides`. A font override must leave shape, icon and dimensions alone. Never reset every property on a node just because it has a customization. Replace the complete material patch on restore or undo so removed tint, blur and lighting leave the live handle. Destroy the handle on close.
4. Use the active theme's ink, muted ink, surface and accent roles. Start from Índigo and keep existing chosen palettes intact. Offer the two coordinated theme variants through `Axx.interfaceTheme.presets`. Keep provider identity independent. In the Notch, retain named choices in the existing agent widget settings and accept only complete six-digit hex overrides. Verify readable foregrounds at both extremes and at middle luminance.
5. Measure workspace width with the panel container. For a wrapping section bar, use its measured height as scroll clearance. Highlight the current section using a persistent shape and `aria-current`. Verify the complete heading and focused control are outside sticky chrome after keyboard and pointer traversal. Respect the reduced-motion preference.
6. Use actual desktop, compact and phone evidence. Record the requested and applied theme, viewport, fixture or native host, revision, observed failures and corrected captures. Test profile isolation, disposal, undo, rollback, failed saves and restart. D-1 and the paired receipt remain separate from native verification.

## Personalizar AXX

Keep one scroll area per visible tab. Interface and Motion share a view, so reset its offset on explicit tab navigation. Do not reset scroll during a repaint. Verify wheel, keyboard, sticky tab clearance, full labels and the final control at 390 × 844, 820 × 620 and 1440 × 900. A narrow screen can leave only 206 CSS pixels for the content.

The 24 styles in the four collections come from Axx.liveUiBridge.getRecipes(). Resolve both the compact Lab entry and the inline sample with the same recipeButton and Axx.interfaceTheme palette. Each style sets the active theme, accent, material, shape, font, radius, density, illumination and timing through the established authorities. Preserve the opposite theme, personal overrides and avatar. In the Lab use one reversible transaction step. Only explicit application persists the preview. Run python scripts/verify-personalization.py and python scripts/verify-design-lab-editing.py before native checks.

### Appearance resolution and lifecycle

1. Resolve defaults through the existing theme and profile, then global preferences, matching component families, the active surface, its local families and the individual selector. The preview draft takes precedence only while editing. Use Axx.contextualProfiles.families, describeElement and visitGroups for preview and runtime. Keep user input out of family selectors. Preserve stable action IDs and the avatar renderer.
2. Use Axx.prefs.batch once per gesture or multi-target edit. Save through the existing revision and read back the value before repainting other windows. Leave a failed or stale transaction open. A group reset removes only the chosen property. Unification requires a review of individual properties and preserves unchecked exceptions.
3. Keep six styles per family and the original twelve IDs readable. A recipe defines typography, geometry, material, spacing and motion in addition to its theme. Keep private state and executable actions out of exported visual profiles. Generate small previews with python scripts/generate-preset-thumbnails.py from disposable production views. Never embed a parallel UI in the gallery.
4. Use Axx.performance for frame policy and Axx.graphics for resource ownership. Respect visibility, reduced motion and recovery before quality. The quality keys eco, balanced and high remain stable. Release handles, observers, listeners and animation callbacks with their owner. Compare equivalent warm intervals without forced collection.
5. Verify with scripts/verify-universal-appearance.py, scripts/verify-preset-surfaces.py and scripts/verify-design-lab-stress.py. Record renderer and native results separately. Count connected nodes and active resources alongside heap samples. A browser heap is only one part of process memory.
6. Compare computed text color on the visible child, not just the edited container. Match the panel geometry, font, light and material on the canvas, after Apply, after navigation and after reload. Resolve window properties with Axx.contextualProfiles.windowStyle. Resolve element paths with componentTarget and exclude transient QuickLiquid layers from new selectors. Run python scripts/verify-design-lab-parity.py and repeat against installed WebView2.

## Spaces (Studio and Notch section)

- Glass is for what floats over content: header, tabs, specialist dock, status message and Ctrl+K. Cards, panels and forms stay solid. Reduced transparency, high contrast and browsers without `backdrop-filter` get an opaque surface.
- One accent, for the selected item and the single primary button of each view. An Act's colour belongs to its own 3D form; it never tints a card, border or background.
- State is a dot plus its word, never the dot alone. A card shows form, name, state and time; everything else lives in Focus.
- Layout answers to its container: below 1080 px the tabs become a bottom bar and the dock joins the content; at 1180 px the list of Spaces appears beside the work; above 1600 px the content is centred.
- Actions that move files or release a session keep the native confirmation dialog.
- Background refreshes must not close an open list, move the focus to another card or lose typed text.
