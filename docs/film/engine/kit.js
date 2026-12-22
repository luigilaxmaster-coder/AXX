/* Shared film vocabulary: plates, kinetic lines, light ink and particles. Each film supplies its own staging. */
const {ramp,mix,clamp,hash,rgb,ease}=window.Cine;
export async function plates(C,names){const out={};await Promise.all(names.map(async n=>{out[n]=await C.image('/build/plates/'+n+'.png',2)}));return out;}
/** Words take their final slots at once; each group arrives with a short focus pull and leaves together. */
export function line(C,t,groups,o={}){
  const{x=0,y=0,z=0,size=84,out=1e9,weight=500,gap=.27,rise=26,color='#f3f5fb',ry=0,rx=0,add=false,gain=1}=o,T=groups.map(g=>C.text(g[1],{size,weight,color:g[2]||color,tracking:o.tracking??-.022}));
  const sp=size*gap,total=T.reduce((a,b)=>a+b.adv,0)+sp*(T.length-1);let cx=x-total/2;const leave=ramp(t,out,out+.35,'in');
  groups.forEach((g,i)=>{const k=ramp(t,g[0],g[0]+.42,'out'),a=clamp((t-g[0])/.16)*(1-leave);if(a>0)C.quad(T[i],{x:cx+T[i].adv/2,y:y+(1-k)*rise-leave*18,z,alpha:a,blur:(1-k)*13+leave*14,ry,rx,add,gain});cx+=T[i].adv+sp;});}
export class Dots{
  constructor(n){this.a=new Float32Array(n*8);this.max=n;this.n=0;}
  reset(){this.n=0;return this;}
  put(x,y,z,s,c,a){if(this.n>=this.max||a<.004)return;this.a.set([x,y,z,s,c[0],c[1],c[2],a],this.n*8);this.n++;}
  draw(C){C.points(this.a,this.n);}
}
/** Light that follows a path p(u)->[x,y,z]; the head is brighter and the tail cools down. */
export function ink(D,p,from,to,c,{size=7,step=.0022,gain=1,head=1}={}){for(let u=from;u<to;u+=step){const q=p(u),h=Math.exp(-(to-u)*26)*head;D.put(q[0],q[1],q[2]||0,size*(1+h*1.3),[c[0]+h*.8,c[1]+h*.8,c[2]+h*.8],gain*(.42+h*.8));}}
/** Sample visible pixels from a texture source so matter can assemble into it. */
export function cloud(text,n,{size=300,weight=600,font='"Segoe UI Variable Display","Segoe UI"',tracking=0}={}){
  const c=document.createElement('canvas');c.width=1920;c.height=600;const x=c.getContext('2d');x.font=`${weight} ${size}px ${font}`;x.letterSpacing=tracking+'px';x.textAlign='center';x.textBaseline='middle';x.fillStyle='#fff';x.fillText(text,960+tracking/2,300);
  const d=x.getImageData(0,0,1920,600).data,p=[];for(let j=0;j<600;j+=2)for(let i=0;i<1920;i+=2)if(d[(j*1920+i)*4+3]>128)p.push([i-960,j-300]);return Array.from({length:n},(_,i)=>p[Math.floor(hash(i*1.37)*p.length)]);}
export const pulse=(t,at,d=.5)=>t<at?0:Math.exp(-(t-at)/d*3);
export const arc=(cx,cy,rx,ry,a0,turns,wob=0)=>u=>{const a=a0+u*turns*6.2832,w=1+wob*Math.sin(a*2.3+1)+wob*.5*Math.sin(a*3.7);return[cx+Math.cos(a)*rx*w,cy+Math.sin(a)*ry*w,0];};
/** Draw a layout once on a 2x canvas and keep it as a texture. */
export function paint(C,w,h,fn){const c=document.createElement('canvas');c.width=w*2;c.height=h*2;const x=c.getContext('2d');x.scale(2,2);fn(x,w,h);return C.upload(c,null,2);}
/** Answer card in the product's own dark material. */
export function answer(C,{w=620,tag,title,body=[],accent='#b9a7ff'}){const h=78+44+body.length*32;return paint(C,w,h,x=>{x.beginPath();x.roundRect(2,2,w-4,h-4,22);x.fillStyle='#1b1f2c';x.fill();x.strokeStyle=accent+'77';x.lineWidth=1.5;x.stroke();const F='"Segoe UI Variable Text","Segoe UI"';x.fillStyle=accent;x.font='600 17px '+F;x.fillText(tag,28,40);x.fillStyle='#f0f2fa';x.font='600 25px '+F;x.fillText(title,28,80);x.fillStyle='#aab3c8';x.font='400 20px '+F;body.forEach((b,i)=>x.fillText(b,28,114+i*30));});}
/** Closing signature: the body rests, matter becomes the film's name, then the brand line. */
export function sign(C,D,t,at,{mark,title,size=150,y=226,sub,color=[.75,.86,1],from=[0,-120],tracking=0}){
  for(let i=0;i<mark.length;i++){const m=mark[i],d=hash(i+1)*.5,q=ramp(t,at+d,at+1.1+d),a=hash(i)*6.283+q*3,r=240*(1-q);D.put(mix(from[0]+Math.cos(a)*r*1.4,m[0],q),mix(from[1]+Math.sin(a)*r,m[1]+y-10,q)-Math.sin(q*3.14)*70,Math.sin(q*3.14)*120,mix(3.4,2.2,q),color,mix(.8,.5,q)*clamp((t-at)*4)*(1-ramp(t,at+1.5,at+2.1)));}
  D.draw(C);C.quad(C.text(title,{size,weight:600,tracking}),{x:tracking*size/2,y,alpha:ramp(t,at+1.35,at+1.95)});if(sub)line(C,t,[[at+1.8,sub]],{y:y+size*.86+18,size:36,weight:400,color:'#a4aec4',rise:10});}
/** Film title: letters arrive from the centre and keep drifting apart, as on a title card. */
export function title(C,t,text,at,o={}){const{x=0,y=0,z=0,size=120,out=1e9,weight=300,track=.34,font,color='#f4f1ea',drift=.012,add=false,gain=1}=o;if(t<at)return;
  const L=[...text].map(c=>c===' '?{adv:size*.32}:C.text(c,{size,weight,color,tracking:0,font})),sp=size*(track+drift*(t-at)),w=L.reduce((a,b)=>a+b.adv+sp,-sp),leave=ramp(t,out,out+.5,'in');let cx=x-w/2;
  L.forEach((T,i)=>{const d=Math.abs(i-(L.length-1)/2)*.055,k=ramp(t,at+d,at+d+.7,'out');if(T.id)C.quad(T,{x:cx+T.adv/2,y,z:z+(1-k)*90,alpha:k*(1-leave),blur:(1-k)*16+leave*20,add,gain:gain+pulse(t,at+d+.1,.5)*1.6});cx+=T.adv+sp;});}
/** Closing card of the second series: film name over the brand. */
export function finale(C,t,at,name,o={}){const y=o.y??190,color=o.color||'#f4f1ea';title(C,t,name,at,{...o,y});
  title(C,t,'AXX',at+1.3,{size:34,weight:600,track:.9,y:y+(o.size||120)*.95,color:o.brand||color,drift:.03});}
/** Reflection plus body, standing on a floor at height f. */
export function stand(C,a,x,y,z,w,f,k=.2,o={}){C.quad(a.T,{...o,x,y:2*f-y,z,w,rx:Math.PI,alpha:k*(o.alpha??1),blur:14});C.quad(a.T,{x,y,z,w,...o});}
