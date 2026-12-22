import {plates,line,Dots,pulse,finale,paint} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* Fire and metal. Code, files and text come out of the furnace; every blow of the hammer is a cut. Blows: 9.2, 11.6, 14, 16.4, 17.6, 18.8. */
const FORGE=`
// k0 fire, k1 blow light, k2 heat of the floor
float vor(vec2 p){vec2 i=floor(p),f=fract(p);float a=9.,b=9.;for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 g=vec2(x,y),o2=vec2(h(i+g),h(i+g+17.3))*.8+.1;float d=length(g+o2-f);if(d<a){b=a;a=d;}else if(d<b)b=d;}return b-a;}
vec3 heat(float x){return vec3(1.7,.50,.07)*x+vec3(1.,.75,.35)*x*x*1.6;}
vec3 back(vec3 ro,vec3 rd){float s=(-26.-ro.z)/min(rd.z,-.05);vec3 q=ro+rd*s;vec2 u=vec2(q.x*.075,q.y*.075);vec3 c=vec3(.004,.0025,.002);
  float y=u.y+.36,f=fbm(vec2(u.x*3.2,y*2.1-t*.95)+fbm(vec2(u.x*2.4+t*.2,y*2.6-t*1.3))*1.5);float body=smoothstep(.95,-.05,abs(u.x)*.82+y*.72);float fl=smoothstep(.40,.98,f*.8+body*.62)*body;c+=heat(fl*fl*1.05)*k0;
  c+=vec3(.55,.16,.035)*.16*k0*exp(-dot(u,u)*2.2);float br=step(.93,fract(q.x*.21+step(1.,mod(q.y*.42,2.))*.5))+step(.9,fract(q.y*.42));c*=1.-.25*min(br,1.)*(1.-fl);return c;}
vec3 world(vec3 ro,vec3 rd,vec2 p){float s=(-4.-ro.y)/rd.y;vec3 c;if(rd.y<0.&&s<44.){vec3 q=ro+rd*s;vec2 g=q.xz*.34;g+=vec2(fbm(g*1.7),fbm(g*1.7+5.))*.55;float e=vor(g),e2=vor(g*2.7+3.);float crack=smoothstep(.085,.0,e)+smoothstep(.05,0.,e2)*.35;float pulse=.55+.45*sin(t*1.1+fbm(q.xz*.2)*9.);
    vec3 N=normalize(vec3((n(q.xz*2.6)-.5)*.7,1.,(n(q.xz*2.6+7.)-.5)*.7));vec3 r=reflect(rd,N);r.y=abs(r.y);c=back(q,r)*.20*(.4+n(q.xz*3.));c+=heat(crack*pulse*.42*k2*exp(-s*.022));vec3 L=lp-q;float d=length(L);c+=vec3(1.,.62,.28)*k1*max(dot(N,L/d),0.)/(1.+d*d*.10)*(.25+.5*n(q.xz*8.));c=mix(back(ro,rd)*.3,c,exp(-s*.030));}
  else c=back(ro,rd);float dl=length(cross(rd,lp-ro));c+=vec3(1.,.5,.18)*k1*.06/(1.+dl*dl*.8);return c;}`;
