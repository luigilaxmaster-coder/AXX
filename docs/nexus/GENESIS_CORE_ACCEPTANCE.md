# AXX Nexus Genesis — Core Acceptance & Delivery Receipt (`antigravity/axx-nexus-genesis-final`)

- **Date (UTC)**: 2026-12-14
- **Frozen code HEAD**: `27ef2130cecf03a9234bd0b6e431b61de4ef00fa`
- **Candidate worktree**: `C:\Users\luigi\Desktop\axx2-genesis-final`
- **Desktop version**: `0.24.6` (reconciled from `main` `93b4dd7` + Codex convergence `f366402` + Codex evolution `e992bf5`)
- **Android Companion version**: `0.2.34` (`versionCode 55`)
- **Evidence directory**: `C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final`
- **Original 256-requirement denominator**: Preserved (`validate_handoff.py`: `STRUCTURE_VALID · 256 requisitos base`; `C-018`–`C-020` remain Apple-only `UNSUPPORTED` on Windows).
- **Complementary 31-scenario ledger (`A01`–`A21`, `X01`–`X10`)**: Validated via `tools/check_evidence.py --require-complete` (`31/31` valid structure & SHA-256 hashes).

## Verified Core Delivery Status
- **Phase A (Feature Complete)**: All 18 delivery units (`U00`–`U12`, `X01`–`X05`) implemented and integrated under Nexus single authority (`CommandService`, `ActionExecutor`, `TaskGraph`, `EventHub`, `Guardian`, `ResourceGovernor`).
- **Phase B (Integration Complete)**: `docs/nexus-audit/GENESIS_UPSTREAM_LOCK.json` materialized for all 14 upstream references (including resolved `esoteria-hq/atlas` `7beccd9`); `scripts/release.py check` PASS (`v0.24.6`); `mobile/design-baseline.json` intact.
- **Phase C (Acceptance & Candidate Builds)**:
  - Full Windows x64 candidate built (`Axx_0.24.6_x64-setup.exe`, `Axx.exe`, `axx-backend.exe`, `axx-dictation-asr.exe`) and isolated packaged `axx-backend.exe` HTTP boot verified (`4.8s`).
  - `validate_companion.py` PASS (**267/267** checks) on frozen HEAD `27ef2130cecf03a9234bd0b6e431b61de4ef00fa`.
  - Android Companion debug APK (`v0.2.34` code `55`) built and hashed.
  - Real Playwright screenshots of Genesis Evolution Center, Diagram Studio SVG/PNG exports, Design Lab editing regression, and bounded performance benchmarks archived in `FINAL_DEMO_INDEX.md`.

## Preserved Owner Restrictions & Explicit External Blockers
- **Stable installation & Git remotes untouched**: Candidate was NOT installed over the stable AXX desktop app, NOT pushed to GitHub, NOT merged to `main`, and NOT published as a GitHub Release.
- **Zero unauthorized spend**: `USD 0.00` spent; Evolution ResourceGovernor defaults to `incremental_usd_authorized = 0.0`.
- **`MAGIC PEN — OMNI PROFESSIONAL`**: Remains **INACTIVE** by default pending owner visual approval.
- **External / Hardware items remaining `BLOCKED_EXTERNAL` (do not block Core)**:
  1. Cloud OAuth accounts (Gmail, Outlook, Slack, Notion, GitHub, Linear, Figma, etc.) and paid cloud AI/media APIs — require explicit owner account connection/budget.
  2. Physical Android phone USB/LAN validation and live physical microphone/camera hardware tests.
  3. Optional GPL-3.0-or-later `Sculta` binary (`AXX_SCULTA_PATH` / `AXX_SCULTA_SHA256`) — not vendored; adapter returns `DEPENDENCY_REQUIRED` or explicit native fallback.
  4. Verified isolated Windows VM/sandbox runtime for `CUA ISOLATED` mode and arbitrary generated Python execution — both fail closed honestly.
  5. Uninstalled third-party desktop apps (`AutoCAD`, `SketchUp`, `Revit`, `Docker Desktop`) and loopback `n8n`/`Home Assistant` live user instances.

## Rollback Procedure
- Original branches (`main` at `93b4dd723b13802b38f566b4f4de25f6d8b7b02b`, `codex/axx-nexus-core-convergence` at `f366402ef365a363bfdc1f55791e16251a5e4ab5`, `codex/axx-genesis-evolution` at `e992bf522ac0abea0a692353e3e65f5f282d136c`) and the installed stable AXX application were never modified.
- To discard the candidate worktree cleanly without affecting any original branch:
  ```powershell
  git -C C:\Users\luigi\Desktop\axx2-nexus-convergence worktree remove C:\Users\luigi\Desktop\axx2-genesis-final
  ```
- Non-destructive backups of pre-takeover dirty files remain preserved in `C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final\recovery\`.
