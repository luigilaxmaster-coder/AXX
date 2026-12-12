"""Sample rendered text/background pairs using the existing Companion controls."""
import json
from pathlib import Path

from capture import open_page, sync_playwright


def measure(page, selector):
    return page.locator(selector).first.evaluate(r"""el => {
      const style = getComputedStyle(el);
      function luminance(value) {
        const [r,g,b] = value.match(/[.\d]+/g).map(n => {
          const c = Number(n) / (value.startsWith('color(srgb') ? 1 : 255);
          return c <= .04045 ? c/12.92 : ((c+.055)/1.055)**2.4;
        });
        return .2126*r + .7152*g + .0722*b;
      }
      const bg = luminance(style.backgroundColor), fg = luminance(style.color);
      return {foreground:style.color, background:style.backgroundColor,
        ratio:(Math.max(bg,fg)+.05)/(Math.min(bg,fg)+.05)};
    }""")


if __name__ == '__main__':
    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for theme in ['light', 'dark']:
            page = open_page(browser, theme=theme)
            page.locator('#character-options').click()
            for accent in ['#000000', '#ffffff', '#7955dd', '#ca4040', '#ded126', '#2864df']:
                color = page.locator('#accent-color')
                color.fill(accent)
                color.dispatch_event('change')
                page.wait_for_function("""accent => !document.querySelector('#accent-color').disabled &&
                  getComputedStyle(document.documentElement).getPropertyValue('--mobile-accent').trim() === accent""",
                  arg=accent)
                selector = '.theme-choice button[aria-pressed=true]'
                rows.append(dict(theme=theme, accent=accent, selector=selector, **measure(page,selector)))
            keyboard_accent = page.locator('#accent-color').input_value()
            page.locator('#character-close').click()
            page.locator('[data-pane=pc]').click()
            page.locator('#control-open-pad').click()
            page.locator('[data-control-mode=keyboard]').click()
            for selector in ['#control-keys button:disabled', '#control-acquire', '#control-keys button:enabled', '#control-stop']:
                if selector == '#control-keys button:enabled':
                    page.locator('#control-acquire').click()
                    page.locator('#control-stop').wait_for()
                page.locator(selector).first.wait_for(state='visible')
                rows.append(dict(theme=theme, accent=keyboard_accent, selector=selector, **measure(page,selector)))
            page.context.close()
        browser.close()
    path = Path(__file__).parent / 'after' / 'contrast.json'
    path.write_text(json.dumps(rows,indent=2,allow_nan=False)+'\n', encoding='utf-8')
    print('Samples',len(rows),'minimum',min(r['ratio'] for r in rows))
    if any(r['ratio'] < 4.5 for r in rows):
        raise SystemExit(1)
