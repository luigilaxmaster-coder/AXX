/* Serves the film stage plus the *actual* Axx sources. The avatar code is cut from Axx.html at
 * request time, so the films always use the product's own renderer and never a copy of it. */
const fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const film=path.resolve(__dirname,'..'),root=path.resolve(film,'../..');
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.png':'image/png','.jpg':'image/jpeg','.json':'application/json','.wav':'audio/wav','.woff2':'font/woff2','.svg':'image/svg+xml','.webp':'image/webp'};
function avatarSource(){
  const html=fs.readFileSync(path.join(root,'1.AXX/Axx.html'),'utf8');
  const end=html.indexOf('Axx.LiquidRenderer = LiquidRenderer;');
  if(end<0)throw new Error('LiquidRenderer no encontrado en Axx.html');
  const start=html.lastIndexOf('<script',end),open=html.indexOf('>',start)+1;
  const close=html.indexOf('})(Axx || (Axx = {}));',end)+'})(Axx || (Axx = {}));'.length;
  return allForms(html.slice(open,close));
}
/* The WebGL body knows forms 0-11; the product draws 12-23 with its CPU mesh. For the stage, the same parametric
 * formulas (deformShape20/tubeShape20) are written as distance fields, so every form can perform live. */
const FORMS=`
vec3 eje(float u,int id){float q=u*2.*PI;if(id==16)return vec3(.99*sin(q),.60*sin(2.*q),.30*cos(q));if(id==17)return vec3(.59*cos(q*2.),(u-.5)*1.95,.59*sin(q*2.));float r=.68+.21*cos(q*3.);return vec3(r*cos(q*2.),r*sin(q*2.),.33*sin(q*3.));}
float tubo(vec3 p,int id){float best=9.,at=0.;for(int i=0;i<36;i++){float u=float(i)/35.;vec3 w=p-eje(u,id);float d=dot(w,w);if(d<best){best=d;at=u;}}
  for(int i=0;i<3;i++){vec3 c=eje(at,id),e=(eje(at+.002,id)-c)/.002;at+=clamp(dot(p-c,e)/dot(e,e),-.02,.02);if(id==17)at=clamp(at,0.,1.);}return length(p-eje(at,id))-(id==16?.16:id==17?.195:.17);}
float extra(vec3 p,int id){
  if(id==16||id==17||id==18)return length(p)>1.6?length(p)-1.3:tubo(p,id)*.9;
  if(id==12){vec3 q=abs(p)-vec3(.52,.50,.46);return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-.32;}
  if(id==13||id==14||id==19){float k=id==13?.65:id==14?.62:.45;vec3 n=vec3(p.xy/(id==13?vec2(1.04,1.):vec2(1.)),p.z/k);float l=max(length(n),.001),m=length(n.xy)/l,a=atan(n.y,n.x);float r=id==13?.87+.23*cos(3.*a-.3)*m*m:id==14?.82+.23*cos(6.*a)*m*m:.85+.23*cos(5.*a+PI*.5)*m*m;return (l-r)*k*.80;}
  if(id==15){p.x=sqrt(p.x*p.x+.004);p.y-=.02;float d=capsule(p,vec3(0.,-.70,0.),vec3(.34,.10,0.),.17);d=smin(d,ellipsoid(p-vec3(.40,.26,0.),vec3(.49,.49,.43)),.30);d=smin(d,ellipsoid(p-vec3(0.,-.10,0.),vec3(.44,.46,.40)),.22);return d*.85;}
  if(id==20){p.xz=rot(-p.z*.0-p.y*.62)*p.xz;vec3 q=abs(p)-vec3(.46,.66,.42);return (length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.)-.26)*.8;}
  if(id==21)return capsule(p,vec3(0.,-.54,0.),vec3(0.,.54,0.),.61);
  if(id==22){float a=atan(p.y,p.x);a=a<0.?a+2.*PI:a;float u=clamp((a-.64)/(2.*PI-1.28),0.,1.),b=.64+u*(2.*PI-1.28);vec3 c=vec3(cos(b),sin(b),0.)*.73;return (length(p-c)-.36*pow(max(sin(u*PI),.02),.64))*.75;}
  float rr=length(p.xy),a=atan(p.y,p.x);return smax(length(vec3(p.xy/(.92+.065*cos(7.*a)),p.z/.40))-1.,-9.,.1)*.36-.05*cos(rr*10.)*smoothstep(1.,.5,rr)*.5;
}
`;
function allForms(js){
  const put=(a,b)=>{if(js.split(a).length!==2)throw new Error('El avatar cambió: '+a);js=js.replace(a,()=>b);};
  put('uniform float uWeights[12];','uniform float uWeights[24];');put('for(int i=0;i<12;i++){if(uWeights','for(int i=0;i<24;i++){if(uWeights');put('weightUniform = new Float32Array(12)','weightUniform = new Float32Array(24)');
  put('float form(vec3 p,int id){',FORMS+'float form(vec3 p,int id){\n  if(id>11)return extra(p,id);');return js;
}
function start(){
  const server=http.createServer((req,res)=>{
    const url=decodeURIComponent(req.url.split('?')[0]);
    try{
      if(url==='/favicon.ico')return res.end();
      if(url==='/avatar.js'){res.setHeader('Content-Type','text/javascript; charset=utf-8');return res.end(avatarSource());}
      const file=path.normalize(path.join(film,url));
      if(!file.startsWith(film+path.sep)||!fs.statSync(file).isFile())throw new Error('404');
      res.setHeader('Content-Type',types[path.extname(file)]||'application/octet-stream');
      fs.createReadStream(file).pipe(res);
    }catch(e){res.statusCode=404;res.end(String(e.message));}
  });
  return new Promise(r=>server.listen(0,'127.0.0.1',()=>r({server,base:`http://127.0.0.1:${server.address().port}`})));
}
/* Playwright is not a dependency of this repository; use whichever copy the machine has. */
function browserType(){
  for(const id of [process.env.AXX_PLAYWRIGHT,'playwright',path.join(process.env.USERPROFILE||'','.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')])
    if(id)try{return require(id).chromium;}catch{}
  throw new Error('Falta Playwright: define AXX_PLAYWRIGHT con la ruta del paquete.');
}
/* Chrome's own GPU compositing drops WebGL contexts on this GL driver; the page never needs it. The avatar shader only compiles in reasonable time through OpenGL. */
const gl=['--use-angle=gl','--ignore-gpu-blocklist','--disable-gpu-compositing','--disable-gpu-rasterization','--disable-accelerated-2d-canvas','--disable-gpu-watchdog','--disable-domain-blocking-for-3d-apis'];
module.exports={gl,start,root,film,browserType};
