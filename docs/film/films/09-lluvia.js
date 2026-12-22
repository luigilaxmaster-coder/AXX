import {plates,Dots,pulse,finale,paint} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* Noir. A wet street of windows that all want something; one light turns them off. Cuts: 4, 8.8, 12.6, 18, 22. */
const CITY=`
// k0 lights alive, k1 rain, k2 travel, k3 glare of the notices
vec3 wall(vec2 q,float side){vec2 g=vec2(q.x*.62,q.y*.82),id=floor(g),f=fract(g);float r=h(id+side*31.);float w=smoothstep(.12,.2,f.x)*smoothstep(.88,.8,f.x)*smoothstep(.16,.24,f.y)*smoothstep(.84,.76,f.y);
  float on=step(.52,r)*step(r,.52+.48*k0);vec3 col=r>.86?c0:(r>.72?c1:vec3(1.,.72,.42));float fl=r>.90?.55+.45*sin(t*(6.+r*30.)+r*90.):1.;vec3 c=vec3(.0035,.0045,.008)*(.5+n(q*3.))+col*w*on*fl*.32*(.5+.7*h(id+9.));
  vec2 s=vec2(q.x*.115+side*.37,q.y*.17),si=floor(s),sf=fract(s);float sr=h(si+side*7.+2.);float sg=smoothstep(.06,.09,sf.x)*smoothstep(.55,.52,sf.x)*smoothstep(.2,.24,sf.y)*smoothstep(.72,.68,sf.y);float line=step(.35,fract(sf.y*9.))*step(.12,sf.x)*step(sf.x,.13+.35*h(vec2(floor(sf.y*9.),sr)));
  float live=step(.60,sr)*step(sr,.60+.4*k0);c=mix(c,(sr>.8?c0:c1)*(.16+line*1.5)*k3*(.8+.2*sin(t*9.+sr*50.)),sg*live);return c;}
vec3 street(vec3 ro,vec3 rd){float s=1e5;vec3 c=vec3(0);float W=11.5;if(abs(rd.x)>1e-4){s=((rd.x>0.?W:-W)-ro.x)/rd.x;vec3 q=ro+rd*s;float side=rd.x>0.?1.:0.;float top=15.+floor(h1(floor(q.z*.09)+side*9.)*5.)*4.;if(q.y<top)c=wall(vec2(q.z-k2,q.y+4.),side);else s=1e5;}
  vec3 fog=mix(c0,c1,.5+.5*sin(rd.x*3.))*.030*k0+vec3(.006,.008,.014);return mix(fog*(1.-.7*smoothstep(0.,.7,rd.y)),c,exp(-min(s,1e4)*.024)*step(s,9e4));}
vec3 world(vec3 ro,vec3 rd,vec2 p){vec3 c;float s=rd.y<-.001?(-3.9-ro.y)/rd.y:1e4;if(abs(ro.x+rd.x*s)<11.5&&s<9e3){vec3 q=ro+rd*s;vec2 g=vec2(q.x,q.z-k2);float pud=smoothstep(.42,.62,fbm(g*.33));vec2 b=vec2(n(g*5.+t*.4),n(g*5.-t*.4+9.))-.5;
    for(int i=0;i<3;i++){vec2 u=g*(1.1+float(i)*.5),id=floor(u);vec2 o2=vec2(h(id),h(id+3.7))*.6+.2;float a=fract(t*1.3+h(id+7.)),d=length(fract(u)-o2);b+=k1*normalize(fract(u)-o2+1e-4)*sin((d-a*.45)*55.)*exp(-abs(d-a*.45)*22.)*(1.-a)*.8;}
    vec3 r=normalize(vec3(rd.x+b.x*mix(.16,.05,pud),-rd.y+b.y*.05,rd.z));c=street(vec3(q.x,-3.89,q.z),r)*mix(.42,1.,pud)*.95;
    vec3 L=lp-q;c+=c2*(.35/(1.+dot(L,L)*.22))*mix(.5,1.,pud);c=mix(vec3(.006,.008,.014),c,exp(-s*.012));}
  else c=street(ro,rd);
  float dl=length(cross(rd,lp-ro));c+=c2*.05/(1.+dl*dl*.35);
  for(int i=0;i<4;i++){float z=1.+float(i)*.8;vec2 u=vec2(p.x*(22.*z)+p.y*2.2,p.y*1.6*z+t*(3.4+z*.4));vec2 id=floor(vec2(u.x,u.y+h1(floor(u.x)+float(i)*13.)*7.));float r=h(id+float(i)*5.);float f=fract(u.y+h1(floor(u.x)+float(i)*13.)*7.);c+=(mix(c0,c1,r)*.5+.5)*k1*.085/z*step(.62,r)*smoothstep(.5,.0,abs(fract(u.x)-.5)*5.)*smoothstep(0.,.35,f)*smoothstep(.75,.35,f);}
  return c;}`;
