# V10 historical baseline recovery

The V10 artifacts are preserved as a **historical development and regression
reference**, with unresolved defects. They are not an approved professional preset,
not a passed blind evaluation, and not evidence of installed Tauri acceptance.

Recovery source: commit `d8a205775d244a6d0a59cf0377a7639ea21a216c` on
`codex/magic-pen-vie`. The original render reports do not include build-time
compiler hashes. The recovered committed source provides historical context; it
cannot retrospectively certify the exact source used for every render.

## Preserved evidence

The ignored directory `build/magic-pen-universal/baseline-v10/` contains:

- `manifest.json`: original artifact locations, SHA256 byte hashes, sizes, historical
  audits, conversion checks, export coverage, and explicit approval limitations.
- `scene_documents/`: SceneDocument V2 derivatives of the three original plans.
  Each is marked `derived_from_original`, linked to the original plan hash, and
  validated. Original object fields, recipes, instance transforms, materials,
  positions, rotations and other supplied fields are checked for preservation.
  Validator-added defaults are allowed; original fields may not disappear.
- `recipes/`: per-object recipe indices and references to the original master
  plans. These are historical candidates, not approved reusable recipes. No
  parametrization or FeatureGraph dependency history is fabricated.
- `source_snapshot/`: small source copies read directly from the V10 Git commit,
  with Git object IDs and SHA256 hashes. Existing working files are not changed.

Large original PNGs, renderer buffers and GLBs remain in
`build/magic-pen-vie/`; the manifest references and hashes them without copying
them. The primary image referenced by the existing Reference Lock is hashed in
place. Private evidence, source photographs and runtime directories must not be
published with this documentation.

## Recovered results

| Case | Objects / rendered instances | Unique mesh triangles in buffers and GLB | Historical critic | Approval |
| --- | ---: | ---: | ---: | --- |
| Gaming PC V10 | 279 / 1,076 | 229,256 | 70/100 | Critical defects; not approved |
| Excavator V10 | 37 / 87 | 13,064 | 54/100 | Critical defects; not approved |
| Educational heart V10 | 13 / 13 | 5,628 | 39/100 | Critical defects; not approved |

Every original object ID appears in its exported buffers and GLB. Mesh triangle
counts match between the source renderer buffers and GLB index accessors.

The PC's archived `qa.triangles = 460870` is a render counter, which can include
multiple rendering passes. It is not the unique mesh triangle count and must not
become a compulsory geometry budget for other objects. The difference from
229,256 exported triangles does not itself establish lost geometry.

The original timing method measures twenty synchronous `viewer.qa()` calls after
shader warmup in headless Chromium with D3D11 flags. It does not establish
sustained interactive FPS, physical-device latency, GPU identity, native
WebView2 behavior, or acceptance of the installed application.

### Provenance and generalization limits

`scripts/run-v10-master-suite.py` constructs the PC through the specific
`assemble_gaming_pc_v9` builder. It contains full, fixed-layout Python builders
for the excavator and heart. The two associated specification calls request only
titles and subtitles; they do not design those objects' geometry.

These are useful development fixtures and local procedural capability examples.
Their names containing “unseen” do not make them blind, prompt-driven generation
tests. They must not occupy reserved generalization cases for a new universal
engine. The historical visual critiques are retained as evidence of unresolved
defects; no new inference was performed during recovery.

None of the three original plans declares assembly `constraints` or
`connections`. No persisted V10 FeatureGraph was recovered. The excavator has
only one rotation channel for its boom; its pressure parameter is not linked to
the declared channel. The heart has no simulation. These gaps remain visible in
the frozen manifest and must not be inferred as verified mechanisms.

### GLB reopening defect

All three GLBs pass the existing basic binary/position validator. The PC GLB
fails the runtime's stronger `validate_offline_glb` admission with
`GLB accessor budget exceeded`: 1,076 exported meshes use 4,304 accessors, above
the current 4,096 budget. The excavator and heart pass that admission check.

The freeze records the PC reopening failure rather than converting the original
`glb.valid` report into a false end-to-end PASS. Any later admission correction
must retain aggregate value, byte, triangle, hierarchy and external-resource
checks, use separate evidence, and leave the historical artifact intact.

## Reproduce and verify

From the repository root:

```powershell
python scripts/freeze-magic-pen-baseline.py
python scripts/freeze-magic-pen-baseline.py --verify
```

The first command freezes existing evidence once. It does not render, generate
geometry, access provider configuration or credentials, invoke AI, download
assets, install the app, or modify originals. Running it again verifies the
existing manifest without replacing it.

`--verify` checks that all pinned originals, derivatives and source snapshots
still have the frozen bytes and sizes. A missing or changed file fails the
integrity check. Exit code 0 means **evidence integrity only**; the result still
states `FROZEN_NOT_APPROVED` and `quality_approved: false`.

To preserve the baseline, render future versions using new tags and directories.
Do not overwrite `v10-*`, silently refresh hashes, replace the reference image,
or promote the candidate to hide a failed check. If evidence must be moved,
preserve its original hash and record a separately reviewed migration.

## Rollback and later evaluation

The original master plans and GLBs can be reopened as historical assets after
their hashes are checked. Derived SceneDocument files can be inspected or
imported in an isolated workspace; recovery never replaces the installed model,
user state, provider preferences or stable application.

For source comparison, use the frozen V10 source snapshot or inspect the named
Git commit. Do not reset the shared checkout or revert another task's edits to
run a historical comparison. Current and historical compiler runs need separate
receipts identifying their source version and inputs.

An improved runtime may later pass an old artifact that originally failed
reopening. Record that result as a new validation receipt against the same
artifact hash; do not rewrite this historical record. Professional promotion
still requires current geometric, assembly, functional, visual, generalization
and user-approval evidence.
