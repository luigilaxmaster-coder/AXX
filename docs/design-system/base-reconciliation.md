# Base reconciliation (F0)

- Base canónica: `bf5ea1e6971c6f32ae9e535dedddafddce1c5e2a` (v0.23.19). `origin/main` verificado igual el 2026-12-11.
- Rama: `codex/axx-graphics-evolution`; worktree `C:\Users\luigi\Desktop\axx2-graphics-evolution`.
- Workspace sucio (`axx2` @ `91208d0`, `codex/magic-pen-vie`): **no tocado**. 47 entradas inventariadas en `evidence/F0/dirty-inventory.json` (SHA-256 por archivo).
- Respaldo verificable (47/47 hashes coinciden, 0 discrepancias): `%LOCALAPPDATA%\Temp\opencode\axx-dirty-backup-20261211-121124` + `tracked.patch` (`git diff HEAD --binary`).

## Veredictos de conflicto (solo lectura; la integración está fuera de alcance)

| Entrada | Veredicto |
|---|---|
| `notch-chat.js`, `notch-ui.js`, `system_media.rs` | Idénticos a `bf5ea1e`: nada que integrar |
| `notch-layout.js` | Mismas 261 líneas y símbolos; contenido distinto: revisar antes de instalar |
| `notch-projections.js`, `notch-subscriptions.js`, `server.py`, `Axx.html`, `music-lyrics.js`, `agent-widgets.js`, `media_lyrics.py` | `bf5ea1e` es superconjunto de símbolos; sin funciones solo-locales |
| `notch.css` | Un selector solo-local: `.notch-chat-surface,.notch-provider-card`; revisar antes de instalar (§3.4 del handoff) |
| Scripts/docs/pruebas Magic Pen / OMNI (36 archivos `??`) | No existen en `bf5ea1e`: se conservan intactos en el workspace sucio; no forman parte de esta rama |

Regla vinculante: antes de promover/instalar este candidato, repetir el diff de capacidades. Si una modificación local contiene una función requerida que falta, no se instala; se reporta como dependencia.