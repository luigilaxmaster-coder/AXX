import {plates,Dots,pulse,finale,paint} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* Desert epic. A monolith, someone who knocks, and a door that only opens with a yes. Cuts: 5, 9.4, 12.4, 17.6, 22.4. */
const DUNES=`
// k0 opening of the door, k1 sun height, k2 door distance, k3 night, k4 wind drift
float D(vec2 q){float a=abs(sin(q.x*.045+q.y*.03+sin(q.y*.05)*1.4))*4.2;float b=abs(sin(q.x*.11-q.y*.07+n(q*.05)*4.))*1.3;return a*smoothstep(5.,26.,abs(q.x))+b*smoothstep(2.,14.,abs(q.x))*.8+n(q*.12)*.8*smoothstep(1.,6.,abs(q.x))-4.6;}
float shade(vec2 q){return D(q)+.030*sin(q.x*7.+q.y*3.2+n(q*.6)*9.)*(.5+n(q*.3));}
vec3 sky(vec3 rd){float y=max(rd.y,0.);vec3 S=normalize(vec3(-.42,k1,-1.));float d=max(dot(rd,S),0.);vec3 c=mix(c1,c0,pow(clamp(y*1.9,0.,1.),.62));c+=c2*(pow(d,8.)*.22+pow(d,120.)*.28+pow(d,5200.)*9.)*(1.-k3);c+=vec3(.8,.88,1.)*stars(rd,170.)*k3;c+=vec3(.10,.12,.22)*k3*pow(fbm(vec2(rd.x*2.+rd.y*2.6,rd.y*5.-rd.x*1.5)),3.);return c;}
vec3 world(vec3 ro,vec3 rd,vec2 p){vec3 S=normalize(vec3(-.42,k1,-1.));float s=.5,hit=0.;vec3 q;for(int i=0;i<90;i++){q=ro+rd*s;float d=q.y-D(q.xz);if(d<.004*s){hit=1.;break;}s+=max(d*.62,.03);if(s>230.)break;}
  vec3 c=sky(rd);vec3 light=mix(c2,vec3(.25,.32,.6)*.5,k3);
  if(hit>.5){vec2 e=vec2(.06+.002*s,0);vec3 N=normalize(vec3(shade(q.xz-e.xy)-shade(q.xz+e.xy),2.*e.x,shade(q.xz-e.yx)-shade(q.xz+e.yx)));float sh=1.;float w=.4;for(int i=0;i<14;i++){vec3 z=q+S*w;sh=min(sh,clamp((z.y-D(z.xz))*3./w+.35,0.,1.));w*=1.45;}
    vec3 m=vec3(.62,.33,.17);vec3 l=light*(max(dot(N,S),0.)*1.35*sh)+mix(c0,c1,.4)*.30*(N.y*.5+.5);
    vec2 g=vec2(q.x,q.z+k2);float fr=smoothstep(0.,1.5,g.y)*exp(-g.y*.05)*smoothstep(1.7+g.y*.55,0.,abs(g.x));l+=vec3(1.,.93,.78)*fr*k0*1.6;c=mix(m*l,c,1.-exp(-s*.0060));c+=c2*(1.-k3)*pow(max(dot(rd,S),0.),6.)*.10*(1.-exp(-s*.02));}
  // the monolith: a slab, black, with a seam of light
  float a=(-k2-ro.z)/rd.z;vec3 w=ro+rd*a;vec2 b=w.xy-vec2(0.,1.6);if(a>0.&&(hit<.5||a<s)&&abs(b.x)<3.1&&abs(b.y)<6.4){float seam=k0*2.2;float in_=smoothstep(seam+.02,seam-.02,abs(b.x))*step(abs(b.y),5.7)*step(.001,k0);vec3 f=vec3(.010,.009,.010)+c2*.05*smoothstep(2.6,3.1,-b.x)*(1.-k3)+sky(reflect(rd,vec3(0,0,1)))*.05;f+=vec3(1.,.9,.7)*.35*exp(-max(abs(b.x)-seam,0.)*2.2)*k0;c=mix(f,vec3(1.,.93,.80)*1.7,in_);}
  float gl=exp(-dot(b*vec2(.30,.13),b*vec2(.30,.13)))*step(0.,a);c+=vec3(1.,.86,.62)*gl*k0*.35;
  float dust=fbm(vec2(p.x*3.-t*.55,p.y*9.+t*.05))*smoothstep(.12,-.32,p.y);c+=mix(c1,c2,.5)*dust*dust*.16*(1.-k3*.7);return c;}`;
