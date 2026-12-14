# F0 capability review — D-1 #8

**Decision:** source-level capability coverage of the 47 protected entries remains **PASS** against checkpoint `a39c53a` (`codex/axx-graphics-evolution`), with the limitations below. Do not cherry-pick the 47 entries wholesale. This does **not** clear visual, Companion, build, installation, or release gates.

## Basis and byte reconciliation

Rechecked the original worktree `C:\Users\luigi\Desktop\axx2` (`codex/magic-pen-vie`, HEAD `91208d0`) against the candidate Git tree at `a39c53a`, not either worktree’s uncommitted state. `91208d0` remains an ancestor through merge `97a70f3`. Release comparisons use origin/main at bf5ea1e. Local main at 10292f1 is stale by 120 commits. The 47-entry byte/CRLF classification is unchanged at `a39c53a`.

The protected inventory contains 47 entries (9 modified, 38 untracked), with no F0 recovery mismatches. A byte comparison with CRLF/CR normalized to LF classifies them as:

| Classification | Count | Entries |
|---|---:|---|
| Line-ending-only difference | 3 | `1.AXX/scripts/notch/notch-chat.js`, `1.AXX/scripts/notch/notch-ui.js`, `src-tauri/src/system_media.rs` |
| Exact bytes already in candidate | 1 | `backend/media_lyrics.py` |
| Candidate has the path, but different source | 8 | `1.AXX/Axx.html`; `notch-layout.js`, `notch-projections.js`, `notch-subscriptions.js`, `notch.css`, `agent-widgets.js`, `music-lyrics.js`; `backend/server.py` |
| Path absent from candidate | 35 | One backend test, two Magic Pen review/recovery documents, and 32 repository-root audit, benchmark, fixture, generation, probe, repair, and verification scripts |

The inventory and F0 recovery decision remain intact: preserve the original worktree; do not stage, reset, or cherry-pick it. See `docs/design-system/evidence/F0/dirty-inventory.json` and `recovery-20261212.json`.

## Capability findings

- **Main renderer and navigation:** the candidate and original have the same 31 static `Axx.FEATURES` IDs, 24 views, and 5 families; their 832 DOM-ID sets and 98 inline function-name sets also match. The candidate loads the shared graphics authorities and layers from `1.AXX/Axx.html` (including `graphics-resource-manager.js`, `adaptive-performance-engine.js`, `axx-materials.js`, `axx-prefs.js`, and `styles/layers.css`). No removed surface or static feature ID was found in this inventory.
- **Real interaction handlers:** the candidate retains `ActionWindows` pointer resize and capture/cancel handlers. The dirty original removes those pointer handlers while keeping the keyboard grip, reducing pointer resizing. The candidate also retains `updateHitMap()` invalidation on resize, scroll, transition, animation, and visibility changes; the dirty original removes those listeners. These are functional differences, not decorative markup. Candidate `TranslationSession.prepare()` also retains the optional `literal` / `improve_style` / `concise` mode; the dirty original removes the argument and prompt selection. A call site passing a non-default mode was not found, so this last difference is API-level, not proven user-visible.
- **Notch and media:** both candidate and original contain the agent-widget and lyrics modules, and both route lyrics through `/axx-api/media/lyrics`; the backend service module is byte-identical. `test-notch-agent-widgets.cjs` and `test-notch-lyrics.cjs` exist in the candidate. The dirty widget revision changes palette values only; both versions have the same per-agent controls and six color choices. At `a39c53a`, the global appearance default is configurable lavender (`#b0baf0`); the remaining green (`#10A37F`) is specifically the per-agent Codex default. The dirty lyrics revision removes the candidate’s visible-only 100 ms ticker, document-hidden stop, and scheduled retry pump, so the candidate keeps more accurate lyric progression and retry behavior. The candidate also retains `collectSentinelProjection()` and subscription `renderUsage()` / usage-card UI that the dirty originals remove. Do not copy those removals over the candidate.
- **Backend and Companion:** candidate `do_POST` retains the original route set and adds `/axx-api/providers/verify-auth` and `/axx-api/providers/revoke`; it also contains desktop discovery/icon helpers. The `/v1` GET path is present in both source versions, and none of the 47 entries is under `mobile/`. Because `backend/server.py` differs and is part of the compiled backend, route-string parity alone does not prove `/v1` payload or authorization compatibility. Companion validation and physical acceptance were not run.
- **Magic Pen:** the 35 absent paths are engineering evidence/tools, not app entry points. The inventory contains no Magic Pen runtime implementation file. Therefore their absence does not show a missing user-facing Magic Pen capability; it does leave the local V5/V6/V7/OMNI audit and benchmark workflows unavailable from this candidate checkout. Keep their results tied to the preserved original inventory; do not treat missing scripts as proof of runtime quality or failure.

## Backend and Companion parity

The release comparison is origin/main (bf5ea1e) to e32c475, 36 commits. Running git diff --exit-code bf5ea1e e32c475 -- backend mobile/companion-contract.json returns 0. The backend handlers, scopes, payloads and versioned Companion contract have no source delta. The Rust host diff in src-tauri/src/lib.rs scales mouse coordinates using the WebView hit map with the monitor scale as fallback. Physical input acceptance is separate.

The D-1 record covers the inline styles and subsequently the four CSS signatures reviewed in c2d4ae0 and recorded in e32c475. The combined desktop 0.24.2 / Android 54 validator succeeded before the independent Android version advance. A new receipt must cover the final inputs.

## Package boundary

`src-tauri/tauri.conf.json` sets `frontendDist` to `../1.AXX`, so the renderer and its referenced JS/CSS are frontend package inputs. `axx-backend.spec` builds `backend/server.py` and collects backend modules while filtering `.tests` and `.test_` imports; the native `system_media.rs` is compiled into the Tauri host. The 32 Magic Pen scripts and F0 documents live outside `frontendDist` and are not in the build script’s selected release-script list. `backend/tests/test_recursive_v5_engine.py` is explicitly outside the backend bundle. These omissions remove developer/test tools, not runtime AXX actions.

The candidate’s two `.cjs` Notch tests sit inside `1.AXX` but are not imported by the renderer and are excluded from the build script’s source-hash extension list. Since `frontendDist` points at the whole directory and no bundle receipt was inspected here, their presence in the final WebView asset tree is **unverified**; check the installer inventory before release.

## Gate status

The 47-entry review finds no unique production capability in the dirty original that is absent from the candidate; several dirty edits actually delete candidate behavior. The exact local visual palette and Notch CSS differences are not carried byte-for-byte, so visual approval still matters, especially the candidate’s green agent default. Baseline evidence is recorded in `docs/design-system/baseline-review.md`. This closes the **capability-diff analysis** for F0 only; it does not authorize more baseline hash updates, merge, push, installation, or publication.
