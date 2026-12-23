import {plates,line,Dots,ink,cloud,pulse,arc,paint,answer,sign} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb,ease}=window.Cine,PI=Math.PI;
/* 90 bpm, bar 2.667 s. A black world where the only lamp is the ink. Cuts: 5.33, 10.67, 13.33, 20. */
export default async({C,actor})=>{
  const P=await plates(C,['u-lapiz']),V=[.62,.34,1],violet=rgb('#8b5cff'),pink=rgb('#ff7ad9'),gold=rgb('#ffd9a0'),blue=rgb('#3b6bff');
  const axx=actor({form:7,palette:1,studio:{roughness:.03}}),D=new Dots(30000),mark=cloud('Magic Pen',5200,{size:150,weight:600});
  // Total eclipse at second contact, drawn once. The bead sits on the upper-right limb.
  const R=205,bead=[R*Math.cos(-.72),R*Math.sin(-.72)];
  const sky=paint(C,1500,900,(x,w,h)=>{x.fillStyle='#05060c';x.fillRect(0,0,w,h);x.save();x.beginPath();x.rect(0,0,w,h);x.clip();for(let i=0;i<260;i++){x.fillStyle=`rgba(210,220,255,${.1+.5*hash(i)**3})`;x.beginPath();x.arc(hash(i+2)*w,hash(i+5)*h,.5+hash(i+9)*1.1,0,7);x.fill();}
    x.translate(w/2,h/2);x.globalCompositeOperation='lighter';let g=x.createRadialGradient(0,0,R*.94,0,0,R*2.6);g.addColorStop(0,'rgba(225,232,255,.85)');g.addColorStop(.09,'rgba(170,190,245,.38)');g.addColorStop(.35,'rgba(90,110,190,.12)');g.addColorStop(1,'rgba(40,50,120,0)');x.fillStyle=g;x.beginPath();x.arc(0,0,R*2.6,0,7);x.fill();
    for(let i=0;i<900;i++){const a=hash(i)*6.283,k=.5+.5*Math.abs(Math.cos(a*1.0+.5))**1.6,l=R*(1.1+k*1.15*hash(i+31)**1.3);const q=x.createLinearGradient(Math.cos(a)*R*.98,Math.sin(a)*R*.98,Math.cos(a)*l,Math.sin(a)*l);q.addColorStop(0,'rgba(215,225,255,.10)');q.addColorStop(1,'rgba(140,160,230,0)');x.strokeStyle=q;x.lineWidth=.6+hash(i+3)*3.4;x.beginPath();x.moveTo(Math.cos(a)*R*.98,Math.sin(a)*R*.98);x.quadraticCurveTo(Math.cos(a+.02)*l*.7,Math.sin(a+.02)*l*.7,Math.cos(a+(hash(i+7)-.5)*.16)*l,Math.sin(a+(hash(i+7)-.5)*.16)*l);x.stroke();}
    x.globalCompositeOperation='source-over';g=x.createRadialGradient(-40,40,20,0,0,R);g.addColorStop(0,'#0a0b13');g.addColorStop(1,'#040409');x.fillStyle=g;x.beginPath();x.arc(0,0,R,0,7);x.fill();
    x.globalCompositeOperation='lighter';x.strokeStyle='rgba(255,120,150,.55)';x.lineWidth=2.4;x.beginPath();x.arc(0,0,R,-1.25,-.2);x.stroke();for(const[r,a]of[[150,.13],[74,.32],[30,.9],[13,1]]){g=x.createRadialGradient(...bead,0,...bead,r);g.addColorStop(0,`rgba(255,248,232,${a})`);g.addColorStop(1,'rgba(255,190,120,0)');x.fillStyle=g;x.beginPath();x.arc(...bead,r,0,7);x.fill();}x.restore();});
  const card=answer(C,{w:560,tag:'Magic Pen',title:'Anillo de diamante',body:['El último rayo de Sol pasa entre los','valles del borde de la Luna.','Dura apenas unos segundos.']});
  // A question mark as one breathable stroke, then its dot.
  const q=u=>{if(u<.72){const a=mix(-2.95,1.35,u/.72);return[Math.cos(a)*190,-150+Math.sin(a)*165,Math.sin(u*9)*70];}const k=(u-.72)/.28;return[mix(42,0,ease.out(k)),mix(11,175,k),Math.sin(u*9)*70];};
  const ring=arc(bead[0]*1.3,bead[1]*1.3,152,118,-2.2,1.09,.045),ring2=arc(-330+0,0,1,1,0,1);
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<5.33){ // the question
      cam.ry=mix(-.42,0,ramp(t,0,3.9));cam.x=mix(-560,0,ramp(t,0,3.9));cam.z=mix(300,-60,ramp(t,0,5));
      const e=ramp(t,.15,2.5),out=ramp(t,3.75,5.2,'in');C.set({t,A:violet,B:blue,pA:[0,.05],pB:[.5,.2],level:.42*e*(1-out*.4),stars:.5});
      C.quad(axx.T,{x:0,y:-10,z:-420,w:1250,alpha:1,gain:(.10+.42*hold(t,.5,5,1.4,.5))*(1-out*.4)});
      for(let u=0;u<e;u+=.0011){const p=q(u),h=Math.exp(-(e-u)*22)*(e<1),k=hash(u*991),d=out*(1+k*2.4);const a=k*6.283;D.put(p[0]+Math.cos(a)*(7*hash(u*77)+d*560),p[1]+Math.sin(a)*(7*hash(u*77)+d*330),p[2]+d*500*(hash(u*13)-.3),7+h*10,[V[0]+h,V[1]+h,V[2]+h],(.5+h)*(1-out));}
      if(t>2.5){const b=ramp(t,2.55,2.85,'back');for(let i=0;i<260;i++){const a=hash(i)*6.283,r=17*Math.sqrt(hash(i+3))*b*(1+out*30*hash(i+5));D.put(Math.cos(a)*r,262+Math.sin(a)*r,0,7,V,.6*(1-out));}}
      for(let i=0;i<500;i++){const s=hash(i)*e,p=q(s),age=t-.15-s*2.35;if(age>0&&age<2.2)D.put(p[0]+(hash(i+3)-.5)*70*age,p[1]+age*age*60*hash(i+4)+(hash(i+5)-.5)*40*age,p[2]+(hash(i+6)-.5)*70*age,3.2,V,(1-age/2.2)*.8);}
      D.draw(C);line(C,t,[[3.95,'Se señalan.']],{y:30,size:104,out:5.0});
    }else if(t<13.33){ // the picture, and the gesture
      const z=ramp(t,10.2,11.6),u=t-5.33;cam.z=mix(mix(240,-20,ramp(t,5.33,10,'out')),-1050-(t-11)*30,z);cam.x=mix(mix(-50,0,ramp(t,5.33,10)),bead[0]*1.3,z);cam.y=mix(0,bead[1]*1.3,z);cam.ry=mix(-.16,.05,ramp(t,5.33,10))*(1-z);cam.rz=z*.12*ramp(t,10.6,13.4);
      const s=ramp(t,6.55,8.5),h=ring(s);C.set({t,A:violet,B:gold,pA:[h[0]/1080,h[1]/1080],pB:[0,0],level:.5,stars:.4});
      C.quad(sky,{x:0,y:0,w:1950,alpha:ramp(t,5.33,5.9),gain:mix(.5,1.05,ramp(t,5.33,7))+z*.15,light:[h[0],h[1],230,1.4*hold(t,6.5,13.2)],lightC:violet,radius:34});
      if(t>6.5){ink(D,ring,0,s,V,{size:mix(9,3.4,z),step:.0016,gain:1.05*(1-ramp(t,12.6,13.2)*.4),head:s<.999?1.7:0});for(let i=0;i<420;i++){const v=hash(i)*s,p=ring(v),age=t-6.55-v*1.95;if(age>0&&age<1.6)D.put(p[0]+(hash(i+3)-.5)*90*age,p[1]+(hash(i+5)-.5)*70*age+age*age*30,(hash(i+6))*130*age,3,V,(1-age/1.6)*.7);}}
      if(t>10.7){const k=(t-10.7)/1.4%1;for(let i=0;i<420;i++){const a=i/420*6.283;D.put(bead[0]*1.3+Math.cos(a)*mix(118,22,k),bead[1]*1.3+Math.sin(a)*mix(92,18,k),0,1.9,[.9,.8,1],.55*Math.sin(k*PI)*(t<12.9));}}
      D.draw(C);C.quad(P['u-lapiz'],{x:0,y:362,z:0,w:640,crop:[0,0,1,.0565],radius:16,alpha:hold(t,5.7,10.1),shadow:.5});
      const g=ramp(t,8.6,10.3,'out');if(t<11)C.quad(axx.T,{x:mix(-1250,-760,g),y:190,z:120,w:620,alpha:1-ramp(t,10.4,10.9)});
      line(C,t,[[6.45,'Rodea.']],{x:-640,y:-20,size:96,out:8.7});
    }else if(t<20){ // the answer beside the drawing
      const k=ramp(t,13.33,14.6,'out');cam.ry=mix(.13,-.03,ramp(t,13.33,20));cam.x=mix(200,0,ramp(t,13.33,17))+260*ramp(t,16.6,19.8);cam.y=-40*ramp(t,16.6,19.8);cam.z=mix(-420,60,k)-430*ramp(t,16.6,19.8);C.set({t,A:violet,B:blue,pA:[-.35,0],pB:[.45,.1],level:1});
      C.quad(sky,{x:-380,y:-10,w:1040,ry:.16,shadow:.7,radius:26,gain:1.05,sheen:mix(-1,1.3,ramp(t,14.4,16.4)),light:[bead[0]*.72,bead[1]*.72,130,1.2],lightC:violet});
      const cx=-380+bead[0]*.693*.985,cy=-10+bead[1]*.693,r=arc(cx,cy,86,66,-2.2,1.09,.045);ink(D,r,0,1,V,{size:5,step:.003,head:0});
      const s=ramp(t,14.3,15.1),L=v=>[mix(cx+80,285,v),mix(cy,-175,v)-Math.sin(v*PI)*70,60*Math.sin(v*PI)];ink(D,L,0,s,V,{size:4.6,step:.003,head:s<.99?1.4:0});
      for(let i=0;i<160;i++){const v=(hash(i)+t*.42)%1;const p=L(v);if(v<s)D.put(p[0],p[1]+(hash(i+4)-.5)*14,p[2],3.4,[.9,.75,1],.7*Math.sin(v*PI));}D.draw(C);
      const o=ramp(t,14.95,15.55,'out');C.quad(card,{x:560,y:-130,z:70,ry:mix(-.7,-.12,o),w:600,alpha:clamp((t-14.95)/.14),blur:(1-o)*9,shadow:.7,sheen:mix(-1,1.4,ramp(t,15.4,17))});
      C.quad(axx.T,{x:560,y:225,z:120,w:620,alpha:ramp(t,13.33,13.7)});
    }else{ // name
      const k=ramp(t,20,21.4,'out');cam.z=mix(220,0,k);C.set({t,A:violet,B:pink,pA:[0,-.14],pB:[.45,.3],beam:.8*k,level:.95,floorY:.36});C.quad(axx.T,{x:0,y:-130,w:mix(1060,800,k)});
      const r=arc(0,-130,mix(430,300,k),mix(150,88,k),t*1.3,.8,.0);ink(D,r,0,ramp(t,20,21),V,{size:6,step:.0018,gain:.8*(1-ramp(t,23.6,25)),head:1.2});sign(C,D,t,21.2,{mark,title:'Magic Pen',size:150,sub:'Pregunta con la mano',color:[.8,.66,1],from:[0,-130]});
    }};
  return{duration:26,actors:{axx},draw,visible:(a,t)=>t<11||t>13.3,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState(t>14&&t<17.6?'speaking':'idle',e*.8);axx.r.studio.lightAngle=t<5.3?mix(-1.6,1.6,t/5.3):Math.sin(t*.5)*.5;axx.r.studio.exposure=1.1;axx.r.angle[0]=t<5.3?t*.35-.9:-.18+Math.sin(t*.7)*.25;axx.look(t>8&&t<11?.9:t>13.3&&t<20?-.6:0,t>13.3&&t<20?-.35:-.05);},
    cues:[[5.33,()=>axx.form(11,.8)],[8.6,()=>axx.poke(.6,0,1.1)],[13.33,()=>axx.form(4,.8)],[15,()=>axx.poke(0,.5,1.2)],[20,()=>{axx.form(7,.9);axx.poke(0,0,1.6)}]],
    post:t=>({bars:.10*(1-ramp(t,13.33,14.1,'out')),bloom:t<5.33?.9:.7,streak:t<5.33?1.1:.6,rays:t<13.33&&t>5.33?.35:.12,sun:t<13.33?C.screen(bead[0]*1.3,bead[1]*1.3).map((v,i)=>i?1-v:v):[.5,.62],th:.6,flash:.8*pulse(t,5.33,.3)+.25*pulse(t,13.33,.3)+.35*pulse(t,20,.35),flashC:[.86,.78,1],ca:.008,fade:ramp(t,0,.3,'lin')*(1-ramp(t,25.3,26,'lin')),grain:.032,sub:(t>10.2&&t<11.6)||(t>13.33&&t<13.8)||(t>4.4&&t<5.33)?5:1}),
    sfx:[[.2,'pen',1.2],[.9,'pen',1.1],[1.7,'pen',1],[2.6,'pop',.9],[2.62,'boom',.6],[4,'boom',.7],[5.33,'riserS',1],[5.33,'impact',1.1],[5.7,'tick',.8],[6.55,'pen',1.7],[7.4,'pen',1.6],[8.5,'shimmer',.4],[9,'liquid',.7],[11,'whoosh',1],[10.75,'tick',.8],[11.4,'tick',.6],[12.1,'tick',.6],[13.33,'riserS',.6],[13.33,'boom',1],[14.3,'pen',1.2],[14.95,'pop',.9],[15,'shimmer',.6],[15.05,'liquid',.5],[20,'whooshL',1],[20,'impact',.9],[21.4,'shimmer',.8],[22.6,'boom',.5]]};
};
