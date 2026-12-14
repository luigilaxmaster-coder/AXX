"""Capture real Chat controls with the 24 canonical palettes, one browser at a time.

Run from the repository root via python scripts/generate-preset-thumbnails.py.
The isolated profile has no conversations. No UI markup, fonts or backgrounds
are substituted. The native transport stub matches verify-personalization.py.
"""
from __future__ import annotations

from base64 import b64decode
import hashlib
import json
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "1.AXX" / "assets" / "presets" / "v1"
HARNESS = run_path(str(Path(__file__).with_name("verify-personalization.py")))


def capture(page, port):
    errors = HARNESS["load_renderer"](page, port)
    page.evaluate("Axx.companion.openFeature('chat')")
    page.wait_for_selector("#cw-browser #cw-search")
    page.evaluate("document.fonts.ready")
    session = page.context.new_cdp_session(page)
    catalog = page.evaluate("Axx.liveUiBridge.getRecipes()")
    assert len(catalog) == 24
    images = {}
    for recipe in catalog:
        name = recipe["id"]
        target = ROOT / "1.AXX" / recipe["thumbnail"]
        assert target.resolve().parent == OUT and target.name == name + ".webp"
        assert page.evaluate("id => Axx.liveUiBridge.applyRecipe(id)", name)
        page.wait_for_function("""r => Axx.interfaceTheme.value === r.theme &&
            document.body.dataset.uiTheme === r.theme && Axx.icons.getPack() === r.iconPack &&
            document.body.style.getPropertyValue('--surface') === r.background""", arg=recipe)
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        rail = page.locator("#cw-browser").bounding_box()
        search = page.locator("#cw-search").bounding_box()
        assert rail and search and page.locator("#cw-search").input_value() == ""
        # Clip only the heading, real chat tabs and empty search field.
        clip = dict(x=rail["x"], y=rail["y"], width=rail["width"],
                    height=search["y"] + search["height"] - rail["y"] + 8, scale=1)
        image = session.send("Page.captureScreenshot", {"format": "webp", "quality": 94, "clip": clip})
        data = b64decode(image["data"], validate=True)
        assert data[:4] == b'RIFF' and data[8:12] == b'WEBP'
        images[target] = data
    assert len(set(images.values())) == 24 and not errors, errors
    OUT.mkdir(parents=True, exist_ok=True)
    for target, data in images.items():
        target.write_bytes(data)
    return {"surface": "chat", "region": "#cw-browser header through #cw-search",
            "bytes": sum(map(len, images.values())),
            "sha256": {t.name: hashlib.sha256(data).hexdigest() for t, data in images.items()}}


if __name__ == "__main__":
    receipt = HARNESS["run_browser"](capture)
    (HARNESS["OUT"] / "thumbnails.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"{len(receipt['sha256'])} WebP thumbnails, {receipt['bytes']} bytes")
