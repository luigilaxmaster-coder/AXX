import {Dots,pulse,title,paint} from '/engine/kit.js';
const {ramp,mix,hold,clamp,hash,rgb}=window.Cine,PI=Math.PI;
/* A fashion film on a seamless cyclorama: one body, twenty-four looks. Cuts: 4.6, 8, 11.6, 15.4, 21.4, 24.6. */
const CYC=`
// c0 paper colour, c1 floor glow, k0 light, k1 spotlight width; lp body position
vec3 world(vec3 ro,vec3 rd,vec2 p){vec3 c=c0*(.80+.34*exp(-dot(p*vec2(1.,1.5)-vec2(0.,.05),p*vec2(1.,1.5)-vec2(0.,.05))*k1));if(rd.y<0.){float s=(-3.9-ro.y)/rd.y;vec3 q=ro+rd*s;float bend=smoothstep(26.,6.,s-8.);vec2 d=(q.xz-lp.xz)*vec2(1.,.8);float r=length(d);float sh=exp(-r*r*.10)*.42+exp(-r*r*.9)*.34;c=mix(c,c0*(1.02-sh)*(.86+.2*exp(-r*.12)),bend);c+=c1*exp(-r*r*.22)*.35*bend;}return c*k0;}`;
export default async({C,actor})=>{
  const D=new Dots(6000),axx=actor({form:0,palette:0,studio:{roughness:.02}}),F='"Segoe UI Variable Display","Segoe UI"',B='Bahnschrift,"Segoe UI"';
  const names=['Core','Flow','Pearl','Torus','Split','Wave','Bloom','Fold','Spike','Drift','Orbit','Morph','Cushion','Trefoil','Nova','Heart','Infinity','Helix','Knot','Petal','Prism','Capsule','Crescent','Ripple'],pals=['Obsidian','Nebula','Ocean','Sunset','Amethyst','Emerald','Champagne','Rose','Arctic'];
  const PN=(Axx.PALETTES||[]).map(p=>p.name);PN.forEach((n,i)=>pals[i]=n);
  const paper=['#e9e6df','#f2c230','#e8473b','#4a8df0','#f0a3bd','#8ed0b4','#f07f2e','#b8a4ec','#e9e6df','#1c1c20'].map(rgb),ink='#15141a';
  // One still portrait per form, taken once from the live body.
  const walls=names.map((_,i)=>{const a=actor({form:i,palette:i%9,studio:{roughness:.02,exposure:1.25}});a.paint();return a.T;});
  const T0=15.4,DT=.25,look=t=>clamp(Math.floor((t-T0)/DT+1e-3),0,23),order=[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23];
  const bg=t=>{if(t<4.6)return paper[0];if(t<8)return paper[7];if(t<11.6)return paper[1];if(t<15.4)return paper[2];if(t<21.4)return paper[[0,3,4,5,6,7,1][look(t)%7]];if(t<24.6)return paper[0];return paper[0];};
  const label=(t,s,x,y,o={})=>{const T=C.text(s,{size:o.size||34,weight:o.weight||600,font:o.font||B,color:o.color||ink,tracking:o.tracking??.02});C.quad(T,{x:C.cam.x+(o.right?x-T.adv/2:x+T.adv/2),y:C.cam.y+y,z:o.z??C.cam.z,alpha:o.alpha??1});return T;};
  const W=(t,c,o={})=>C.world(CYC,{t,k0:.80,k1:2.2,c0:c,c1:c.map(v=>v*.25),lp:[0,0,0],...o});
  const body=(x,y,w,o={})=>{C.quad(axx.T,{x,y:780-y,w,rx:PI,alpha:.13,blur:12});C.quad(axx.T,{x,y,w,...o});};
  const draw=t=>{D.reset();const cam=C.cam;Object.assign(cam,{x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0});const c=bg(t);
    if(t<4.6){cam.z=mix(560,240,ramp(t,0,4.6));cam.x=mix(-160,40,ramp(t,0,4.6));W(t,c);body(0,-10,820);
    }else if(t<8){ // never the same twice
      const u=t-4.6;cam.ry=mix(.10,-.08,u/3.4);cam.z=mix(60,180,u/3.4);W(t,c);body(0,-15,840);
      const i=Math.min(3,Math.floor(u/.85));label(t,['MONDAY','TUESDAY','WEDNESDAY','THURSDAY'][i],-900,-330,{size:44});label(t,names[[1,3,10,16][i]],900,-330,{size:44,right:true});
    }else if(t<11.6){const e=ramp(t,8,9,'out');cam.z=mix(380,60,e)+(t-8)*22;W(t,c);const T=C.text('STAR',{size:760,weight:700,font:B,color:'#16130a',tracking:-.03});C.quad(T,{x:mix(500,-60,ramp(t,8,11.6,'out')),y:0,z:-420,alpha:.94});body(0,-10,mix(700,900,e));
    }else if(t<15.4){const e=ramp(t,11.6,12.6,'out'),b=pulse((t-11.9)%1.05,0,.3)*.06+pulse((t-12.12)%1.05,0,.25)*.03;cam.z=mix(380,60,e)+(t-11.6)*22;W(t,c);const T=C.text('HEART',{size:660,weight:700,font:B,color:'#2a0604',tracking:-.03});C.quad(T,{x:mix(-560,40,ramp(t,11.6,15.4,'out')),y:0,z:-420,alpha:.92});body(0,-15,mix(700,900,e)*(1+(t>11.9?b:0)));
    }else if(t<21.4){ // twenty-four looks, four per beat
      const i=look(t),u=(t-T0-i*DT)/DT;cam.z=mix(90,130,u)+(i%3)*50;cam.rz=(i%2?1:-1)*.012;cam.x=(i%4-1.5)*26;W(t,c);body(0,-15,880);
      label(t,String(i+1).padStart(2,'0'),-930,300,{size:150,weight:700,tracking:-.03,z:cam.z});label(t,names[i],-700,262,{size:54,weight:700});label(t,pals[i%9],-700,324,{size:34,weight:400});label(t,'24',930,322,{size:34,weight:400,right:true});
    }else if(t<24.6){ // the whole wardrobe
      const o=ramp(t,23.4,24.5,'in');cam.z=mix(320,-60,ramp(t,21.4,23.2,'out'));W(t,c,{lp:[60,0,60]});for(let i=0;i<24;i++){const col=i%8,r=Math.floor(i/8),k=ramp(t,21.4+(col+r)*.05,21.9+(col+r)*.05,'out'),X=-805+col*230,Y=-250+r*245;C.quad(walls[i],{x:mix(X,0,o),y:mix(Y+(1-k)*140,-10,o),z:-60,w:mix(330,160,o),alpha:k*(1-ramp(t,24.2,24.5)),rz:(1-k)*.4+Math.sin(t*1.4+i)*.03});}
    }else{const k=ramp(t,24.6,25.5,'out'),f=ramp(t,26.2,27.4);cam.z=mix(-100,60,ramp(t,24.6,29));W(t,c,{lp:[0,0,mix(0,-1,f)]});C.quad(axx.T,{x:0,y:mix(-10,-110,f),w:mix(460,760,k)*mix(1,.86,f)});title(C,t,'TWENTY-FOUR',26.4,{size:120,y:205,weight:700,font:B,track:.12,color:ink});title(C,t,'AXX',27.6,{size:34,weight:600,track:.9,y:318,color:'#c2281c',drift:.03});}
  };
  const cues=[[5.45,()=>axx.form(3,.4)],[4.62,()=>axx.form(1,.01)],[6.3,()=>axx.form(10,.4)],[7.15,()=>axx.form(16,.4)],[7.99,()=>{axx.form(19,.01);axx.r.palette=6}],[8.3,()=>axx.poke(0,.1,1.8)],[11.59,()=>{axx.form(15,.01);axx.r.palette=3}],[21.4,()=>{axx.form(11,.01);axx.r.palette=0}],[25,()=>axx.poke(0,0,1.8)],[26.4,()=>axx.poke(0,.2,1.2)]];
  order.forEach((f,i)=>cues.push([T0+i*DT,()=>{axx.form(f,.01);axx.r.palette=i%9;}]));
  return{duration:30.5,actors:{axx},draw,visible:(a,t)=>t<21.4||t>24.5,
    act(t,e){axx.r.activeState='idle';axx.r.motion.setState(t>15.4&&t<21.4?'idle':'speaking',e*.8);axx.r.studio.lightAngle=Math.sin(t*.7)*.7;axx.r.studio.exposure=1.25;axx.r.angle[0]=t>7.9&&t<15.4?-.1+Math.sin((t-8)*.8)*.45:-.2+Math.sin(t*.6)*.35;axx.look(0,0);},cues,
    post:t=>({bars:.128,bloom:.10,th:1.05,streak:0,rays:0,flash:0,ca:.0015,grain:.028,vig:.30,fade:ramp(t,.1,.9,'lin')*(1-ramp(t,29.4,30.5,'lin')),sub:1}),
    sfx:[[.4,'shimmer',.4],[2.6,'liquid',.5],[4.6,'shutter',.9],[5.45,'liquid',.7],[6.3,'liquid',.7],[7.15,'liquid',.7],[8,'shutter',1],[8,'impact',.6],[11.6,'shutter',1],[11.6,'impact',.6],[11.92,'heart',1],[12.97,'heart',1],[14.02,'heart',1],...order.map((_,i)=>[T0+i*DT,i%4?'tick':'shutter',i%4?.55:.8]),[21.4,'whoosh',.9],...[0,1,2,3,4,5,6,7].map(i=>[21.45+i*.06,'pop',.3]),[23.5,'riserS',.8],[24.55,'impact',1],[26.4,'shutter',.8],[26.4,'shimmer',.7]]};
};
