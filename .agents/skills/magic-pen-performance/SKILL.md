---
name: magic-pen-performance
description: Optimize and measure Magic Pen's interactive rendering while preserving master geometry, semantic selection and reproducible evidence.
---

Inspect `geometry-client.js`, `spatial-scene.js`, master/runtime export paths and the relevant performance harness.

Optimize runtime tessellation, instancing, texture budgets, cache, visibility and on-demand rendering. Keep the master recipe and component identities intact. Restore detail on close inspection within explicit hardware budgets; do not silently simplify the stored model.

Record frame-time distribution, duration, hardware/context, resolution, runtime profile, draw calls, memory and disposal. Distinguish unique exported triangles from renderer counters that include extra passes. Twenty synchronous `qa()` calls are not sustained native performance.

Exercise cancellation, repeated mount/dispose, editing and export. Do not refresh shared design-baseline hashes to bypass a regression. Browser tests support development; installed Tauri/WebView2 and physical acceptance require their own receipts.
