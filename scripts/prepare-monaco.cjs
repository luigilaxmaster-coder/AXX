/** Build from source so the pinned sanitizer override reaches the shipped editor. */
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const { build } = require('esbuild');
const root = path.resolve(__dirname, '..'), config = require('../package.json');
// Keep the terminal lazy and local in both the development and packaged renderer.
const terminal = path.join(root, '1.AXX/scripts/vendor/xterm');
fs.mkdirSync(terminal, {recursive: true});
for (const name of ['xterm', 'addon-fit']) {
  const dir = path.join(root, 'node_modules/@xterm', name);
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, 'package.json'))).version, config.dependencies['@xterm/' + name]);
  fs.copyFileSync(path.join(dir, 'lib', name + '.mjs'), path.join(terminal, name + '.js'));
  fs.copyFileSync(path.join(dir, 'LICENSE'), path.join(terminal, name + '-LICENSE'));
}
fs.copyFileSync(path.join(root, 'node_modules/@xterm/xterm/css/xterm.css'), path.join(terminal, 'xterm.css'));
const source = path.join(root, 'node_modules/monaco-editor');
const version = config.dependencies['monaco-editor'];
assert.equal(JSON.parse(fs.readFileSync(path.join(source, 'package.json'), 'utf8')).version, version);
assert.equal(require('dompurify').version, config.overrides.dompurify);
const target = path.join(root, '1.AXX/scripts/vendor', 'monaco-' + version + '-esm');
const entry = path.join(root, 'build/monaco-entry.mjs');
// Monaco does not import the npm package: it bundles its own copy under
// vs/base/browser/dompurify. Resolve that module to the pinned override so the
// shipped editor cannot keep a stale sanitizer that the lockfile hides.
const sanitizer = path.join(root, 'node_modules/dompurify/dist/purify.es.mjs');
const vendored = /dompurify\/dompurify\.js$/;
const sanitizerVersion = JSON.parse(fs.readFileSync(path.join(root,'node_modules/dompurify/package.json'),'utf8')).version;
fs.mkdirSync(path.dirname(entry), { recursive: true });
fs.mkdirSync(target, { recursive: true });
// editor.api ships no editor contributions: suggest shows LSP completions, hover shows diagnostic messages.
fs.writeFileSync(entry, "export * from 'monaco-editor/editor/editor.api.js';\nimport 'monaco-editor/basic-languages/monaco.contribution.js';\n"
  + "import 'monaco-editor/editor/contrib/suggest/browser/suggestController.js';\nimport 'monaco-editor/editor/contrib/hover/browser/hoverContribution.js';\n");
(async () => {
  const started = Date.now();
  const result = await build({absWorkingDir:root,entryPoints:{editor:entry,
    'editor.worker':path.join(source,'esm/vs/editor/editor.worker.js')},outdir:target,
    bundle:true,splitting:true,format:'esm',platform:'browser',minify:true,
    loader:{'.ttf':'file'},legalComments:'external',metafile:true,
    plugins:[{name:'pinned-sanitizer',setup(build){
      build.onResolve({filter:vendored},args=>args.kind==='entry-point'?null:{path:sanitizer});
    }}]});
  const inputs = Object.keys(result.metafile.inputs);
  assert(inputs.some(input => input.replace(/\\/g,'/').endsWith('node_modules/dompurify/dist/purify.es.mjs')));
  assert(!inputs.some(input => vendored.test(input)), 'Monaco vendored DOMPurify must not reach the bundle');
  const bundled = fs.readdirSync(target).filter(name => name.endsWith('.js'))
    .map(name => fs.readFileSync(path.join(target,name),'utf8')).join('\n');
  const escaped = config.overrides.dompurify.replace(/\./g,'\\.');
  assert.match(bundled, new RegExp('version="' + escaped + '"'), 'bundle must carry the pinned sanitizer');
  for (const name of fs.readdirSync(target)) {
    const full = path.join(target, name);
    if (!fs.statSync(full).isFile()) continue;
    // esbuild rewrites every output of this build; anything older is stale.
    if (fs.statSync(full).mtimeMs < started && /\.(js|css|ttf|woff2?)(\.LEGAL\.txt)?$/.test(name)) {
      fs.rmSync(full);
    }
  }
  for (const file of fs.readdirSync(target)) {
    assert(!/\.js$/.test(file) || !/version="3\.4\.\d+"/.test(fs.readFileSync(path.join(target,file),'utf8')),
      'stale sanitizer output in ' + file);
  }
  fs.copyFileSync(path.join(source,'LICENSE'),path.join(target,'LICENSE'));
  fs.copyFileSync(path.join(root,'node_modules/dompurify/LICENSE'),path.join(target,'DOMPURIFY-LICENSE'));
  assert(fs.statSync(path.join(target,'editor.js')).size > 0);
  assert(fs.statSync(path.join(target,'editor.worker.js')).size > 0);
  console.log('Prepared Monaco ' + version + ' with DOMPurify ' + config.overrides.dompurify);
})().catch(error => { console.error(error); process.exitCode = 1; });
