"""Instrumented 9-Artifact Magic Pen 3D WebGL Reproduction (Incremento 09).

Runs the exact 11-step Magic Pen 3D lifecycle across 9 geometric fixtures in a
real Chromium/WebGL context loading 1.AXX/scripts/spatial-scene.js (Three.js r162),
Axx.graphics, and Axx.performance. Records real Three.js memory counters, JS heap,
liveScenes, and visual verification screenshots without spending AI credits.
"""
from __future__ import annotations

import functools
import http.server
import json
from pathlib import Path
import socketserver
import threading
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "build/omnis/increment-09"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SHAPES = [
    "piston", "connecting_rod", "crankshaft", "engine_cylinder",
    "gear", "coil", "heatsink", "flange", "dna_helix",
]
MATERIALS = ["metal_brushed", "metal_polished", "metal_anodized", "glass", "ceramic", "emissive", "plastic", "paint", "metal_brushed"]
COLORS = ["#78b8ff", "#d8e4f2", "#9274ff", "#4de1c1", "#ff9b54", "#66d9ef", "#a6e22e", "#f92672", "#e6db74"]


def _start_static_server(directory: Path):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def main() -> int:
    httpd, port = _start_static_server(ROOT / "1.AXX")
    url = f"http://127.0.0.1:{port}/"
    console_errors: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--enable-webgl",
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-unsafe-swiftshader",
                    "--enable-precise-memory-info",
                ],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: console_errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

            page.set_content("""<!doctype html><html><head><meta charset="utf-8"><style>
                body { margin: 0; background: #0b101b; color: #fff; font-family: sans-serif; }
                #stage { width: 960px; height: 640px; position: relative; }
            </style></head><body><div id="stage"></div></body></html>""")
            page.goto(url + "MANUAL.html", wait_until="domcontentloaded")
            page.evaluate("""() => {
                document.body.innerHTML = '<div id="stage" style="width:960px;height:640px;position:relative;background:#0b101b;"></div>';
            }""")
            page.add_script_tag(url=url + "scripts/graphics-resource-manager.js")
            page.add_script_tag(url=url + "scripts/adaptive-performance-engine.js")

            # Run 9-artifact full 11-step cycle in real Three.js r162
            results = []
            for idx, shape in enumerate(SHAPES):
                mat = MATERIALS[idx % len(MATERIALS)]
                color = COLORS[idx % len(COLORS)]
                res = page.evaluate("""async ({url, idx, shape, mat, color}) => {
                    const mod = await import(url + 'scripts/spatial-scene.js');
                    const host = document.getElementById('stage');
                    host.innerHTML = '';
                    const baseScene = {
                        objects: [
                            { id: 'part_a', label: shape + ' principal', shape, size: [1.4, 1.8, 1.4], position: [0, 0, 0], color, material: mat },
                            { id: 'part_b', label: 'Soporte ' + (idx + 1), shape: 'box', size: [1.8, 0.35, 1.8], position: [0, -1.2, 0], color: '#24344a', material: 'metal_anodized' },
                        ],
                        arrows: [{ from: 'part_a', to: 'part_b' }],
                    };
                    // 1-2. Generate & open 3D scene
                    const scene = mod.mountScene(host, baseScene, { reducedMotion: false });
                    const afterMount = scene.getResourceStats();
                    // 3-5. Modify object, change material, manipulate geometry (explode, focus, section)
                    const modScene = {
                        objects: [
                            { id: 'part_a', label: shape + ' actualizado', shape, size: [1.5, 1.9, 1.5], position: [0, 0.1, 0], color: '#4de1c1', material: 'metal_polished' },
                            { id: 'part_b', label: 'Soporte ' + (idx + 1), shape: 'cylinder', size: [1.6, 0.4, 1.6], position: [0, -1.25, 0], color: '#78b8ff', material: 'glass' },
                            { id: 'part_c', label: 'Aro auxiliar', shape: 'flange', size: [1.1, 0.25, 1.1], position: [0, 1.1, 0], color: '#9274ff', material: 'emissive' },
                        ],
                        arrows: [{ from: 'part_a', to: 'part_b' }],
                    };
                    scene.update(modScene);
                    scene.setExploded(true);
                    scene.focus(['part_a']);
                    scene.setSection('y', 0.25);
                    // 6. Generate annotations & illustrative motion
                    scene.setGuide({ targets: ['part_a'], callouts: { part_a: 'Inspección Inc 09' } });
                    scene.animateObject('part_a', { kind: 'rotate', axis: 'y', speed: 1.2 });
                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                    // 7. Export snapshot
                    const snap = scene.snapshot({ maxWidth: 640, maxHeight: 400 });
                    const qa = scene.qa();
                    const duringPeak = scene.getResourceStats();
                    // Wait 1 frame before capture if first or last
                    window.__lastScene = scene;
                    window.__lastMod = mod;
                    const heapMb = performance.memory ? +(performance.memory.usedJSHeapSize / 1048576).toFixed(2) : null;
                    return {
                        artifact: idx + 1,
                        shape,
                        qa,
                        snapshot_bytes: snap.length,
                        afterMount,
                        duringPeak,
                        heapMb,
                        gfx: window.Axx.graphics.getTelemetry(),
                        perf: window.Axx.performance.getStatus(),
                    };
                }""", {"url": url, "idx": idx, "shape": shape, "mat": mat, "color": color})

                if idx in (0, len(SHAPES) - 1):
                    page.screenshot(path=str(OUT_DIR / f"magic-pen-3d-artifact-{idx + 1}.png"))

                # 8. Close/dispose scene and verify zero leaked scenes/owners
                after_dispose = page.evaluate("""() => {
                    window.__lastScene.dispose();
                    window.__lastScene = null;
                    window.Axx.graphics.evictStaleCache(0);
                    return {
                        liveScenes: window.__lastMod.liveScenes(),
                        gfx: window.Axx.graphics.getTelemetry(),
                        heapMb: performance.memory ? +(performance.memory.usedJSHeapSize / 1048576).toFixed(2) : null,
                    };
                }""")
                res["afterDispose"] = after_dispose
                results.append(res)

            browser.close()
    finally:
        httpd.shutdown()

    final_live_scenes = results[-1]["afterDispose"]["liveScenes"]
    final_live_owners = results[-1]["afterDispose"]["gfx"]["liveOwners"]
    final_live_resources = results[-1]["afterDispose"]["gfx"]["liveResources"]
    heaps = [r["afterDispose"]["heapMb"] for r in results if r["afterDispose"]["heapMb"] is not None]
    all_qa_ok = all(r["qa"]["webgl"] and r["qa"]["finite"] and r["snapshot_bytes"] > 1000 for r in results)

    summary = {
        "result": "PASS_NATIVE_WEBGL_9_ARTIFACT_REPRO" if (all_qa_ok and final_live_scenes == 0 and final_live_owners == 0 and not console_errors) else "FAIL_REPRO",
        "artifacts_tested": len(results),
        "all_webgl_qa_ok": all_qa_ok,
        "console_errors": console_errors,
        "final_live_scenes": final_live_scenes,
        "final_live_owners": final_live_owners,
        "final_live_resources": final_live_resources,
        "js_heap_mb_series": heaps,
        "js_heap_start_mb": heaps[0] if heaps else None,
        "js_heap_end_mb": heaps[-1] if heaps else None,
        "js_heap_delta_mb": round(heaps[-1] - heaps[0], 2) if len(heaps) >= 2 else None,
        "screenshots": [
            str(OUT_DIR / "magic-pen-3d-artifact-1.png"),
            str(OUT_DIR / "magic-pen-3d-artifact-9.png"),
        ],
        "artifacts": results,
    }
    out_file = OUT_DIR / "magic-pen-3d-9-artifact-repro.json"
    out_file.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "artifacts"}, indent=2, ensure_ascii=False))
    return 0 if summary["result"].startswith("PASS_") else 1


if __name__ == "__main__":
    raise SystemExit(main())
