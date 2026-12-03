---
name: magic-pen-functional-mechanisms
description: Implement or verify Magic Pen joints, transmissions, connected movement and educational simulation driven by a common state.
---

Inspect `assembly_constraints.py`, `connection_routing.py` and `simulation-engine.js` alongside the actual scene's joints and channels.

Define pivots, axes, local frames, dependencies and the mathematical domain before animating. Use the same state for geometry, controls and telemetry. Move dependent parts coherently; independent decorative rotations do not demonstrate a mechanism.

Keep exploded inspection transforms separate from assembled geometry. Verify endpoint positions, gear ratios or linkage-length invariants through a full cycle and after editing parameters. An AABB contact is a heuristic, not solid interference verification.

Label flow, thermal colors and biological processes as illustrative when no physical solver exists. Missing anatomy, disconnected hoses or an unbound control remain failures/unknowns; do not invent measurements or call an animation CFD/FEM.
