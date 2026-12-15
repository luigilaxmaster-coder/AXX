# Third-Party Notices and Pinned Reference Attributions

This document records third-party open-source projects studied and selectively adapted into **AXX HYPERDRIVE** without altering the human authorship of AXX.

All integrations below were adapted cleanly into AXX's own Rust, Python, and Tauri architecture under its existing security boundaries (`Guardian`, `REFLEX`, `ActionExecutor`, and `WindowsInput`).

---

## 1. DeskDive
- **Repository:** https://github.com/lymvista/DeskDive
- **Pinned Reference Commit:** `0f887c1902eba29b71bb888ef03df11a0ab44753`
- **License:** Dual-licensed under Apache-2.0 or MIT (`Copyright (c) 2026 DeskDive contributors`)
- **Adapted Patterns:**
  - Win32 Per-Monitor V2 DPI awareness RAII guard and reusable 32-bit top-down GDI DIB section capture patterns (`src/desktop/win32/gdi.rs`)
  - Multi-signal pre/post verification taxonomy (`CONFIRMED`, `CONTRADICTED`, `UNCERTAIN`) and separation of action effect from full goal satisfaction (`src/models/verify/`)
  - Separation of general planning, grounding, execution, and verification (`src/models/motor/`)

---

## 2. Opensky
- **Repository:** https://github.com/saadkamal/opensky
- **Pinned Reference Commit:** `681c344058454774bbb8d00927e08e4a4d6b3d6c`
- **License:** MIT License (`Copyright (c) 2026 Saad Kamal and Opensky contributors`)
- **Adapted Patterns:**
  - Zero-inference deterministic local command grammar and bounded follow-up resolution (`app/commands.js`, `app/languages.js`)
  - Configurable input takeover tolerance modes and pointer alignment guard (`app/input-guard.js`)
  - Semantic pointing cascade prior to visual grounding (`app/pointing.js`)
  - Fast voice early end-of-intent detection (`docs/fast-voice.md`)

---

## 3. Spacedive
- **Repository:** https://github.com/abuzar0013/spacedive
- **Pinned Reference Commit:** `01903331d21f0cc3815e046718e47863a84d8f06`
- **License:** MIT License (`Copyright (c) 2026 Abuzar Akhtar`)
- **Adapted Patterns:**
  - Interactive session lifecycle, `Halt` reason semantics, 3-second trailing transcript suppression, and pending-call cancellation (`Sources/Spacedive/Takeover.swift`, `Sources/Spacedive/Agent.swift`)
  - Net-displacement mouse takeover filtering with pause reset and grace window (`Sources/Spacedive/Takeover.swift`)
  - Adaptive visual stabilization and frame change detection (`Sources/Spacedive/Screen.swift`)
  - Offscreen UI element filtering (`Sources/Spacedive/UIElements.swift`)
