import {plates,line,Dots,ink,cloud,pulse,arc} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb,ease}=window.Cine,PI=Math.PI;
/* 100 bpm. Downbeats from 6.6 s: 9.0, 12.6, 16.2, 21.0, 25.8, 30.6. */
export default async({C,actor})=>{
  const P=await plates(C,['chat','music','screen','settings','acts','personalize','timer','ai','files','converter','commands','textstudio','u-notas','u-tareas-2','u-calculadora','u-temporizador','u-chat-1','u-codigo','u-texto-1','u-traductor','u-lector','u-lapiz','u-catalogo-create','u-dictado-0','u-dictado-1','u-dictado-2','u-dictado-3','voices']);
  const blue=rgb('#157eff'),cyan=rgb('#79e7ff'),violet=rgb('#a14dff'),peach=rgb('#edb58c'),teal=rgb('#079c84'),mint=rgb('#8dfad5'),red=rgb('#ea4228'),sand=rgb('#ffb47a');
  const axx=actor({form:11,palette:0,studio:{roughness:.04}}),team=[actor({form:1,palette:1,seed:1}),actor({form:6,palette:5,seed:2}),actor({form:8,palette:3,seed:3})];
  const wall=Object.keys(P).filter(k=>!k.startsWith('u-dictado')&&k!=='u-lapiz'),D=new Dots(26000),mark=cloud('AXX',5200,{size:250,weight:600,tracking:46});
  const forms=[[21.0,3,2],[22.2,10,4],[23.4,7,3],[24.6,8,5]];
  // Windows that rush past, then collapse into one point.
  const rush=t=>{const s=ramp(t,5.55,6.6,'in'),L=[];for(let i=0;i<34;i++){const a=i*2.39996,r=mix(620,1150,hash(i+40)),z=mix(-5600+i/34*6600+(t-3.9)*2300,-300,s);if(z>1400)continue;const px=Math.cos(a)*r*(1-s),py=Math.sin(a)*r*.66*(1-s);L.push([z,()=>C.quad(P[wall[i%wall.length]],{x:px,y:py,z,ry:-px/1700+s*4*(hash(i)-.5),rx:py/2300,rz:s*3*(hash(i+9)-.5),scale:mix(1.0,.03,s),alpha:clamp((z+5600)/900)*clamp((1400-z)/260),gain:mix(.12,.95,clamp((z+4600)/4200)),sheen:mix(-1,1.4,(t*.5+hash(i))%1),lightC:cyan})]);}
    L.sort((a,b)=>a[0]-b[0]).forEach(x=>x[1]());};
  const draw=t=>{
    D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<3.9){ // 1 · matter, seen too close
      cam.x=mix(-60,40,t/3.9);C.set({t,A:blue,B:violet,pA:[.35,-.1],pB:[-.5,.2],level:.55*ramp(t,.2,2.5),stars:.7});
      C.quad(axx.T,{x:mix(330,120,ramp(t,0,3.9,'lin')),y:mix(260,120,ramp(t,0,3.9,'lin')),w:mix(4300,3700,ramp(t,0,3.9,'lin')),alpha:ramp(t,0,.7)*.8+ramp(t,.4,1.6)*.2});
    }else if(t<6.6){ // 2 · every other window
      cam.rz=mix(-.05,.10,(t-3.9)/2.7);C.set({t,A:blue,B:violet,pA:[0,0],pB:[.4,.3],level:.9,stars:.4});rush(t);
      const s=ramp(t,5.55,6.6,'in');for(let i=0;i<1500;i++){const a=hash(i)*6.283,r=1500*hash(i+7)*(1-ramp(t,5.4+hash(i+3)*.5,6.6,'in'))+4;D.put(Math.cos(a+s*2)*r,Math.sin(a+s*2)*r*.7,0,3.5,i%3?cyan:violet,s*.8);}D.draw(C);
    }else if(t<9.0){ // 3 · birth
      const k=ramp(t,6.6,7.5,'out'),h=t-6.6;cam.z=mix(-260,40,ramp(t,6.6,9.2,'out'));C.set({t,A:blue,B:violet,pA:[0,-.06],pB:[.42,.3],beam:1.5*k,level:1.25,floorY:.30,stars:1});
      C.quad(axx.T,{x:0,y:-70,w:mix(500,1180,k),alpha:clamp(h/.06)});
      C.quad(axx.T,{x:0,y:640,w:1180,rx:PI,alpha:.13*k,blur:16});
      for(let i=0;i<2600;i++){const a=hash(i)*6.283,b=Math.acos(2*hash(i+5)-1),v=(260+1500*hash(i+2)**2)*(1-Math.exp(-h*2.6)),f=Math.exp(-h*(1.1+hash(i+8)*1.8));D.put(Math.sin(b)*Math.cos(a)*v,-70+Math.sin(b)*Math.sin(a)*v+h*h*30,Math.cos(b)*v,2.4+hash(i)*3.4,i%4?cyan:(i%8?violet:peach),f*.9);}D.draw(C);
      line(C,t,[[7.05,'Soy'],[7.28,'Axx.']],{y:368,size:88,out:8.72});
    }else if(t<12.6){ // 4 · point
      const u=t-9;cam.ry=mix(-.10,.05,ramp(t,9,12.6));cam.x=mix(90,-20,ramp(t,9,12.6));cam.z=mix(80,-90,ramp(t,9,12.6));C.set({t,A:violet,B:blue,pA:[-.45,0],pB:[.4,.1],level:1.1});
      const e=ramp(t,9,9.7,'out'),L=arc(470,-6,300,118,-2.4,1.06,.05),q=ramp(t,9.75,10.95),head=L(q);
      C.quad(P['u-notas'],{x:470,y:10,w:mix(660,800,e),ry:mix(-.75,-.16,e),alpha:clamp(u/.12),shadow:.6,sheen:mix(-1,1.2,ramp(t,9.1,10.4)),light:[(head[0]-470),head[1]-10,240,1.5*hold(t,9.7,12.4)],lightC:violet});
      cam.focus=0;C.quad(axx.T,{x:mix(-900,-520,e),y:-10,z:60,w:860});ink(D,L,0,q,[.62,.34,1],{size:8,gain:1.0,head:q<.999?1.4:0});
      // The eye of the pen is Axx's own light.
      if(q<.999)ink(D,v=>{const s=v;return[mix(-330,head[0],s),mix(-20,head[1],s)+Math.sin(s*PI)*-120,40*Math.sin(s*PI)]},0,1,[.34,.5,1],{size:3.2,step:.004,gain:.55*hold(t,9.7,10.98,.1,.1),head:0});D.draw(C);
      line(C,t,[[9.45,'Señala.']],{x:-520,y:400,size:78,out:12.3});const r=ramp(t,11.05,11.55,'out');C.quad(card(C),{x:500,y:272,z:120,w:620,alpha:clamp((t-11.05)/.15),rx:(1-r)*.7,shadow:.7,blur:(1-r)*8,sheen:mix(-1,1.3,ramp(t,11.2,12.2))});
    }else if(t<16.2){ // 5 · speak
      const e=ramp(t,12.6,13.3,'out');cam.ry=mix(.12,-.04,ramp(t,12.6,16.2));cam.z=mix(60,-130,ramp(t,12.6,16.2));C.set({t,A:cyan,B:blue,pA:[.42,0],pB:[-.4,.15],level:.95});
      const st=['u-dictado-0','u-dictado-1','u-dictado-2','u-dictado-3'],i=Math.min(3,Math.floor(clamp((t-13.45)/1.7)*4));
      C.quad(P[st[i]],{x:-430,y:-30,w:mix(760,930,e),ry:mix(.7,.17,e),gain:1.35,alpha:clamp((t-12.6)/.1),shadow:.6,crop:[0,.655,1,1],radius:26,sheen:mix(-1,1.2,ramp(t,12.7,14)),light:[0,60,360,.9],lightC:cyan});
      C.quad(axx.T,{x:mix(900,520,e),y:-20,w:900});
      // Voice leaves the body as light and arrives as text.
      for(let i=0;i<900;i++){const l=(t*1.25+hash(i))%1,s=ease.io(l),y=(hash(i+3)-.5)*150*Math.sin(l*PI);D.put(mix(360,-430,s),mix(-20,0,s)+y+Math.sin(l*18+i)*12*axx.r.motion.output.energy,60*Math.sin(l*PI),3.2,i%3?cyan:blue,.75*Math.sin(l*PI)*hold(t,13.3,15.9)*(.4+axx.r.motion.output.energy*2.2));}D.draw(C);line(C,t,[[12.95,'Habla.']],{x:520,y:380,size:78,out:15.9});
    }else if(t<21){ // 6 · team
      const u=t-16.2,e=ramp(t,16.5,17.6,'io');cam.ry=mix(.08,-.05,ramp(t,16.2,21));cam.x=mix(60,-40,ramp(t,16.2,21));cam.z=mix(120,-140,ramp(t,16.2,17.6));cam.dof=.004;C.set({t,A:blue,B:rgb('#734bff'),pA:[0,0],pB:[.5,.3],level:1.1,floorY:.33});
      C.quad(P['u-codigo'],{x:0,y:-60,z:-520,w:1720,alpha:ramp(t,17.1,17.9)*.95,rx:.04,light:[Math.sin(t*1.7)*620,120,420,.9],lightC:cyan,sheen:mix(-1,1.2,ramp(t,17.3,19.2))});
      const slots=[[-600,40],[-215,150],[610,40]],cols=[rgb('#734bff'),teal,red];
      team.forEach((a,i)=>{const k=ramp(t,16.55+i*.14,17.55+i*.14,'back'),x=mix(0,slots[i][0],k),y=mix(20,slots[i][1],k);C.quad(a.T,{x,y,z:mix(0,60+i*20,k),w:mix(700,600,k),alpha:clamp((t-16.5)*5)});
        for(let j=0;j<160;j++){const l=(t*.8+hash(j+i*200))%1;D.put(mix(230,x,l),mix(110,y,l)-Math.sin(l*PI)*150,30,2.6,cols[i],.6*Math.sin(l*PI)*ramp(t,17.8,18.3));}});
      C.quad(axx.T,{x:mix(0,235,e),y:mix(0,130,e),z:90,w:mix(900,640,e)});D.draw(C);line(C,t,[[17.9,'Un equipo,'],[18.3,'no una respuesta.']],{y:440,size:64,out:20.6});
    }else if(t<25.8){ // 7 · form
      let i=0;while(i<3&&t>=forms[i+1][0])i++;const f=forms[i],u=t-f[0],col=[[cyan,blue],[violet,rgb('#d8a5ff')],[red,sand],[teal,mint]][i],o=[[0,0],[-60,20],[40,-10],[0,0]][i];
      cam.rz=[-.03,.05,-.04,0][i]*(1-ramp(u,0,1.2,'out'));cam.z=mix(260,0,ramp(u,0,.5,'out'))+u*40;C.set({t,A:col[0],B:col[1],pA:[o[0]/900,-.02],pB:[-o[0]/300,.3],beam:.8,level:1.35,floorY:.36});
      C.quad(axx.T,{x:o[0],y:o[1]-20,w:1240});C.quad(axx.T,{x:o[0],y:700,w:1240,rx:PI,alpha:.10,blur:20});line(C,t,[[21.6,'Cambio de forma.']],{y:430,size:62,out:23.1});line(C,t,[[23.55,'Nunca de dueño.']],{y:430,size:62,out:25.5});
    }else if(t<30.6){ // 8 · everything in reach
      const u=t-25.8,sp=u*.42+ramp(t,29.4,30.6,'in')*1.4,sh=ramp(t,29.7,30.6,'in');cam.y=mix(-210,-60,ramp(t,25.8,29.5));cam.rx=mix(.13,.035,ramp(t,25.8,29.5));cam.z=mix(-700,60,ramp(t,25.8,29.6,'out'));cam.dof=.0035;cam.focus=350;
      C.set({t,A:blue,B:violet,pA:[0,-.02],pB:[.45,.25],beam:1,level:1.2,floorY:.32});
      const ring=[];const names=['u-chat-1','u-notas','u-temporizador','u-tareas-2','u-codigo','u-calculadora','music','screen','personalize','u-texto-1','u-traductor','converter','u-lector','files','u-catalogo-create','ai'];
      names.forEach((n,i)=>{for(const row of [0,1]){const a=(i+row*.5)/names.length*6.283+sp*(row?-.7:1),R=mix(row?1250:1000,30,sh);ring.push({n:names[(i+row*7)%names.length],x:Math.sin(a)*R,z:Math.cos(a)*R-420*(1-sh),y:(row?-430:370)*(1-sh),a,row})}});
      ring.push({axx:1,z:-120});ring.sort((a,b)=>a.z-b.z).forEach(r=>{if(r.axx)return C.quad(axx.T,{x:0,y:-20,z:-120,w:880+pulse(t,30.4,.3)*100});const near=clamp((r.z+1500)/2300);C.quad(P[r.n],{x:r.x,y:r.y,z:r.z,ry:r.a,scale:.56*(1-sh*.9),alpha:(1-sh)*clamp((1000-r.z)/160),gain:mix(.22,1.15,near),light:[0,0,300,near*.25],lightC:cyan});});
    }else{ // 9 · name
      const u=t-30.6,k=ramp(t,31.0,32.3,'io');cam.z=mix(90,0,ramp(t,30.6,34,'out'));C.set({t,A:blue,B:violet,pA:[0,-.14],pB:[.4,.3],beam:1.1*ramp(t,30.6,31.4),level:1.05*(1-ramp(t,35,36)*.3),floorY:.34});
      C.quad(axx.T,{x:0,y:mix(-20,-170,k),w:mix(1040,720,k)});
      for(let i=0;i<mark.length;i++){const m=mark[i],d=hash(i+1)*.55,q=ramp(t,31.1+d,32.3+d),a=hash(i)*6.283+q*3,r=260*(1-q);const bx=Math.cos(a)*r*1.5,by=-170+Math.sin(a)*r;D.put(mix(bx,m[0],q)+Math.sin(i+t*2)*20*(1-q),mix(by,m[1]+215,q)-Math.sin(q*PI)*90,Math.sin(q*PI)*120,mix(3.4,2.3,q),i%5?[.75,.86,1]:cyan,mix(.8,.5,q)*clamp((t-31)*4)*(1-ramp(t,32.6,33.3)));}D.draw(C);
      C.quad(C.text('AXX',{size:250,weight:600,tracking:.184}),{x:23,y:226,alpha:ramp(t,32.45,33.1)});
      line(C,t,[[33.0,'Tú decides.'],[33.35,'Yo me encargo.']],{y:412,size:46,weight:400,color:'#aab4c8',rise:12});
    }
  };
  let cardT=null;const card=()=>{if(cardT)return cardT;const c=document.createElement('canvas');c.width=1240;c.height=300;const x=c.getContext('2d');x.beginPath();x.roundRect(4,4,1232,292,44);x.fillStyle='#1d2130';x.fill();x.strokeStyle='#4b4a86';x.lineWidth=3;x.stroke();x.fillStyle='#b9a7ff';x.font='600 34px "Segoe UI Variable Text","Segoe UI"';x.fillText('Magic Pen',56,78);x.fillStyle='#eef1fa';x.font='500 46px "Segoe UI Variable Text","Segoe UI"';x.fillText('Al amanecer la luz dura unos 20 minutos.',56,158);x.fillStyle='#a9b2c7';x.font='400 40px "Segoe UI Variable Text","Segoe UI"';x.fillText('Llega antes y monta el trípode a oscuras.',56,226);return cardT=C.upload(c,null,2);};
  return{duration:36,actors:{axx,a:team[0],b:team[1],c:team[2]},draw,sub:1,body:t=>t<3.95?2200:1100,
    visible:(a,t)=>a===axx?(t<3.92||t>6.55):t>16.15&&t<21,
    act(t,e){const talk=(t>12.6&&t<16.2)?'speaking':t>16.2&&t<21?'processing':'idle';axx.r.activeState='idle';axx.r.motion.setState(talk==='speaking'?'speaking':'idle',talk==='speaking'?e:e*.25);
      axx.r.studio.lightAngle=t<3.9?mix(-2.7,.5,ramp(t,.2,3.9,'io')):t<9?mix(-1.4,0,ramp(t,6.6,8.6,'out')):t>21&&t<25.8?Math.sin((t-21)*2.2)*.7:0;axx.r.studio.exposure=t<3.9?1.25:1.12;
      axx.r.angle[0]=t<3.9?mix(-.9,.1,t/3.9):t<9?-.18+(1-ramp(t,6.6,8.4,'out'))*-3.4:t<21?-.18+Math.sin(t*.6)*.25:t<25.8?(t-21)*.75:-.18+Math.sin((t-25.8)*.5)*.3;
      if(t>9&&t<12.6)axx.look(.8,.05);else if(t>12.6&&t<16.2)axx.look(-.8,.1);else axx.look(0,0);},
    cues:[[6.6,()=>{axx.poke(0,0,1.5)}],[7.3,()=>axx.poke(.3,.2,.8)],[9.72,()=>axx.poke(.7,.1,.9)],[12.6,()=>axx.form(5,.8)],[16.2,()=>{axx.form(11,.7);axx.poke(0,0,1.5)}],[16.5,()=>axx.poke(-.4,.2,1.4)],
      [20.6,()=>axx.form(3,.45)],...forms.slice(1).map(f=>[f[0]-.16,()=>axx.form(f[1],.42)]),...forms.map(f=>[f[0],()=>{axx.r.palette=f[2];axx.poke(.2,.2,1.1)}]),[25.6,()=>axx.form(11,.7)],[25.8,()=>{axx.r.palette=0}],[30.5,()=>axx.poke(0,0,1.5)]],
    post(t){const f=pulse(t,6.6,.34)*(t>=6.6),c=[9,12.6,16.2,21,22.2,23.4,24.6,25.8,30.6].reduce((a,x)=>Math.max(a,pulse(t,x,.22)),0);
      return{bars:.128*(1-ramp(t,6.6,7.3,'out')),flash:Math.max(f*.9,c*.05),flashC:[.92,.97,1],rays:t>6.6&&t<9?1.1*pulse(t,6.6,2.6)+.25:t>30.6?.5*pulse(t,30.6,1.5)+.12:0,sun:t<9?C.screen(0,-70).map((v,i)=>i?1-(-v*.5+.5)-0:v):[.5,.6],streak:t<3.9?1.2:.55,bloom:.6+f*1.1,ca:.006+f*.03+c*.01,fade:ramp(t,0,.25,'lin')*(1-ramp(t,35.2,36,'lin')),grain:.032,sub:(t>3.9&&t<6.62)?14:(t<9.7&&t>9)||(t>12.6&&t<13.3)||(t>21&&t<25.8&&[21,22.2,23.4,24.6].some(x=>t-x<.4&&t>=x))||t>29.4&&t<30.6?4:1};},
    sfx:[[.5,'boom',.7],[2.6,'liquid',.4],[3.9,'whoosh',.8],[4.6,'whooshL',.7],[5.2,'whoosh',.8],[5.7,'whooshL',.7],[6.6,'riser',1],[6.6,'impact',1.1],[7.05,'shimmer',.8],[9,'whoosh',.9],[9.7,'pen',1.3],[11.05,'pop',.8],[11.2,'shimmer',.35],[12.6,'whooshL',.9],[12.62,'liquid',.6],[13.4,'type',.7],[14.6,'type',.5],[16.2,'boom',.9],[16.55,'liquid',.9],[16.7,'liquid',.7],[16.85,'liquid',.7],[17.3,'whoosh',.6],[21,'riserS',.8],[21,'impact',.7],[22.2,'liquid',1],[22.2,'boom',.7],[23.4,'liquid',1],[23.4,'boom',.7],[24.6,'liquid',1],[24.6,'boom',.7],[25.8,'whoosh',1],[27.2,'whooshL',.4],[30.6,'riser',1],[30.6,'impact',1.2],[31.3,'shimmer',.7],[32.6,'boom',.6]]};
};
