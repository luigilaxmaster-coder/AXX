import {plates,line,Dots,cloud,pulse,paint,sign} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* 120 bpm. A sea whose surface is the recorded voice, played outward from the speaker. Cuts: 4, 6, 11, 15, 19.5. */
export default async({C,data,actor})=>{
  const P=await plates(C,['u-dictado-0','u-dictado-1','u-dictado-2','u-dictado-3','u-lector','u-traductor','transcript']);
  const sea=rgb('#0a7fb8'),aqua=rgb('#5ff0e0'),deep=rgb('#1236a8'),foam=rgb('#d8fbff'),warm=rgb('#ffc48a');
  const axx=actor({form:5,palette:2,studio:{roughness:.03}}),D=new Dots(60000),mark=cloud('Voz',4600,{size:190,weight:600}),idea=cloud('una idea',5200,{size:210,weight:500});
  const E=t=>{const e=data.env;if(!e)return .3+.3*Math.sin(t*9)**2;const i=t*60,k=Math.floor(i);return mix(e[k]||0,e[k+1]||0,i-k);};
  // Height field: each ring carries the loudness spoken when it left the centre.
  const water=(t,o)=>{const{x=0,y=330,z=-200,R=2300,amp=230,cols=260,rows=120,k=1,c0=sea,c1=foam}=o;for(let j=0;j<rows;j++)for(let i=0;i<cols;i++){const px=(i/(cols-1)-.5)*R*2+(hash(j)*8),pz=-1900+j/(rows-1)*2900,d=Math.hypot(px-x,pz-z),e=E(t-d/1500),w=Math.sin(d*.017-t*7.5)*e*amp*Math.exp(-d/1500)+Math.sin(px*.0042+t*1.1)*13+Math.sin(pz*.006-t*.9+px*.002)*11,h=clamp(e*Math.exp(-d/1300)*1.3-.05);D.put(px,y-w-e*amp*.35*Math.exp(-d/700),pz,3.6+h*4.5,[mix(c0[0],c1[0],h),mix(c0[1],c1[1],h),mix(c0[2],c1[2],h)],(.42+h*1.5)*k*clamp((pz+1900)/700)*clamp((1000-pz)/300));}};
  const wave=(t,cx,cy,r,k,c)=>{for(let i=0;i<900;i++){const a=i/900*2*PI,f=Math.abs(((i/900*2)%2)-1),e=E(t-f*.55),h=e*(120+80*Math.sin(i*.9+t*20))*(1-f*.35);D.put(cx+Math.cos(a-PI/2)*(r+h),cy+Math.sin(a-PI/2)*(r+h),0,2.6,c,k*(.6+e*1.3));if(i%2)D.put(cx+Math.cos(a-PI/2)*(r-h*.4),cy+Math.sin(a-PI/2)*(r-h*.4),0,2,deep,k*.9);}};
  // Reader: the real sentence, word by word.
  const story=['El','mar','estaba','en','calma.'],at=[11.35,11.65,12.05,12.6,12.85];
  const sub=(a,b)=>paint(C,900,190,x=>{x.beginPath();x.roundRect(2,2,896,186,34);x.fillStyle='rgba(8,18,30,.92)';x.fill();x.strokeStyle='rgba(120,235,230,.35)';x.lineWidth=1.5;x.stroke();const F='"Segoe UI Variable Display","Segoe UI"';x.textAlign='center';x.fillStyle='#7fe9df';x.font='600 21px '+F;x.fillText(a,450,56);x.fillStyle='#f3fbff';x.font='500 52px '+F;x.fillText(b,450,128);});
  const es=sub('Español','Nos vemos al amanecer.'),en=sub('English','See you at dawn.');
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});
    if(t<4){ // an idea dissolves
      cam.z=mix(160,-120,ramp(t,0,4,'lin'));cam.rz=mix(-.02,.02,t/4);C.set({t,A:sea,B:deep,pA:[0,.1],pB:[.4,.4],level:.7,stars:.7});
      for(let i=0;i<idea.length;i++){const m=idea[i],a=ramp(t,.0+hash(i)*.7,.7+hash(i)*.7),L=ramp(t,1.55+(m[0]+800)/1600*1.3+hash(i+2)*.5,3.3+(m[0]+800)/1600*.7,'in'),k=a*(1-L);D.put(m[0]*1.5+(1-a)*(hash(i+4)-.5)*500+L*(420+hash(i+5)*700),m[1]*1.5-20+(1-a)*(hash(i+6)-.5)*400-L*(120+hash(i+7)*420)+Math.sin(i+t*3)*L*60,L*(hash(i+8)-.3)*900,4.2+L*3.5,i%4?aqua:foam,k*1.1);}D.draw(C);
    }else if(t<6){ // say it
      const u=t-4,k=ramp(t,4,4.8,'out');cam.z=mix(-420,-60,ramp(t,4,6,'out'));C.set({t,A:sea,B:aqua,pA:[0,0],pB:[-.4,.3],beam:.8*k,level:1.25,stars:1});
      for(let r=0;r<4;r++){const q=u-r*.16;if(q>0)for(let i=0;i<700;i++){const a=i/700*2*PI,R=q*1500*(1-q*.18)+120;D.put(Math.cos(a)*R,Math.sin(a)*R*.62+Math.sin(a*9+t*9)*8,0,3.6-r*.5,r%2?aqua:foam,.75*Math.exp(-q*2.1));}}D.draw(C);
      C.quad(axx.T,{x:0,y:-30,w:mix(560,1180,k)});line(C,t,[[4.0,'Dila.']],{y:352,size:120,out:5.6});
    }else if(t<11){ // dictation over the sea
      const u=t-6,e=ramp(t,6,6.9,'out');cam.y=mix(-215,-70,ramp(t,6,8.6));cam.rx=mix(.15,.085,ramp(t,6,9));cam.ry=mix(-.10,.05,ramp(t,6,11));cam.z=mix(60,-90,ramp(t,6,11));C.set({t,A:sea,B:deep,pA:[.25,-.05],pB:[-.4,.1],level:1.05});
      water(t,{x:500,z:-100,y:330});D.draw(C);const i=Math.min(3,Math.floor(clamp((t-6.5)/2.1)*4));
      C.quad(P['u-dictado-'+i],{x:-390,y:-95,z:30,w:mix(760,980,e),ry:mix(.6,.13,e),crop:[0,.655,1,1],radius:26,gain:1.35,alpha:clamp(u/.1),shadow:.6,sheen:mix(-1,1.3,ramp(t,6.2,8)),light:[0,60,340,.7],lightC:aqua});
      C.quad(axx.T,{x:mix(900,520,e),y:-40,z:60,w:820});D.reset();for(let i=0;i<1100;i++){const l=(t*1.1+hash(i))%1,s=l*l*(3-2*l);D.put(mix(370,-420,s),mix(-40,-60,s)+(hash(i+3)-.5)*170*Math.sin(l*PI)+Math.sin(l*20+i)*30*E(t-l*.5),90*Math.sin(l*PI),3.4,i%3?aqua:foam,Math.sin(l*PI)*(.15+E(t-l*.5))*hold(t,6.4,9.6));}D.draw(C);
      line(C,t,[[6.35,'Yo la escribo.'],[7.75,'Tú la revisas.']],{y:285,z:60,size:68,out:10.5});
    }else if(t<15){ // read aloud: words become places
      const u=t-11;cam.x=mix(-700,620,ramp(t,11.1,14.2));cam.ry=mix(-.20,.16,ramp(t,11,14.8));cam.z=mix(120,-60,ramp(t,11,14));C.set({t,A:deep,B:sea,pA:[-.2,-.1],pB:[.3,.3],level:.95,stars:1.2});
      water(t,{x:cam.x,z:200,y:390,k:.8});D.draw(C);C.quad(P['u-lector'],{x:0,y:-40,z:-900,w:1500,crop:[0,.22,1,.62],radius:30,alpha:.42,blur:7,gain:.8});
      let x=-900;story.forEach((w,i)=>{const T=C.text(w,{size:190,weight:600}),k=ramp(t,at[i]-.12,at[i]+.35,'out'),lit=Math.exp(-Math.max(0,t-at[i])*1.5);C.quad(T,{x:x+T.adv/2,y:-60+(1-k)*60+Math.sin(t*1.2+i)*6,z:mix(-500,0,k)+Math.sin(i*2)*60,alpha:k*mix(.55,1,lit),blur:(1-k)*16,gain:1+lit*1.3,tint:[mix(1,.7,1-lit),1,1]});x+=T.adv+52;});
      C.quad(axx.T,{x:cam.x+mix(-300,330,ramp(t,11,14.6)),y:215,z:260,w:460});
    }else if(t<19.5){ // translate and subtitle
      const u=t-15,f=ramp(t,16.25,17.05);cam.ry=mix(.12,-.08,ramp(t,15,19.5));cam.z=mix(140,-60,ramp(t,15,19.5));cam.dof=.013;C.set({t,A:sea,B:warm,pA:[-.3,.05],pB:[.42,.1],level:.9,floorY:.36});
      C.quad(P['u-traductor'],{x:-650,y:-40,z:-330,w:760,ry:.42,alpha:ramp(t,15,15.6)*.95,gain:.95});C.quad(P['transcript'],{x:650,y:-40,z:-330,w:760,ry:-.42,alpha:ramp(t,15.2,15.9)*.95,gain:.95});
      for(let i=0;i<1500;i++){const l=(t*.55+hash(i))%1,a=l*PI*2+hash(i+1)*.4;D.put(Math.cos(a)*(620+hash(i+3)*50),130+Math.sin(a)*64+(hash(i+2)-.5)*18,Math.sin(a)*330,2.8,l<.5?aqua:warm,.55*hold(t,15.5,19.3));}D.draw(C);
      C.quad(axx.T,{x:0,y:-165,z:40,w:680});const fr=f<.5;C.quad(fr?es:en,{x:0,y:225,z:150,w:900,ry:fr?f*PI:(f-1)*PI,alpha:ramp(t,15.15,15.4),shadow:.6,sheen:mix(-1,1.3,ramp(t,17,18.4))});
    }else{ // the voice itself
      const k=ramp(t,19.5,20.6,'out'),q=ramp(t,22.9,24);cam.z=mix(-260,-10,k);cam.y=mix(-60,0,k);C.set({t,A:sea,B:aqua,pA:[0,-.12],pB:[.45,.35],beam:1*k,level:1.1,floorY:.4});
      water(t,{x:0,z:0,y:470,k:1*(1-q*.5),amp:150});wave(t,0,mix(-40,-140,q),mix(380,300,q),k*(1-ramp(t,24.6,25.6)*.6),aqua);C.quad(axx.T,{x:0,y:mix(-40,-140,q),w:mix(1000,790,q)});sign(C,D,t,23.1,{mark,title:'Voz',size:190,y:240,sub:'Háblale. Te responde.',color:[.6,1,.95],from:[0,-140]});
    }};
  return{duration:28,actors:{axx},draw,visible:(a,t)=>t>3.95,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState('speaking',e);axx.r.studio.lightAngle=Math.sin(t*.6)*.5;axx.r.studio.exposure=1.12;axx.r.angle[0]=-.1+Math.sin(t*.5)*.22;axx.look(t>6&&t<11?-.8:0,.05);},
    cues:[[4,()=>axx.poke(0,0,2)],[6,()=>axx.poke(-.5,0,1)],[10.8,()=>axx.form(2,.5)],...at.map(x=>[x,()=>axx.poke(.2,.3,.8)]),[14.8,()=>axx.form(11,.6)],[16.3,()=>axx.poke(.7,0,1.5)],[19.3,()=>axx.form(5,.7)],[19.5,()=>axx.poke(0,0,1.6)]],
    post:t=>({bars:.10*(1-ramp(t,4,4.5,'out')),bloom:.75,streak:.6,rays:t>19.5?.35:t>4&&t<6?.8*pulse(t,4,2):.1,sun:[.5,.6],flash:.8*pulse(t,4,.3)*(t>=4)+.22*[6,11,15].reduce((a,x)=>a+pulse(t,x,.25),0)+.45*pulse(t,19.5,.35),flashC:[.7,1,1],ca:.007,grain:.032,fade:ramp(t,0,.25,'lin')*(1-ramp(t,27.2,28,'lin')),sub:(t>4&&t<4.6)||(t>6&&t<6.5)||(t>11&&t<11.6)||(t>16.2&&t<17.1)?4:1}),
    sfx:[[.1,'shimmer',.6],[1.9,'down',.7],[4,'riser',.9],[4,'impact',1.1],[4.1,'liquid',.8],[6,'whoosh',.9],[6.5,'type',.8],[7.7,'type',.6],[11,'whooshL',.9],[11.35,'pop',.5],[12.05,'pop',.5],[12.85,'pop',.5],[15,'whoosh',.8],[15.15,'pop',.7],[16.65,'whooshL',.8],[17,'shimmer',.7],[19.5,'riserS',.9],[19.5,'impact',.9],[23.3,'shimmer',.8],[24.5,'boom',.5]]};
};
