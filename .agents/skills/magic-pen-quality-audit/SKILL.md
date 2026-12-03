---
name: magic-pen-quality-audit
description: Audit Magic Pen scene completeness, component fidelity and real-render evidence using revision-bound G0–G8 quality receipts.
---

Use `backend/spatial/universal_quality.py` and the canonical blueprint/scene. Run local checks first; request multimodal review only for questions the checks cannot resolve.

Audit required component bindings, distinguishing geometry, assembly, materials, function, render/export evidence and unresolved defects. Cite real object IDs, severity, observed evidence and verification criteria. Do not penalize an appropriately simple physical part for using a primitive.

Use independent technical and visual reviews of actual multiview/macro renders. An opaque housing can hide missing internals. Scene edits invalidate affected evidence; never carry an approved screenshot score to different geometry.

Keep PASS, FAIL, PARTIAL, UNKNOWN and NOT_APPLICABLE distinct. Mandatory defects veto promotion. Record browser, fixture and native acceptance separately. Stop bounded refinement when there is no measured improvement and retain the better revision.
