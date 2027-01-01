# Microsoft Security Intelligence Submission — AXX 0.37.0

**Subject:** Request for review of `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) on an unsigned internal Tauri desktop build
**Date:** 2026-12-18 (local timezone UTC-04:00)
**Submission owner:** AXX project owner (`luigilaxmaster-coder`, repository `https://github.com/luigilaxmaster-coder/AXX`)
**Status:** Prepared for manual submission. This document does **not** assert that the detection is a false positive; Microsoft's analysis is requested.

## 1. What is being submitted

AXX is an open-source desktop assistant written with Tauri 2 (Rust host) plus a bundled Python backend (`axx-backend.exe`, PyInstaller onedir). Version `0.37.0` is an internal, **unsigned** Windows candidate built locally from a clean Git tree at commit `3ed3cc2633d7a11e0a2a25bdd830d68960b6ad50` on a Windows 11 Home machine (`10.0.26300`, x64). No Authenticode signature is present on the executable, installer, or helper binaries.

Microsoft Defender Antivirus flagged the installed `Axx.exe` as `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) while it was running after a verified installation. We would like Microsoft to review the file and detection context and advise whether the heuristic detection is correct or should be corrected.

## 2. Detection metadata

| Field | Value |
| --- | --- |
| Detection name | `Trojan:Win32/Bearfoos.A!ml` |
| ThreatID | `2147731250` |
| Severity / Category | Severe / Trojan |
| Detection source | Real-time protection (Computer locale) |
| Detection type (16:30 event) | Fast path (`Percorso rapido`) |
| Defender engine | `1.1.26110.10` (AM/NIS `1.1.26110.10`) |
| Security intelligence | `1.467.57.0` (AV/AS/NIS) |
| AMServiceVersion | `4.18.26110.10` |
| OS | Microsoft Windows 11 Home 10.0.26300 x64 |
| Primary detected path | `C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe` |
| Installed file SHA-256 | `D213F79DD84C13C3B23DC3530D46C0B94C5F7F0AE19EDB6A344B7BF1FCA56551` (18,217,472 bytes) |
| Installed file version | `0.37.0` (ProductName `Axx`, CompanyName `axx`, FileDescription `Axx`) |
| Process referenced by Defender | `Axx.exe`, PID `26068` (started 2026-12-18 15:45:44 local) |
| Removing process (16:18:59) | `C:\Program Files\Intel\SUR\QUEENCREEK\x64\esrv_svc.exe` |
| Action reported | Quarantine (`Metti in quarantena`), action status `No additional actions required` |

## 3. Detection records and timeline (reconciled with installation receipt)

All times are local (UTC-04:00) on 2026-12-18.

| Time | Event / evidence |
| --- | --- |
| 15:16:42–15:41:54 | Local build completed (`build/release-current/build-result.json`, `analysis_only=false`, clean tree, commit `3ed3cc26`). Steps: PyInstaller backend, QR verification, native gateway help, dictation worker `cargo test`/`cargo build`, `tauri build --bundles nsis`. |
| 15:41:25 | Release artifacts written: `Axx.exe` SHA-256 `83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212`; NSIS installer SHA-256 `93959B13CBB177B879AC6CF87FD8EC46B0F7E0E79AC95B3CE1721F6EC90D9AF7` (577,648,366 bytes). |
| 15:44:19–15:45:43 | Installer ran silently (`/S /UPDATE`), exit 0. Installed files verified against the build receipt (`installed-files.json`): installed `Axx.exe` SHA-256 `D213F79DD84C13C3B23DC3530D46C0B94C5F7F0AE19EDB6A344B7BF1FCA56551`; installed backend `resources\axx-backend.exe` SHA-256 `B5D09979A2C05A32196B7BBDC2D3520EE5779F328FB33B080730B9466BAC440D`; 2,724 backend bundle files verified. The installed executable differs from the release executable only by Tauri's documented three-byte NSIS marker patch (`BUNDLE_TYPE_VAR_UNK` → `BUNDLE_TYPE_VAR_NSS`), as encoded in `scripts/verify-installed-files.py`. |
| 15:45:44 | Installer verification launched the installed host. PID `26068`; child backend PID `23212` on loopback port `49407`. |
| 15:46:02 | `%LOCALAPPDATA%\Axx\logs\native-runtime.json`: `backendReady=true`, `version=0.37.0`, `windowVisible=true`, backend instance `a17d2495-7d91-4775-bbc5-1ab9ae325d57`. |
| 15:46:06 | Installation receipt `INSTALLED_RUNTIME_STARTED` (`build/release-current/installed-runtime.json`), `unauthenticated_http_status=401`, authenticated by native host, native surface ready. |
| 15:47:44 | Last normal backend log write (`backend-stderr.log`); only recorded startup issue was the existing mobile/Tailscale persistent access retry, unrelated to the detection. |
| 16:05:08 / 16:17:52 | Local SQLite WAL/database files updated under `%LOCALAPPDATA%\Axx` (`state.db`, `freellmapi-runtime\freeapi.db-wal`). |
| 16:18:13.061 | Defender event 1116: `Trojan:Win32/Bearfoos.A!ml` detected at `...\Programs\Axx\Axx.exe`; detection process `svchost.exe`. Detection record `{92DBCF34-0D77-49F7-87F1-C4085729DA5B}` at 16:18:13.032 lists path `Axx.exe`, Start Menu/Desktop `.lnk` files, process `pid:26068` (ProcessStart `134420967448437957`), and HKCU uninstall key `...\CurrentVersion\Uninstall\Axx`. Action: Quarantine. |
| 16:18:57.838 / 16:18:59.600 | Additional real-time detections on the same `Axx.exe` path from `C:\Program Files\Intel\SUR\QUEENCREEK\x64\esrv_svc.exe` (Intel System Usage Report service). Detection record `{D2CD4AB7-039D-4021-9EB2-59C0F1E969DA}` at 16:18:59.591; event 1117 at 16:18:59.710 reports quarantine. |
| 16:19:04 | Application log SecurityCenter state update (`SECURITY_PRODUCT_STATE_ON`). By 16:19 there was no `Axx.exe`/`axx-backend.exe` process and `Axx.exe`, both shortcuts, and the HKCU uninstall key were absent. `resources\axx-backend.exe`, `resources\ai-memory.exe`, and `resources\axx-dictation-asr.exe` remained with hashes matching the build receipt. |

## 4. Controlled observation at 16:30 (derived installed-equivalent sample)

To prepare a sample for Microsoft without restoring Defender quarantine, the release artifact `Axx.exe` (SHA-256 `83C3F29D…`) was copied into `build/security-20261218/samples/` and transformed deterministically with the exact three-byte NSIS marker replacement used to verify installations. The derived file's SHA-256 matched the installed/detected hash `D213F79D…` before Defender intervened.

- **16:30:55**: derived file written at `C:\Users\luigi\Desktop\axx2-freefall-parity\build\security-20261218\samples\Axx-0.37.0-installed-equivalent.exe`.
- **16:30:56.591**: Defender detection record `{EE9AE7EE-C52A-4187-9EA2-926519DB977F}` on that path; event 1116 at 16:30:57.753 reports `Detection type: Percorso rapido` (Fast path), detection process `python.exe` (read/hash operation), user `LAPTOP-9CJBQB83\luigi`, same engine/signature versions. The read returned `OSError: [Errno 22] Invalid argument` and the file was not read or executed further. No quarantine restoration was performed.
- The release copy (`83C3F29D…`, marker `BUNDLE_TYPE_VAR_UNK`) was readable and hashed under the same signature version. This byte-level difference is offered as a reproducible diagnostic for Microsoft; it is not a claim about root cause.

## 5. Provenance and build supply chain

| Artifact | SHA-256 | Bytes | Notes |
| --- | --- | ---: | --- |
| Installer `Axx_0.37.0_x64-setup.exe` | `93959B13CBB177B879AC6CF87FD8EC46B0F7E0E79AC95B3CE1721F6EC90D9AF7` | 577,648,366 | Unsigned; kept at `src-tauri\target\release\bundle\nsis\` |
| Release `Axx.exe` | `83C3F29D4ECD774AD622F55863F5939E5DF5842F97FEE2C392328692A65D4212` | 18,217,472 | Unsigned; original available copy in `build/security-20261218/samples/Axx-0.37.0-release.exe` |
| Installed `Axx.exe` (detected) | `D213F79DD84C13C3B23DC3530D46C0B94C5F7F0AE19EDB6A344B7BF1FCA56551` | 18,217,472 | Original in Defender quarantine (not restored); derived byte-identical copy blocked on access |
| `axx-backend.exe` | `B5D09979A2C05A32196B7BBDC2D3520EE5779F328FB33B080730B9466BAC440D` | 48,008,068 | Unsigned; PyInstaller onedir; verified installed copy |
| `axx-dictation-asr.exe` | `83DB972CABE2CD65B80C3E4A799A5C3882AFA96C4517A18079741765B930B37C` | 3,707,392 | Unsigned; Rust worker |
| `ai-memory.exe` 3.1.1 | `C2BA1391A763E3D68E2B1CB10677F428934D1F54DDF066103C6A9DBEA372DC11` | 58,050,560 | Frozen upstream dependency; official archive SHA-256 `26a295fd3268adc5774168c4b01d462c554d65deaa9cda59eba5d592c160ab4f`; source `https://github.com/akitaonrails/ai-memory/releases/tag/v3.1.1` |

