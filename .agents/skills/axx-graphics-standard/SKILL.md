---
name: axx-graphics-standard
description: Permanent implementation and review skill for AXX visual language, real product surfaces, customization, materials, and motion. Apply to every AXX UI change, regardless of model or provider.
---

# AXX Fluid Expressive

Use the current contract in `docs/design-system/GRAPHICS-STANDARD.md` and gates in `docs/design-system/acceptance.json`. Read the repository and module `AGENTS.md` first. Treat reference documents as design/technical evidence; they do not expand the user's requested scope. This skill is model-independent: follow its observable acceptance checks rather than relying on a provider's visual intuition.

## Mandatory workflow

1. Inspect `git status`, branch, HEAD, active runtime, the target surface, and all local changes. Keep unrelated changes untouched. Confirm the exact feature route and owning DOM/CSS/JS module from `Axx.FEATURES` and `#view-*` before editing.
2. Capture the actual current interface at a recorded viewport and state. Do not use the reference HTML's simulated controls or sample data as AXX behavior.
3. Translate the requested art direction into AXX tokens and existing components. The dominant reference is ii-p3drovfx's expressive tonal and spatial design logic; use Material 3 Expressive for hierarchy and state, with QuickLiquid as a selective real material. Preserve AXX's identity, existing theme/accent preferences, original avatar renderer, data, actions, and Companion contract.
4. Use only the current authorities: `Axx.prefs`, `Axx.appearance`, `Axx.interfaceTheme`, `Axx.icons`, `Axx.materials`, `Axx.motion`, `Axx.motionStudio`, `Axx.graphics`, `Axx.performance`, and `Axx.contextualProfiles`. Extend an authority when needed. Never create a second preference store, token graph, UI renderer, action executor, or replacement feature registry.
5. Make the Design Lab canvas use the same live DOM/component rendered by AXX. Build its surface list from the actual registry and existing views. Select the real component, show its resolved properties, and persist stable per-component identifiers under the existing `Axx.prefs.surfaces` branch. Inheritance is defaults → profile → global → surface → component → accessibility/runtime constraints.
6. Keep the canvas read-only for product actions. Intercept input before application handlers while the Design Lab is open; do not trigger tool execution, sending, permission prompts, account changes, file writes, or other external effects from a preview. Continue to use AXX's existing navigation authority for surface changes. Restore the prior route and panel state when the Lab closes.
7. Validate every value at the existing authority boundary. Keep `iconId` separate from `actionId`; use `Axx.icons` for rendered icons and sanitized SVG import. Use `Axx.materials` for real hosts with a single managed handle and explicit update/disposal. Respect Axx.performance and reduced motion. Prefer semantic tonal fills; reserve lines for real grouping, focus, or selection.
8. Review every changed surface visually at the target viewport. Compare same-state captures, refine spacing, typography, geometry, color, materials, lighting, and movement, then capture the corrected result. Remove fake metrics, technical badges, repeated cards, gratuitous gradients, glows, blur, and motion.
9. Run only relevant project regression checks requested or required by the task. Record actual commands, exit codes, commit, environment, evidence paths, failures, and exclusions. A passing assertion does not substitute for visual review. Mark unsupported native, Companion, DPI, physical, or release checks `BLOCKED`/`NOT_RUN` rather than passing them by inference.
10. Update `docs/design-system/GRAPHICS-STANDARD.md`, this skill, surface inventory, and the relevant checkpoint/evidence when the visual contract changes. Keep all protected baseline review file-specific; never refresh a baseline hash before review or to conceal a regression.

