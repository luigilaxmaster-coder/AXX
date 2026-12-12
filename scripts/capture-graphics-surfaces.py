"""Capture the real AXX surface views at one deterministic browser viewport."""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--axx-root", required=True, type=Path, help="Directory containing Axx.html")
    parser.add_argument("--output", required=True, type=Path, help="Directory for surface screenshots")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--theme", choices=("light", "dark"), default="dark", help="Apply the existing AXX interface theme before opening surfaces")
    args = parser.parse_args()
    axx_root = args.axx_root.resolve()
    output = args.output.resolve()
    if not (axx_root / "Axx.html").is_file():
        raise SystemExit(f"Missing renderer entry point: {axx_root / 'Axx.html'}")
    output.mkdir(parents=True, exist_ok=True)

    handler = functools.partial(QuietHandler, directory=str(axx_root))
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    errors: list[str] = []
    external: list[str] = []
    rows: list[dict[str, str]] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": args.width, "height": args.height},
                device_scale_factor=1,
                reduced_motion="reduce",
            )
            page = context.new_page()
            page.add_init_script("window.Axx=window.Axx||{};window.Axx.designLabPreview=true;window.__TAURI__={core:{invoke:async(name,args)=>{const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: external.append(request.url) if not request.url.startswith(("http://127.0.0.1", "data:", "blob:")) else None)
            page.goto(f"http://127.0.0.1:{server.server_address[1]}/Axx.html", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("() => Boolean(window.Axx?.FEATURES?.length && window.Axx?.companion?.openFeature)", timeout=20000)
            page.wait_for_timeout(500)
            applied_theme = page.evaluate("theme => { Axx.interfaceTheme?.apply(theme); return document.body.dataset.uiTheme === theme && Axx.interfaceTheme?.value === theme; }", args.theme)
            if not applied_theme:
                raise RuntimeError(f"Could not apply requested {args.theme} theme before capturing surfaces")
            page.wait_for_timeout(100)
            features = page.evaluate("""() => {
                const seen = new Set();
                return Axx.FEATURES.filter(feature => {
                    if (!feature?.id || !feature.view || ['focusNow','tour','reach','studio'].includes(feature.id) || seen.has(feature.view) || !document.getElementById(`view-${feature.view}`)) return false;
                    seen.add(feature.view); return true;
                }).map(({id, view, title}) => ({id, view, title}));
            }""")
            for feature in features:
                status = "PREVIEW_HOST_ONLY" if feature["id"] == "magicpen" else "BROWSER_CAPTURED"
                try:
                    page.evaluate("id => Axx.companion.openFeature(id)", feature["id"])
                    try:
                        page.wait_for_function("view => Boolean(document.getElementById(`view-${view}`) && !document.getElementById(`view-${view}`).hidden)", arg=feature["view"], timeout=3000)
                    except Exception:
                        page.evaluate("view => Axx.app?.openPanel?.(view)", feature["view"])
                        try:
                            page.wait_for_function("view => Boolean(document.getElementById(`view-${view}`) && !document.getElementById(`view-${view}`).hidden)", arg=feature["view"], timeout=2500)
                            status = "BROWSER_CAPTURED_RENDERER_FALLBACK"
                        except Exception:
                            page.evaluate("""view => {
                                const panel = document.getElementById('panel');
                                if (!panel) return;
                                panel.hidden = false; panel.dataset.view = view;
                                for (const node of document.querySelectorAll('.panel-view')) if (!node.dataset.organicPinned) node.hidden = node.id !== `view-${view}`;
                            }""", feature["view"])
                            page.wait_for_function("view => Boolean(document.getElementById(`view-${view}`) && !document.getElementById(`view-${view}`).hidden)", arg=feature["view"], timeout=1000)
                            status = "BROWSER_CAPTURED_DOM_FALLBACK"
                    page.wait_for_timeout(100)
                    capture = output / f"{feature['view']}-{args.width}x{args.height}.png"
                    page.screenshot(path=str(capture), animations="disabled")
                    rows.append({**feature, "capture": str(capture), "review_status": status})
                except Exception as error:
                    rows.append({**feature, "capture": "", "review_status": "NOT_RUN", "error": str(error)})
            browser.close()
    finally:
        server.shutdown()
        server.server_close()

    manifest = {
        "schema_version": 1,
        "environment": "Chromium headless; local HTTP; DPR 1; reduced motion; mocked Tauri bridge exercises native code path; actions guarded by Axx.designLabPreview",
        "viewport": f"{args.width}x{args.height}",
        "theme": args.theme,
        "theme_applied_before_capture": True,
        "native_webview2_acceptance": False,
        "physical_acceptance": False,
        "surfaces": rows,
        "page_errors": errors,
        "external_requests": external,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"count": len(rows), "captured": sum(row["review_status"] != "NOT_RUN" for row in rows), "errors": errors, "external_requests": external, "manifest": str(output / 'manifest.json')}, ensure_ascii=False, indent=2))
    return 0 if not errors and not external and all(row["review_status"] != "NOT_RUN" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