Build source: clean tree at commit `3ed3cc2633d7a11e0a2a25bdd830d68960b6ad50`; release branch `feature/axx-freefall-parity`; no Authenticode signing key is configured. Build receipts and manifests preserved under `build/release-current/` include:

- `build-result.json` (SHA-256 `5c0a9e2cac714dd5f8c17c7e31aa8e0322e046fba3ab36468a899c5a6d934dfa`): artifacts, 721 source-file hashes, build steps, `analysis_only=false`.
- `installed-runtime.json` (SHA-256 `ad54422c8de277a01fc794e55f0998bd3fe769f5bc322eaa180672848b414830`): install/launch receipt.
- `installed-files.json` (SHA-256 `f03c1916d2babe2c05ad81e354fe6dbb3c0c4c7c87406122c32af0bcb9d9b965`): installed file hashes, 36 license notices, bundle verification.
- `backend-bundle.json` (SHA-256 `a0a3f54d20488e8af23e7f9685e3a8589bfeec6c2dc8511bd6fa45345a37c2f0`): 2,724 backend bundle files with per-file hashes.
- `resources/dependency-manifest.json` (SHA-256 `569ae507d260e00864ac4794aad2fd927e66a76d941c36211ac889496c1b3540`) and `resources/_internal/package-versions.json` / license notices: Python/JS dependency versions and notices.
- Existing repository SBOM `docs/nexus-audit/GENESIS_SOURCE_SBOM.cdx.json` (SHA-256 `e1ee11785c820407228a6e009b9f449ec4fbd27a643c8e187617e9f2577cf3db`, 176,473 bytes; CycloneDX, Nexus/genesis source scope — not a complete Windows installer SBOM).
- Toolchain/config hashes: `src-tauri/Cargo.lock` `789187bf528194fadae406ae9d9a282bacf0bb5ffe560068d24a349bef32e3d3`, `package-lock.json` `b47eaf6b7cc43b86bdeea4b78621f1d4b07c7992b87552745ef63cac583036bd`, `scripts/build-windows.ps1` `d356876b186c973c4bc199c15155f35dac481a1c32968009375493ffac3a9a2b`.

