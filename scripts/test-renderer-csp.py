"""HTTP renderer CSP contract; mock IPC/OS/network, real bundled JS and workers.

Run: python scripts/test-renderer-csp.py --output build/renderer-csp.json
Prepare existing dependencies/assets first: node scripts/prepare-monaco.cjs
This emulates Tauri inline hashes; it does not establish native WebView2 acceptance.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import threading
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / '1.AXX'


class InlineScripts(HTMLParser):
    """Hash executable inline text without treating JS strings as HTML attributes."""
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.inline = False
        self.text: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            attributes = dict(attrs)
            self.inline = 'src' not in attributes and attributes.get('type', '') in (
                '', 'module', 'text/javascript', 'application/javascript')
            self.text = []

    def handle_data(self, data):
        if self.inline:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.inline:
            self.scripts.append(''.join(self.text))
            self.inline = False


def csp_header(policy: dict, html: str | None = None) -> str:
    effective = dict(policy)
    if html is not None:
        parser = InlineScripts()
        parser.feed(html.replace('\r\n', '\n').replace('\r', '\n'))
        hashes = ["'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'"
                  for s in parser.scripts]
        effective['script-src'] += ' ' + ' '.join(hashes)
    return '; '.join(f'{key} {value}' for key, value in effective.items())


IPC_MOCK = r"""(() => {
  window.__cspViolations = []; window.__ipcCalls = [];
  document.addEventListener('securitypolicyviolation', e => __cspViolations.push({
    directive:e.effectiveDirective, blocked:e.blockedURI, disposition:e.disposition}));
  const backend = path => {
    const value={profiles:[],projects:[],flags:[],providers:[],models:[],commands:[],
      operations:[],capabilities:[],groups:[],spaces:[],agents:[],acts:[],teams:[],
      conversations:[],items:[],events:[],entries:[],sources:{},grants:[],sessions:[],
      connected:false,authenticated:false,enabled:false,available:false};
    if(path.includes('/evolution/flags')) value.flags=[{flag_id:'code_studio_v1',enabled:true}];
    return value;
  };
  window.__TAURI__={core:{invoke:async(name,args={})=>{
    __ipcCalls.push({name,path:args.path||null});
    if(name==='backend_request') return backend(args.path||'');
    if(name==='native_status') return {native:true,backendReady:true,alwaysOnTop:true,
      autostart:false,timer:null,shortcut:'Ctrl+Alt+Space'};
    if(name==='notch_monitors') return [{id:'D1',primary:true,scaleFactor:1,
      workX:0,workY:0,workWidth:1440,workHeight:900}];
    if(name==='desktop_layout') return {...args,screenX:0,screenY:0,width:1440,height:900,
      anchorX:720,anchorY:0,scaleFactor:1,workX:0,workY:0,workWidth:1440,workHeight:900,
      displayId:'D1',ready:true};
    if(name==='hit_map') return {accepted:true,epoch:args.map?.epoch||0,revision:args.map?.revision||0};
    return {};
  }},event:{listen:async()=>()=>{}}};
})();"""

# Both helpers are served as ordinary same-origin external scripts. Negative
# payloads execute via the document, never DevTools evaluate/add_script_tag.
POSITIVE = r"""addEventListener('load',()=>{
 const button=document.createElement('button');button.id='csp-positive';button.textContent='CSP checks';
 button.style.cssText='position:fixed;inset:0 auto auto 0;z-index:2147483647';document.body.append(button);
 const output=document.createElement('pre');output.id='csp-result';document.body.append(output);
 button.onclick=async()=>{const checks={};try{
  checks.app=Boolean(Axx.app?.renderer && Axx.notch && Axx.resident?.firstFrame);
  checks.quickLiquid=typeof AxxQuickLiquid?.LiquidGlassEngine==='function';
  const widgets=Axx.agentWidgets.controls();widgets.id='csp-widgets';document.body.append(widgets);
  checks.widgets=widgets.querySelectorAll('input,select,button').length>5;
  Axx.app.toggleDiagnosticOverlay(true);
  const close=document.querySelector('[data-diagnostic-close]');
  if(!close)throw Error('Diagnostic close must use data-diagnostic-close and a listener');
  close.click();checks.diagnostic=true;
  const {prepareGeometry}=await import('/scripts/magic-pen/geometry-client.js');
  const mesh=await prepareGeometry({profile:'light',objects:[{id:'csp-mesh',shape:'procedural',
    size:[1,1,1],geometry:{op:'mesh',vertices:[[0,0,0],[1,0,0],[0,1,0]],faces:[[0,1,2]]}}]});
  checks.geometryWorker=mesh.get('csp-mesh')?.positions.length===9;
  const audio=new OfflineAudioContext(1,128,48000);
  await audio.audioWorklet.addModule('/scripts/live/pcm-worklet.js');checks.audioWorklet=true;
  const bytes=new Uint8Array(46),view=new DataView(bytes.buffer);
  for(const [offset,text] of [[0,'RIFF'],[8,'WAVE'],[12,'fmt '],[36,'data']])
    for(let i=0;i<text.length;i++)bytes[offset+i]=text.charCodeAt(i);
  view.setUint32(4,38,true);view.setUint32(16,16,true);view.setUint16(20,1,true);
  view.setUint16(22,1,true);view.setUint32(24,8000,true);view.setUint32(28,16000,true);
  view.setUint16(32,2,true);view.setUint16(34,16,true);view.setUint32(40,2,true);
  const url=URL.createObjectURL(new Blob([bytes],{type:'audio/wav'})),media=new Audio();
  await new Promise((resolve,reject)=>{media.onloadedmetadata=resolve;media.onerror=()=>reject(Error('Blob audio blocked'));media.src=url;});
  URL.revokeObjectURL(url);checks.blobMedia=true;
  Axx.companion.openFeature('codestudio');
  for(let i=0;i<150&&!Axx.codeStudio.editor;i++)await new Promise(r=>setTimeout(r,100));
  const editor=Axx.codeStudio.editor;if(!editor)throw Error('Real Monaco editor did not load');
  editor.getModel().setValue('const csp = 1;');checks.monaco=editor.getValue()==='const csp = 1;';
  const worker=MonacoEnvironment.getWorker();
  await new Promise((resolve,reject)=>{worker.onerror=e=>reject(Error(e.message));setTimeout(resolve,500);});
  worker.terminate();checks.monacoWorker=true;
  const response=await fetch('http://127.0.0.1:11434/api/tags');
  checks.legacyIpv4=(await response.json()).models.length===0;
  // Exercise the production legacy client through inert IPC. No model request
  // leaves this page; the raw IPv6 renderer fetch remains blocked below.
  const previous=Axx.backendRequest, calls=[];
  try {
    Axx.backendRequest=async(method,path,body)=>{
      calls.push({method,path,body});
      if(path==='/axx-api/providers/discover')return {models:['csp-fixture']};
      if(path==='/axx-api/prompts/compose')return {version:'fixture',text:'Fixture instructions',mode:'content'};
      if(path==='/axx-api/chat')return {choices:[{message:{content:'Fixture answer'},finish_reason:'stop'}]};
      return previous(method,path,body);
    };
    for(const kind of ['ollama','compat']) {
      const prefs={provider:kind,endpoint:'http://[::1]:11434',model:'csp-fixture',selection_mode:'manual'};
      const original=JSON.stringify(prefs), brain=new Axx.BrainClient(), controller=new AbortController();
      await brain.connect(prefs,controller.signal);
      const answer=await brain.chat(prefs,[{role:'user',content:'Fixture only'}],controller.signal,()=>{});
      const request=calls.find(c=>c.path==='/axx-api/chat'&&c.body.legacy_local.kind===kind);
      checks['legacyIpv6Ipc_'+kind]=answer.text==='Fixture answer'&&JSON.stringify(prefs)===original
        &&calls.some(c=>c.path==='/axx-api/providers/discover'&&c.body.legacy_local.base_url===prefs.endpoint)
        &&request.body.legacy_local.kind===kind&&request.body.legacy_local.base_url===prefs.endpoint
        &&request.body.allow_fallback===false&&request.body.selection_mode==='manual'
        &&!calls.some(c=>c.path==='/axx-api/providers/save');
    }
  } finally {Axx.backendRequest=previous;}
  checks.ok=Object.values(checks).every(v=>v===true);
 }catch(e){checks.ok=false;checks.error=String(e.stack||e);}
 output.textContent=JSON.stringify(checks);output.dataset.done='true';};
});"""

NEGATIVE = r"""addEventListener('load',()=>{
 const button=document.createElement('button');button.id='csp-negative';button.textContent='Negative CSP';document.body.append(button);
 const output=document.createElement('pre');output.id='csp-result';document.body.append(output);
 button.onclick=async()=>{const checks={};
  const inline=document.createElement('script');inline.textContent='window.__injectedInline=true';document.body.append(inline);
  const image=document.createElement('img');image.setAttribute('onerror','window.__injectedHandler=true');image.src='/__csp__/missing.png';document.body.append(image);
  try{new Function('window.__injectedFunction=true')();}catch(e){checks.functionBlocked=e instanceof EvalError;}
  const remote=document.createElement('script');remote.src='https://blocked.invalid/probe.js';document.body.append(remote);
  const url=URL.createObjectURL(new Blob(['postMessage("escaped")'],{type:'text/javascript'}));
  checks.blobWorkerBlocked=await new Promise(resolve=>{try{const w=new Worker(url);w.onmessage=()=>{w.terminate();resolve(false)};w.onerror=e=>{e.preventDefault();w.terminate();resolve(true)};setTimeout(()=>{w.terminate();resolve(false)},1500)}catch(e){resolve(true)}});
  URL.revokeObjectURL(url);
  try{await fetch('http://[::1]:11434/api/tags');checks.legacyIpv6Blocked=false;}catch{checks.legacyIpv6Blocked=true;}
  await new Promise(r=>setTimeout(r,250));
  checks.inlineBlocked=window.__injectedInline!==true;checks.handlerBlocked=window.__injectedHandler!==true;
  checks.remoteBlocked=window.__injectedRemote!==true;
  checks.ok=Object.values(checks).every(v=>v===true);output.textContent=JSON.stringify(checks);output.dataset.done='true';
 };
});"""


def run(output: Path) -> int:
    receipt = {'result': 'FAIL', 'scope': 'HTTP Chromium CSP emulation',
               'native_webview2': 'PENDING', 'legacy_ipv6': 'BROWSER_FIXTURE: native IPC path; raw renderer fetch blocked',
               'positive': {}, 'negative': {}, 'violations': {}, 'requests': [], 'errors': []}
    config_file = ROOT / 'src-tauri/tauri.conf.json'
    config = json.loads(config_file.read_text('utf-8'))
    receipt['source_sha256'] = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                                for path in (config_file, ASSETS / 'Axx.html', Path(__file__))}
    policy = config['app']['security']['csp']
    assert config['app']['withGlobalTauri'] is True
    assert isinstance(policy, dict) and "'unsafe-eval'" not in ' '.join(policy.values())
    assert "'unsafe-inline'" not in policy['script-src'] and policy['script-src-attr'] == "'none'"
    assert not any(source in policy['connect-src'].split() for source in ('http:', 'https:', '*'))
    version = json.loads((ROOT / 'package.json').read_text('utf-8'))['dependencies']['monaco-editor']
    for asset in ('editor.js', 'editor.worker.js', 'editor.css'):
        assert (ASSETS / f'scripts/vendor/monaco-{version}-esm' / asset).is_file(), f'Missing real Monaco {asset}'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            pathname = unquote(urlsplit(self.path).path)
            if pathname == '/__csp__/positive.js':
                content, mime = POSITIVE.encode(), 'application/javascript'
            elif pathname == '/__csp__/negative.js':
                content, mime = NEGATIVE.encode(), 'application/javascript'
            elif pathname == '/__csp__/negative.html':
                content = b'<!doctype html><meta charset="utf-8"><script src="/__csp__/negative.js"></script>'
                mime = 'text/html'
            else:
                file = (ASSETS / (pathname.lstrip('/') or 'Axx.html')).resolve()
                if not file.is_relative_to(ASSETS.resolve()) or not file.is_file():
                    self.send_error(404)
                    return
                content = file.read_bytes()
                mime = {'.js': 'application/javascript', '.mjs': 'application/javascript',
                        '.css': 'text/css', '.html': 'text/html', '.ttf': 'font/ttf',
                        '.woff2': 'font/woff2'}.get(file.suffix, mimetypes.guess_type(str(file))[0] or 'application/octet-stream')
                if file.name == 'Axx.html':
                    content += b'\n<script src="/__csp__/positive.js"></script>'
            receipt['requests'].append(pathname)
            self.send_response(200)
            self.send_header('Content-Type', mime + ('; charset=utf-8' if mime.startswith('text/') or mime == 'application/javascript' else ''))
            self.send_header('Content-Security-Policy', csp_header(policy, content.decode('utf-8') if mime == 'text/html' else None))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(content)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        with sync_playwright() as pw:
            options = {'headless': True}
            if os.environ.get('AXX_TEST_CHROMIUM'):
                options['executable_path'] = os.environ['AXX_TEST_CHROMIUM']
            browser = pw.chromium.launch(**options)
            receipt['chromium_version'] = browser.version
            try:
                context = browser.new_context(viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
                def route(request):
                    url = request.request.url
                    if url.startswith(origin + '/'):
                        request.continue_()
                    elif url == 'http://127.0.0.1:11434/api/tags':
                        request.fulfill(status=200, content_type='application/json', body='{"models":[]}', headers={'Access-Control-Allow-Origin': origin})
                    else:
                        receipt.setdefault('blocked_external', []).append(url)
                        request.abort()
                context.route('**/*', route)
                context.add_init_script(IPC_MOCK)
                page = context.new_page()
                page.on('pageerror', lambda e: receipt['errors'].append(str(e)))
                page.goto(origin + '/Axx.html', wait_until='load')
                page.wait_for_function('Boolean(window.Axx?.app?.renderer && window.Axx?.notch && window.Axx?.codeStudio && window.Axx?.resident?.firstFrame)')
                page.locator('#csp-positive').click(force=True)
                page.locator('#csp-result[data-done="true"]').wait_for(timeout=35000)
                receipt['positive'] = json.loads(page.locator('#csp-result').text_content())
                receipt['violations']['positive'] = page.evaluate('window.__cspViolations')
                assert receipt['positive'].get('ok'), receipt['positive']
                assert not receipt['violations']['positive'], receipt['violations']['positive']
                assert not receipt['errors'], receipt['errors']
                assert any(f'/monaco-{version}-esm/editor.worker.js' in u for u in receipt['requests'])
                page.goto(origin + '/__csp__/negative.html', wait_until='load')
                page.locator('#csp-negative').click()
                page.locator('#csp-result[data-done="true"]').wait_for(timeout=10000)
                receipt['negative'] = json.loads(page.locator('#csp-result').text_content())
                receipt['violations']['negative'] = page.evaluate('window.__cspViolations')
                assert receipt['negative'].get('ok'), receipt['negative']
                directives = {v['directive'] for v in receipt['violations']['negative']}
                assert {'script-src-elem', 'script-src-attr', 'script-src', 'worker-src', 'connect-src'} <= directives, directives
                assert not receipt.get('blocked_external'), receipt.get('blocked_external')
                receipt['result'] = 'PASS'
            finally:
                browser.close()
    except Exception as error:
        receipt['failure'] = f'{type(error).__name__}: {error}'
    finally:
        server.shutdown()
        server.server_close()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'receipt': str(output), 'native': 'PENDING',
                      'legacy_ipv6': receipt['legacy_ipv6'], 'failure': receipt.get('failure')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/renderer-csp.json')
    raise SystemExit(run(parser.parse_args().output))