export default async({C,actor})=>{
  const P=await plates(C,['u-temporizador','u-tareas-2','u-notas']),D=new Dots(16000),pink=rgb('#ff2f7e'),teal=rgb('#1fd3e8'),amber=rgb('#ffbf73');
  const axx=actor({form:11,palette:4,studio:{roughness:.03}});
  const F='"Segoe UI Variable Text","Segoe UI"',note=(a,b,c)=>paint(C,420,112,x=>{x.beginPath();x.roundRect(2,2,416,108,20);x.fillStyle='rgba(20,22,34,.94)';x.fill();x.strokeStyle=c;x.lineWidth=2;x.stroke();x.fillStyle=c;x.beginPath();x.arc(44,56,17,0,7);x.fill();x.fillStyle='#fff';x.font='600 24px '+F;x.fillText(a,80,50);x.fillStyle='#a9b0c4';x.font='400 20px '+F;x.fillText(b,80,80);});
  const M=[['14 mensajes sin leer','Grupo del trabajo','#ff2f7e'],['Reunión en 5 minutos','Sala 2','#1fd3e8'],['Actualización disponible','Reiniciar ahora','#ffbf73'],['Llamada perdida','Hace un momento','#ff2f7e'],['Oferta de última hora','Solo hoy','#1fd3e8'],['¿Sigues ahí?','Han respondido','#ffbf73'],['Batería al 12 %','Conecta el cargador','#ff2f7e'],['Nueva publicación','A 48 personas les gusta','#1fd3e8'],['Recordatorio','Vence esta noche','#ffbf73'],['Archivo compartido','Presupuesto final','#1fd3e8']].map(m=>note(...m));
  const digits='0123456789:'.split('').reduce((o,c)=>(o[c]=C.text(c,{size:300,weight:200,tracking:0}),o),{}),clock=(s,o)=>{const W=c=>c===':'?84:170;let w=[...s].reduce((a,c)=>a+W(c),0),x=(o.x||0)-w/2;for(const c of s){C.quad(digits[c],{...o,x:x+W(c)/2});x+=W(c);}};
  const swarm=(t,a,k)=>{const L=[];for(let i=0;i<34;i++){const s=a+i*.12;if(t<s)continue;const u=t-s,g=hash(i)*6.283,R=mix(1500,500+hash(i+2)*560,ramp(u,0,.55,'out')),blow=ramp(t,k,k+.55+hash(i)*.25,'in');const x=Math.cos(g)*R*1.1*(1+blow*2.2),y=Math.sin(g)*R*.45-20-blow*200*(hash(i+5)-.4),z=mix(-500,320,hash(i+7))+blow*500;L.push([z,()=>C.quad(M[i*7%10],{x,y,z,w:380,ry:-x/2600,rz:Math.sin(t*9+i)*.025+(hash(i+1)-.5)*.2+blow*2*(hash(i)-.5),alpha:clamp(u/.1)*(1-blow),blur:blow*18,shadow:.5})]);}L.sort((a,b)=>a[0]-b[0]).forEach(q=>q[1]());};
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});const shake=t>8.6&&t<12.6?ramp(t,9,12.4)*9:0;
    const quiet=ramp(t,12.65,14.4),W=o=>C.world(CITY,{t,k0:1-quiet*.94,k1:1-ramp(t,15.5,19)*.85,k2:t*1.1,k3:1.1*(1-quiet),c0:pink,c1:teal,c2:amber,lp:[0,-.2,0],...o});
    if(t<4){cam.y=mix(-640,-170,ramp(t,0,4.4));cam.rx=mix(-.10,.02,ramp(t,0,4));cam.ry=.09;W({k2:t*1.6,lp:[0,-90,0]});
    }else if(t<8.8){const u=t-4;cam.x=mix(-160,60,u/4.8);cam.ry=mix(-.30,-.04,ramp(t,4,8.8));cam.y=-60;cam.z=mix(-60,160,u/4.8);W({c2:amber.map(v=>v*.35),lp:[0,-3,0]});C.quad(axx.T,{x:0,y:660,w:380,rx:PI,alpha:.28,blur:12});C.quad(axx.T,{x:0,y:130,w:380});swarm(t,5.1,99);
    }else if(t<12.6){const u=t-8.8;cam.x=(hash(Math.floor(t*30))-.5)*shake;cam.y=-20+(hash(Math.floor(t*30)+3)-.5)*shake;cam.rz=mix(.03,-.05,u/3.8);cam.z=mix(80,330,ramp(t,8.8,12.6,'in'));cam.dof=.004;W({c2:amber.map(v=>v*.35),lp:[0,-.5,0]});C.quad(axx.T,{x:0,y:20,w:520});swarm(t,7.2,99);
    }else if(t<18){ // the gesture that turns everything off
      const u=t-12.6,k=ramp(t,12.6,13.3,'out');cam.z=mix(-160,60,k)+u*6;cam.y=-20;W({c2:amber.map(v=>v*mix(3,1,k)),lp:[-3.6,.2,0]});if(t<13.7)swarm(t,7.2,12.6);C.quad(axx.T,{x:mix(0,-430,ramp(t,12.9,14.2)),y:800,w:640,rx:PI,alpha:.22,blur:14});C.quad(axx.T,{x:mix(0,-430,ramp(t,12.9,14.2)),y:0,w:mix(900,700,k)});
      const e=ramp(t,13.7,14.7,'out'),s=Math.max(0,1500-Math.floor(Math.max(0,t-15.2)));if(e>0){clock(`${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`,{x:330,y:-10,alpha:e,blur:(1-e)*20,tint:[1,.86,.66],gain:1.1});clock(`${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`,{x:330,y:770,rx:PI,alpha:e*.12,blur:16,tint:[1,.8,.55]});}
    }else if(t<22){ // breathe
      const u=t-18,b=.5-.5*Math.cos(u*PI/2);cam.z=mix(330,250,u/4)+b*70;cam.y=-10;W({c2:amber.map(v=>v*(.6+b)),lp:[0,.1,0]});C.quad(axx.T,{x:0,y:800,w:900,rx:PI,alpha:.2,blur:16});C.quad(axx.T,{x:0,y:0,w:800*(1+b*.05)});for(let i=0;i<900;i++){const a=hash(i)*6.283,q=(hash(i+1)+u*.18)%1,R=(300+q*760);D.put(Math.cos(a)*R,Math.sin(a)*R*.55,(hash(i+4)-.5)*400,2.6,amber,.35*Math.sin(q*PI)*(.3+b));}D.draw(C);
    }else{const u=t-22,f=ramp(t,24.6,26);cam.y=mix(-120,-10,ramp(t,22,25));cam.z=mix(140,-30,ramp(t,22,26));W({lp:[0,1,0]});C.quad(P['u-tareas-2'],{x:-560,y:-30,z:-200,w:520,ry:.4,gain:.9,alpha:ramp(t,22.1,22.9)*(1-f)});C.quad(P['u-temporizador'],{x:560,y:-30,z:-200,w:520,ry:-.4,gain:.9,alpha:ramp(t,22.3,23.1)*(1-f)});C.quad(axx.T,{x:0,y:900,w:600,rx:PI,alpha:.16,blur:16});C.quad(axx.T,{x:0,y:mix(-10,-150,f),w:mix(640,540,f)});finale(C,t,25.2,'LLUVIA',{size:150,y:172,track:.5,color:'#fff1dd',brand:'#ffbf73'});}
  };
  return{duration:30,actors:{axx},draw,visible:(a,t)=>t>3.9,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e*.8);axx.r.palette=t<12.6?4:6;axx.r.studio.lightAngle=Math.sin(t*.5)*.5;axx.r.studio.exposure=1.12;axx.r.angle[0]=-.18+Math.sin(t*.45)*.3;axx.look(t>14&&t<18?.8:0,0);},
    cues:[[8.8,()=>axx.form(3,.8)],[12.6,()=>{axx.form(0,.5);axx.poke(0,0,2.2)}],[17.8,()=>axx.form(2,1)],[21.8,()=>axx.form(11,.9)],[25.2,()=>axx.poke(0,0,1.5)]],
    post:t=>({bars:.128,bloom:.75,streak:t<13?1.1:.6,rays:.08,flash:.95*pulse(t,12.6,.45)+.35*pulse(t,25.2,.4)+.4*pulse(t,.9,.25)*(t>.9),flashC:t<4?[.7,.8,1]:[1,.86,.66],ca:.007+(t>9&&t<12.6?.012*ramp(t,9,12.6):0),grain:.045,vig:.75,fade:ramp(t,0,.8,'lin')*(1-ramp(t,28.8,30,'lin')),sub:t>12.55&&t<13.4?4:1}),
    sfx:[[.9,'thunder',1],[4,'boom',.6],[5.1,'pop',.7],[5.5,'pop',.6],[5.9,'tick',1],[6.3,'pop',.7],[6.6,'tick',1],[7,'pop',.7],[7.3,'pop',.7],[7.6,'tick',1],[7.9,'pop',.8],[8.2,'pop',.8],[8.8,'braam',.7],[9.6,'pop',.8],[9.9,'pop',.8],[10.2,'pop',.9],[10.5,'pop',.9],[10.8,'pop',.9],[12.6,'riser',1.2],[12.6,'impact',1.2],[12.7,'down',.8],[15.2,'tick',.8],[16.2,'tick',.8],[17.2,'tick',.8],[18.1,'heart',.7],[20.1,'heart',.7],[25.2,'riserS',.8],[25.2,'taiko',1],[25.3,'braam',.6],[26.4,'thunder',.45]]};
};