## 6. Post-launch behavior and auxiliary-executable audit

- **Process tree observed by install receipt:** `Axx.exe` (PID 26068) → `resources\axx-backend.exe` (PID 23212) bound to loopback port 49407; `native-runtime.json` reports `backendReady=true`, `unauthenticated_http_status=401`, authenticated by native host. Logs show startup of the bundled local `ai-memory.exe` helper (log timestamp 15:46:01; loopback MCP bind 49398) and normal initialization of local SQLite databases under `%LOCALAPPDATA%\Axx`.
- **Files modified between 15:45 and 16:20:** 23 files under `%LOCALAPPDATA%\Axx` only: SQLite state/WAL databases, logs, DPAPI endpoint files (`connect\endpoint.dpapi`, `telegram\endpoint.dpapi`), `freellmapi.json`, `native-window.json`, `ai-memory` data/logs. No new `.exe`, `.dll`, `.ps1`, `.cmd`, `.bat`, `.vbs`, `.js`, or `.py` files were created under `%LOCALAPPDATA%\Axx` in that window.
- **Installed files remaining after Defender action:** `resources\axx-backend.exe` (`B5D09979…`), `resources\ai-memory.exe` (`C2BA1391…`), `resources\axx-dictation-asr.exe` (`83DB972C…`) all match the build receipt; `Axx.exe` is absent; `Axx.exe` was the only file mentioned in all 16:18 detection records.
- **Persistence introduced by the installer:** standard desktop and Start Menu shortcuts plus HKCU uninstall registration for Axx. Defender's 16:18:13 record lists and removes `Axx.exe`, both shortcuts, the startup shortcut, the uninstall key, and process `pid:26068`. No Windows service, Run-key entry, or scheduled task for Axx was found in the environment audit.
- **Pre-existing automation tasks in the environment (not created by the 0.37.0 installer and not pointing into `Programs\Axx` or `%LOCALAPPDATA%\Axx`):** `AXX-Build-02318` (Ready; Python script dated 2026-12-02), `AXX-Engineering-Supervisor` (Disabled), `AXX-OMNIS-Stage-DE` (Ready; PowerShell chain dated 2026-12-02). These are recorded transparently for completeness; their files pre-date this build and were not modified or executed by this delivery.
- **Pre-existing orphan processes:** nine `ai-memory.exe` processes were already running from earlier local development/test runs (`C:\Users\luigi\Desktop\axx2-graphics-evolution\...`, start times 2026-12-17 22:28 through 2026-12-18 10:50, loopback binds on various ephemeral ports). They were not spawned by the 0.37.0 install and were not associated with the Defender detections. The installed application's own helper log is at `%LOCALAPPDATA%\Axx\ai-memory\logs\ai-memory.log.2026-12-18` (15:46 local).
- **No further execution was attempted after detection.** Defender was not disabled, no exclusions were created, quarantine was not restored, and the blocked candidate was not reinstalled. A separate controlled read of the reconstructed installed-equivalent sample (Section 4) triggered one additional detection record; no code from the derived sample was executed.

