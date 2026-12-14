# AXX Nexus Genesis — Final Reproducible Demo Index

- **Candidate branch**: `antigravity/axx-nexus-genesis-final`
- **Candidate worktree**: `C:\Users\luigi\Desktop\axx2-genesis-final`
- **Frozen code HEAD**: `27ef2130cecf03a9234bd0b6e431b61de4ef00fa`
- **Desktop / Android versions**: Desktop `0.24.6` (x64) · Android Companion `0.2.34` (`versionCode 55`)
- **Evidence root**: `C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final`
- **Incremental spend authorized / spent**: `USD 0.00` / `USD 0.00`
- **`MAGIC PEN — OMNI PROFESSIONAL`**: **INACTIVE** (pending owner visual approval)

---

## 1. Magic Pen Multi-Domain PBR, Closed-Mesh Orientation & Optional Sculta Adapter (`A02`–`A04`)
- **Command**:
  ```powershell
  python -B -m unittest backend.tests.test_u01_magic_pen_sculta_pbr backend.tests.test_sculta_adapter backend.tests.test_universal_quality_engine -v
  python -B 'C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final\run_acceptance_demos.py'
  ```
- **Observed result**: 14/14 unit tests PASS; 6 unseen domains (`machinery`, `optics_electronics`, `anatomy`, `architecture`, `robotics`, `everyday`) planned with distinct PBR materiality; gear deterministic gate PASS; closed-mesh orientation `OUTWARD` vs open-mesh `NOT_SUPPORTED`; Sculta adapter returns honest `DEPENDENCY_REQUIRED` (GPL-3.0-or-later not vendored) and explicit non-silent fallback `axx_native_geometry`; host `Blender 4.5.5 LTS` detected `AVAILABLE`.
- **Artifact**: `demos/magic_pen_sculta_receipt.json` (`SHA-256: 13fb25fcd38bc79a32acd481932a60e0c0a877db6bdf8c2e78fce63a8cb2da7f`).
- **Boundary**: Local deterministic + Blender 4.5 probe verified; live cloud/Ollama 3D prompt generation not invoked under `$0` spend / no-auto-start-Ollama policy.

## 2. Dynamic Topology-Aware Diagram Studio (`A05`)
- **Command**:
  ```powershell
  python -B -m unittest backend.tests.test_scene_document_and_diagram_studio backend.tests.test_u02_diagram_studio_dynamic -v
  ```
- **Observed result**: 10/10 PASS; 10/30/100/250-node graphs passed QA with **0 overlaps** and **0 clipped labels**; Tarjan SCC/backedge detection, pinned manual node preservation, and live `TaskGraph` state binding verified.
- **Artifacts**:
  - `demos/diagram_workflow_live.svg` (`SHA-256: 4dc55821264c4edd642ac64540a32089c35bec75b615beb2fdb5a448d0eccc00`)
  - `demos/diagram_workflow_live.png` (`SHA-256: 219659497110864b9b1480064319594c98747a65710a91e29989c413c9b0572e`)
  - `demos/diagram_30_nodes.svg` (`SHA-256: a693386fea826e47014c67c79d360812b91517f0d7a1d64f6fa124948abbd379`)
  - `demos/diagram_250_nodes.svg` (`SHA-256: 7e420ca31b2a6f6835e4e9ff43c58d014d8a6f7ca17ceaa753c0bca12de919ac`)

## 3. Window-Bound Guidance & CUA Windows Capability Manifest (`A06`–`A07`)
- **Command**:
  ```powershell
  python -B -m unittest backend.tests.test_u03_guidance_cua_manifest backend.tests.test_nexus_guidance_workflow backend.tests.test_omnis_live_guide backend.tests.test_omnis_cua_reader -v
  ```
- **Observed result**: 36/37 PASS (1 opt-in native desktop WPF test skipped to preserve owner active session); `CUAEffectsAdapter` exposes explicit Windows manifest (`OBSERVE`/`BACKGROUND`/`FOREGROUND`/`ISOLATED`) and fails closed on `sandbox_vm` (`ISOLATED_MODE_UNAVAILABLE`) with zero silent foreground fallback; `validate_window_observation` rejects cross-window mismatch, occlusion, and staleness.

## 4. Persistent Acts, Code Studio & Hi Harness / Atlas Proactivity (`A08`–`A09`, `A14`)
- **Command**:
  ```powershell
  $env:NO_PROXY='127.0.0.1,localhost'
  python -B -m unittest backend.tests.test_acts_complete_handoff backend.tests.test_multiagent_orchestration backend.tests.test_code_studio_core backend.tests.test_code_studio_pro backend.tests.test_task_graph_and_superpowers backend.tests.test_u05_proactivity_hi_harness_atlas backend.tests.test_anticipation_http -v
  ```
- **Observed result**: 30/30 PASS including Playwright Monaco UI, isolated Git worktrees, CAS multi-hunk changesets, rollback, Hi Harness signal batching/cooldown/quiet hours, persistent versioned goals, Atlas Needs You hash-bound review cards, and permission-scoped Rolodex forget.

## 5. Reflexio Corrective Learning & EverOS Portable Memory Across Restart (`X01`–`X02`)
- **Command**:
  ```powershell
  $env:NO_PROXY='127.0.0.1,localhost'
  python -B -m unittest backend.tests.test_u06_x01_x02_reflexio_everos backend.tests.test_memory_http -v
  ```
