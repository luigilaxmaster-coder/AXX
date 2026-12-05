# Magic Pen Visual Intelligence Engine — work ledger

Status: implementation in progress, source branch `codex/magic-pen-vie`.
No desktop version change, installation, publication or native acceptance is recorded here.

## Architecture and boundaries

- Historical PresentationPlan 1.0 and its limits remain compatible. New generation uses
  Presentation 1.1 and imports losslessly into SceneDocument 2.0, including recipes,
  instance transforms, PBR parameters, component provenance and teaching steps.
- `backend/spatial/visual_intelligence.py`: closed recipe compiler contract, budgets,
  validation, atomic edits and evidence-aware quality reports. Unknown 1.1 shapes
  are rejected, rather than silently becoming boxes.
- `backend/spatial/assembly_generation.py` and `MagicPenService._generate_assembly`:
  model-designed decomposition for long/complex requests, followed by separate
  subsystem generation. No topic-specific assemblies, computer templates, predefined
  object meshes or object-name routing are used. IDs are assigned disjoint ranges.
- Stage cache keys include image hash, selection, exact instruction, provider/model
  and contract. Cache entries contain prior model output, are validated again, and
  do not replace new-image generation with a preset. Incomplete builds remain failed.
- `geometry-engine.js`, `geometry-worker.js`, `geometry-client.js`: extrusion with
  holes/bevel, revolution, loft, sweep, helix, custom mesh, sampled surface, reflection
  and bounded BSP CSG. Tessellation runs in a disposable module worker. Arbitrary
  model-generated scripts, expressions, Python, shaders and shell commands are forbidden.
- Original recipes survive render LOD. Display tessellation and pixel ratio depend
  on the visual profile. CPU buffer cache is limited to 32 MiB. Workers terminate on
  cancellation/completion; renderer-owned geometries/materials are disposed on close.
- Existing Three.js r162 is reused; no competing runtime is introduced.
- New PBR scalars: roughness, metalness, opacity, transmission, IOR, clearcoat and
  emissive intensity. Existing GLB loader retains imported asset materials/textures.
- Styles: Studio, Obsidian, Photoreal, Blueprint, X-Ray and Cutaway. Names describe
  render treatments; they do not certify photorealism, closed CAD cut faces or dimensions.
- Simulation uses deterministic ideal rotation, translation, gear ratios and
  slider-crank equations. Flow/thermal/signal channels are explicitly illustrative.
  Controls, telemetry and poses use the same state. No CFD/FEM solver is claimed.
- Scene groups/assembly paths form a navigable component tree. Existing part selection,
  hiding, isolation, explode, material editing, history and export paths are retained.
- Quality review uses fresh technical and visual contexts on the selected connection.
  A six-angle actual-render montage and exact scene/render hashes bind the evidence.
  A changed scene requires another render; reviewing the old image cannot approve
  its unseen correction. Missing animation/performance evidence produces no total score.

## Provider policy

The existing router, encrypted credentials, manual provider selection, cancellation
and shared Magic Pen spend ledger remain authoritative. `allow_paid` remains false;
only existing connection-specific authorization can permit a metered call.
No model names are added by this implementation. Claude/Codex use a small strict
JSON-string envelope; Axx validates the full decoded declarative document. Other
compatible connections can use prompted JSON plus bounded repair without native schemas.

The tested saved Ollama connection `axx 11` had no available credential; its first
probe was rejected before dispatch. This does not establish that Ollama is incapable.
The existing configured Claude connection produced the recorded real-model results.

## Evidence to date

Private/generated evidence stays in ignored `build/magic-pen-vie/`.

- Before implementation: 90 Magic Pen/presentation/pipeline/registry tests passed.
- Real Claude baseline: electric motor, 41 expanded parts, 7 teaching steps;
  rendered with 18,996 triangles / 88 main draw calls before advanced shadow changes.
- Real VIE generation: 14 semantic parts / 36 exported instances, 22,172 triangles /
  34 main draw calls before advanced shadow/LOD changes. One format correction was
  required. These figures describe that render, not installed-app FPS or final quality.
- Browser worker/WebGL tests exercised actual geometry, holes, CSG, multiview capture,
  instance export and disposal. The slider-crank rod-length invariant had maximum
  numerical error below 1e-14. Fixture geometry is not a real-model acceptance case.
- Both fresh-context reviewers rejected important visual/technical faults in the
  electric motor (closed-looking housing, external copper loops, floating fan).
  The correction route changed specific components and recorded
  `corrected_requires_new_render`; it did not claim approval.
- Existing complete Magic Pen DOM/browser contract passed, including pointer input,
  cancellation, narration, camera, 20 mount/dispose cycles, narrow layout and legacy
  fixtures. This is browser evidence, not Windows installed acceptance.

## User-supplied image acceptance

The current primary acceptance case is the gaming tower photograph supplied by the
user on 2 December 2026, together with their full attached instruction. Commercial
models and invisible internals are not identified with certainty. Hidden parts must
be compatible reference reconstructions with explicit provenance.

The test harness calls `MagicPenService.start`, with the actual image and instruction;
it records input hashes, real provider/model, stage response hashes, usage, costs,
scene document and resulting renders. Two early subsystem attempts returned no valid
upstream content and are failed receipts, not completed towers. Transport diagnostics
and exact-input stage resumption are being tested. No special computer template was added.

## Remaining acceptance / limitations

- Complete, render and audit the supplied tower; correct defects without replacing
  unaffected parts. Verify selection, editing, dismantling, animation, reopening and GLB.
- Exercise an unfamiliar non-computer object through the same subsystem pipeline;
  the electric-motor text case alone does not establish universal generalization.
- Finish the requested wider acceptance matrix (V8, turbofan, watch, robot joint,
  electronics, anatomy, architecture, hydraulics, Transformer, sorting, industrial process).
- Native Windows visual/functional acceptance, installed Intel Iris Xe performance,
  final companion compatibility gate and release delivery remain pending.
- GPU neural generation/TRELLIS weights are not installed. The existing local GLB
  import/asset provenance path is retained; a new remote generation service is not
  represented as configured or verified.
- Generic geometric fillets/subdivision, arbitrary section caps, certified anatomical
  reconstruction, texture baking and engineering dynamics are not implemented by
  the procedural operations listed above.

## Reproducible checks

```powershell
python -m unittest backend.tests.test_visual_intelligence backend.tests.test_presentation_plan backend.tests.test_spatial_pipeline backend.tests.test_magic_pen -q
node scripts/test-magic-pen-vie.cjs --plan build/magic-pen-vie/vie-electric-repaired.json
# Existing browser suites need the bundled Playwright directory in NODE_PATH.
node 1.AXX/scripts/test-magic-pen.cjs
```

Real-model probes are opt-in and metered against the existing ledger:
`scripts/magic-pen-model-probe.py` and `scripts/magic-pen-review-probe.py`.
The latter supports an isolated persistent `--workspace` for exact-input resume tests.
Do not publish that runtime directory, source image, prompts or private evidence.

## OMNI Professional candidate update

The current Part Factory, persistent recipe-review boundary, G0–G10 receipts and
mocked-provider VIE service integration are recorded in
[`UNIVERSAL-QUALITY.md`](UNIVERSAL-QUALITY.md). This source-level integration does
not certify real provider generations, rendered quality, unseen-domain performance
or native acceptance. The OMNI preset remains inactive pending those checks and the
user's visual approval.