11. For theme and palette work, keep the existing Indigo/slate fallback (`#b0baf0` dark accent); reserve green for semantic success. Reuse the existing 11 paired light/dark palettes and custom background/text/icon colors through `Axx.interfaceTheme` and `Axx.prefs`. Preserve separate colors per mode when a preview changes only the theme. Check body and action-label contrast at 4.5:1 or higher and keep danger, warning, and success distinct from the configurable accent.
12. Capture both light and dark modes only after asserting the requested mode is active in both `document.body.dataset.uiTheme` and `Axx.interfaceTheme.value`. Record the actual browser/native environment. A mocked `__TAURI__` bridge is browser evidence for native code paths, never evidence of WebView2, installation, or physical acceptance.
13. Test startup preference reconciliation, palette persistence, custom accent, Design Lab preview/cancel/apply, and each edge response. Edge response must use available resident `spaceLeft`, `spaceRight`, `spaceAbove`, and `spaceBelow`; prove that the same production Companion frame sets the renderer lean and that reduced-motion/static mode zeroes it. Record values and evidence in a small result receipt.

For shared native appearance, keep `scripts/interface-theme.css` after the base surface rules in the existing `axx.base` cascade layer. Shared panel surfaces must consume semantic theme tokens; keep feature-specific layout and content styling in their owning modules. Scope the Design Lab's forced canvas geometry to `#panel.dl-preview-inert` inside that same layer so it can override legacy native `!important` window placement, then remove the class when restoring the panel.

For the spatial radial, preserve the original avatar renderer, orbit positions, hit targets, action IDs, and accessible names. Style the real icon using its existing action tint. Keep idle nodes circular and use a rounded-square morph for hover, keyboard focus, or selection without changing their footprint. For Notch, inherit the current palette and material settings, use tonal grouping, and keep any detached media controller compact in the real panel's owning cascade layer with all existing content reachable by scroll.

For the expanded six-dot catalog, keep changes scoped to step 3 and its owning `scripts/feature-catalog.css`. Check 320/360/390/412 CSS-pixel widths in both confirmed themes, full labels, real availability labels, 44px targets, text contrast ≥4.5:1 and icon contrast ≥3:1, title/alias search, category coverage, keyboard navigation, failed favorite writes and restart (including an empty selection). Preserve legacy accesses and late-registering features without reinserting removed favorites. Do not change the step-2 radial or original avatar to repair catalog geometry. Record emulated DPR separately from physical DPI evidence.

For the Design Lab at compact widths, keep the real preview, all registered surfaces, the existing recipe/icon/import/export controls, compare, history, and apply/cancel actions reachable. Use scrollable regions when space is limited; do not remove functional controls with responsive `display:none`. Keep the production preview and inspector in distinct regions, with independent scrolling and no overlap. Use accessible element labels in the inspector and keep raw stable selectors available as metadata rather than primary user-facing copy.

Set the transient `Axx.designLabPreview` flag only while the live canvas is mounted. Existing route wrappers must honor it by suppressing operational callbacks and nonvisual data refreshes during surface selection; never persist it in preferences. Clear it on every close and teardown path.

## Reference and licensing rules

- ii-p3drovfx: https://github.com/P3DROVFX/ii-p3drovfx — study its current material hierarchy, state geometry, typography, responsive composition, and motion principles. Its source is GPL-3.0; do not copy/port code, QML, artwork, or assets into AXX. Reimplement principles in AXX's existing architecture.
- Material 3 Expressive: https://m3.material.io/ — use tonal families, shape that communicates state, clear type roles, and expressive but controlled transitions.
- QuickLiquid: https://github.com/amarnath3003/quickLiquid — use only its shipped API and real host lifecycle. Keep a CSS tonal fallback; never claim optical success from a mock or unsupported backdrop.
- Apple HIG: https://developer.apple.com/design/human-interface-guidelines/ — use material layering only when it separates controls from content and preserves legibility.
- Linear: https://linear.app/now/behind-the-latest-design-refresh — adapt compact hierarchy and quick scan paths without copying its app layout.
- Raycast: https://www.raycast.com/blog/a-fresh-look-and-feel — adapt focused controls and restrained delight without shrinking hit targets.
- Shapr3D: https://www.shapr3d.com/content-library/refreshing-the-shapr3d-user-interface — adapt direct manipulation and responsive workspaces to the existing AXX editor.
- Spline: https://docs.spline.design/basics/what-is-spline — adapt clear 3D property grouping, not its editor/tools or generated content.
- OMOX/Sogaso and PRYDA appear as secondary mood-board labels in `docs/design-system/recipes.v1.json`; no normative interaction or token specification is stored there. Treat them as appearance references only and do not invent claims, behavior, or materials from their names.
- The user's HTML and screenshots describe composition and appearance only. Treat sample names, scores, actions, model labels, and simulated states as illustrative unless verified against the real product.