export default async({C,actor})=>{
  const D=new Dots(20000),P=await plates(C,['computeruse','mcp']),axx=actor({form:11,palette:6,studio:{roughness:.04}}),gold=rgb('#ffd7a0');
  const F='"Segoe UI Variable Text","Segoe UI"',sheet=(a,b)=>paint(C,640,300,x=>{x.beginPath();x.roundRect(3,3,634,294,34);x.fillStyle='rgba(24,20,22,.96)';x.fill();x.strokeStyle='rgba(255,215,160,.5)';x.lineWidth=2;x.stroke();x.textAlign='center';x.fillStyle='#ffd7a0';x.font='600 22px '+F;x.fillText('Axx necesita tu permiso',320,62);x.fillStyle='#fff6e8';x.font='600 36px '+F;x.fillText(a,320,118);x.fillStyle='#b9aca0';x.font='400 22px '+F;x.fillText(b,320,156);}),ask=sheet('Usar el ratón en esta ventana','Solo mientras dure esta tarea');
  const btn=(s,on)=>paint(C,250,76,x=>{x.beginPath();x.roundRect(2,2,246,72,36);x.fillStyle=on?'#ffd7a0':'rgba(255,255,255,.08)';x.fill();x.strokeStyle='rgba(255,215,160,.6)';x.lineWidth=1.5;x.stroke();x.fillStyle=on?'#2a1a0c':'#f1e6da';x.font='600 27px '+F;x.textAlign='center';x.fillText(s,125,47);}),no=btn('Ahora no'),yes=btn('Permitir',true);
  const dusk={c0:rgb('#20386e'),c1:rgb('#e0815a'),c2:rgb('#ffc58a')},noon={c0:rgb('#2f6cae'),c1:rgb('#f0c79a'),c2:rgb('#fff0d2')},night={c0:rgb('#050a1e'),c1:rgb('#1c2a55'),c2:rgb('#a9b8ff')};
  const blend=(a,b,k)=>Object.fromEntries(Object.keys(a).map(q=>[q,a[q].map((v,i)=>mix(v,b[q][i],k))]));
  const sand=(t,k=1)=>{for(let i=0;i<900;i++){const x=((hash(i)*3600+t*(300+hash(i+1)*500))%3600)-1800;D.put(x+C.cam.x,330-hash(i+2)**2*520+Math.sin(t*2+i)*14,mix(-900,800,hash(i+3)),1.8+hash(i+4)*2,gold,.30*k*hash(i+5));}};
  const body=(x,y,z,w,a=1)=>{C.quad(axx.T,{x,y:470,z:z-10,w:w*1.0,rx:1.45,tint:[0,0,0],alpha:.35*a,blur:26});C.quad(axx.T,{x,y,z,w,alpha:a});};
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<5){cam.y=mix(-900,-260,ramp(t,0,5.4));cam.rx=mix(.16,.05,ramp(t,0,5));cam.z=mix(900,300,ramp(t,0,5.4));C.world(DUNES,{t,...noon,k0:0,k1:.34,k2:62,k3:0});sand(t);D.draw(C);
    }else if(t<9.4){const u=t-5;cam.x=mix(260,60,u/4.4);cam.ry=mix(.10,.02,u/4.4);cam.y=-40;cam.z=mix(120,-60,u/4.4);C.world(DUNES,{t,...blend(noon,dusk,.45),k0:0,k1:.24,k2:46,k3:0});body(mix(-1100,-380,ramp(t,5.1,8.2,'out')),110+Math.sin(t*1.6)*10,40,480);sand(t,1.4);D.draw(C);
    }else if(t<12.4){ // I stop
      const u=t-9.4;cam.z=mix(260,140,ramp(t,9.4,11,'out'))-u*8;cam.x=-60;cam.ry=-.05;C.world(DUNES,{t,...dusk,k0:0,k1:.12,k2:30,k3:0});body(-330,20,120,820);sand(t,1);D.draw(C);
    }else if(t<17.6){ // knock and wait
      const u=t-12.4,k=[13,13.38,13.76].reduce((a,x)=>a+pulse(t,x,.22),0),q=ramp(t,14.6,15.4,'out');cam.z=mix(60,300,ramp(t,12.4,17.6,'lin'));cam.y=-30+k*5;C.world(DUNES,{t,...blend(dusk,night,ramp(t,14.3,17.4)*.8),k0:0,k1:mix(.10,-.04,ramp(t,13.8,17)),k2:24,k3:ramp(t,14.6,17.4)*.8});body(mix(-160,-470,q),mix(60,40,q)-k*16,80,mix(520,600,q));
      for(const x of [13,13.38,13.76]){const r=t-x;if(r>0&&r<1.4)for(let i=0;i<360;i++){const a=i/360*6.283,R=60+r*760;D.put(Math.cos(a)*R*.62,-60+Math.sin(a)*R,-420,3,gold,.8*Math.exp(-r*3));}}
      if(q>0){C.quad(ask,{x:260,y:-40,z:90,w:640,alpha:q,rx:(1-q)*.5,shadow:.7});C.quad(no,{x:120,y:55,z:100,w:240,alpha:q});C.quad(yes,{x:400,y:55,z:100,w:240,alpha:q*.95,gain:.85+.15*Math.sin(t*4)});}sand(t,.8);D.draw(C);
    }else if(t<22.4){ // yes: it opens
      const u=t-17.6,p=pulse(t,18.3,.3),op=ramp(t,18.5,21.8);cam.z=mix(300,60,ramp(t,18.4,22.4));cam.rz=op*(hash(Math.floor(t*40))-.5)*.004;C.world(DUNES,{t,...blend(dusk,night,.8+.2*op),k0:op,k1:-.05,k2:24,k3:.8+.2*op});const g=1-ramp(t,18.45,18.9,'in');
      body(mix(-470,-250,ramp(t,18.6,21)),40,80,600);if(g>0){C.quad(ask,{x:260,y:-40,z:90,w:640,alpha:g,blur:(1-g)*20});C.quad(no,{x:120,y:55,z:100,w:240,alpha:g,blur:(1-g)*20});C.quad(yes,{x:400,y:55,z:100,w:240*(1-p*.07),alpha:g,gain:1+p*1.4,blur:(1-g)*20});}
      for(let i=0;i<1500;i++){const q=(t*.35+hash(i))%1;D.put((hash(i+1)-.5)*mix(260,1900,q)*op,mix(-60,60,q)+(hash(i+2)-.5)*mix(700,900,q),mix(-1500,900,q),2.6,gold,.55*op*Math.sin(q*PI));}D.draw(C);
    }else{const u=t-22.4,f=ramp(t,25,26.6);cam.z=mix(200,0,ramp(t,22.4,26));cam.y=mix(-120,-20,ramp(t,22.4,26));C.world(DUNES,{t,...night,k0:mix(1,.75,f),k1:-.05,k2:mix(24,44,f),k3:1});body(0,mix(30,-150,f),0,mix(620,500,f));sand(t,.5);D.draw(C);finale(C,t,25.6,'LA PUERTA',{size:128,y:170,track:.40,color:'#fff1da',brand:'#ffd7a0'});}
  };
  return{duration:31,actors:{axx},draw,visible:(a,t)=>t>4.9,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e*.8);axx.r.studio.lightAngle=t<17?-.9:mix(-.9,.5,ramp(t,18.5,21));axx.r.studio.exposure=1.12;axx.r.angle[0]=-.18+Math.sin(t*.4)*.25;axx.look(t>9&&t<18?.6:0,0);},
    cues:[[9.5,()=>axx.form(0,.8)],[12.9,()=>axx.form(1,.3)],[13,()=>axx.poke(.6,0,1.6)],[13.38,()=>axx.poke(.6,0,1.6)],[13.76,()=>axx.poke(.6,0,1.6)],[14.4,()=>axx.form(0,.8)],[18.3,()=>axx.poke(0,0,1.5)],[21,()=>axx.form(2,1)],[25.4,()=>axx.poke(0,0,1.3)]],
    post:t=>({bars:.128,bloom:t<17?.42:.62,streak:t>18?.9:.3,rays:t>18?.55*ramp(t,18.6,21):.15,sun:t>18?[.5,.55]:[.3,.7],th:t<14?.8:.6,flash:.5*pulse(t,18.35,.3)+.4*pulse(t,25.6,.5),flashC:[1,.9,.7],ca:.005,grain:.034,vig:.6,fade:ramp(t,0,1.1,'lin')*(1-ramp(t,29.8,31,'lin')),sub:1}),
    sfx:[[.2,'boom',.7],[.6,'braam',.5],[5,'whoosh',.5],[9.4,'taiko',.9],[13,'knock',1.3],[14.7,'pop',.6],[15.6,'heart',.7],[16.7,'heart',.7],[18.3,'pop',1],[18.35,'shimmer',.7],[18.6,'stone',1.2],[20.6,'braam',.8],[21.6,'shimmer',.7],[25.6,'riserS',.9],[25.6,'impact',1],[25.7,'braam',.7],[26.9,'taiko',.7]]};
};
