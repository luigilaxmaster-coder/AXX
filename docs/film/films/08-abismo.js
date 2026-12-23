import {plates,Dots,pulse,finale} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* Underwater. The descent, the wreck of forgotten notes, a light that swims down and brings them back. Cuts: 5, 9.6, 14.8, 19.6, 24.6. */
const SEA=`
// k0 depth 0..1, k1 body light, k2 floor height, k3 shafts; lp body position
float H(vec2 q){return fbm(q*.16)*3.4+fbm(q*.7)*.5;}
vec3 world(vec3 ro,vec3 rd,vec2 p){vec3 top=mix(c0*.42,c0*.010,k0),low=mix(c1*.05,c1*.0012,k0);vec3 c=mix(low,top,smoothstep(-.55,.75,rd.y));
  float a=atan(rd.x,rd.y+1.25),ray=pow(n(vec2(a*13.+t*.10,t*.22))*n(vec2(a*31.-t*.16,4.)),1.3);c+=c0*ray*k3*.75*smoothstep(-.45,.5,rd.y)*(1.-k0*.8);
  c+=c0*k3*.35*exp(-pow(length(rd.xy-vec2(.05,.62))*2.6,2.))*(1.-k0);
  // floor
  float s=2.,hit=0.;vec3 q;for(int i=0;i<64;i++){q=ro+rd*s;float d=q.y-(k2+H(q.xz));if(d<.02*s*.2){hit=1.;break;}s+=max(d*.55,.05);if(s>75.)break;}
  if(hit>.5){vec2 e=vec2(.09,0);vec3 N=normalize(vec3(H(q.xz-e.xy)-H(q.xz+e.xy),.18,H(q.xz-e.yx)-H(q.xz+e.yx)));vec3 L=lp-q;float r=length(L);float caus=pow(1.-abs(sin(n(q.xz*1.3+t*.4)*6.283)),6.);
    vec3 m=vec3(.20,.24,.26)*(.5+.8*n(q.xz*9.));vec3 l=c2*k1*max(dot(N,L/r),0.)*7./(1.+r*r*.10)+c0*(1.-k0)*(.10+caus*.5)*max(N.y,0.);c=mix(m*l,c,1.-exp(-s*.030));}
  // light in water
  float u=clamp(dot(lp-ro,rd),0.,hit>.5?s:80.);float dl=length(ro+rd*u-lp);c+=c2*k1*(.10/(1.+dl*dl*.9)+.020/(1.+dl*dl*.05));
  return c;}`;
