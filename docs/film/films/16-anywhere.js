import {plates,Dots,pulse,finale,paint} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* Night road, one passenger who is not in the car. Cuts: 5, 8.6, 12.6, 16, 22. */
const ROAD=`
// k0 headlights, k1 dawn, k2 distance travelled, k3 bend, k4 moon, lp glow of the body
float cx(float z){return k3*z*z*.0016+sin((k2-z)*.013)*k3*4.*smoothstep(0.,60.,-z);}
float hill(float a,float s){return fbm(vec2(a*s,s*3.1));}
vec3 sky(vec3 rd){float y=max(rd.y,0.);vec3 nt=mix(vec3(.020,.036,.085),vec3(.003,.006,.020),smoothstep(0.,.55,y));vec3 dw=mix(vec3(1.15,.42,.13),vec3(.10,.12,.28),smoothstep(0.,.36,y));dw=mix(dw,vec3(.02,.035,.10),smoothstep(.3,.8,y));vec3 c=mix(nt,dw,k1);c+=vec3(.85,.9,1.)*stars(rd,170.)*(1.-k1*.92);
  vec3 m=normalize(vec3(.36,.185,-1.));float d=max(dot(rd,m),0.);c+=vec3(.75,.85,1.)*(smoothstep(.99955,.99972,d)*(.75+.3*n(rd.xy*160.))*1.3+pow(d,900.)*.22+pow(d,60.)*.045)*k4;
  float cl=fbm(vec2(rd.x/(y+.12)*.8+t*.01,1./(y+.12)*.5));c+=mix(vec3(.012,.018,.035),vec3(.9,.30,.14),k1)*smoothstep(.48,.85,cl)*smoothstep(.0,.12,y)*(1.-smoothstep(.2,.6,y));
  vec3 s=normalize(vec3(-.05,.012,-1.));float g=max(dot(rd,s),0.);c+=vec3(1.,.55,.22)*(pow(g,40.)*.5+pow(g,900.)*2.5)*k1;
  float a=rd.x/max(-rd.z,.05);for(int i=0;i<3;i++){float f=float(i),h=.115-.034*f+(.13-.03*f)*(hill(a+f*3.+k2*.00005*(f+1.),1.6+f*1.3)-.42);float w=smoothstep(h+.0012,h-.0012,rd.y);vec3 mc=mix(vec3(.010,.016,.034)*(1.-f*.30),vec3(.30,.115,.085)*(.8-f*.26),k1);c=mix(c,mc,w);}return c;}
vec3 world(vec3 ro,vec3 rd,vec2 p){vec3 c=sky(rd);if(rd.y<-.002){float s=(-4.1-ro.y)/rd.y;vec3 q=ro+rd*s;float z=q.z,x=q.x-cx(z),w=k2-z;float edge=9.2;float asp=.75+.5*n(vec2(x*9.,w*9.));vec3 g=vec3(.010,.013,.016)*(.6+.9*fbm(vec2(x*.4,w*.4)));vec3 r=vec3(.016,.017,.021)*asp;float on=smoothstep(edge+.4,edge+.2,abs(x));float aa=clamp(s*.012,.02,.9);
    float dash=smoothstep(.17+aa*.12,.13,abs(x))*smoothstep(.0,.04,.45-abs(fract(w/11.)-.5)*1.)*step(abs(fract(w/11.)-.5),.24);float side=smoothstep(.15+aa*.1,.11,abs(abs(x)-8.4));float paintl=max(dash,side);
    float hl=k0*(exp(-pow(abs(x-3.4)*.24,2.))*.9+.12)*smoothstep(4.,-10.,z)*exp(z*.022);vec3 lum=mix(vec3(.09,.13,.24),vec3(.55,.24,.16),k1)+vec3(1.,.90,.72)*hl*3.6;c=mix(g*(lum*1.3+.2),r*(lum*1.4+.3)*2.,on)+paintl*vec3(.80,.78,.70)*lum*.42;
    vec3 rr=normalize(vec3(rd.x+(n(vec2(x*3.,w*3.))-.5)*.13,-rd.y-.02,rd.z));float fr=pow(1.-max(-rd.y,0.),7.);c+=min(sky(rr),vec3(.10)+k1)*fr*.45*on;float d2=dot(q.xz-lp.xz,q.xz-lp.xz);c+=c0*k5*(.7/(1.+d2*.10))*(on*.5+.5)*asp*.22;c=mix(c,mix(vec3(.007,.012,.026),vec3(.42,.19,.12),k1),1.-exp(-s*.0042));}
  // roadside reflectors and posts rushing by
  for(int i=0;i<16;i++){float z=-float(i)*11.+mod(k2,11.);if(z>12.)continue;for(int j=0;j<2;j++){float sx=j==0?-1.:1.;vec3 b=vec3(cx(z)+sx*10.4,-2.9,z);vec3 d=b-ro;float w=dot(d,rd);if(w<1.)continue;float r=length(cross(d,rd));c+=(sx<0.?vec3(1.,.35,.12):vec3(1.,.9,.7))*(.0024/(r*r+.0012+w*w*3e-6))*exp(-w*.018)*k0*.55;}}return c;}`;