- **Observed result**: 13/13 PASS; Archviz preference persisted across full SQLite close/reopen, isolated from mechanical project, superseded cleanly, blocked LLM authority injection, invalidated FTS/cache/generation on forget, exported/imported portable bundle without resurrecting tombstones, and passed 8-thread concurrent churn with zero lock timeouts.

## 6. OpenEvolve + AutoResearch/Rigor + Genesis Evolution Center Live UI (`X03`–`X10`)
- **Command**:
  ```powershell
  $env:NO_PROXY='127.0.0.1,localhost'
  python -B -m unittest backend.tests.test_x03_x05_evolution_center backend.tests.test_omnis_evolution -v
  ```
- **Observed result**: 8/8 PASS; real Magic Pen gear, Diagram layout, and Planner policy experiments evaluated on sealed holdouts; inferior candidate `REJECT`, improved candidate `KEEP_CANDIDATE` (`auto_promoted=False`), arbitrary `code_patch` `BLOCKED` (`REVIEW_REQUIRED`), MAP-Elites archive populated, hash-bound human promotion verified, crash recovery reconciled without redispatching `UNKNOWN`.
- **Live Playwright UI Captures**:
  - `demos/evolution_center_overview.png` (`SHA-256: 5300782bfdb497da78233dc575d684a5397ea17e3747333df0862a34de0e5ec2`)
  - `demos/evolution_center_experiments.png` (`SHA-256: b8c07d1c05fe13b553f8693ed36f158da41df381a911b15c06575014a820855d`)
  - `demos/evolution_center_learnings.png` (`SHA-256: c6793ea8c21cac844ad4b01b0a0d546f5289299d8d80b478391c28b848b368eb`)
  - `demos/evolution_center_review.png` (`SHA-256: 7d534f74e9fd81900e6bb3d13ccf4ab8aea56a0f5dd72c7edafe405d0d7a75f5`)

## 7. Design Studio (`0.24.6`), Connectors (54), Jarvis Workflows & Governance (`A10`–`A13`, `A18`–`A20`)
- **Command**:
  ```powershell
  $env:NO_PROXY='127.0.0.1,localhost'
  python -B scripts/verify-design-lab-editing.py
  python -B -m unittest backend.tests.test_connectors_54_sdk backend.tests.test_activation_center_and_local_apis backend.tests.test_correspondence_workflow backend.tests.test_creative_and_scientific_solvers backend.tests.test_document_command_authority backend.tests.test_platform_governance -v
  ```
- **Observed result**: Design Lab regression PASS (`errors: []`, reload persistence verified, `mobile/design-baseline.json` intact); 59/59 connector/correspondence/document/creative/governance tests PASS.
- **Artifact**: `demos/design_lab_editing.log`, `demos/bounded_performance_benchmark.json` (`rss_delta_mib: 0.17`, `reflex_decision_ms p95: 0.04 ms`, `everos_query_ms p95: 1.744 ms`, `diagram_30_layout_ms p95: 2.323 ms`).

## 8. Packaged Windows Candidate (`v0.24.6`), Companion Validation & Android APK (`A17`, `A21`)
- **Commands**:
  ```powershell
  .\scripts\build-windows.ps1 -PythonExecutable 'C:\Users\luigi\AppData\Local\Programs\Python\Python312\python.exe' -WorkerTargetDirectory 'C:\axb-w' -EvidenceDirectory 'evidence\antigravity-genesis-final'
  python scripts/validate_companion.py --output 'C:\Users\luigi\Desktop\axx2-nexus-evidence\antigravity-genesis-final\companion-validation.json'
  cd mobile\android; .\gradlew.bat assembleDebug --no-daemon
  ```
- **Verified Artifacts (NOT installed over stable, NOT pushed, NOT published)**:
  - `Axx_0.24.6_x64-setup.exe` (`576,179,055` B, SHA-256 `E37C93C4A930F7BAB22D2DDBF4133DFDA314E0508092AC5DE3974443854C1DDE`)
  - `Axx.exe` (`18,030,080` B, SHA-256 `7CDEAD80B4205AD785C51C76A5D1ED553421BFD6E38816F1D34ABA7C9CDBDC56`)
  - `axx-backend.exe` (`46,678,327` B, SHA-256 `7860621E48A631C4640DB4379E539FD3B37AFC65C720FC9EBFC6A70ED936818C`) — booted in isolated temp profile in `4.8s` and served authenticated `/evolution-center/overview` and `/proactive/goals`.
  - `axx-dictation-asr.exe` (`3,707,392` B, SHA-256 `FE6A07D05C89CE4057B8D2444EAEBE1A767AEC0074E93468EDDED6E303EC18EE`)
  - `app-debug.apk` (`13,860,183` B, Android `0.2.34` code `55`, SHA-256 `0EB2D9785D08D0E875DA8996100C6621F2B8FEC34AABA9A029B7D57496C84E5C`)
  - `companion-validation.json`: **267/267 PASS** (`contract` 15, `renderer_build`, `backend_tests` 155 [1 skip], `browser_tests` 89, `desktop file selector` 8).
  - `genesis_evidence_ledger.json`: `check_evidence.py --require-complete` -> **31/31 PASS**.
