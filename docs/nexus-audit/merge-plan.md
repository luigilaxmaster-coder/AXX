# Plan de convergencia OMNIS + VIE

main/origin-main 10292f1583be1e4a7e8f56390fd5132077508ab8; VIE 91208d0 con main...VIE = 0 5; OMNIS ec459ef con main...OMNIS = 0 61; VIE...OMNIS = 5 61. No hubo fetch. La topología no certifica integración.

1. Congelar refs/status/worktrees; owner asigna cambios locales, sin stage global.
2. Crear candidato aislado desde main o base más nueva confirmada; preservar source refs.
3. Importar commits autocontenidos revisados con cherry-pick; integrar conflictos semánticos manualmente. No rebase/merge ciego bajo concurrencia.
4. Revisar Axx.html, Magic Pen/spatial/renderer, mobile gateway, server, agents/events/task graph/continuity, connect/inference/vault, Tauri, flags/manifests: contratos, migraciones, eventos, authority, retry/cancel, consumers y pruebas.
5. Preservar PresentationPlan 1.0 y SceneDocument 2.0; probar Presentation 1.1, IDs, transforms, materials, GLB, anchors/DPI, renderer y budget.
6. Probar CommandService, ActionExecutor, EventHub, TaskGraph, Continuity y Mobile con mismo operation/workflow ID; fallos antes/después del efecto, grant stale, cancel, revoke, UNKNOWN/reconcile.
7. Correr pruebas focales, companion final, aceptación visual/native y Android físico por separado. Release sigue docs; no autorizado aquí.

Rollback por flags/revert en candidato; preservar journal, migrations, IDs y receipts.