export default async({C,actor})=>{
  const P=await plates(C,['mobile-keyboard','mobile-trackpad','mobile-pairing']),D=new Dots(40000),amber=rgb('#ffb566'),blue=rgb('#8fc0ff'),redd=[1,.07,.04],axx=actor({form:11,palette:0,studio:{roughness:.03}});
  const shell=paint(C,470,900,(x,w,h)=>{const g=x.createLinearGradient(0,0,w,h);g.addColorStop(0,'#6b7488');g.addColorStop(.35,'#171a22');g.addColorStop(1,'#4a5160');x.fillStyle=g;x.beginPath();x.roundRect(2,2,w-4,h-4,74);x.fill();x.fillStyle='#020203';x.beginPath();x.roundRect(12,12,w-24,h-24,64);x.fill();});
  const desk=paint(C,900,640,x=>{x.fillStyle='#0a0c12';x.beginPath();x.roundRect(150,20,600,370,14);x.fill();const g=x.createLinearGradient(160,30,740,380);g.addColorStop(0,'#bcd6ff');g.addColorStop(1,'#5a86d8');x.fillStyle=g;x.fillRect(164,34,572,342);x.fillStyle='#ffffffd0';x.fillRect(200,76,250,16);x.fillStyle='#ffffff80';for(let i=0;i<6;i++)x.fillRect(200,116+i*30,[420,380,440,300,400,220][i],10);x.fillStyle='#0a0c12';x.fillRect(425,390,50,56);x.fillRect(360,440,180,10);x.fillStyle='#120f0d';x.fillRect(40,450,820,20);x.fillRect(80,470,18,170);x.fillRect(802,470,18,170);x.fillStyle='#16181f';x.beginPath();x.roundRect(560,424,150,26,4);x.fill();});
  const V=t=>t<5?t*34:t<8.6?170+(t-5)*30:t<12.6?278+(t-8.6)*62:t<16?526+(t-12.6)*44:t<22?676+(t-16)*36:892+(t-22)*30;
  const W=(t,o)=>C.world(ROAD,{t,k0:1,k1:0,k2:V(t),k3:0,k4:1,k5:0,c0:blue,lp:[0,0,0],...o});
  // Tail lights: a car ahead and passing traffic, drawn as exposed light.
  const cars=(t,k=1,bend=0)=>{const X=z=>bend*z*z*.0016*100+Math.sin((V(t)-z)*.013)*bend*400*clamp(-z/60);for(let c=0;c<4;c++){const q=((t*.11+c*.27)%1),z=mix(-190,16,q*q);let zz=z;for(let j=0;j<230;j++){zz-=.0035*(17.4-zz);if(zz>14)continue;for(const s of[-1,1])D.put(X(zz)-430+s*62,335,zz*100,(j?5:11)+8*q,[1,.93,.78],k*(j?.17*(1-j/230):1)*clamp(q*5));}}
    for(let j=0;j<110;j++)for(const s of[-1,1]){const z=-34-Math.sin(t*.4)*5+j*.07;D.put(X(z)+420+s*70,318,z*100,j?5:15,redd,k*(j?.16*(1-j/110):1.3));}};
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<5){cam.y=mix(-420,-90,ramp(t,0,5));cam.rx=mix(-.10,.015,ramp(t,0,5));const b=.5;W(t,{k3:b});cars(t,1,b);D.draw(C);
    }else if(t<8.6){ // the desk stays behind
      const u=(t-5)/3.6,z=mix(-250,-2600,u*u*.7+u*.3);cam.y=-60;cam.rz=Math.sin(t*2)*.003;W(-t,{k0:.55,k2:-V(t)+2000,k5:1.6*(1-u*.7),lp:[0,0,z/100]});C.quad(desk,{x:0,y:410-290*1.05,z,w:820,gain:1.05,alpha:1-ramp(t,8.1,8.6)});for(let i=0;i<260;i++){const l=(t*.5+hash(i))%1;D.put((hash(i+1)-.5)*900*(1-l*.5),mix(400,-300,l*hash(i+2)),mix(z,z-900,l),2.5,blue,.35*Math.sin(l*PI));}D.draw(C);
    }else if(t<12.6){ // yours
      const u=(t-8.6)/4,b=mix(-.9,1.1,ramp(t,8.8,12.4));cam.y=250;cam.rx=.035;cam.rz=mix(-.05,.05,ramp(t,8.8,12.4));cam.x=Math.sin(t*21)*2.5;W(t,{k3:b,k0:1.25});for(let i=0;i<360;i++){const l=(t*1.6+hash(i))%1,s=hash(i+1)<.5?-1:1,z=mix(-7000,900,l),x=s*(1100+hash(i+2)*700)+b*z*z*.0000016*100*.0;for(let j=0;j<10;j++)D.put(x,mix(-200,400,hash(i+3)),z-j*46,3,i%3?amber:blue,.75*l*(1-j/10));}cars(t,1.1,b);D.draw(C);
    }else if(t<16){ // so I came
      const k=ramp(t,12.7,14.4,'out');cam.y=-20;cam.z=mix(80,-30,ramp(t,12.6,16));cam.ry=mix(.06,-.02,ramp(t,12.6,16));const x=mix(-1500,-190,k),z=mix(900,0,k);W(t,{k3:.35,k5:2.4*k,lp:[x/100,0,z/100]});cars(t,.9,.35);D.draw(C);C.quad(axx.T,{x,y:800,z,w:760,rx:PI,alpha:.16,blur:16});C.quad(axx.T,{x,y:-10+Math.sin(t*3)*8,z,w:760,rz:-.10*(1-k)});D.reset();for(let i=0;i<500;i++){const l=hash(i),q=(t*2+hash(i+1))%1;D.put(x+(hash(i+2)-.5)*330,-10+(hash(i+3)-.5)*330,z+150+q*900,2.6,i%2?blue:amber,.55*(1-q)*k*l);}D.draw(C);
    }else if(t<22){ // in the palm of your hand
      const e=ramp(t,16,17.2,'out'),s=ramp(t,18.9,19.7,'io');cam.ry=mix(-.10,.07,ramp(t,16,22));cam.z=mix(-200,30,e);W(t,{k3:-.3,k1:.12*ramp(t,18,22),k5:1.4,lp:[-4.8,0,0]});cars(t,.7,-.3);D.draw(C);C.quad(axx.T,{x:-500,y:-20+Math.sin(t*2)*8,z:-60,w:620});
      [['mobile-keyboard',760,-.42,-190,.25],['mobile-trackpad',330,-.16,60,0]].forEach(([n,x,ry,z,d],i)=>{const k=ramp(t,16.2+d,17.2+d,'out'),y=mix(900,-10,k)+Math.sin(t*1.3+i)*7,K=430/470,w=400;C.quad(shell,{x,y,z,w,ry,shadow:.6});C.quad(P[n],{x:x+Math.sin(ry)*4,y,z:z+4,w:404*K,ry,radius:50*K,gain:1.2});});
      const h=ramp(t,17.6,18.3);for(let i=0;i<1500;i++){const u=hash(i),q=(u+t*.45)%1;D.put(mix(-360,170,q),-20-Math.sin(q*PI)*170+(hash(i+1)-.5)*26*Math.sin(q*PI),mix(0,70,q),2.8,i%3?blue:amber,.55*h*Math.sin(q*PI));}D.draw(C);
    }else{const d=ramp(t,21.6,26.5),f=ramp(t,25.8,27.2);cam.y=mix(60,-40,ramp(t,22,27));cam.z=mix(120,0,ramp(t,22,27));W(t,{k0:1-d*.8,k1:mix(.15,1,d),k4:1-d,k3:.12,k5:1-d*.6,c0:[1,.7,.45],lp:[0,0,-1]});cars(t,1-d*.4,.12);D.draw(C);C.quad(axx.T,{x:0,y:mix(-10,-150,f)+Math.sin(t*2)*6,w:mix(700,560,f),z:-40});finale(C,t,26.2,'ANYWHERE',{size:128,y:160,track:.36,color:'#fff1de',brand:'#ffd2a0'});}
  };
  return{duration:31.5,actors:{axx},draw,visible:(a,t)=>t>12.5,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e);axx.r.studio.lightAngle=Math.sin(t*1.3)*.9;axx.r.studio.exposure=1.12;axx.r.angle[0]=-.18+Math.sin(t*.6)*.3;axx.look(t<22?.8:0,0);},
    cues:[[14.4,()=>axx.poke(-.3,0,1.6)],[16,()=>axx.form(2,.9)],[21.9,()=>axx.form(11,1)],[26.2,()=>axx.poke(0,0,1.4)]],
    post:t=>({bars:.128,bloom:.72,streak:.75,rays:.10+.18*ramp(t,22,26),sun:[.48,.54],flash:.3*pulse(t,8.6,.3)+.25*pulse(t,26.2,.4),flashC:[1,.85,.65],ca:.006,grain:.045,vig:.62,fade:ramp(t,.1,1.4,'lin')*(1-ramp(t,30.2,31.5,'lin')),sub:1}),
    sfx:[[.5,'boom',.5],[2.4,'whooshL',.6],[5,'whoosh',.6],[8.1,'down',.5],[8.6,'impact',.9],[9.6,'whoosh',.8],[10.9,'whooshL',.8],[12.7,'riserS',.6],[13.3,'whoosh',.7],[14.4,'liquid',.7],[14.4,'boom',.6],[16.2,'whooshL',.6],[17.2,'pop',.6],[17.5,'pop',.5],[17.7,'shimmer',.7],[22,'taiko',.7],[26.2,'riserS',.9],[26.2,'impact',.9],[26.3,'braam',.5],[27.5,'shimmer',.7]]};
};
