/**
 * Bundle pinned quick-liquid@0.2.0 locally for offline WebView2/Tauri usage.
 * Exposes window.QuickLiquid (LiquidGlassEngine, LiquidInteractive, LiquidTabBar,
 * LiquidSwitch, LiquidPopover, LiquidMorphModal, LiquidGroup, LiquidGesture,
 * AnimationScheduler, Spring, MATERIAL_PRESETS, QUALITY_PRESETS, etc.).
 */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { build } = require('esbuild');

const root = path.resolve(__dirname, '..');
const pkg = require('../package.json');
const qlPkgPath = path.join(root, 'node_modules/quick-liquid/package.json');
const qlPkg = JSON.parse(fs.readFileSync(qlPkgPath, 'utf8'));
const expectedVersion = (pkg.dependencies && pkg.dependencies['quick-liquid']) || '0.2.0';
assert.equal(qlPkg.version, expectedVersion, `Expected quick-liquid@${expectedVersion}, got ${qlPkg.version}`);

const vendorDir = path.join(root, '1.AXX/scripts/vendor');
fs.mkdirSync(vendorDir, { recursive: true });

const outfile = path.join(vendorDir, `quick-liquid-${qlPkg.version}.iife.js`);
const entryPath = path.join(root, 'build/quick-liquid-entry.mjs');
fs.mkdirSync(path.dirname(entryPath), { recursive: true });
fs.writeFileSync(
  entryPath,
  "export * from 'quick-liquid';\n",
  'utf8'
);

(async () => {
  await build({
    absWorkingDir: root,
    entryPoints: [entryPath],
    outfile,
    bundle: true,
    format: 'iife',
    globalName: 'QuickLiquid',
    platform: 'browser',
    target: ['chrome110', 'edge110'],
    minify: true,
    legalComments: 'none',
  });
  fs.copyFileSync(
    path.join(root, 'node_modules/quick-liquid/LICENSE'),
    path.join(vendorDir, 'QUICK-LIQUID-LICENSE')
  );
  const stat = fs.statSync(outfile);
  assert(stat.size > 10000, 'quick-liquid bundle unexpectedly small');
  console.log(`Prepared quick-liquid ${qlPkg.version} -> ${path.relative(root, outfile)} (${stat.size} bytes)`);
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
