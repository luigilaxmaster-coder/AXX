---
name: magic-pen-material-rendering
description: Improve Magic Pen's component materials, inspection lighting and renderer/export consistency without altering AXX's avatar.
---

Use the existing Three.js runtime, material/finish library and Studio Capture path in `spatial-scene.js`. Preserve the avatar, Notch and shared appearance.

Assign finish from material and function. Keep optical glass, painted metal, rubber, PCB and tissue distinct. RGB belongs to emissive geometry and must not substitute for structural detail. Inspect the object with RGB off, neutral/clay shading and close views.

Keep Studio Capture separate from the interactive hardware profile. Preserve UV, normals, PBR and optical factors through mesh export and verified GLB reopening. A header-only GLB check is insufficient.

When comparing upstream examples, record source commit, capture conditions and actual render evidence. Do not claim comparative superiority from different objects, polygon counts or an unmeasured renderer counter.