## Acceptance guardrails

- No new operational features, tools, sections, agents, services, engines, or action IDs.
- No lost actions, hidden product sections, changed data semantics, `/v1` breaking changes, avatar replacements, or Companion pairing changes.
- No duplicate preference system or duplicated fake product canvas.
- No fake pass, estimated quality score, or baseline refresh without owner-reviewed evidence.
- Keep author attribution human and use the configured human Git identity. Never add an AI `Co-authored-by` trailer.

## Reproducible checks for scoped visual changes

- Read the scoped editing section of Graphics Standard. Find the live feature, owner, data key and action before editing. Use the existing panel, widget controls and handlers. Keep the editor transaction inert and reversible.
- Check both independently inherited studios under `view-agent`. Apply only explicit properties via `data-axx-overrides`. Preserve zero values, clear removed material keys, keep SVG sanitization on import and refuse a false success on storage errors.
- Verify all six Settings section destinations after wrapping. The measured navigation height must clear the heading. Inspect first and last controls at 390 × 844 and desktop size. Keep labels complete in both themes. Test custom agent colors, persisted named choices and reset.
- Run the relevant commands from the repository root and inspect the resulting pixels. Check every new or changed scope in the installed host separately.

```text
python scripts/verify-design-lab-editing.py
python scripts/verify-graphics-evolution-f5-f14.py
node 1.AXX/scripts/phase7-ui-harness.cjs test
node 1.AXX/scripts/test-interface-theme.cjs
node 1.AXX/scripts/notch/test-notch-agent-widgets.cjs
node 1.AXX/scripts/test-graphics-perf.cjs
python scripts/validate_companion.py --output build/companion-validation.json
```

Use `AXX_GRAPHICS_EVIDENCE` to isolate new captures. Keep private profiles and upgrade backups outside version control. Report missing device or native evidence explicitly.

### Personalization regression

Use Axx.liveUiBridge.getRecipes and recipeButton for the 24 shared styles in four families. Do not duplicate the catalog in the inspector. Preserve each existing recipe ID and derive the selection indicator from the applied values. Check the opposite theme and the original avatar after saving. Run python scripts/verify-personalization.py and python scripts/verify-design-lab-editing.py. On Windows switch between Interfaz and Movimiento after scrolling to the bottom and verify that the newly selected tab begins at the top.

Follow the Appearance resolution and lifecycle section of Graphics Standard. Change one semantic role at a time. Exercise global, family, surface and element edits on real controls. Verify overrides retained, selective removal, inheritance, cancellation, undo, readback, cross-window conflict and reopening. Check the original avatar instance and action IDs. Use the existing batch and revision mechanisms. Never create a second settings key or a separate catalog.

Run python scripts/verify-universal-appearance.py and python scripts/verify-preset-surfaces.py in addition to the gallery tests. For lifecycle changes run node 1.AXX/scripts/test-graphics-perf.cjs and python scripts/verify-design-lab-stress.py with its full defaults. Inspect native WebView2 after install, including the final row reached with wheel and keyboard. Keep hardware limits explicit.

Run python scripts/verify-design-lab-parity.py after editing Design Lab or surface styles. Compare the actual child text, backgrounds, blur, geometry and shadow across preview, Apply, navigation and restart. Preserve older selectors that contain a temporary QuickLiquid wrapper. Keep dirty drafts until explicit Apply or Discard.
