import {plates,Dots,pulse,finale,title} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* Science fiction. A dark planet, an eclipse, and every window in orbit waiting for light. Cuts: 5.2, 10, 14.4, 21, 26. */
const PLANET=`
// k0 sun height, k1 sun strength, k2 city wave, k3 spin
vec3 world(vec3 ro,vec3 rd,vec2 p){vec3 C=vec3(0.,-64.-k4,-34.),S=normalize(vec3(0.,k0,-1.));float Rr=60.;vec3 oc=ro-C;float b=dot(oc,rd),q=dot(oc,oc)-b*b,dd=b*b-dot(oc,oc)+Rr*Rr;
  vec3 c=vec3(.0008,.0011,.002)+vec3(.8,.88,1.)*stars(rd,150.)*.8;float neb=fbm(rd.xy*3.+4.);c+=vec3(.010,.014,.035)*neb*neb*smoothstep(-.1,.5,rd.y);
  float sd=max(dot(rd,S),0.),hit=step(0.,dd)*step(b,0.);
  if(hit<.5){c+=k1*(c0*pow(sd,5000.)*30.+c0*pow(sd,320.)*.9+c1*pow(sd,26.)*.20);}
  float alt=sqrt(q)-Rr;float side=pow(sd,7.)*k1;
  if(hit>.5){vec3 P=ro+rd*(-b-sqrt(dd)),N=normalize(P-C);vec3 g=N;float a=k3,cs=cos(a),sn=sin(a);g.yz=mat2(cs,-sn,sn,cs)*g.yz;float land=smoothstep(.47,.56,n3(g*5.)*.6+n3(g*13.)*.28+n3(g*41.)*.12);
    float day=smoothstep(-.06,.22,dot(N,S))*k1;float cl=smoothstep(.45,.8,n3(g*9.+3.)*.6+n3(g*27.)*.4);
    c=mix(vec3(.001,.002,.005),mix(vec3(.010,.035,.10),vec3(.05,.055,.05),land),day)+vec3(.5,.55,.6)*cl*day*.35;
    float net=smoothstep(.62,.9,n3(g*70.)*.6+n3(g*190.)*.55)*smoothstep(.40,.62,n3(g*8.)),wave=smoothstep(k2-.10,k2-.14,length(vec2(N.x,(N.z-.55)*.7)));
    c+=vec3(1.,.62,.28)*net*(.05+wave*1.7)*land*(1.-day);float ring=exp(-pow((length(vec2(N.x,(N.z-.55)*.7))-k2+.12)*46.,2.));c+=c1*ring*.35*step(.13,k2);
    float rim=pow(1.-max(dot(N,-rd),0.),5.);c+=mix(vec3(.05,.13,.4)*.35,c1*2.6,side)*rim*(.35+side*2.4);}
  else{float at=exp(-alt*1.7);c+=mix(vec3(.02,.06,.2)*.5,c1*1.9+c0*.6,side)*at*(.35+side*2.6)*step(0.,-b);}
  return c;}`;
