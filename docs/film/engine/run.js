/* Boots one film and exposes stage.seek/stage.shot. Simulation always advances at 60 fps from zero, so any frame,
 * still or parallel segment is identical to the same frame of a full render. */
window.boot=async(id,data)=>{
  // The avatar asks for antialiasing, which this offline GL path does not offer.
  const get=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(k,a){return get.call(this,k,a&&k==='webgl2'?{...a,antialias:false}:a)};
  const C=new Cine.Cine(document.getElementById('out')),shared=new Axx.LiquidRenderer(document.getElementById('body'),{...Axx.DEFAULT_SETTINGS,quality:'high',scale:1});
  const film=(await import('/films/'+id+'.js')).default,ctx={C,data,actor:o=>new Cine.Actor(C,shared,o)};
  await document.fonts.ready;const F=await film(ctx),actors=()=>Object.values(F.actors||{});let n=0;const cues=[...(F.cues||[])].sort((a,b)=>a[0]-b[0]);let q=0;
  const energy=t=>data.env?data.env[Math.round(t*60)]||0:0;
  const step=()=>{const t=n/60;while(q<cues.length&&cues[q][0]<=t+1e-6)cues[q++][1]();F.act?.(t,energy(t));for(const a of actors())a.step(1/60);n++;};
  // Subtitles sit inside the lower black bar, so they never cover the picture.
  const caps=(data.captions||[]).map(([a,b,s])=>{const c=document.createElement('canvas');c.width=1920;c.height=138;const x=c.getContext('2d');x.font='400 31px "Segoe UI Variable Text","Segoe UI"';x.textAlign='center';x.fillStyle='#fff';x.fillText(s,960,74);return[a,b,C.upload(c,null,1)];});
  const caption=t=>{const q=caps.find(c=>t>=c[0]-.1&&t<c[1]+.45);return q?{capT:q[2],cap:Cine.ramp(t,q[0]-.1,q[0]+.12)*(1-Cine.ramp(t,q[1]+.2,q[1]+.45))}:{};};
  let bodySize=1100; // macro shots ask for a denser body
  window.stage={duration:F.duration,sfx:F.sfx||[],
    seek(frame){if(C.g.isContextLost())throw new Error('contexto GL perdido');if(frame+1<n)throw new Error('solo avanza');while(n<=frame)step();const t=frame/60,size=F.body?.(t)||1100;if(size!==bodySize){bodySize=size;Object.assign(document.getElementById('body').parentElement.style,{width:size+'px',height:size+'px'});shared.resize();}for(const a of actors())if(!F.visible||F.visible(a,t))a.paint();const p={...(F.post?.(t)||{}),...caption(t)};C.frame(t,F.draw,p,p.sub||F.sub||1);},
    blob:(q=.96)=>new Promise(r=>C.canvas.toBlob(r,'image/jpeg',q))};
  return{duration:F.duration,sfx:window.stage.sfx};
};