export default async({C,actor})=>{
  const N=['u-notas','files','u-lector','notes','u-texto-0','u-tareas-0','reader','todos','u-dictado-3','textstudio'],P=await plates(C,N),D=new Dots(24000),aqua=rgb('#2fa8e0'),deep=rgb('#0b3a8a'),bio=rgb('#6ff5e2'),pearl=rgb('#dffcff');
  const axx=actor({form:5,palette:2,studio:{roughness:.03}});
  const snow=(t,vy,k,n=1500)=>{for(let i=0;i<n;i++){const z=-1500+hash(i)*2500,y=(((hash(i+2)*2000-t*(vy+hash(i+3)*24))%2000)+2000)%2000-1000;D.put((hash(i+1)-.5)*3200+Math.sin(t*.5+i)*26+C.cam.x,y+C.cam.y,z,2+hash(i+5)*2.6,[.65,.85,1],k*(.16+.3*hash(i+6)));}};
  // Tail of light, like a creature swimming.
  const tail=(p,t,k)=>{for(let i=0;i<1500;i++){const l=hash(i),q=p(t-l*1.1),w=l*120;D.put(q[0]+(hash(i+1)-.5)*w,q[1]+(hash(i+2)-.5)*w+Math.sin(i+t*5)*l*20,q[2]+(hash(i+3)-.5)*w,3.8*(1-l)+1.4,i%3?bio:pearl,k*(1-l)*.7);}};
  const wreck=(t,o={})=>[[-880,190,-420,.6,-.35],[-420,262,-160,-.3,.22],[60,232,-520,.2,.5],[520,270,-120,-.5,-.18],[930,180,-460,-.7,.42],[-1300,120,-900,.4,.3],[1350,130,-880,-.3,-.5]].map(([x,y,z,ry,rz],i)=>({x,y:y+Math.sin(t*.4+i)*7,z,ry,rz:rz+Math.sin(t*.3+i)*.02,rx:-.35,T:P[N[i]],i}));
  const swim=t=>{const q=ramp(t,14.2,18.6,'lin');return[mix(-900,780,q),-120+Math.sin(q*PI*2.2)*150,60+Math.sin(q*PI*3)*180];};
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<5){ // down
      const k=ramp(t,0,5.4,'lin');cam.rx=mix(-.24,.10,ramp(t,.3,5));cam.rz=mix(.06,-.02,k);C.world(SEA,{t,k0:mix(0,.93,k**.7),k1:0,k2:-30,k3:1.5*(1-k*.8),c0:aqua,c1:deep,c2:bio,lp:[0,0,0]});snow(t,-230,1.2);D.draw(C);
      const s=ramp(t,.4,5,'in');C.quad(P['u-notas'],{x:mix(180,40,k),y:mix(-260,130,k),z:mix(260,-1300,k),w:520,rx:.5+t*.16,ry:-.4+t*.10,rz:.2-t*.11,gain:mix(1.1,.12,k),tint:[mix(.8,.3,k),.9,1],blur:k*5,alpha:1-s*.6});
    }else if(t<9.6){ // the graveyard of ideas
      const u=t-5;cam.x=mix(-520,360,u/4.6);cam.y=-70;cam.rx=.05;cam.ry=mix(-.08,.08,u/4.6);cam.dof=.004;cam.focus=-120;C.world(SEA,{t,k0:.93,k1:.05,k2:-5.6,k3:.3,c0:aqua,c1:deep,c2:bio,lp:[cam.x/100,3,2]});
      wreck(t).sort((a,b)=>a.z-b.z).forEach(o=>C.quad(o.T,{...o,w:430,mono:.8,gain:.20,tint:[.6,.9,1]}));snow(t,14,1);D.draw(C);
    }else if(t<14.8){ // three finds
      const h=[9.7,11.5,13.1],i=t<11.35?0:t<12.95?1:2,u=t-h[i],T=[P['u-notas'],P.files,P['u-lector']][i],k=ramp(t,h[i]-.1,h[i]+.8,'out');cam.z=mix(180,40,k)+u*18;cam.ry=[-.10,.10,0][i];cam.rz=[.03,-.04,.02][i];C.world(SEA,{t:t+i*9,k0:.93,k1:k*.75,k2:-5.2,k3:.15,c0:aqua,c1:deep,c2:bio,lp:[[-3.2,3.4,0][i],-1.2,1.5]});
      C.quad(T,{x:[190,-210,0][i],y:8+Math.sin(t)*8,z:-60,w:[700,820,720][i],ry:[-.30,.30,.05][i],rz:[.10,-.08,.05][i],rx:-.08,crop:[[0,.32,1,.98],[0,.16,1,.9],[0,.36,1,.98]][i],radius:26,gain:mix(.12,1.15,k),mono:1-k,shadow:.4,light:[[-300,320,0][i],80,420,k*.9],lightC:bio,alpha:clamp((u+.12)/.16)});snow(t,12,1.1);
      const p=[[-430,120],[430,120],[0,330]][i];for(let j=0;j<420;j++){const a=hash(j)*6.283+t*2,r=50+hash(j+1)*80;D.put(p[0]+Math.cos(a)*r,p[1]+Math.sin(a)*r,150,2.6,bio,.5*k);}D.draw(C);
    }else if(t<19.6){ // I go down for them
      const s=swim(t),u=t-14.8;cam.x=s[0]*.42;cam.y=-60+s[1]*.15;cam.rx=.04;cam.ry=s[0]/9000;cam.dof=.0022;C.world(SEA,{t,k0:.9,k1:1.15,k2:-5.6,k3:.35,c0:aqua,c1:deep,c2:bio,lp:[s[0]/100,-s[1]/100,s[2]/100]});
      wreck(t).sort((a,b)=>a.z-b.z).forEach(o=>{const n=ramp(s[0],o.x-330,o.x+240),up=ramp(s[0],o.x+20,o.x+760);C.quad(o.T,{...o,y:o.y-up*330,rz:o.rz*(1-up*.8),rx:o.rx*(1-up),w:430,mono:1-n,gain:mix(.22,1.1,n),light:[s[0]-o.x,s[1]-o.y,340,n*1.1],lightC:bio});});tail(swim,t,1);snow(t,12,1);D.draw(C);C.quad(axx.T,{x:s[0],y:s[1],z:s[2],w:560,rz:Math.cos(ramp(t,14.2,18.6,'lin')*PI*2.2)*.35});
    }else if(t<24.6){ // read aloud
      const u=t-19.6,e=ramp(t,19.6,20.6,'out');cam.z=mix(160,-20,e)-u*8;cam.ry=mix(.10,-.05,ramp(t,19.6,24));C.world(SEA,{t,k0:.72,k1:1,k2:-6.2,k3:.6,c0:aqua,c1:deep,c2:bio,lp:[-4.4,.2,1]});
      C.quad(P['u-lector'],{x:350,y:-10,w:mix(600,760,e),ry:-.24,crop:[0,.36,1,.98],radius:26,gain:1.25,alpha:clamp(u/.15),shadow:.6,light:[-330,0,400,.8],lightC:bio,sheen:mix(-1,1.3,ramp(t,20,22))});C.quad(axx.T,{x:-440,y:-10,z:60,w:800});
      const en=axx.r.motion.output.energy;for(let r=0;r<7;r++){const q=((t*.55+r/7)%1),R=230+q*900;for(let i=0;i<230;i++){const a=(i/230-.5)*1.7;D.put(-440+Math.cos(a)*R,-10+Math.sin(a)*R*.8,40,3,i%2?bio:pearl,(1-q)*Math.min(1,q*5)*(.12+en*.9));}}snow(t,20,1);D.draw(C);
    }else{ // ascent and name
      const u=t-24.6,k=ramp(t,24.6,30,'lin'),f=ramp(t,26.4,28);cam.rx=mix(.06,-.16,ramp(t,24.6,27.4));C.world(SEA,{t,k0:mix(.7,.05,ramp(t,24.6,28.4)),k1:.7,k2:-30,k3:mix(.5,1.5,ramp(t,24.6,28)),c0:aqua,c1:deep,c2:bio,lp:[0,1.3,0]});cam.rx=0;
      N.forEach((n,i)=>{const a=i/N.length*6.283+t*.35,R=620,y=mix(900,-900,((hash(i)+u*.16)%1));C.quad(P[n],{x:Math.cos(a)*R*1.5,y,z:Math.sin(a)*R-500,w:330,ry:-Math.cos(a)*.5,gain:mix(.4,.95,(Math.sin(a)+1)/2),blur:3,alpha:(1-ramp(t,28,29.4)*.65)*ramp(t,24.6,25.4)});});
      snow(t,-150,1.2);D.draw(C);C.quad(axx.T,{x:0,y:mix(-30,-150,f),w:mix(760,560,f)});finale(C,t,27,'ABISMO',{size:150,y:172,track:.5,color:'#e9fbff',brand:'#9ff3e8'});
    }};
  return{duration:32,actors:{axx},draw,body:t=>t<14.6?700:1100,visible:(a,t)=>t>14.7,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e);axx.r.studio.lightAngle=Math.sin(t*.7)*.6;axx.r.studio.exposure=1.15;axx.r.angle[0]=-.18+Math.sin(t*.6)*.35;axx.look(t>19.6&&t<24.6?.8:0,0);},
    cues:[[15.4,()=>axx.poke(.5,.3,1.4)],[17,()=>axx.poke(-.4,.3,1.4)],[19.2,()=>axx.form(2,.7)],[24.4,()=>axx.form(11,.9)],[27,()=>axx.poke(0,0,1.6)]],
    post:t=>({bars:.128,bloom:.7,streak:.35,rays:t<4||t>25?.35:.1,sun:[.52,.95],flash:.28*[9.7,11.5,13.1].reduce((a,x)=>a+pulse(t,x,.3),0)+.4*pulse(t,27,.5),flashC:[.6,1,.95],ca:.009,grain:.036,vig:.75,fade:ramp(t,0,.9,'lin')*(1-ramp(t,30.8,32,'lin'))*(1-hold(t,4.7,5.3,.3,.3)),sub:1}),
    sfx:[[0,'down',1],[.6,'boom',.9],[5,'braam',.5],[7.4,'heart',.6],[9.7,'liquid',.9],[9.7,'boom',.6],[11.5,'liquid',.9],[11.5,'boom',.6],[13.1,'liquid',.9],[13.1,'boom',.6],[14.8,'whoosh',.9],[15.4,'shimmer',.6],[17,'shimmer',.5],[18.4,'shimmer',.5],[19.6,'whooshL',.7],[24.6,'riser',.9],[24.6,'taiko',.7],[27,'riserS',.9],[27,'impact',1],[27.1,'braam',.7],[28.3,'shimmer',.7]]};
};
