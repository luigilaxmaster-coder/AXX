# Upstream investigation

Cloned for source inspection outside the app repository under
`C:/Users/luigi/.codex/research/magic-pen-vie/`. These are research checkouts,
not runtime dependencies or installed agent skills. No repository was copied wholesale
into Axx and no model weights were downloaded.

| Repository / inspected commit | Owning sources examined | Application to Axx |
| --- | --- | --- |
| [Teardown](https://github.com/elvarofficial/teardown/tree/a91262ac1109051e014662d42ecb0b7bc1f113b1) | `sims/v8-shared/engine.js`, `kin.js`, `sims/kit/director.js`, `stage3d.js`, build pipeline | Procedural part construction, consistent kinematic state, deterministic camera/teaching direction. Reimplement declaratively; do not execute LLM-authored JS. |
| [TRELLIS](https://github.com/microsoft/TRELLIS/tree/193e0502b5cb3eb5997ec457d5340e95d09b158e) | `trellis/utils/postprocessing_utils.py`, pipeline and setup documentation | Optional external neural assets and multiview/mesh checks. CUDA postprocessing and local inference are not the primary laptop path. |
| [TRELLIS Studio](https://github.com/yoslo59/TRELLIS-Studio/tree/1a5962864a2b995b1e329dc03b607407add25d51) | `normal_glb.py`, `api_contract.py`, finishing/import/export worker layout, dependency license directory | Separate master/derived meshes, validated assets, lineage and PBR handling. Existing Axx GLB/asset/history infrastructure is reused. |
| [Motion Educator](https://github.com/zeative/motion-educator/tree/7ff07ee71d02ebc31ffc128da5a59351c413b1fd) | `kit/engine/stage3d.js`, `kit/tools/storyboard.mjs`, test harness, example storyboard | Storyboard as a construction contract, camera and part focus synchronized with explanation. Axx keeps its existing narration/TTS owner. |
| [Visualize](https://github.com/Aaryan1524/Visualize/tree/e1b4ccfc140869e48277228dd2d20918d5099ccf) | `src/studio/engine-a.ts`, `references/studio-qa.md`, `studio-engines.md`, watch model/tests/claims | Real-render review, separate technical/visual contexts, physics-driven telemetry, appropriate 2D versus 3D representation. Evidence must not be inferred from valid JSON. |
| [TRELLIS.2](https://github.com/microsoft/TRELLIS.2/tree/75fbf0183001ed9876c8dbb35de6b68552ee08bd) | `trellis2/pipelines/trellis2_image_to_3d.py`, model list, hardware and license sections | Optional neural geometry/PBR pipeline. It must remain independent from Axx's procedural renderer and provider routing. |

## Hardware, dependencies and cost

The inspected official TRELLIS instructions require NVIDIA with at least 16 GB memory;
TRELLIS.2 requires at least 24 GB. The local adapter inventory reports Intel Iris Xe,
not a compatible dedicated NVIDIA device. No neural GPU example was run, no CUDA stack
was installed and no inference-performance claim is made for those projects.

Teardown uses Three.js 0.186.1, esbuild and Playwright; Visualize currently declares
Three.js 0.187.0 and Node >=24. Axx ships r162. Their renderer internals and shaders
are not drop-in compatible: adding either complete engine would introduce version,
resource-ownership and security conflicts. Axx's implementation uses its existing
Three.js revision and a closed geometry vocabulary.

Motion Educator's full film pipeline includes FFmpeg, Python/numpy, a browser and
optional paid narration. Axx does not adopt those paid voice services or frame-by-frame
film rendering as its interactive playback engine. Existing TTS and on-demand rendering
remain in use. Language-model generation/review consumes only the configured provider's
authorized quota/budget; no free-cost or low-latency guarantee is inferred.

## Licenses

The inspected repository roots identify MIT licensing for Teardown, Motion Educator,
Visualize and TRELLIS Studio. TRELLIS states MIT for its models and most code but lists
separate submodule terms (including modified FlexiCubes). TRELLIS.2 identifies MIT for
its code/model with separately licensed rendering dependencies such as nvdiffrast and
nvdiffrec. Studio's optional dependencies include DINOv3 terms and noncommercial UniMate
weights, among others. Root MIT licensing does not automatically authorize every model,
dataset, bundled audio sample or optional dependency. None of those assets were integrated.
Existing third-party notices and human authorship remain unchanged.

## Executed evidence

- Visualize: `node --test examples/watch-everyday/model.test.mjs examples/watch-everyday/claims.test.mjs`
  passed 16 tests, including planted kinematic/collision faults. These certify that
  upstream example, not Axx generation.
- Motion Educator: `node kit/tools/storyboard.mjs examples/why-seasons`
  produced 19 shots / 48 frames, zero errors and seven warnings (missing template,
  model-reference and camera detail). Warnings were retained.
- Teardown: isolated `npm ci --ignore-scripts --no-audit --no-fund`, then
  `node sims/build.mjs v8-live` produced the bundled 806 KB live example. Browser
  execution/visual inspection of that upstream bundle remains separate from the build.
- TRELLIS/TRELLIS.2 neural examples were not executed because the documented GPU
  requirement is unmet. Studio's CUDA/optional-model workers were not installed.

These findings motivated selective original implementation rather than complete-engine
integration. Research checkouts are not evidence that the new Axx feature is delivered.