export default async({C,actor})=>{
  const P=await plates(C,['u-codigo','converter','u-texto-0','u-texto-1','images','files']),D=new Dots(30000),hot=rgb('#ff7a22'),white=rgb('#ffe9bd'),ember=rgb('#ff3d0a');
  const axx=actor({form:0,palette:3,studio:{roughness:.06}}),blows=[9.2,11.6,14,16.4,17.6,18.8],floor=392;
  const embers=(t,k=1,n=900)=>{for(let i=0;i<n;i++){const q=(t*(.10+hash(i)*.14)+hash(i+1))%1;D.put((hash(i+2)-.5)*2600+Math.sin(t*1.4+i)*70*q,430-q*1050,mix(-1400,700,hash(i+3)),2+hash(i+4)*2.6,i%3?hot:white,k*Math.sin(q*PI)*(.35+.65*hash(i+5))*.9);}};
  const sparks=(t,at,x,y,n=1300,pow=1)=>{const u=t-at;if(u<0||u>1.7)return;for(let i=0;i<n;i++){const a=-PI*hash(i+at)*1.0,v=(40+hash(i+2)**1.7*2400)*pow,g=1150,f=Math.exp(-u*1.2);for(let j=0;j<3;j++){const w=Math.max(0,u-j*.012),px=x+Math.cos(a)*v*w*f,z=(hash(i+4)-.5)*v*w*.9,py=Math.min(floor,y+Math.sin(a)*v*.75*w*f+g*w*w*.5);D.put(px,py,z,3.2-j*.7,i%4?hot:white,(1.25-j*.35)*clamp(1-u/(.5+hash(i+6)*1.2)));}}};
  const F='Consolas,"Cascadia Mono",monospace',code=['def resumen(carpeta):','    archivos = sorted(carpeta.glob("*.py"))','    return f"{len(archivos)} archivos"'],type=(s,n)=>C.text(s.slice(0,n)||' ',{size:58,weight:500,tracking:0,font:F,color:'#ffe2b8'});
  const tag=(s,c)=>paint(C,210,250,x=>{const g=x.createLinearGradient(0,0,210,250);g.addColorStop(0,'#3a3431');g.addColorStop(.5,'#1b1817');g.addColorStop(1,'#2d2724');x.fillStyle=g;x.beginPath();x.roundRect(4,4,202,242,22);x.fill();x.strokeStyle=c;x.lineWidth=3;x.stroke();x.fillStyle=c;x.font='700 54px "Bahnschrift","Segoe UI"';x.textAlign='center';x.fillText(s,105,144);}),docx=tag('DOCX','#ff8a3c'),pdf=tag('PDF','#ffd28a');
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});let last=-9;for(const b of blows)if(t>=b)last=b;const hit=pulse(t,last,.35),sh=hit*16;cam.x=(hash(Math.floor(t*60))-.5)*sh;cam.y=(hash(Math.floor(t*60)+5)-.5)*sh;
    const W=o=>C.world(FORGE,{t,k0:1,k1:.35+hit*3.2,k2:1,lp:[0,0,.6],...o});
    if(t<4.4){cam.z=mix(-900,120,ramp(t,0,4.6));cam.y=mix(60,-10,ramp(t,0,4.4));W({k0:.25+.85*ramp(t,.4,3),k1:ramp(t,2,4.4)*.8,k2:ramp(t,.2,3)});embers(t,1);D.draw(C);C.quad(axx.T,{x:0,y:2*floor-20,w:640,rx:PI,alpha:.18*ramp(t,1.6,3),blur:18});C.quad(axx.T,{x:0,y:20,w:640,alpha:ramp(t,1.4,2.6),gain:mix(3.2,1.1,ramp(t,1.4,4.4)),tint:[1,mix(.5,1,ramp(t,2,4.4)),mix(.2,1,ramp(t,2.4,4.4))]});
    }else if(t<9.2){ // a line, a spark
      const u=t-4.4;cam.x+=mix(-380,300,ramp(t,4.6,8.8,'lin'));cam.z=mix(260,160,u/4.8);cam.ry=mix(-.14,.10,ramp(t,4.4,9));cam.dof=.0022;W({k0:.85,k1:.7,lp:[cam.x/100+1.5,.8,1]});C.quad(P['u-codigo'],{x:180,y:-40,z:-620,w:1500,alpha:.55*ramp(t,4.6,5.4),gain:.75,blur:3});
      const total=code.join('').length,n=Math.floor(ramp(t,4.9,8.2,'lin')*total);let c=n,X=0,Y=0;code.forEach((s,i)=>{const m=Math.min(s.length,Math.max(0,c));c-=s.length;if(m>0){const T=type(s,m),y=-120+i*98;C.quad(T,{x:-720+T.w/2,y,z:40,gain:1.1});if(m<s.length||i===2){X=-720+T.adv+18;Y=y;}}});
      for(let i=0;i<700;i++){const b=Math.floor(t*30-hash(i)*18)/30,w=t-b;if(b<4.9||b>8.2)continue;const a=-PI*(.15+hash(i+b*7)*.7),v=240+hash(i+3)*620;D.put(X+Math.cos(a)*v*w-w*260,Y+Math.sin(a)*v*w+900*w*w,40+(hash(i+5)-.5)*260*w,3.2,i%3?hot:white,1.3*clamp(1-w*1.7));}embers(t,.7);D.draw(C);
    }else if(t<16.4){ // convert, clean, shape
      const i=t<11.6?0:t<14?1:2,b=blows[i],u=t-b,k=ramp(u,0,.45,'out');cam.z=mix(300,0,k)+u*22;cam.rz=[-.03,.03,-.02][i]*(1-k)+[.008,-.008,.006][i];cam.ry=[-.06,.06,0][i];W({k0:.9,lp:[[-3.6,0,0][i],-.4,1.4]});embers(t,.8);
      if(i===0){const m=ramp(u,.0,.10),x=mix(-420,-120,ramp(u,.3,1.9));C.quad(P.converter,{x:380,y:-20,z:-200,w:680,ry:-.28,gain:.95,alpha:.95});C.quad(docx,{x:-420-u*30,y:-40,z:120,w:250*(1-m*.2),alpha:1-ramp(u,.05,.35),blur:m*20,rz:-.1});C.quad(pdf,{x:x-20,y:-40,z:140,w:290,alpha:ramp(u,.05,.25),gain:1+hit*3,tint:[1,mix(.7,1,k),mix(.4,1,k)],rz:.04});}
      if(i===1){const v=ramp(u,.05,.6);C.quad(P['u-texto-0'],{x:-60-v*700,y:-6,z:-40,w:860,crop:[0,.2,1,.72],radius:24,rz:-v*.4,alpha:1-v,blur:v*14});C.quad(P['u-texto-1'],{x:0,y:-6,z:20,w:860,crop:[0,.2,1,.72],radius:24,alpha:ramp(u,.02,.2),gain:1.15+hit*2,tint:[1,mix(.75,1,k),mix(.45,1,k)],shadow:.6,light:[0,-60,420,.4+hit],lightC:hot});}
      if(i===2){C.quad(axx.T,{x:0,y:2*floor,w:900,rx:PI,alpha:.2,blur:18});C.quad(axx.T,{x:0,y:0,w:900,gain:1.1+hit*2.4,tint:[1,mix(.6,1,k),mix(.3,1,k)]});}
      sparks(t,b,[-200,0,0][i],[60,160,120][i]);D.draw(C);
    }else if(t<20.2){ // blow by blow
      const i=t<17.6?0:t<18.8?1:2,b=blows[3+i],u=t-b,k=ramp(u,0,.3,'out');cam.z=mix(480,[120,200,60][i],k)+u*40;cam.rz=[.05,-.06,.02][i]*(1-k*.6);cam.x+=[-160,180,0][i]*(1-k*.5);W({k0:.85+hit*.9,k2:1+hit*1.5});embers(t,.8);C.quad(axx.T,{x:0,y:2*floor,w:[1000,1040,1100][i],rx:PI,alpha:.2,blur:18});C.quad(axx.T,{x:0,y:0,w:[1000,1040,1100][i],gain:1.05+hit*3,tint:[1,mix(.55,1,k),mix(.25,1,k)]});sparks(t,b,0,150,2000,1.35);D.draw(C);
    }else{ // cooled, finished
      const u=t-20.2,f=ramp(t,24.6,26.2);cam.z=mix(330,0,ramp(t,20.2,25));cam.ry=mix(.10,0,ramp(t,20.2,25));W({k0:mix(.7,.62,f),k1:.5,k2:.6});embers(t,.7);D.draw(C);C.quad(axx.T,{x:0,y:2*floor-mix(0,-150,f),w:mix(980,580,f),rx:PI,alpha:.16,blur:18});C.quad(axx.T,{x:0,y:mix(0,-150,f),w:mix(980,580,f)});finale(C,t,25.2,'FORJA',{size:170,y:168,track:.42,weight:600,font:'"Bahnschrift","Segoe UI"',color:'#ffe7c4',brand:'#ffffff'});
    }};
  return{duration:30,actors:{axx},draw,visible:(a,t)=>t<4.5||t>13.9,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e*.7);axx.r.studio.lightAngle=Math.sin(t*.8)*.6;axx.r.studio.exposure=1.15;axx.r.angle[0]=-.18+Math.sin(t*.5)*.4+(t>20?(t-20)*.12:0);},
    cues:[[13.86,()=>{axx.form(12,.35);axx.poke(0,-.6,2.4)}],[16.26,()=>axx.form(8,.35)],[16.4,()=>axx.poke(0,-.6,2.6)],[17.46,()=>axx.form(13,.35)],[17.6,()=>axx.poke(0,-.6,2.6)],[18.66,()=>axx.form(18,.4)],[18.8,()=>axx.poke(0,-.6,2.6)],[24.4,()=>axx.form(11,1)],[25.2,()=>axx.poke(0,0,1.5)]],
    post:t=>({bars:.128,bloom:.72,streak:.5,rays:.12,sun:[.5,.55],flash:blows.reduce((a,b)=>a+.42*pulse(t,b,.22),0)+.35*pulse(t,25.2,.4),flashC:[1,.5,.16],ca:.007+blows.reduce((a,b)=>a+.02*pulse(t,b,.25),0),grain:.036,vig:.7,fade:ramp(t,.1,1.2,'lin')*(1-ramp(t,28.8,30,'lin')),sub:blows.some(b=>t>=b&&t<b+.35)?3:1}),
    sfx:[[.3,'boom',.8],[2.2,'riser',.5],[4.4,'whoosh',.7],[4.9,'type',1],[6.2,'type',1],[7.4,'type',.8],...blows.flatMap((b,i)=>[[b,'anvil',i<3?.9:1.1],[b,'taiko',1]]),[9.2,'braam',.6],[14.1,'liquid',.7],[18.8,'impact',1.1],[18.9,'braam',.8],[20.3,'down',.7],[23,'shimmer',.5],[25.2,'riserS',.9],[25.2,'anvil',.9],[25.2,'impact',.9],[26.5,'shimmer',.6]]};
};
