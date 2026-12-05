---
name: magic-pen-geometry-design
description: Design or extend Magic Pen's declarative geometry operators, component frames and CAD adapter boundaries.
---

Inspect `backend/spatial/geometric_skill_registry.py`, `visual_intelligence.py`, `v8_primitives.py`, `v9_surface_modeling.py` and `1.AXX/scripts/magic-pen/geometry-engine.js` for the owning implementation.

Choose construction from silhouette, cross-sections, wall thickness and function. A physically simple part may use a primitive; complex components need their distinguishing geometry. Inspect references before inventing inaccessible internals.

Validate counts, finite dimensions, profiles and operator domains before allocating geometry. Preserve local recipe coordinates and compose rotations through `Frame`/matrices. Presentation uses degrees and relative units; the CAD worker consumes explicit dimensions and a different rotation convention—convert at the adapter.

Run geometry operator tests and inspect normals, UV, volume or open-surface status as appropriate. Bézier/NURBS surfaces are not automatically closed CAD solids. FeatureGraph pass-through nodes do not prove implemented multilayer construction or general fillets.

Example: a new impeller should combine a reusable curved-blade construction with radial repetition, hub and mounting relations, rather than importing a complete turbine benchmark.
