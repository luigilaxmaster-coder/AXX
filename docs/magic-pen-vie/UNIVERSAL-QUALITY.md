# Magic Pen Universal Quality Engine

Status: development candidate on `codex/magic-pen-vie`. This document separates implemented source behavior from provider, rendered, native and user-acceptance evidence.

The December 4 follow-up recovered live Ollama and ChatGPT generation. See [OMNI recovery and evidence](OMNI-RECUPERACION.md). The earlier provider failures below remain as historical evidence.

## Runtime path

The VIE path remains inside `MagicPenService`. It accepts a model-authored PresentationPlan and compiles declared geometry through a bounded local registry. The registry runs trusted builders; model-authored Python, JavaScript, shaders and shell commands are not executed.

`PartFactory` is the adapter between VIE plans, `GeometricSkillRegistry` and `GeometricKnowledgeLibrary`:

1. The model receives a compact catalogue of available skills and a bounded selection of approved recipe metadata.
2. A plan may describe a component using `{ "feature": { "name": "skill_id", "params": { ... } } }`.
3. Validation compiles that feature into selectable procedural scene objects. Invalid skill names, extra feature keys and invalid parameters fail closed.
4. Validated recipe inputs are saved as candidates. They do not become approved knowledge automatically.
5. The completed V1.1 plan receives a checksummed quality receipt bound to the entire plan and scene revision. The reference to its SceneDocument V2 revision is also sealed.

The current registry has 17 bounded skills. It is a reusable operator set, not a library of finished computer, vehicle, building or anatomy layouts. The existing V10 gaming-PC benchmark remains a regression baseline; it does not establish generalization.

## Knowledge and review boundary

The disk-backed knowledge library separates `candidate`, `approved` and `rejected` recipes, retains versions and supports bounded listing. Search supplies approved recipes only. Promotion requires evidence for the exact recipe and render/export hashes, at least two parameter variations, at least two generalization cases, a verified export round trip, no critical defects, and an explicit human visual approval. A recipe cannot approve itself by passing unit tests.

The Magic Pen panel now includes a lightweight, collapsible library browser with local search, state filters, bounded pagination and expandable metadata. It renders all remote fields as text. It does not claim to preview a recipe as a 3D mesh or allow candidates to be promoted from this panel.

The authenticated API exposes:

- `GET /axx-api/pen/skills` — executable geometric skill catalogue.
- `GET /axx-api/pen/recipes?state=&offset=&limit=` — bounded recipe-library page.

The library panel reads these routes and keeps the established desktop interface around it.

## Quality receipt

`backend/spatial/quality_floor.py` reports `PASS`, `FAIL`, `PARTIAL`, `UNKNOWN` or `NOT_APPLICABLE` for evidence gates G0–G10. `UNKNOWN` never counts as a pass. The gates cover reference grounding, semantic component coverage, geometry, component detail, assembly, materials/rendering, visual review, function, explanation, scoped edits/export and measured runtime performance. Legacy aliases remain for old reports.

Receipts are valid only for the exact canonical plan hash and scene revision. Editing geometry or narration invalidates the receipt. A structurally valid plan or exported GLB is not a professional-quality approval.

## Evidence recorded in this checkout

- Python compilation passed for the touched runtime, server, geometry and test modules.
- `python -m unittest backend.tests.test_part_factory_integration backend.tests.test_universal_quality_engine backend.tests.test_visual_intelligence` passed 21 tests.
- `python -m unittest backend.tests.test_magic_pen_omni_runtime backend.tests.test_part_factory_integration backend.tests.test_universal_quality_engine backend.tests.test_visual_intelligence backend.tests.test_magic_pen_http` passed 27 tests, including a loopback HTTP test for the bounded skills and recipe routes. The mocked VIE integration invokes `MagicPenService.start()`, compiles a `fastener_field` into two selectable procedural objects, persists one unapproved recipe candidate, and verifies a revision-bound receipt. This proves the local runtime contract only; it is not a real model generation.
- The expanded regression command across Magic Pen, VIE, presentation plans, geometry pipeline and HTTP passed 106 tests.
- JavaScript syntax checks passed for `magic-pen.js` and the Magic Pen browser regression script. The browser regression could not run because the checkout has no resolvable `playwright` package.
- The desktop visual-change review and blocked browser/native scope are recorded in [`OMNI-LIBRARY-UI-REVIEW.md`](OMNI-LIBRARY-UI-REVIEW.md).
- `python scripts/validate_companion.py --output build/companion-validation.json` returned `FAIL`: contract, renderer build and 119 backend tests passed; the browser stage failed (missing Playwright Chromium executable and synchronous Playwright calls rejected inside an asyncio loop). The receipt is not a release authorization.
- Two real image-generation attempts used the authenticated `@codex` / `gpt-6.1-sol` subscription route with paid fallback disabled. The first did not return a terminal response within 255 seconds; the second used a shorter single-stage prompt and was cancelled after 250 seconds. Neither returned usage, a plan or a receipt. Their evidence is `build/magic-pen-vie/omni-pc/codex-subscription-generation.json` (`unknown`) and `build/magic-pen-vie/omni-pc/codex-subscription-generation-retry.json` (`cancelled`). The subscription did not report its usage; no API-billed fallback was enabled.
- No successful real-provider generation, Magic Pen render, multiview visual inspection, native WebView2 performance measurement or human visual acceptance is recorded.

The preset `MAGIC PEN — OMNI PROFESSIONAL` is a candidate. It remains inactive pending real authorized model generations, unseen-domain testing, render/export evidence, native acceptance and the user's approval.

## Acceptance still required

Use the same runtime with user-provided references and requests across representative domains: mechanical (boxer motor or differential), industrial (excavator or espresso machine), organic (kidney), architectural (building), plus optical/precision (DSLR or watch) and aerodynamic (turbofan). Record the exact source hash, provider/model, usage, generated plan, scene revision, real captures, multiview review, export round trip, runtime measurements and defects. Do not call a static fixture or upstream repository render an AXX generation.

The read-only provider probe found an authenticated Codex subscription and image-capable model catalogue, but inference was unverified. Both image requests stalled without a terminal result, including the shorter single-stage attempt. The local cost ledger reported zero remaining under its configured cap; no Ollama, Claude or API-billed fallback was used. Reconcile the AXX Connect subscription/runtime before another attempt.
