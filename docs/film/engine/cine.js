/* AXX film compositor: linear-light WebGL2, perspective camera, real shutter blur, depth of field,
 * bloom, light shafts and grain. World units are 1920x1080 pixels, origin at frame centre, y down. */
(() => {
const W=1920,H=1080,clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const ease={io:x=>{x=clamp(x);return x*x*x*(x*(x*6-15)+10)},out:x=>1-Math.pow(1-clamp(x),4),in:x=>Math.pow(clamp(x),3),
  back:x=>{x=clamp(x);const c=1.4;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2)},lin:x=>clamp(x)};
const ramp=(t,a,b,e='io')=>ease[e]((t-a)/(b-a)),mix=(a,b,k)=>a+(b-a)*k,hold=(t,a,b,i=.4,o=.4)=>ramp(t,a,a+i,'out')*(1-ramp(t,b-o,b));
const hash=n=>{const s=Math.sin(n*127.1+11.7)*43758.5453;return s-Math.floor(s)};
const rgb=h=>[1,3,5].map(i=>Math.pow(parseInt(h.slice(i,i+2),16)/255,2.2));
const VS=`#version 300 es
in vec2 p;out vec2 v;void main(){v=p*.5+.5;gl_Position=vec4(p,0,1);}`;
const QVS=`#version 300 es
in vec2 p;uniform mat4 M;uniform vec2 size,pad;out vec2 uv;void main(){vec2 q=p*(size*.5+pad);uv=q/size+.5;gl_Position=M*vec4(q,0,1);}`;
const QFS=`#version 300 es
precision highp float;in vec2 uv;out vec4 o;uniform sampler2D T;uniform vec2 size;uniform vec4 crop;uniform float alpha,blur,lod,radius,sheen,gain,mono;
uniform vec3 tint,lightC,edgeC;uniform vec4 light,reveal;
float h(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
vec4 s(vec2 u,float l){vec2 e=.75/size;vec2 m=smoothstep(-e,e,u)*smoothstep(-e,e,1.-u);
  if(radius>0.){vec2 q=abs((u-.5)*size)-size*.5+radius;float d=length(max(q,0.))+min(max(q.x,q.y),0.)-radius;m.x*=1.-smoothstep(-.8,.8,d);}
  vec4 c=textureLod(T,mix(crop.xy,crop.zw,clamp(u,0.,1.)),l);if(c.a>.001){c.rgb/=c.a;}c.rgb=pow(c.rgb,vec3(2.2))*c.a;return c*m.x*m.y;}
void main(){vec4 c=vec4(0);
  if(blur<.6)c=s(uv,lod);else{float a=h(gl_FragCoord.xy)*6.283;for(int i=0;i<20;i++){float r=sqrt((float(i)+.5)/20.);float t=a+float(i)*2.39996;c+=s(uv+vec2(cos(t),sin(t))*r*blur/size,lod+log2(max(blur*.28,1.)));}c/=20.;}
  vec2 q=(uv-.5)*size;float lum=dot(c.rgb,vec3(.3,.6,.1));c.rgb=mix(c.rgb,vec3(lum),mono)*tint*gain;
  if(light.w>0.){float d=length(q-light.xy)/light.z;c.rgb+=lightC*light.w*exp(-d*d*2.2)*(c.a*.10+lum*1.6);}
  if(sheen>-1.){float d=(q.x+q.y*.45)/size.x-sheen;c.rgb+=c.a*(.045*exp(-d*d*120.)+.018*exp(-d*d*12.));}
  if(reveal.z>=0.){float d=length(q-reveal.xy)+(n(q*.018)-.5)*reveal.w*1.6+(n(q*.07)-.5)*reveal.w*.5;float k=1.-smoothstep(reveal.z-reveal.w,reveal.z,d);
    float e=exp(-pow((d-reveal.z+reveal.w*.35)/(reveal.w*.35),2.));c*=k;c.rgb+=edgeC*e*c.a*2.2;}
  o=c*alpha;}`;
const SET=`#version 300 es
precision highp float;in vec2 v;out vec4 o;uniform float t,beam,haze,floorY,stars,level;uniform vec2 cam,pA,pB;uniform vec3 A,B;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,r=0.;for(int i=0;i<5;i++){r+=a*n(p);p=mat2(1.6,1.2,-1.2,1.6)*p+7.3;a*=.5;}return r;}
void main(){vec2 p=vec2((v.x-.5)*1.7778,.5-v.y);vec2 q=p+cam*.12;vec3 c=vec3(.0011,.0013,.0021);
  float w=fbm(q*2.1+vec2(t*.035,-t*.02)),w2=fbm(q*3.7+vec2(-t*.05,t*.03)+w*1.4);
  float da=length((p-pA)*vec2(1.,1.25)),db=length((p-pB)*vec2(1.,1.25));
  c+=A*.075*exp(-da*da*5.)*(1.-haze+haze*2.*w2)+A*.018*exp(-da*da*1.1)*(.4+w);
  c+=B*.060*exp(-db*db*4.)*(1.-haze+haze*2.*w)+B*.012*exp(-db*db*1.2)*(.4+w2);
  if(beam>0.){vec2 s=p-vec2(pA.x*.6,-.62);float a=abs(s.x)/(s.y*.34+.03);float k=exp(-a*a*1.7)*exp(-s.y*1.15);c+=mix(A,vec3(1),.55)*beam*.11*k*(.35+1.3*w2*w2*2.);}
  if(p.y>floorY){float d=(p.y-floorY)/(.5-floorY+.001);float x=(p.x-pA.x)/(.35+d*.9);c+=mix(A,B,.35)*.05*exp(-x*x*2.6)*exp(-d*2.2)*(.6+.8*w)*smoothstep(0.,.22,d);}
  for(int i=0;i<3;i++){float z=1.+float(i)*.9;vec2 g=(p+cam*(.10+.16*float(i)))*(26./z)+vec2(t*.10*float(i+1),-t*.16);vec2 id=floor(g),f=fract(g)-.5;float r=h(id+float(i)*17.);
    if(r>.90){vec2 off=(vec2(h(id+3.1),h(id+9.7))-.5)*.6;float d=length(f-off);float s=mix(.03,.10,h(id+5.))*(.5+.5*z);c+=mix(A,B,h(id+1.7))*stars*.35*(1.-smoothstep(0.,s,d))*max(0.,.4+.6*sin(t*.9+r*90.))/z;}}
  o=vec4(max(c,0.)*level,1);}`;
const PVS=`#version 300 es
in vec4 a;in vec4 b;uniform mat4 M;uniform float focus,dof;out vec4 c;void main(){gl_Position=M*vec4(a.xyz,1);float k=1700./gl_Position.w;float co=abs(a.z-focus)*dof;float s=a.w*k+co;gl_PointSize=clamp(s,1.,180.);float f=a.w*k/max(s,1.);c=vec4(b.rgb,b.a*f*f);}`;
const PFS=`#version 300 es
precision highp float;in vec4 c;out vec4 o;void main(){float d=length(gl_PointCoord-.5)*2.;float k=smoothstep(1.,.35,d);o=vec4(c.rgb*c.a*k,0);}`;
const BRIGHT=`#version 300 es
precision highp float;in vec2 v;out vec4 o;uniform sampler2D T;uniform vec2 px;uniform float th;void main(){vec3 c=vec3(0);for(int i=0;i<4;i++)c+=texture(T,v+(vec2(i&1,i>>1)-.5)*px*2.).rgb*.25;float l=max(c.r,max(c.g,c.b));o=vec4(min(c*smoothstep(th,th+.5,l),vec3(6)),1);}`;
const BLUR=`#version 300 es
precision highp float;in vec2 v;out vec4 o;uniform sampler2D T;uniform vec2 d;void main(){vec3 c=texture(T,v).rgb*.1964;const float w[4]=float[](.2969,.0945,.0103,0.);const float f[4]=float[](1.4117,3.2941,5.1765,7.);for(int i=0;i<3;i++)c+=(texture(T,v+d*f[i]).rgb+texture(T,v-d*f[i]).rgb)*w[i];o=vec4(c,1);}`;
const ADD=`#version 300 es
precision highp float;in vec2 v;out vec4 o;uniform sampler2D T;uniform float k;void main(){o=vec4(texture(T,v).rgb*k,k);}`;
const FINAL=`#version 300 es
precision highp float;in vec2 v;out vec4 o;uniform sampler2D T,B1,B2,B3,S;uniform float cap;uniform float t,bloom,rays,streak,grain,vig,ca,fade,flash,bars;uniform vec2 sun;uniform vec3 flashC;
float h(vec2 p){p=fract(p*vec2(443.897,441.423));p+=dot(p,p.yx+19.19);return fract((p.x+p.y)*p.x);}
void main(){vec2 d=v-.5;vec3 c;float a=ca*dot(d,d);c.r=texture(T,v+d*a).r;c.g=texture(T,v).g;c.b=texture(T,v-d*a).b;
  c+=(texture(B1,v).rgb*.5+texture(B2,v).rgb*.35+texture(B3,v).rgb*.45)*bloom;
  if(rays>0.){vec3 r=vec3(0);vec2 s=(sun-v)/40.;vec2 q=v+s*h(v*999.+t);float w=1.;for(int i=0;i<40;i++){r+=texture(B2,q).rgb*w;w*=.955;q+=s;}c+=r*rays*.045;}
  if(streak>0.){vec3 r=vec3(0);for(int i=-16;i<=16;i++){float f=float(i);r+=texture(B1,v+vec2(f*.011,0)).rgb*exp(-f*f*.012);}c+=r*vec3(.35,.6,1.)*streak*.05;}
  c*=1.-vig*smoothstep(.12,.75,dot(d*vec2(1.,.9),d*vec2(1.,.9))*2.4);c=(c*(1.+flash*3.5)+flashC*flash*flash*1.1)*fade;
  c=mix(c,.75+(1.-exp(-(c-.75)*2.2))*.25,step(.75,c));c=pow(max(c,0.),vec3(1./2.2));
  float g=h(v*vec2(1920,1080)*.5+fract(t*7.13)*61.)-.5;c+=g*grain*(.35+.65*(1.-c.g));
  if(abs(d.y)>.5-bars){c=vec3(0);if(cap>0.&&d.y<0.)c=vec3(.80,.82,.86)*texture(S,vec2(v.x,1.-v.y/bars)).a*cap;}o=vec4(c,1);}`;
/* Each film may bring a whole world: a fragment shader seen through the same camera as the quads.
 * It defines vec3 world(vec3 ro,vec3 rd,vec2 p). One shader unit is 100 px, y up; the actors stand around the origin. */
const WORLD=`#version 300 es
precision highp float;in vec2 v;out vec4 o;uniform float t,k0,k1,k2,k3,k4,k5;uniform vec3 eye,c0,c1,c2,lp;uniform mat3 R;
float h1(float n){return fract(sin(n*127.1+11.7)*43758.5453);}
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float a=.5,r=0.;for(int i=0;i<5;i++){r+=a*n(p);p=mat2(1.6,1.2,-1.2,1.6)*p+7.3;a*=.5;}return r;}
float h3(vec3 p){p=fract(p*vec3(.1031,.1030,.0973));p+=dot(p,p.yzx+33.33);return fract((p.x+p.y)*p.z);}
float n3(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(h3(i),h3(i+vec3(1,0,0)),f.x),mix(h3(i+vec3(0,1,0)),h3(i+vec3(1,1,0)),f.x),f.y),mix(mix(h3(i+vec3(0,0,1)),h3(i+vec3(1,0,1)),f.x),mix(h3(i+vec3(0,1,1)),h3(i+vec3(1,1,1)),f.x),f.y),f.z);}
float stars(vec3 d,float s){vec3 q=d*s,i=floor(q);float r=h3(i);return r>.985?smoothstep(.35,.0,length(fract(q)-.5))*(r-.985)*66.*(.6+.4*sin(t*2.+r*900.)):0.;}
`;
const WMAIN=`
void main(){vec2 p=(v-.5)*vec2(1.77778,1.);vec3 rd=normalize(R*vec3(p,-1.57407));o=vec4(max(world(eye,rd,p),0.),1);}`;
class Cine{
  constructor(canvas){canvas.width=W;canvas.height=H;this.canvas=canvas;const g=this.g=canvas.getContext('webgl2',{alpha:false,antialias:false,preserveDrawingBuffer:true});if(!g)throw new Error('sin webgl2');
    if(!g.getExtension('EXT_color_buffer_float'))throw new Error('sin float');g.getExtension('OES_texture_float_linear');
    g.pixelStorei(g.UNPACK_PREMULTIPLY_ALPHA_WEBGL,true);
    this.P={};for(const[k,a,b]of[['quad',QVS,QFS],['set',VS,SET],['pts',PVS,PFS],['bright',VS,BRIGHT],['blur',VS,BLUR],['add',VS,ADD],['final',VS,FINAL]])this.P[k]=this.prog(a,b);
    this.buf=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,this.buf);g.bufferData(g.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),g.STATIC_DRAW);this.pbuf=g.createBuffer();
    this.scene=this.fbo(W,H);this.acc=this.fbo(W,H);this.b=[[W/2,H/2],[W/4,H/4],[W/8,H/8],[W/16,H/16]].map(([w,h])=>[this.fbo(w,h),this.fbo(w,h)]);
    this.texts=new Map();this.cam={x:0,y:0,z:0,rx:0,ry:0,rz:0,focus:0,dof:0};g.disable(g.DEPTH_TEST);}
  prog(a,b){const g=this.g,p=g.createProgram();for(const[t,s]of[[g.VERTEX_SHADER,a],[g.FRAGMENT_SHADER,b]]){const x=g.createShader(t);g.shaderSource(x,s);g.compileShader(x);if(!g.getShaderParameter(x,g.COMPILE_STATUS))throw new Error(g.getShaderInfoLog(x));g.attachShader(p,x);}
    g.bindAttribLocation(p,0,'p');g.linkProgram(p);if(!g.getProgramParameter(p,g.LINK_STATUS))throw new Error(g.getProgramInfoLog(p));const u={};for(let i=0,n=g.getProgramParameter(p,g.ACTIVE_UNIFORMS);i<n;i++){const q=g.getActiveUniform(p,i);u[q.name]=[g.getUniformLocation(p,q.name),q.type];}return{p,u};}
  use(k,v){const g=this.g,P=this.P[k];g.useProgram(P.p);for(const n in v){const e=P.u[n];if(!e)continue;const x=v[n];switch(e[1]){case g.FLOAT:g.uniform1f(e[0],x);break;case g.SAMPLER_2D:g.uniform1i(e[0],x);break;case g.FLOAT_VEC2:g.uniform2fv(e[0],x);break;case g.FLOAT_VEC3:g.uniform3fv(e[0],x);break;case g.FLOAT_VEC4:g.uniform4fv(e[0],x);break;case g.FLOAT_MAT3:g.uniformMatrix3fv(e[0],false,x);break;case g.FLOAT_MAT4:g.uniformMatrix4fv(e[0],false,x);}}return P;}
  fbo(w,h){const g=this.g,t=g.createTexture(),f=g.createFramebuffer();g.bindTexture(g.TEXTURE_2D,t);g.texImage2D(g.TEXTURE_2D,0,g.RGBA16F,w,h,0,g.RGBA,g.HALF_FLOAT,null);for(const[k,v]of[[g.TEXTURE_MIN_FILTER,g.LINEAR],[g.TEXTURE_MAG_FILTER,g.LINEAR],[g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE],[g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE]])g.texParameteri(g.TEXTURE_2D,k,v);g.bindFramebuffer(g.FRAMEBUFFER,f);g.framebufferTexture2D(g.FRAMEBUFFER,g.COLOR_ATTACHMENT0,g.TEXTURE_2D,t,0);return{t,f,w,h};}
  bind(f){const g=this.g;g.bindFramebuffer(g.FRAMEBUFFER,f?f.f:null);g.viewport(0,0,f?f.w:W,f?f.h:H);}
  full(){const g=this.g;g.bindBuffer(g.ARRAY_BUFFER,this.buf);g.enableVertexAttribArray(0);g.vertexAttribPointer(0,2,g.FLOAT,false,0,0);g.drawArrays(g.TRIANGLE_STRIP,0,4);}
  upload(src,old,scale=1){const g=this.g,T=old||{id:g.createTexture()};g.activeTexture(g.TEXTURE0);g.bindTexture(g.TEXTURE_2D,T.id);g.texImage2D(g.TEXTURE_2D,0,g.RGBA,g.RGBA,g.UNSIGNED_BYTE,src);g.generateMipmap(g.TEXTURE_2D);
    if(!old){g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MIN_FILTER,g.LINEAR_MIPMAP_LINEAR);g.texParameteri(g.TEXTURE_2D,g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE);g.texParameteri(g.TEXTURE_2D,g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE);}T.pw=src.width;T.ph=src.height;T.w=src.width/scale;T.h=src.height/scale;return T;}
  async image(url,scale=2){const i=new Image();i.src=url;await i.decode();const c=document.createElement('canvas');c.width=i.naturalWidth;c.height=i.naturalHeight;c.getContext('2d').drawImage(i,0,0);return this.upload(c,null,scale);}
  /** One shaped run on its own texture (2x). w/h are layout pixels; the baseline box is centred. */
  text(str,o={}){const{size=84,weight=500,color='#f3f5fb',tracking=-.02,font='"Segoe UI Variable Display","Segoe UI"',scale=2}=o,k=[str,size,weight,color,tracking,font].join('|');if(this.texts.has(k))return this.texts.get(k);
    const c=document.createElement('canvas'),x=c.getContext('2d'),set=()=>{x.font=`${weight} ${size*scale}px ${font}`;x.letterSpacing=`${tracking*size*scale}px`;x.fillStyle=color;x.textBaseline='alphabetic';};set();const m=x.measureText(str),p=size*.3*scale;c.width=Math.ceil(m.width+p*2);c.height=Math.ceil(size*1.5*scale);set();x.fillText(str,p,size*1.08*scale);
    const T=this.upload(c,null,scale);T.adv=m.width/scale;this.texts.set(k,T);return T;}
  matrix(o){const c=this.cam,s=Math.sin,k=Math.cos,mul=(a,b)=>{const r=new Float32Array(16);for(let i=0;i<4;i++)for(let j=0;j<4;j++)r[i*4+j]=a[j]*b[i*4]+a[4+j]*b[i*4+1]+a[8+j]*b[i*4+2]+a[12+j]*b[i*4+3];return r;};
    const X=a=>[1,0,0,0,0,k(a),s(a),0,0,-s(a),k(a),0,0,0,0,1],Y=a=>[k(a),0,-s(a),0,0,1,0,0,s(a),0,k(a),0,0,0,0,1],Z=a=>[k(a),s(a),0,0,-s(a),k(a),0,0,0,0,1,0,0,0,0,1],T=(x,y,z)=>[1,0,0,0,0,1,0,0,0,0,1,0,x,y,z,1],S=(x,y)=>[x,0,0,0,0,y,0,0,0,0,1,0,0,0,0,1];
    // z grows toward the viewer; w = 1700 - z, so z=0 maps one world unit to one pixel.
    const proj=[1700/(W/2),0,0,0,0,-1700/(H/2),0,0,0,0,0,-1,0,0,0,1700];let m=mul(proj,mul(Z(-c.rz),mul(X(-c.rx),mul(Y(-c.ry),T(-c.x,-c.y,-c.z)))));
    if(o)m=mul(m,mul(T(o.x||0,o.y||0,o.z||0),mul(Z(o.rz||0),mul(Y(o.ry||0),mul(X(o.rx||0),S(o.sx??1,o.sy??1))))));return m;}
  screen(x,y,z=0){const m=this.matrix(),w=m[3]*x+m[7]*y+m[11]*z+m[15];return[(m[0]*x+m[4]*y+m[8]*z+m[12])/w*.5+.5,(m[1]*x+m[5]*y+m[9]*z+m[13])/w*.5+.5];}
  quad(T,o={}){const a=o.alpha??1;if(!T||a<=.002)return;const g=this.g,c=o.crop||[0,0,1,1],cw=T.w*(c[2]-c[0]),ch=T.h*(c[3]-c[1]),k=o.w?o.w/cw:(o.scale??1),w=cw*k,h=ch*k;const M=this.matrix(o),dist=M[15],per=1700/Math.max(dist,60);if(dist<60)return;
    const blur=(o.blur||0)+Math.abs((o.z||0)-this.cam.focus)*this.cam.dof/per,lod=Math.max(0,Math.log2(T.pw*(c[2]-c[0])/(w*per))-.35);
    if(o.shadow)this.quad(T,{...o,shadow:0,light:null,sheen:null,x:(o.x||0),y:(o.y||0)+h*.06,z:(o.z||0)-20,tint:[0,0,0],alpha:a*o.shadow,blur:blur+w*.05,scale:k*1.01,w:null});
    this.use('quad',{M,size:[w,h],pad:[blur*1.05+1,blur*1.05+1],T:0,crop:c,alpha:a,blur,lod,radius:o.radius||0,sheen:o.sheen??-9,gain:o.gain??1,mono:o.mono||0,tint:o.tint||[1,1,1],light:o.light||[0,0,1,0],lightC:o.lightC||[1,1,1],reveal:o.reveal||[0,0,-1,1],edgeC:o.edgeC||[0,0,0]});
    g.activeTexture(g.TEXTURE0);g.bindTexture(g.TEXTURE_2D,T.id);g.enable(g.BLEND);o.add?g.blendFunc(g.ONE,g.ONE):g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA);this.full();g.disable(g.BLEND);}
  world(src,u={}){const g=this.g,c=this.cam,s=Math.sin,k=Math.cos,rot=([x,y,z])=>{let a=x*k(c.rz)-y*s(c.rz),b=x*s(c.rz)+y*k(c.rz);x=a;y=b;b=y*k(c.rx)-z*s(c.rx);z=y*s(c.rx)+z*k(c.rx);y=b;a=x*k(c.ry)+z*s(c.ry);z=-x*s(c.ry)+z*k(c.ry);return[a,-y,z];};
    const key='w:'+src.length+':'+src.slice(0,80);if(!this.P[key])this.P[key]=this.prog(VS,WORLD+src+WMAIN);const e=rot([0,0,1700]);
    this.use(key,{R:[...rot([1,0,0]),...rot([0,-1,0]),...rot([0,0,1])],eye:[(c.x+e[0])/100,(e[1]-c.y)/100,(c.z+e[2])/100],t:0,k0:0,k1:0,k2:0,k3:0,k4:0,k5:0,c0:[1,1,1],c1:[1,1,1],c2:[1,1,1],lp:[0,0,0],...u});this.full();}
  points(arr,n){if(!n)return;const g=this.g;this.use('pts',{M:this.matrix(),focus:this.cam.focus,dof:this.cam.dof});const P=this.P.pts.p,a=g.getAttribLocation(P,'a'),b=g.getAttribLocation(P,'b');g.bindBuffer(g.ARRAY_BUFFER,this.pbuf);g.bufferData(g.ARRAY_BUFFER,arr.subarray(0,n*8),g.DYNAMIC_DRAW);g.disableVertexAttribArray(0);g.enableVertexAttribArray(a);g.enableVertexAttribArray(b);g.vertexAttribPointer(a,4,g.FLOAT,false,32,0);g.vertexAttribPointer(b,4,g.FLOAT,false,32,16);g.enable(g.BLEND);g.blendFunc(g.ONE,g.ONE);g.drawArrays(g.POINTS,0,n);g.disable(g.BLEND);g.disableVertexAttribArray(a);g.disableVertexAttribArray(b);}
  set(o={}){this.use('set',{t:0,beam:0,haze:.8,floorY:9,stars:1,level:1,cam:[this.cam.x/H,this.cam.y/H],pA:[0,0],pB:[.5,.2],A:rgb('#157eff'),B:rgb('#a14dff'),...o});this.full();}
  /** draw(t) is evaluated `sub` times across a 180-degree shutter and averaged in linear light. */
  frame(t,draw,post={},sub=1){const g=this.g;if(sub>1){this.bind(this.acc);g.clearColor(0,0,0,0);g.clear(g.COLOR_BUFFER_BIT);}
    for(let i=0;i<sub;i++){this.bind(this.scene);g.disable(g.BLEND);draw(t+(sub>1?(i/sub-.5)/120:0));if(sub>1){this.bind(this.acc);g.enable(g.BLEND);g.blendFunc(g.ONE,g.ONE);this.use('add',{T:0,k:1/sub});g.activeTexture(g.TEXTURE0);g.bindTexture(g.TEXTURE_2D,this.scene.t);this.full();g.disable(g.BLEND);}}
    const src=sub>1?this.acc:this.scene,o={bloom:.55,rays:0,streak:0,grain:.045,vig:.55,ca:.006,fade:1,flash:0,flashC:[1,1,1],bars:0,sun:[.5,.6],th:.55,cap:0,...post};
    g.activeTexture(g.TEXTURE0);let prev=src;for(const[a,b]of this.b){this.bind(a);this.use('bright',{T:0,px:[1/prev.w,1/prev.h],th:prev===src?o.th:-1});g.bindTexture(g.TEXTURE_2D,prev.t);this.full();for(let k=0;k<2;k++){this.bind(b);this.use('blur',{T:0,d:[1.3/a.w,0]});g.bindTexture(g.TEXTURE_2D,a.t);this.full();this.bind(a);this.use('blur',{T:0,d:[0,1.3/a.h]});g.bindTexture(g.TEXTURE_2D,b.t);this.full();}prev=a;}
    this.bind(null);if(o.capT){g.activeTexture(g.TEXTURE4);g.bindTexture(g.TEXTURE_2D,o.capT.id);}this.use('final',{...o,t,T:0,B1:1,B2:2,B3:3,S:4});[src.t,this.b[1][0].t,this.b[2][0].t,this.b[3][0].t].forEach((x,i)=>{g.activeTexture(g.TEXTURE0+i);g.bindTexture(g.TEXTURE_2D,x);});this.full();g.activeTexture(g.TEXTURE0);}
}
/** A performer: the product's LiquidRenderer drives the body; several performers share one GL program. */
class Actor{
  constructor(cine,shared,o={}){this.c=cine;this.r=Object.assign(Object.create(shared),{motion:new Axx.LivingMotion(),transition:new Axx.ShapeTransition(o.form??11),pulse:new Axx.Spring(0,130,18),pointerX:new Axx.Spring(0,60,13),pointerY:new Axx.Spring(0,60,13),dragX:new Axx.Spring(0,70,15),dragY:new Axx.Spring(0,70,15),pointerTarget:[0,0],dragTarget:[0,0],angle:[-.18,.08],lastRotation:[0,0],activeState:'idle',formB:o.form??11,palette:o.palette||0,energy:0,settings:{...shared.settings,scale:o.scale||1},studio:{...shared.studio,floor:false,exposure:1.05,roughness:.05,...(o.studio||{})}});
    this.t=0;this.r.time=()=>this.t;this.r.motion.configure({enabled:true,intensity:1.25});for(let i=0;i<40+(o.seed||0)*37;i++)this.step(1/60);this.T=null;}
  step(dt){this.t+=dt;this.r.advanceMotion(dt);}
  form(i,d=.9){this.r.formB=i;this.r.transition.to(i,d);}state(s,e=0){this.r.activeState=s;this.r.energy=e;this.r.motion.setState(s,e);}
  look(x,y){this.r.pointerTarget=[x,y];this.r.motion.setPointer(x,y,true);}poke(x=0,y=.1,k=1.2){this.r.motion.poke(x,y,k);this.r.pulse.impulse(3.3);}
  paint(){this.r.draw(this.t);this.T=this.c.upload(this.r.canvas,this.T,1);}
}
window.Cine={Cine,Actor,ease,ramp,mix,hold,clamp,hash,rgb,W,H};
})();