export default async({C,actor})=>{
  const names=['u-notas','u-lector','u-codigo','u-tareas-2','u-traductor','u-temporizador','u-calculadora','u-texto-1','converter','u-chat-1','music','screen','personalize','files','u-catalogo-create','ai'];
  const P=await plates(C,names),D=new Dots(20000),gold=rgb('#ffd9a0'),blue=rgb('#4f9dff'),cyan=rgb('#a8e4ff');
  const axx=actor({form:0,palette:0,studio:{roughness:.03}});
  const orbit=(t,lit)=>{const L=[];for(let i=0;i<30;i++){const a=i*2.39996+t*.05,d=620+hash(i)*900,z=-2600+hash(i+3)*3000+((t*150)%900);if(z>1150)continue;if(t>14.4&&(d<900||z>150))continue;const x=Math.cos(a)*d,y=Math.sin(a)*d*.55-60,k=lit(i,x,y,z);L.push([z,()=>C.quad(P[names[i%16]],{x,y,z,w:430,ry:Math.sin(t*.22+i)*.7,rz:Math.sin(t*.13+i*2)*.35,rx:Math.cos(t*.17+i)*.3,mono:1-k,gain:mix(.10,1.15,k),tint:[mix(.7,1,k),mix(.85,1,k),1],alpha:clamp((z+2600)/500)*clamp((1150-z)/250),light:[0,-120,260,k*.5],lightC:cyan})]);}return L;};
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<5.2){cam.y=mix(-210,-40,ramp(t,0,5.2,'lin'));cam.rx=.02;cam.rz=mix(.05,.0,t/5.2);C.world(PLANET,{t,k0:-.30,k1:.0,k2:.12,k3:t*.012,c0:gold,c1:blue});
    }else if(t<10){ // asleep, in orbit
      const u=t-5.2;cam.ry=mix(-.10,.08,u/4.8);cam.z=u*26;cam.dof=.0045;cam.focus=200;C.world(PLANET,{t,k0:-.24,k1:.12,k2:.12,k3:t*.012,c0:gold,c1:blue});orbit(t,()=>0).sort((a,b)=>a[0]-b[0]).forEach(x=>x[1]());
    }else if(t<14.4){ // eclipse
      const k=ramp(t,10,14.3,'lin');cam.z=mix(420,40,ramp(t,10,14.4,'out'));C.world(PLANET,{t,k0:mix(-.13,.075,k),k1:1,k2:.12,k3:t*.012,c0:gold,c1:rgb('#ff9a55')});C.quad(axx.T,{x:0,y:-128,z:0,w:760,gain:.8});
    }else if(t<21){ // everything wakes as it passes
      const u=t-14.4,e=ramp(t,14.4,15.4,'out');cam.ry=mix(.16,-.10,ramp(t,14.4,21));cam.rz=mix(-.05,.03,u/6.6);cam.z=mix(-200,60,e)+u*14;cam.dof=.0028;cam.focus=60;C.world(PLANET,{t,k0:.17,k1:1,k2:.12,k3:t*.03,c0:gold,c1:rgb('#6fb4ff')});
      const L=orbit(t,(i,x,y)=>ramp(t,14.7+Math.hypot(x,y)/900+hash(i)*.6,15.3+Math.hypot(x,y)/900+hash(i)*.6,'out'));L.push([80,()=>C.quad(axx.T,{x:0,y:-10,z:80,w:mix(620,900,e)})]);
      [['u-lector',-590,.34,15.3,-20],['u-codigo',600,-.34,17.6,-30]].forEach(([n,x,r,a,y])=>L.push([20,()=>{const k=ramp(t,a,a+.9,'out');C.quad(P[n],{x:mix(x*2.4,x,k),y,z:mix(-900,20,k),w:n==='u-codigo'?760:520,ry:r,alpha:k,shadow:.5,sheen:mix(-1,1.3,ramp(t,a+.5,a+2)),light:[0,-100,300,.6],lightC:cyan});}]));L.sort((a,b)=>a[0]-b[0]).forEach(x=>x[1]());
      for(let i=0;i<1500;i++){const q=(t*.5+hash(i))%1,a=hash(i+1)*6.283,R=120+q*1300;D.put(Math.cos(a)*R,Math.sin(a)*R*.7,(hash(i+4)-.3)*700,2.6,cyan,.5*(1-q)*Math.min(1,q*6));}D.draw(C);
    }else{ // the planet lights up; name
      const u=t-21,f=ramp(t,25.6,27.2);cam.y=mix(-300,-30,ramp(t,21,26.5));cam.rx=mix(.10,.0,ramp(t,21,26));cam.z=mix(260,0,ramp(t,21,27));C.world(PLANET,{t,k0:mix(-.2,.055,ramp(t,24.6,28.5)),k1:mix(.1,1,ramp(t,24.6,28)),k2:mix(.12,1.5,ramp(t,21.4,25.6,'lin')),k3:t*.012,k4:9*ramp(t,24.4,28),c0:gold,c1:[0,1,2].map(i=>mix(blue[i],rgb('#ffa566')[i],ramp(t,24.6,27)))});
      C.quad(axx.T,{x:0,y:mix(-90,-150,f),w:mix(620,560,f),alpha:ramp(t,21.4,22.4)});finale(C,t,26.4,'DESPERTAR',{size:128,y:120,track:.42});
    }};
  return{duration:32,actors:{axx},draw,visible:(a,t)=>t>9.9,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e*.8);axx.r.studio.lightAngle=t<14.4?mix(-2.4,-1.6,ramp(t,10,14)):Math.sin(t*.5)*.5;axx.r.studio.exposure=t<14.4?.75:1.12;axx.r.angle[0]=-.18+Math.sin(t*.4)*.3;},
    cues:[[14.3,()=>{axx.form(11,.8);axx.poke(0,0,2)}],[17.6,()=>axx.poke(.6,0,1.3)],[20.8,()=>axx.form(10,1)],[26.3,()=>axx.poke(0,0,1.6)]],
    post:t=>({bars:.128,bloom:.62,streak:t>10&&t<14.4?1.5:.7,rays:t>10&&t<14.4?.7*ramp(t,11,13.5):.1,sun:[.5,.6],flash:.95*pulse(t,14.4,.4)+.4*pulse(t,26.4,.4),flashC:[1,.93,.82],ca:.006+pulse(t,14.4,.4)*.02,grain:.034,vig:.6,fade:ramp(t,.2,1.6,'lin')*(1-ramp(t,30.8,32,'lin'))*(1-hold(t,9.7,10.35,.3,.35)),sub:t>14.35&&t<15?4:1}),
    sfx:[[.4,'boom',.7],[5.2,'braam',.55],[7.6,'heart',.7],[10.2,'braam',.7],[11.6,'heart',.9],[12.8,'heart',1],[14.4,'riser',1.1],[14.4,'impact',1.2],[14.45,'braam',.9],[15.3,'whoosh',.8],[17.6,'whooshL',.8],[19.6,'taiko',.8],[21,'braam',.7],[21.5,'shimmer',.6],[23.6,'taiko',.7],[26.4,'riser',1.1],[26.4,'impact',1.2],[26.5,'braam',1],[27.7,'taiko',.8]]};
};
