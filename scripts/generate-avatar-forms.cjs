/* Renders every Axx form (24) in every palette (9) and finish (3) with the desktop's own renderer (Axx.actAvatar.portrait,
 * the same one the Acts studio uses) into WebP stills for the phone's "Axx · Forma" widget. Nothing is invented: the
 * pixels come from SoftwareRenderer. Usage: node scripts/generate-avatar-forms.cjs [size=200] */
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const root = path.join(__dirname, '..');
const { requirePlaywright, launchChromium } = require(path.join(root, '1.AXX/scripts/test-browser-runtime.cjs'));
const assets = require(path.join(root, '1.AXX/scripts/test-static-assets.cjs'));
const html = fs.readFileSync(path.join(root, '1.AXX/Axx.html'), 'utf8');
const out = path.join(root, 'mobile/android/app/src/main/assets/avatar-forms');
const size = Number(process.argv[2]) || 200;
const FINISHES = { obsidian: 'obsidian', prism: 'iridescent_pearl', smoke: 'velvet_matte' };   // widget finish -> Act material (act-avatar.js FINISH)

(async () => {
  const server = http.createServer((req, res) => {
    const clean = (req.url || '').split('?')[0];
    const file = /^\/scripts\/.*\.(js|css)$/.test(clean) ? assets.scriptPath(clean) : null;
    if (file && fs.existsSync(file)) { res.writeHead(200, { 'Content-Type': file.endsWith('.css') ? 'text/css' : 'application/javascript' }); res.end(fs.readFileSync(file)); return; }
    res.writeHead(200, { 'Content-Type': 'text/html' }); res.end(html);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await launchChromium(requirePlaywright().chromium);
  try {
    const page = await (await browser.newContext({ viewport: { width: 1200, height: 800 }, reducedMotion: 'reduce' })).newPage();
    page.setDefaultTimeout(60000);
    await page.addInitScript(() => { window.__TAURI__ = { core: { invoke: async () => ({}) }, event: { listen: async () => () => {} } }; });
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.waitForFunction(() => window.Axx?.actAvatar?.portrait && Axx.FORMS?.length === 24 && Axx.PALETTES?.length === 9);
    fs.rmSync(out, { recursive: true, force: true });
    fs.mkdirSync(out, { recursive: true });
    let bytes = 0, count = 0;
    for (const [finish, material] of Object.entries(FINISHES)) {
      for (let palette = 0; palette < 9; palette++) {
        for (let form = 0; form < 24; form++) {
          const data = await page.evaluate(async ({ form, palette, material, size }) => {
            const png = await Axx.actAvatar.portrait({ form_id: form, palette_id: palette, material_preset: material }, size);
            if (!png) return null;
            const image = new Image(); image.src = png; await image.decode();
            const canvas = Object.assign(document.createElement('canvas'), { width: size, height: size });
            canvas.getContext('2d').drawImage(image, 0, 0, size, size);
            return canvas.toDataURL('image/webp', 0.8).split(',')[1];
          }, { form, palette, material, size });
          if (!data) throw new Error(`The renderer produced nothing for form ${form}, palette ${palette}, ${finish}`);
          const buffer = Buffer.from(data, 'base64');
          if (buffer.subarray(8, 12).toString() !== 'WEBP') throw new Error('Chromium did not produce WebP');
          fs.writeFileSync(path.join(out, `f${form}-p${palette}-${finish}.webp`), buffer);
          bytes += buffer.length; count++;
        }
      }
    }
    console.log(`${count} stills, ${(bytes / 1048576).toFixed(2)} MB, ${size}px -> ${path.relative(root, out)}`);
  } finally { await browser.close(); server.close(); }
})().catch(error => { console.error(error); process.exit(1); });