## 7. Samples available for Microsoft

Prepared under `build/security-20261218/samples/` (not tracked in Git) with `MANIFEST.json` and `SHA256SUMS.txt`:

1. `Axx-0.37.0-release.exe` — original release artifact, SHA-256 `83C3F29D…` (readable).
2. `axx-backend-0.37.0.exe` — original bundled backend, SHA-256 `B5D09979…`.
3. `axx-dictation-asr-0.37.0.exe` — original worker, SHA-256 `83DB972C…`.
4. `ai-memory-3.1.1.exe` — frozen dependency, SHA-256 `C2BA1391…`.
5. Installer `Axx_0.37.0_x64-setup.exe` remains at `src-tauri\target\release\bundle\nsis\` (577,648,366 bytes; SHA-256 `93959B13…`); copy on upload if the portal accepts it.
6. The exact installed/detected sample (`Axx-0.37.0-installed-equivalent.exe`, SHA-256 `D213F79D…`) was generated deterministically from item 1 using the exact three-byte Tauri NSIS marker patch (`BUNDLE_TYPE_VAR_UNK` → `BUNDLE_TYPE_VAR_NSS`). The original installed file and this derived copy are blocked/quarantined by Defender on access (detections `{92DBCF34…}` and `{EE9AE7EE…}`); **we did not restore them from quarantine**. If Microsoft needs the exact installed bytes and they are not recoverable from quarantine through standard portal/support handling, the hash and deterministic derivation from item 1 are provided; item 1 itself is available.

A zip of the safe available samples and this report is prepared at `build/security-20261218/AXX-0.37.0-defender-submission.zip` (79,991,058 bytes, SHA-256 `FF0E19ADD6360C7DA327E1723255CF74A38191ED970B942D95AF348CC35BCE3D`; it excludes the blocked reconstructed copy and the 577 MB installer, which is referenced separately above). Do not upload from quarantine paths.

## 8. Request to Microsoft

Please review the detection `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) against the supplied samples and provenance. Specifically:

1. Confirm whether `Axx.exe` (release hash `83C3F29D…` and installed variant hash `D213F79D…`) contains malicious behavior.
2. If the heuristic is incorrect, correct the signature/heuristic for this unsigned Tauri application and its NSIS-installed variant.
3. If the detection is correct, identify the exact offending component/behavior so the project can remove it; we will not distribute the candidate until resolved.

We are not asking for an exclusion or protection bypass; this is a request for a security-intelligence review and, if appropriate, a corrected definition. No part of this report should be read as a conclusion that the detection is a false positive before Microsoft's verdict.

## 9. Attachment checklist

- [x] This report (`DEFENDER-20261218-MICROSOFT-SUBMISSION.md`)
- [x] `build/security-20261218/samples/MANIFEST.json` and `SHA256SUMS.txt`
- [x] `Axx-0.37.0-release.exe`, `axx-backend-0.37.0.exe`, `axx-dictation-asr-0.37.0.exe`, `ai-memory-3.1.1.exe`
- [x] Installer path/hash (upload separately if accepted)
- [x] Defender event exports (`build/security-20261218/defender-events-1617-1620.json`, `defender-events-1630.json`, `defender-detections.json`)
- [x] Build/install receipts (`build/release-current/build-result.json`, `installed-runtime.json`, `installed-files.json`, `backend-bundle.json`)
- [x] Source provenance: repository `https://github.com/luigilaxmaster-coder/AXX`, branch `feature/axx-freefall-parity`, build commit `3ed3cc2633d7a11e0a2a25bdd830d68960b6ad50`
