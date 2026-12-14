# ADR — Reconciliation of `main` (0.24.6) with `codex/axx-nexus-core-convergence` & `codex/axx-genesis-evolution`

- **Date (UTC)**: 2026-12-14
- **Candidate branch**: `antigravity/axx-nexus-genesis-final`
- **Candidate worktree**: `C:\Users\luigi\Desktop\axx2-genesis-final`
- **Merge base**: `bf5ea1e6971c6f32ae9e535dedddafddce1c5e2a` (`origin/codex/axx-nexus-core-convergence`, 0.23.19)
- **Source heads preserved (untouched)**:
  - `main`: `93b4dd723b13802b38f566b4f4de25f6d8b7b02b` (desktop `0.24.6`, Android `0.2.34` / versionCode `55`, 76 commits ahead of merge base)
  - `codex/axx-nexus-core-convergence`: `f366402ef365a363bfdc1f55791e16251a5e4ab5` (140 commits ahead of merge base)
  - `codex/axx-genesis-evolution`: `e992bf522ac0abea0a692353e3e65f5f282d136c` (1 commit on top of `f366402`) + 4 uncommitted files preserved in commit `4f67922f45038226a1413964c981ddf6de6da7ae`
- **Non-destructive backups saved outside Git**:
  - `C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final\recovery\dirty-GENESIS_CHECKPOINT-20261214.md` (SHA-256 `74E0F74ED2B3173670410239CB3AEC45F40EBEFA0A3D9357B4F4C604DCED2F1C`)
  - `C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final\recovery\codex-evo-uncommitted.patch` (SHA-256 `D000F1106474253D5FCDEAFE26646D8C96BA037AACEB84FAB0E407AEF4CDF4CC`)

## Overlap & Conflict Resolution
Out of 1,112 files modified on `main` and 219 files modified on `codex/axx-nexus-core-convergence`, only 10 frontend files overlapped (zero backend Python, Rust, or Android conflicts), and 5 required manual semantic resolution:

1. `1.AXX/scripts/agents/acts-studio.css`: Combined `container: acts acts-studio / inline-size` with `main`'s `--surface-subtle` token fallback so both `@container acts` (0.24.6) and `@container acts-studio` (Genesis) rules apply.
2. `1.AXX/scripts/code-studio/code-ui.css`: Kept `main`'s Fluid Expressive heading typography (`13px`, `610`).
3. `1.AXX/scripts/phase7-ui-harness.cjs`: Preserved BOTH Genesis `/_correspondence_bridge`, `/_reminder_bridge`, and `mailBefore` routes AND `main`'s `assets.rendererPath` multi-MIME static asset server.
4. `1.AXX/scripts/phase7-ui.css`: Preserved BOTH Genesis Activation Center / Model Manager state badge and responsive container styles (`.nx-*`, `@container nx-card`, `@container p7-personalize`, `prefers-reduced-motion`) AND `main`'s V4 Fluid Expressive Settings/AI layout (`#view-settings .p7-nav`, `#view-ai #p7-ai-now`, `@container axx-surface`).
5. `1.AXX/scripts/test-magic-pen.cjs`: Kept `main`'s `rendererPath` static asset server with `server.unref()` from Genesis.

## Version & Baseline Preservation
- Desktop version remains `0.24.6` (no downgrade to `0.23.19`, no unauthorized version bump).
- Android version remains `0.2.34` (versionCode `55`).
- `mobile/design-baseline.json` preserved verbatim from `main` without hash regeneration.
- `MAGIC PEN — OMNI PROFESSIONAL` remains inactive by default pending owner visual approval.
