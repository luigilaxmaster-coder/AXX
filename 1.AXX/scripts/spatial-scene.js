// Spatial scene runtime for backend-validated ScenePlan data (backend/presentation_plan.py).
// Loaded on demand by Magic Pen. It renders only after a change, so it never runs a
// continuous loop next to the avatar, and dispose() releases every GPU resource.
import * as THREE from './three.module.min.js';
import {GLTFLoader} from './vendor/three-r162/GLTFLoader.js';
import {geometryFromBuffers} from './magic-pen/geometry-engine.js';
import {prepareGeometry,clearGeometryCache} from './magic-pen/geometry-client.js';
import {simulationState} from './magic-pen/simulation-engine.js';
export {prepareGeometry};

let live = 0;
export const liveScenes = () => live;

const scaled=(g,x,y,z)=>{g.scale(x,y,z);return g;};
// Physically based presets (roughness, metalness, base opacity). Environment reflections make the metals read as metal.
const MATERIALS={metal_brushed:{r:.38,m:.92},metal_polished:{r:.14,m:1},metal_anodized:{r:.34,m:.8},plastic:{r:.46,m:0},rubber:{r:.92,m:0},glass:{r:.06,m:0,a:.32},ceramic:{r:.18,m:0},wood:{r:.72,m:0},fabric:{r:.96,m:0},stone:{r:.88,m:0},paint:{r:.38,m:.12},emissive:{r:.5,m:0,glow:true}};
const sceneSignature=o=>JSON.stringify([o.size,o.param??null,o.material??null,o.assetId,o.assetNode,o.normalizeGlb,o.geometry,o.instances,o.pbr]);

function geometry(shape, [x, y, z], param) {
    switch (shape) {
        case 'box': {
            const r=Math.min(x,y,z)*Math.min(.3,param??.08);
            if(r<.015||z<=2*r||x<=2*r||y<=2*r)return new THREE.BoxGeometry(x,y,z);
            const s=new THREE.Shape();
            s.moveTo(-x/2+r,-y/2);s.lineTo(x/2-r,-y/2);s.quadraticCurveTo(x/2,-y/2,x/2,-y/2+r);
            s.lineTo(x/2,y/2-r);s.quadraticCurveTo(x/2,y/2,x/2-r,y/2);
            s.lineTo(-x/2+r,y/2);s.quadraticCurveTo(-x/2,y/2,-x/2,y/2-r);
            s.lineTo(-x/2,-y/2+r);s.quadraticCurveTo(-x/2,-y/2,-x/2+r,-y/2);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:Math.max(.01,z-2*r),bevelEnabled:true,bevelThickness:r,bevelSize:r,bevelSegments:3,steps:1});
            g.translate(0,0,-(z-2*r)/2);return g;
        }
        case 'sphere': return new THREE.SphereGeometry(x / 2, 40, 24);
        case 'ellipsoid': return scaled(new THREE.SphereGeometry(.5, 40, 24), x, y, z);
        case 'cylinder': return scaled(new THREE.CylinderGeometry(.5, .5, 1, 48), x, y, z);
        case 'cone': return scaled(new THREE.ConeGeometry(.5, 1, 48), x, y, z);
        case 'frustum': return scaled(new THREE.CylinderGeometry(.5 * Math.max(.05, param ?? .6), .5, 1, 48), x, y, z);
        case 'hexprism': return scaled(new THREE.CylinderGeometry(.5, .5, 1, 6), x, y, z);
        case 'tube': {
            const inner=.5*(1-Math.min(.9,Math.max(.04,param ?? .18)));
            const profile=[[inner,-.5],[.5,-.5],[.5,.5],[inner,.5],[inner,-.5]].map(([r,h])=>new THREE.Vector2(r,h));
            return scaled(new THREE.LatheGeometry(profile, 48), x, y, z);
        }
        case 'capsule': {
            const r=Math.min(x,z)/2;
            return scaled(new THREE.CapsuleGeometry(r, Math.max(0,y-2*r), 10, 32), x/(2*r), 1, z/(2*r));
        }
        case 'dome': {
            const g=scaled(new THREE.SphereGeometry(.5, 40, 20, 0, Math.PI*2, 0, Math.PI/2), x, 2*y, z);
            g.translate(0, -y/2, 0);return g;
        }
        case 'wedge': {
            const s=new THREE.Shape();s.moveTo(-x/2,-y/2);s.lineTo(x/2,-y/2);s.lineTo(-x/2,y/2);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:z,bevelEnabled:false,steps:1});g.translate(0,0,-z/2);return g;
        }
        case 'gable': {
            const s=new THREE.Shape();s.moveTo(-x/2,-y/2);s.lineTo(x/2,-y/2);s.lineTo(0,y/2);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:z,bevelEnabled:false,steps:1});g.translate(0,0,-z/2);return g;
        }
        case 'gear': {
            const rawP=(param&&typeof param==='object')?(param.teeth??param.value):param;
            const teeth=Math.max(6,Math.min(36,Math.round(Number.isFinite(Number(rawP))?Number(rawP):14))),s=new THREE.Shape();
            const rOuter=.5,rRoot=.38,rHole=.16;
            for(let i=0;i<teeth;i++){
                const a0=(i/teeth)*Math.PI*2,a1=a0+(Math.PI/teeth)*.25,a2=a0+(Math.PI/teeth)*.55,a3=a0+(Math.PI/teeth)*.8;
                if(i===0)s.moveTo(Math.cos(a0)*rRoot,Math.sin(a0)*rRoot);else s.lineTo(Math.cos(a0)*rRoot,Math.sin(a0)*rRoot);
                s.lineTo(Math.cos(a1)*rOuter,Math.sin(a1)*rOuter);s.lineTo(Math.cos(a2)*rOuter,Math.sin(a2)*rOuter);s.lineTo(Math.cos(a3)*rRoot,Math.sin(a3)*rRoot);
            }
            s.closePath();const hole=new THREE.Path();hole.absarc(0,0,rHole,0,Math.PI*2,true);s.holes.push(hole);
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:true,bevelThickness:.02,bevelSize:.012,bevelSegments:2,steps:1});g.translate(0,0,-.5);g.rotateX(Math.PI/2);return scaled(g,x,y,z);
        }
        case 'coil':
        case 'spring': {
            const rawP=(param&&typeof param==='object')?(param.turns??param.value):param;
            const turns=Math.max(2,Math.min(12,Number.isFinite(Number(rawP))?Number(rawP):4.5));
            const wireR=Math.max(.012,Math.min(x,z)*.048), rx=Math.max(.02,x*.42-wireR), rz=Math.max(.02,z*.42-wireR), spanY=Math.max(.04,y-wireR*2);
            class HelixCurve extends THREE.Curve{
                getPoint(t){const a=t*Math.PI*2*turns;return new THREE.Vector3(Math.cos(a)*rx,(t-.5)*spanY,Math.sin(a)*rz);}
            }
            return new THREE.TubeGeometry(new HelixCurve(),Math.round(turns*28),wireR,12,false);
        }
        case 'l_bracket': {
            const t=Math.min(.45,Math.max(.06,param??.18)),s=new THREE.Shape();
            s.moveTo(-.5,-.5);s.lineTo(.5,-.5);s.lineTo(.5,-.5+t);s.lineTo(-.5+t,-.5+t);s.lineTo(-.5+t,.5);s.lineTo(-.5,.5);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);return scaled(g,x,y,z);
        }
        case 'u_channel': {
            const t=Math.min(.35,Math.max(.06,param??.15)),s=new THREE.Shape();
            s.moveTo(-.5,.5);s.lineTo(-.5+t,.5);s.lineTo(-.5+t,-.5+t);s.lineTo(.5-t,-.5+t);s.lineTo(.5-t,.5);s.lineTo(.5,.5);s.lineTo(.5,-.5);s.lineTo(-.5,-.5);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);return scaled(g,x,y,z);
        }
        case 'i_beam': {
            const tf=Math.min(.25,Math.max(.05,param??.12)),tw=tf*.9,s=new THREE.Shape();
            s.moveTo(-.5,.5);s.lineTo(.5,.5);s.lineTo(.5,.5-tf);s.lineTo(tw/2,.5-tf);s.lineTo(tw/2,-.5+tf);s.lineTo(.5,-.5+tf);s.lineTo(.5,-.5);s.lineTo(-.5,-.5);s.lineTo(-.5,-.5+tf);s.lineTo(-tw/2,-.5+tf);s.lineTo(-tw/2,.5-tf);s.lineTo(-.5,.5-tf);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);return scaled(g,x,y,z);
        }
        case 'pipe_elbow': {
            const g=new THREE.TorusGeometry(.5,Math.min(.3,Math.max(.08,param??.22)),20,32,Math.PI/2);
            g.translate(-.5,-.5,0);return scaled(g,x,y,z);
        }
        case 'heatsink': {
            const fins=Math.max(3,Math.min(12,Math.round(param??6))),s=new THREE.Shape(),baseH=.18,finSpan=1/fins,finW=finSpan*.35;
            s.moveTo(-.5,-.5);s.lineTo(.5,-.5);s.lineTo(.5,-.5+baseH);
            for(let i=fins-1;i>=0;i--){
                const xr=-.5+i*finSpan+finW,xl=-.5+i*finSpan;
                s.lineTo(xr,-.5+baseH);s.lineTo(xr,.5);s.lineTo(xl,.5);s.lineTo(xl,-.5+baseH);
            }
            s.lineTo(-.5,-.5+baseH);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);return scaled(g,x,y,z);
        }
        case 'flange': {
            const s=new THREE.Shape();s.absarc(0,0,.5,0,Math.PI*2,false);
            const ch=new THREE.Path();ch.absarc(0,0,.22,0,Math.PI*2,true);s.holes.push(ch);
            const bolts=Math.max(4,Math.min(12,Math.round(param??6)));
            for(let i=0;i<bolts;i++){
                const a=(i/bolts)*Math.PI*2,bh=new THREE.Path();bh.absarc(Math.cos(a)*.38,Math.sin(a)*.38,.04,0,Math.PI*2,true);s.holes.push(bh);
            }
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);g.rotateX(Math.PI/2);return scaled(g,x,y,z);
        }
        case 'pyramid': return scaled(new THREE.ConeGeometry(.5*Math.SQRT2,1,4),x,y,z);
        case 'threaded_rod': {
            const pitches=Math.max(4,Math.min(40,Math.round(param??14))),profile=[new THREE.Vector2(0,-.5)];
            for(let i=0;i<=pitches*2;i++)profile.push(new THREE.Vector2(i%2?.5:.41,-.5+i/(pitches*2)));
            profile.push(new THREE.Vector2(0,.5));
            return scaled(new THREE.LatheGeometry(profile,32),x,y,z);
        }
        case 'slot': {
            const s=new THREE.Shape(),r=.5*Math.min(1,y/Math.max(x,1e-3)),hx=.5-r;
            s.absarc(hx,0,r,-Math.PI/2,Math.PI/2,false);s.absarc(-hx,0,r,Math.PI/2,Math.PI*1.5,false);s.closePath();
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1,curveSegments:24});g.translate(0,0,-.5);return scaled(g,x,x,z);
        }
        case 'rect_tube': {
            const t=Math.min(.4,Math.max(.04,param??.12)),s=new THREE.Shape();
            s.moveTo(-.5,-.5);s.lineTo(.5,-.5);s.lineTo(.5,.5);s.lineTo(-.5,.5);s.closePath();
            const h=new THREE.Path();h.moveTo(-.5+t,-.5+t);h.lineTo(-.5+t,.5-t);h.lineTo(.5-t,.5-t);h.lineTo(.5-t,-.5+t);h.closePath();s.holes.push(h);
            const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);g.rotateX(Math.PI/2);return scaled(g,x,y,z);
        }
        case 'arc': {
            const angle=THREE.MathUtils.degToRad(Math.max(30,Math.min(360,param??180)));
            return scaled(new THREE.TorusGeometry(.42,.08,16,48,angle),x,y,z);
        }
        case 'knurled_cylinder': {
            const ribs=Math.max(8,Math.min(48,Math.round(param??24))),s=new THREE.Shape();
            for(let i=0;i<ribs*2;i++){const a=(i/(ribs*2))*Math.PI*2,r=i%2?.46:.5;i?s.lineTo(Math.cos(a)*r,Math.sin(a)*r):s.moveTo(Math.cos(a)*r,Math.sin(a)*r);}
            s.closePath();const g=new THREE.ExtrudeGeometry(s,{depth:1,bevelEnabled:false,steps:1});g.translate(0,0,-.5);g.rotateX(Math.PI/2);return scaled(g,x,y,z);
        }
        case 'chamfer_cylinder': {
            const c=Math.min(.25,Math.max(.02,param??.08));
            const profile=[[0,-.5],[.5-c,-.5],[.5,-.5+c],[.5,.5-c],[.5-c,.5],[0,.5]].map(([r,h])=>new THREE.Vector2(r,h));
            return scaled(new THREE.LatheGeometry(profile,48),x,y,z);
        }
                case 'octaprism': return scaled(new THREE.CylinderGeometry(.5, .5, 1, 8), x, y, z);
        case 'paraboloid': {
            const steps=24,profile=[new THREE.Vector2(0,-.5)];
            for(let i=1;i<=steps;i++){const t=i/steps;profile.push(new THREE.Vector2(Math.sqrt(t)*.5,t-.5));}
            return scaled(new THREE.LatheGeometry(profile,36),x,y,z);
        }
        case 'arch': {
            const angle=THREE.MathUtils.degToRad(Math.max(30,Math.min(180,param??180)));
            const g=new THREE.TorusGeometry(.5,Math.min(.3,Math.max(.05,param??.15)),20,36,angle);
            g.translate(-.5,0,0);return scaled(g,x,y,z);
        }
        case 'dna_helix': {
            const turns=Math.max(1.5,Math.min(6,param??3));
            class DoubleHelixCurve extends THREE.Curve{
                getPoint(t){
                    if(t<=0.48){const s=t/0.48,a=s*Math.PI*2*turns;return new THREE.Vector3(Math.cos(a)*.4,s-.5,Math.sin(a)*.4);}
                    else if(t<=0.52){const u=(t-0.48)/0.04,a=Math.PI*2*turns+u*Math.PI;return new THREE.Vector3(Math.cos(a)*.4,.5,Math.sin(a)*.4);}
                    else{const s=1-(t-0.52)/0.48,a=s*Math.PI*2*turns+Math.PI;return new THREE.Vector3(Math.cos(a)*.4,s-.5,Math.sin(a)*.4);}
                }
            }
            return scaled(new THREE.TubeGeometry(new DoubleHelixCurve(),Math.round(turns*48),.06,10,false),x,y,z);
        }
        case 'tapered_capsule': {
            const profile=[new THREE.Vector2(0,-.5),new THREE.Vector2(.25,-.48),new THREE.Vector2(.45,-.2),new THREE.Vector2(.5,.1),new THREE.Vector2(.35,.4),new THREE.Vector2(0,.5)];
            return scaled(new THREE.LatheGeometry(profile,36),x,y,z);
        }
        case 'hyperboloid': {
            const steps=32,profile=[],waist=Math.min(.45,Math.max(.1,param??.25));
            for(let i=0;i<=steps;i++){const t=i/steps,y=t-.5,r=Math.sqrt(waist*waist+y*y*(.25-waist*waist)/.25);profile.push(new THREE.Vector2(r,y));}
            return scaled(new THREE.LatheGeometry(profile,36),x,y,z);
        }
        case 'barrel': {
            const steps=32,profile=[],bulge=Math.min(.5,Math.max(.2,param??.42));
            for(let i=0;i<=steps;i++){const t=i/steps,y=t-.5,r=bulge*Math.cos(y*Math.PI*.7);profile.push(new THREE.Vector2(r,y));}
            return scaled(new THREE.LatheGeometry(profile,36),x,y,z);
        }
        case 'trefoil_knot': {
            const p=Math.max(1,Math.min(8,Math.round(param??2))),q=3;
            return scaled(new THREE.TorusKnotGeometry(.35,.08,64,16,p,q),x,y,z);
        }
        case 'triangular_prism': return scaled(new THREE.CylinderGeometry(.5, .5, 1, 3), x, y, z);
        case 'pentaprism': return scaled(new THREE.CylinderGeometry(.5, .5, 1, 5), x, y, z);
        case 'helix_spring': {
            const turns=Math.max(2,Math.min(10,param??4));
            class SpringCurve extends THREE.Curve{
                getPoint(t){const a=t*Math.PI*2*turns;return new THREE.Vector3(Math.cos(a)*.4,t-.5,Math.sin(a)*.4);}
            }
            return scaled(new THREE.TubeGeometry(new SpringCurve(),Math.round(turns*36),.07,12,false),x,y,z);
        }
        case 'tetrahedron': return scaled(new THREE.TetrahedronGeometry(0.5), x, y, z);
        case 'dodecahedron': return scaled(new THREE.DodecahedronGeometry(0.5), x, y, z);
        case 'icosahedron': return scaled(new THREE.IcosahedronGeometry(0.5), x, y, z);
        case 'bipyramid': return scaled(new THREE.OctahedronGeometry(0.5), x, y, z);
        case 'fluted_column': return scaled(new THREE.CylinderGeometry(0.48, 0.48, 1, 32), x, y, z);
        case 'conical_spring': {
            const turns = Math.max(2, Math.min(10, param ?? 4));
            class ConicalCurve extends THREE.Curve {
                getPoint(t) {
                    const a = t * Math.PI * 2 * turns;
                    const r = 0.15 + 0.35 * (1 - t);
                    return new THREE.Vector3(Math.cos(a) * r, t - 0.5, Math.sin(a) * r);
                }
            }
            return scaled(new THREE.TubeGeometry(new ConicalCurve(), Math.round(turns * 36), 0.06, 12, false), x, y, z);
        }
        case 'torus': return new THREE.TorusGeometry(x / 2, Math.max(.02, Math.min(x / 4, y / 2)), 20, 48);
        default: return new THREE.BoxGeometry(x, .02, z);
    }
}

// Studio environment (warm key, cool fill, overhead specular strip, horizon gradient) for physically based reflections; no external HDR asset is loaded.
function studioEnvironment(renderer){
    const pm=new THREE.PMREMGenerator(renderer),env=new THREE.Scene(),disposables=[];
    const sky=new THREE.SphereGeometry(12,32,20),pos=sky.attributes.position,colors=[];
    for(let i=0;i<pos.count;i++){
        const y=pos.getY(i)/12,t=(y+1)/2;
        const lum=y<0?.05+.08*(y+1):(.10+.44*Math.pow(y,.75));
        const c=new THREE.Color().setHSL(.60,.14,lum);colors.push(c.r,c.g,c.b);
    }
    sky.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));
    const skyMaterial=new THREE.MeshBasicMaterial({side:THREE.BackSide,vertexColors:true});env.add(new THREE.Mesh(sky,skyMaterial));disposables.push(sky,skyMaterial);
    // [x,y,z, w,h, r,g,b] — warm key, cool fill, overhead specular strip, rim strip, floor bounce
    for(const [x,y,z,w,h,r,g,b] of [
        [5,7,6, 5.5,3.5, 4.4,4.25,4.0],
        [-7,3.5,4, 2.5,5.5, 2.0,2.35,2.9],
        [0,9.5,0.5, 8.0,1.6, 3.6,3.7,3.9],
        [-3,6,-8, 6.5,2.2, 2.1,2.6,3.4],
        [0,-6,0, 10,10, 0.25,0.28,0.34],
    ]){
        const geo=new THREE.PlaneGeometry(w,h),m=new THREE.MeshBasicMaterial({color:new THREE.Color(r,g,b),side:THREE.DoubleSide}),box=new THREE.Mesh(geo,m);
        box.position.set(x,y,z);box.lookAt(0,0,0);env.add(box);disposables.push(geo,m);
    }
    const target=pm.fromScene(env,.035);pm.dispose();disposables.forEach(d=>d.dispose());return target;
}

// Lightweight procedural surface-finish micro-textures (128x128 each), shared per viewer and disposed on close.
function createFinishTextures(){
    if(typeof document==='undefined')return null;
    const make=(repeatX,repeatY,fillFn)=>{
        const c=document.createElement('canvas');c.width=128;c.height=128;
        const ctx=c.getContext('2d');if(!ctx)return null;
        const img=ctx.createImageData(128,128),d=img.data;
        fillFn(d);ctx.putImageData(img,0,0);
        const tex=new THREE.CanvasTexture(c);tex.wrapS=tex.wrapT=THREE.RepeatWrapping;tex.repeat.set(repeatX,repeatY);tex.needsUpdate=true;return tex;
    };
    const hash=(x,y)=>{let h=((x*374761393)^(y*668265263))>>>0;h=((h^(h>>>13))*1274126177)>>>0;return ((h^(h>>>16))&255)/255;};
    const bank={
        brushed:make(3,3,d=>{
            for(let y=0;y<128;y++){
                let seed=(y*2654435761)>>>0;const row=((seed>>>16)&255)/255;
                for(let x=0;x<128;x++){
                    seed=(seed*1664525+1013904223)>>>0;const n=((seed>>>24)&255)/255;
                    const v=Math.max(75,Math.min(225,Math.round(145+(row-.5)*58+(n-.5)*22)));
                    const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
                }
            }
        }),
        anodized:make(4,4,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const n=hash(x,y)*.65+hash(x>>1,y>>1)*.35;
                const v=Math.round(122+n*36);const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
        braided:make(6,6,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const u=(x+y)&15,w=(x-y+256)&15;
                const strand=Math.sin(u/16*Math.PI)*.5+Math.sin(w/16*Math.PI)*.5;
                const v=Math.round(70+strand*160+(hash(x,y)-.5)*18);
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=Math.max(40,Math.min(240,v));d[i+3]=255;
            }
        }),
        pcb:make(4,4,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const weave=((x&7)<4)^((y&7)<4)?140:124;
                const trace=(x%16===2||y%24===5||((x+y)%32===0))?178:weave;
                const v=Math.round(trace+(hash(x,y)-.5)*10);
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=Math.max(90,Math.min(210,v));d[i+3]=255;
            }
        }),
        abs_matte:make(5,5,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const v=Math.round(130+(hash(x,y)-.5)*46);const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
        painted:make(4,4,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const v=Math.round(128+(hash(x>>2,y>>2)-.5)*30+(hash(x,y)-.5)*14);
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
        knurl:make(8,8,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const a=Math.abs(((x+y)&15)-7.5)/7.5,b=Math.abs(((x-y+256)&15)-7.5)/7.5;
                const v=Math.round(60+(1-Math.min(a,b))*180);const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
        silicon:make(6,6,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const grid=(x%16===0||y%16===0)?95:((x%4===0&&y%4===0)?165:132);
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=grid;d[i+3]=255;
            }
        }),
        wood:make(3,3,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const ring=Math.sin((x*.18+Math.sin(y*.08)*4.5))*36;
                const v=Math.max(55,Math.min(220,Math.round(135+ring+(hash(x,y)-.5)*16)));
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
        organic:make(4,4,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const w=Math.sin(x*.12)*Math.cos(y*.12)*22+(hash(x>>1,y>>1)-.5)*28;
                const v=Math.max(70,Math.min(210,Math.round(132+w)));
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
        ceramic:make(4,4,d=>{
            for(let y=0;y<128;y++)for(let x=0;x<128;x++){
                const v=Math.round(134+(hash(x,y)-.5)*12);
                const i=(y*128+x)*4;d[i]=d[i+1]=d[i+2]=v;d[i+3]=255;
            }
        }),
    };
    bank.abs_satin=bank.abs_matte;
    bank.translucent_diffuser=bank.ceramic;
    // High-detail procedural PCB silkscreen albedo+bump texture (traces, gold pads, via rings, clean technical markings)
    const pcbCanvas=document.createElement('canvas');pcbCanvas.width=256;pcbCanvas.height=256;
    const pctx=pcbCanvas.getContext('2d');
    if(pctx){
        pctx.fillStyle='#0c0f14';pctx.fillRect(0,0,256,256);
        // Subtle copper traces beneath dark matte solder mask
        pctx.strokeStyle='#18222d';pctx.lineWidth=1.5;
        for(let i=8;i<256;i+=14){
            pctx.beginPath();pctx.moveTo(0,i);pctx.lineTo(96,i);pctx.lineTo(118,i+18);pctx.lineTo(256,i+18);pctx.stroke();
        }
        pctx.strokeStyle='#1f2c3a';pctx.lineWidth=1;
        for(let i=12;i<256;i+=22){
            pctx.beginPath();pctx.moveTo(i,0);pctx.lineTo(i,110);pctx.lineTo(i+16,126);pctx.lineTo(i+16,256);pctx.stroke();
        }
        // Gold via rings & test pads
        for(let y=20;y<248;y+=28)for(let x=20;x<248;x+=32){
            pctx.fillStyle='#c49a3a';pctx.beginPath();pctx.arc(x,y,2.8,0,Math.PI*2);pctx.fill();
            pctx.fillStyle='#080a0e';pctx.beginPath();pctx.arc(x,y,1.2,0,Math.PI*2);pctx.fill();
        }
        // Clean technical silkscreen outlines & generic component markers
        pctx.strokeStyle='rgba(208,220,234,0.34)';pctx.lineWidth=1;
        for(let y=34;y<240;y+=56){pctx.strokeRect(26,y,26,12);pctx.strokeRect(148,y+12,32,14);}
        const pcbTex=new THREE.CanvasTexture(pcbCanvas);pcbTex.colorSpace=THREE.SRGBColorSpace;
        pcbTex.wrapS=pcbTex.wrapT=THREE.RepeatWrapping;pcbTex.repeat.set(3,3);pcbTex.needsUpdate=true;
        bank.pcb_silkscreen_map=pcbTex;
        bank.pcb_silkscreen=bank.pcb;
    }
    // Continuous smooth RGB diffusion maps (no discrete dots!)
    const makeRgb=(fn)=>{
        const rc=document.createElement('canvas');rc.width=256;rc.height=256;
        const rctx=rc.getContext('2d');if(!rctx)return null;
        fn(rctx,256,256);
        const t=new THREE.CanvasTexture(rc);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.needsUpdate=true;return t;
    };
    bank.rgb_rainbow_radial=makeRgb((ctx,w,h)=>{
        const img=ctx.createImageData(w,h),d=img.data;
        const hsl=(hh,s,l)=>{const a=s*Math.min(l,1-l),f=n=>{const k=(n+hh*12)%12;return l-a*Math.max(-1,Math.min(k-3,9-k,1));};return [f(0)*255,f(8)*255,f(4)*255];};
        for(let y=0;y<h;y++)for(let x=0;x<w;x++){
            // Tile-seamless continuous rainbow wave (zero quadrant seam even when ExtrudeGeometry UV origin is at (0,0)!)
            const u=x/w,v=y/h;
            const sx=Math.sin(u*Math.PI*2),cy=Math.cos(v*Math.PI*2);
            const ang=(Math.atan2(Math.sin(v*Math.PI*2),Math.sin(u*Math.PI*2))/(Math.PI*2)+1)%1;
            const wave=0.5+0.5*Math.sin((u+v)*Math.PI*2);
            const hue=(ang*0.65+wave*0.35)%1;
            const [r,g,b]=hsl(hue,0.92,0.52);
            const i=(y*w+x)*4;d[i]=r;d[i+1]=g;d[i+2]=b;d[i+3]=255;
        }
        ctx.putImageData(img,0,0);
    });
    bank.rgb_blade_soft=makeRgb((ctx,w,h)=>{
        const img=ctx.createImageData(w,h),d=img.data;
        const hsl=(hh,s,l)=>{const a=s*Math.min(l,1-l),f=n=>{const k=(n+hh*12)%12;return l-a*Math.max(-1,Math.min(k-3,9-k,1));};return [f(0)*255,f(8)*255,f(4)*255];};
        for(let y=0;y<h;y++)for(let x=0;x<w;x++){
            // Soft frosted acrylic translucent diffuser lit smoothly from hub (pastel neon spill, zero harsh stripes)
            const u=x/w,v=y/h;
            const hue=(0.48+0.42*(0.5+0.5*Math.sin(u*Math.PI*2+v*Math.PI*2)))%1;
            const [r,g,b]=hsl(hue,0.78,0.68);
            const i=(y*w+x)*4;d[i]=r;d[i+1]=g;d[i+2]=b;d[i+3]=255;
        }
        ctx.putImageData(img,0,0);
    });
    bank.rgb_rainbow_linear=makeRgb((ctx,w,h)=>{
        const grd=ctx.createLinearGradient(0,0,w,h);
        grd.addColorStop(0,'#ff1e6b');grd.addColorStop(.2,'#ff9800');grd.addColorStop(.4,'#4eff3b');
        grd.addColorStop(.6,'#00f0ff');grd.addColorStop(.8,'#4f46ff');grd.addColorStop(1,'#e11dff');
        ctx.fillStyle=grd;ctx.fillRect(0,0,w,h);
    });
    bank.rgb_cyan_magenta_linear=makeRgb((ctx,w,h)=>{
        const grd=ctx.createLinearGradient(0,0,w,0);
        grd.addColorStop(0,'#00f2ff');grd.addColorStop(.35,'#3b82f6');grd.addColorStop(.7,'#a855f7');grd.addColorStop(1,'#ff2a9d');
        ctx.fillStyle=grd;ctx.fillRect(0,0,w,h);
    });
    bank.rgb_cyan_blue_linear=makeRgb((ctx,w,h)=>{
        const grd=ctx.createLinearGradient(0,0,w,h);
        grd.addColorStop(0,'#00f5ff');grd.addColorStop(.5,'#0ea5ff');grd.addColorStop(1,'#3b5bff');
        ctx.fillStyle=grd;ctx.fillRect(0,0,w,h);
    });
    bank.dispose=()=>{const seen=new Set();for(const [k,t] of Object.entries(bank))if(k!=='dispose'&&t&&!seen.has(t)){seen.add(t);t.dispose();}};
    return bank;
}

const FINISH_BUMP={brushed:.009,anodized:.004,braided:.022,pcb:.006,pcb_silkscreen:.007,abs_matte:.005,abs_satin:.0025,painted:.0035,knurl:.028,silicon:.005,wood:.014,organic:.010,ceramic:.002,translucent_diffuser:.002};

function objectMesh(o, fallbackExplode, glbRoot=null, buffers=null, finishBank=null) {
    const [x,y,z]=o.size, engineered=['piston','connecting_rod','crankshaft','engine_cylinder'].includes(o.shape);
    const preset=MATERIALS[o.material]||{r:engineered?.32:.42,m:engineered?.45:.28};
    const physical=o.pbr||{},opacity=physical.opacity??preset.a??1;
    const metalness=physical.metalness??preset.m, transmission=physical.transmission??0;
    const isOpticalGlass=o.material==='glass'||transmission>0;
    const clearcoat=physical.clearcoat??(isOpticalGlass?1.0:o.material==='paint'?.25:0);
    const envIntensity=isOpticalGlass?1.85:metalness>=.6?1.28:.92;
    const needsPhysical=isOpticalGlass||clearcoat>0||(physical.ior!==undefined&&physical.ior!==1.5);
    const matOpts={color:o.color,roughness:physical.roughness??preset.r,metalness,transparent:opacity<1||transmission>0,opacity,
        envMapIntensity:envIntensity,depthWrite:!isOpticalGlass&&opacity>=0.98,
        side:['procedural','engine_cylinder','tube','dome','pipe_elbow','flange','u_channel','l_bracket','rect_tube','arc'].includes(o.shape)?THREE.DoubleSide:THREE.FrontSide};
    if(needsPhysical){
        matOpts.clearcoat=clearcoat;matOpts.clearcoatRoughness=isOpticalGlass?.03:.18;
        matOpts.transmission=transmission;matOpts.ior=physical.ior??1.52;
        if(isOpticalGlass){matOpts.thickness=physical.thickness??.08;matOpts.attenuationDistance=3.5;}
    }
    const finishKey=physical.finish||(o.material==='metal_brushed'?'brushed':o.material==='metal_anodized'?'anodized':null);
    const finishTex=finishKey&&finishBank?finishBank[finishKey]:null;
    if(finishTex){matOpts.bumpMap=finishTex;matOpts.bumpScale=FINISH_BUMP[finishKey]??.006;matOpts.roughnessMap=finishTex;}
    if(finishKey==='pcb_silkscreen'&&finishBank?.pcb_silkscreen_map){matOpts.map=finishBank.pcb_silkscreen_map;matOpts.color='#ffffff';}
    const rgbGradTex=physical.rgb_gradient&&finishBank?finishBank['rgb_'+physical.rgb_gradient]:null;
    if(rgbGradTex){matOpts.map=rgbGradTex;matOpts.color='#20242c';}
    const material=needsPhysical?new THREE.MeshPhysicalMaterial(matOpts):new THREE.MeshStandardMaterial(matOpts), geometries=[],materials=[material];
    const glowIntensity=preset.glow?(rgbGradTex?Math.min(0.88,(physical.emissive_intensity??1.2)*0.56):(physical.emissive_intensity??.9)):0;
    material.userData={base:opacity,glow:!!preset.glow,baseEmissiveIntensity:glowIntensity,baseColor:o.color,baseMap:matOpts.map||null,rgbGradTex:rgbGradTex||null};
    if(preset.glow){
        material.emissive.set(rgbGradTex?'#ffffff':o.color);
        if(rgbGradTex)material.emissiveMap=rgbGradTex;
        material.emissiveIntensity=glowIntensity;
    }
    if(preset.glow&&o.instances?.some(i=>i.color)){
        material.onBeforeCompile=shader=>{shader.fragmentShader=shader.fragmentShader.replace('#include <emissivemap_fragment>',
            '#include <emissivemap_fragment>\n#if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA )\n totalEmissiveRadiance *= vColor.rgb;\n#endif');};
        material.customProgramCacheKey=()=> 'axx-r162-instance-emission-v1';
    }
    const trim=engineered?new THREE.MeshStandardMaterial({color:0xd8e4f2,roughness:.26,metalness:.48,side:THREE.DoubleSide}):material;
    const seal=engineered?new THREE.MeshStandardMaterial({color:0x24344a,roughness:.50,metalness:.38}):material;
    if(engineered)materials.push(trim,seal);
    const addContour=(target,geo)=>{
        const edges=new THREE.EdgesGeometry(geo,26);
        const line=new THREE.LineSegments(edges,new THREE.LineBasicMaterial({color:0x162230,transparent:true,opacity:.65,depthWrite:false}));
        line.userData.contour=true;line.visible=false; // Drawn only in technical mode -> cuts PBR draw calls by >50% & removes CAD edge lines!
        target.add(line);geometries.push(edges);materials.push(line.material);
    };
    const part=(root,g,position=[0,0,0],rotation=[0,0,0],finish=material)=>{
        const m=new THREE.Mesh(g,finish);m.position.fromArray(position);m.rotation.set(...rotation);m.userData.id=o.id;
        addContour(m,g);root.add(m);geometries.push(g);
    };
    let root;
    if(o.assetId){
        if(!glbRoot)throw Error('El GLB validado todavía no se ha cargado.');
        const source=o.assetNode?glbRoot.getObjectByName(o.assetNode):glbRoot;
        if(!source)throw Error('La pieza CAD no existe en el GLB verificado.');
        glbRoot.updateMatrixWorld(true);const loaded=source.clone(true);loaded.matrixAutoUpdate=false;loaded.matrix.copy(source.matrixWorld);
        root=new THREE.Group();root.add(loaded);
        loaded.traverse(child=>{if(child.isMesh){child.userData.id=o.id;child.geometry=child.geometry.clone();geometries.push(child.geometry);
            const clone=m=>{const next=m.clone();next.userData={...next.userData,base:next.opacity};materials.push(next);return next;};
            child.material=Array.isArray(child.material)?child.material.map(clone):clone(child.material);
        }});
        root.scale.fromArray(o.scale||[1,1,1]);
    }else if(o.shape==='procedural'){
        if(!buffers)throw Error('La geometría procedural debe compilarse antes de renderizar.');
        const g=geometryFromBuffers(buffers);geometries.push(g);
        if(o.instances?.length){
            root=new THREE.InstancedMesh(g,material,o.instances.length);const dummy=new THREE.Object3D();
            for(const [index,instance] of o.instances.entries()){
                dummy.position.fromArray(instance.position);dummy.rotation.set(...instance.rotation.map(THREE.MathUtils.degToRad));dummy.scale.fromArray(instance.scale);dummy.updateMatrix();root.setMatrixAt(index,dummy.matrix);if(instance.color)root.setColorAt(index,new THREE.Color(instance.color));
            }root.instanceMatrix.needsUpdate=true;root.computeBoundingBox();root.computeBoundingSphere();
        }else{root=new THREE.Mesh(g,material);addContour(root,g);}
    }else if(['piston','connecting_rod','crankshaft','engine_cylinder'].includes(o.shape)){
        root=new THREE.Group();
        if(o.shape==='piston'){
            part(root,new THREE.CylinderGeometry(x*.46,x*.48,y*.82,48));
            part(root,new THREE.CylinderGeometry(x*.43,x*.46,y*.12,48),[0,y*.43,0]);
            for(const offset of [.12,.24,.34])part(root,new THREE.TorusGeometry(x*.465,Math.max(.012,y*.025),8,48),[0,y*offset,0],[Math.PI/2,0,0],seal);
            part(root,new THREE.CylinderGeometry(x*.14,x*.14,z*1.04,24),[0,-y*.13,0],[Math.PI/2,0,0],trim);
        }else if(o.shape==='connecting_rod'){
            part(root,new THREE.BoxGeometry(x*.52,y*.78,z*.52));
            for(const offset of [-.42,.42]){
                for(const face of [-.22,.22])part(root,new THREE.TorusGeometry(x*.38,x*.11,10,32),[0,y*offset,z*face],[0,0,0],trim);
            }
        }else if(o.shape==='crankshaft'){
            part(root,new THREE.CylinderGeometry(z*.24,z*.24,x,32),[0,0,0],[0,0,Math.PI/2]);
            for(const offset of [-.22,.22])part(root,new THREE.CylinderGeometry(y*.56,y*.56,x*.13,32),[x*offset,0,0],[0,0,Math.PI/2]);
            for(const offset of [-.44,.44])part(root,new THREE.CylinderGeometry(z*.36,z*.36,x*.1,32),[x*offset,0,0],[0,0,Math.PI/2],trim);
            part(root,new THREE.CylinderGeometry(z*.22,z*.22,x*.46,32),[0,y*.5,0],[0,0,Math.PI/2],seal);
        }else{
            part(root,new THREE.CylinderGeometry(x/2,x/2,y,48,1,true,Math.PI*.15,Math.PI*1.4));
            for(const offset of [-.42,-.14,.14,.42])part(root,new THREE.RingGeometry(x*.51,x*.58,48,1,Math.PI*.15,Math.PI*1.4),[0,y*offset,0],[-Math.PI/2,0,0],trim);
        }
    }else{
        const g=geometry(o.shape,o.size,o.param);
        if(o.instances?.length){
            root=new THREE.InstancedMesh(g,material,o.instances.length);const dummy=new THREE.Object3D();
            for(const [i,instance] of o.instances.entries()){dummy.position.fromArray(instance.position);dummy.rotation.set(...instance.rotation.map(THREE.MathUtils.degToRad));dummy.scale.fromArray(instance.scale);dummy.updateMatrix();root.setMatrixAt(i,dummy.matrix);if(instance.color)root.setColorAt(i,new THREE.Color(instance.color));}
            root.instanceMatrix.needsUpdate=true;root.computeBoundingBox();root.computeBoundingSphere();
        }else{root=new THREE.Mesh(g,material);addContour(root,g);}
        geometries.push(g);
    }
    root.position.fromArray(o.position);if(o.rotation)root.rotation.set(...o.rotation.map(THREE.MathUtils.degToRad));if(o.scale)root.scale.fromArray(o.scale);
    if(o.assetId)material.dispose();
    root.userData={id:o.id,base:root.position.clone(),explode:new THREE.Vector3(...(o.explode||fallbackExplode||[0,1.5,0])),material:o.assetId?materials[1]:material,materials:o.assetId?materials.slice(1):materials,geometries,shape:o.shape,size:sceneSignature(o)};
    return root;
}

function releaseObject(mesh){mesh.traverse(m=>{if(m.isInstancedMesh)m.dispose();});for(const g of mesh.userData.geometries)g.dispose();for(const m of mesh.userData.materials)m.dispose();mesh.removeFromParent();}

// Default exploded view when the model gives no `explode` vector (it almost never does, and the old default lifted every piece by the same
// amount, so nothing visibly separated). Sub-assemblies (same `group`) move together away from the assembly centre and open slightly inside
// themselves; central pieces move along the main axis, alternating direction. Explicit vectors from the plan are always respected.
export function explodeVectors(objects){
    const list=Array.isArray(objects)?objects:[];
    const out=new Map(),todo=list.filter(o=>o&&!Array.isArray(o.explode));if(!todo.length)return out;
    const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
    // Effective size: a quarter turn about an axis swaps the other two dimensions (the usual case: shafts and tubes lying on their side).
    const dims=o=>{const d=[...(o.size||[0,0,0])];(o.rotation||[0,0,0]).forEach((deg,axis)=>{if(Math.round(Math.abs(deg)/90)%2===1){const [i,j]=[0,1,2].filter(k=>k!==axis);[d[i],d[j]]=[d[j],d[i]];}});return d;};
    for(const o of objects){const d=dims(o);for(let i=0;i<3;i++){lo[i]=Math.min(lo[i],o.position[i]-d[i]/2);hi[i]=Math.max(hi[i],o.position[i]+d[i]/2);}}
    const center=lo.map((v,i)=>(v+hi[i])/2),ext=hi.map((v,i)=>v-lo[i]),span=Math.max(...ext,1),axis=ext.indexOf(Math.max(...ext));
    const norm=v=>{const l=Math.hypot(...v);return l>1e-6?v.map(x=>x/l):null;},alongAxis=sign=>{const a=[0,0,0];a[axis]=sign;return a;};
    const units=new Map();
    for(const o of todo){const key=Array.isArray(o.assembly_path)&&o.assembly_path.length?'p:'+JSON.stringify(o.assembly_path):o.group?'g:'+o.group:'o:'+o.id,u=units.get(key)||{items:[],sum:[0,0,0]};u.items.push(o);for(let i=0;i<3;i++)u.sum[i]+=o.position[i];units.set(key,u);}
    // A shared axis can be inferred from at least two surfaces of revolution;
    // place a concentric subassembly along that axis instead of giving all
    // coincident pieces the same vector. This is a visual layout, not a
    // mechanical assembly path or a claim that contact has been verified.
    const axialSlots=items=>{
        const revolved=items.filter(o=>o.geometry?.op==='revolve');if(revolved.length<2)return null;
        const direction=o=>new THREE.Vector3(0,1,0).applyEuler(new THREE.Euler(...(o.rotation||[0,0,0]).map(THREE.MathUtils.degToRad))).normalize();
        const av=direction(revolved[0]);if(revolved.some(o=>Math.abs(direction(o).dot(av))<.999))return null;
        const origin=new THREE.Vector3(...revolved[0].position);
        if(items.some(o=>{const p=new THREE.Vector3(...o.position).sub(origin);return p.addScaledVector(av,-p.dot(av)).length()>span*.025;}))return null;
        const sorted=[...items].sort((a,b)=>{const d=new THREE.Vector3(...a.position).sub(new THREE.Vector3(...b.position)).dot(av);return Math.abs(d)>1e-6?d:String(a.id).localeCompare(String(b.id),undefined,{numeric:true});});
        const widths=sorted.map(o=>{const d=dims(o);return Math.max(span*.025,Math.abs(av.x)*d[0]+Math.abs(av.y)*d[1]+Math.abs(av.z)*d[2]);});
        const gap=span*.1,total=widths.reduce((a,b)=>a+b,0)+gap*(sorted.length-1);let cursor=-total/2;
        const slots=new Map();sorted.forEach((o,i)=>{const current=new THREE.Vector3(...o.position).sub(origin).dot(av),target=cursor+widths[i]/2;slots.set(o.id,av.clone().multiplyScalar(target-current).toArray());cursor+=widths[i]+gap;});
        return slots;
    };
    let turn=0;
    for(const u of units.values()){
        const c=u.sum.map(v=>v/u.items.length),off=c.map((v,i)=>v-center[i]),dist=Math.hypot(...off);
        // A central sub-assembly opens up on itself without travelling; a lone central piece slides along the main axis.
        const central=dist<=span*.12,multi=u.items.length>1,dir=!central?norm(off):multi?[0,0,0]:alongAxis(turn++%2?-1:1),push=dir.map(v=>v*span*(.22+.5*Math.min(1,dist/span)));
        const axial=axialSlots(u.items);
        for(const o of u.items){
            let local=[0,0,0];
            if(axial)local=axial.get(o.id);
            else if(u.items.length>1){const d=o.position.map((v,i)=>v-c[i]),n=norm(d)||alongAxis(1),k=central?1:.8,m=Math.min(span*(central?.3:.16),Math.hypot(...d)*k+span*(central?.05:.04));local=n.map(v=>v*m);}
            out.set(o.id,push.map((v,i)=>+(v+local[i]).toFixed(3)));
        }
    }
    return out;
}

export function mountScene(container, scene, {reducedMotion = false, onPick = () => {}, onLost = () => {}, onChange = () => {}, initialView = null, preparedGeometry = new Map()} = {}) {
    const gfx = globalThis.Axx?.graphics || null;
    const ownerId = 'spatial-scene-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7);
    gfx?.setOwnerState(ownerId, 'INITIALIZE');
    const trackResource = (kind, resource, estimatedBytes = 0, label = '') => {
        if (!gfx || !resource) return null;
        return gfx.acquire({
            ownerId,
            kind,
            resource,
            estimatedBytes,
            disposeFn: null, // spatial-scene owns ordered WebGL teardown
            label: label || kind,
        })?.id || null;
    };
    const trackMesh = (id, mesh) => {
        if (!gfx || !mesh) return;
        const ids = [];
        for (const g of mesh.userData?.geometries || []) {
            const rid = trackResource('geometry', g, 0, `${id}:geo`);
            if (rid) ids.push(rid);
        }
        for (const m of mesh.userData?.materials || []) {
            const rid = trackResource('material', m, 0, `${id}:mat`);
            if (rid) ids.push(rid);
        }
        mesh.userData._gfxResourceIds = ids;
    };
    const untrackMesh = mesh => {
        if (!gfx || !mesh?.userData?._gfxResourceIds?.length) return;
        for (const rid of mesh.userData._gfxResourceIds) gfx.release(rid, ownerId);
        mesh.userData._gfxResourceIds = [];
    };
    const glbResourceIds = new Map();
    scene={...scene}; // interactive appearance never mutates the model's master recipe
    const canvas = document.createElement('canvas');
    const renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true}); // Throws when WebGL is unavailable.
    renderer.outputColorSpace=THREE.SRGBColorSpace;
    renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.15;
    canvas.className = 'mp-scene-canvas'; canvas.tabIndex = 0; canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', 'Escena 3D conceptual. Arrastra o usa las flechas para girar; rueda, + o − para acercar.');
    const pixelCap={light:1,balanced:1.5,professional:1.75,maximum:2}[scene.profile]||1.5;
    const perfCap = globalThis.Axx?.performance?.getProfile?.().pixelRatioCap || 1.5;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, pixelCap, perfCap));
    const annotations=document.createElement('div');annotations.className='mp-scene-annotations';
    const tooltip=document.createElement('div');tooltip.className='mp-scene-tooltip';tooltip.hidden=true;tooltip.setAttribute('aria-hidden','true');
    container.append(canvas,annotations,tooltip); live++;
    gfx?.setOwnerState(ownerId, 'ACTIVE');

    const world = new THREE.Scene(), camera = new THREE.PerspectiveCamera(40, 1, .1, 200), meshes = new Map(), arrows = [];
    const glbRoots=new Map(),glbMetadata=new Map();let glbBytes=0,glbTexturePixels=0;
    const releaseGlb=root=>{const textures=new Set();root.traverse(m=>{if(m.geometry)m.geometry.dispose();for(const material of m.material?(Array.isArray(m.material)?m.material:[m.material]):[]){
        for(const value of Object.values(material))if(value?.isTexture)textures.add(value);material.dispose();}});for(const texture of textures){texture.source?.data?.close?.();texture.dispose();}};
    const environment=studioEnvironment(renderer);world.environment=environment.texture;
    trackResource('renderTarget', environment.texture || environment, 0, 'studio-environment');
    const finishBank=createFinishTextures();
    if (finishBank) trackResource('texture', finishBank, 128 * 128 * 4 * 10, 'finish-texture-bank');
    const hemiLight = new THREE.HemisphereLight(0xf2f7ff, 0x182434, 0.85);
    world.add(hemiLight);
    const sun = new THREE.DirectionalLight(0xfffaf2, 2.25); sun.position.set(6, 10, 8); world.add(sun);
    const fill = new THREE.DirectionalLight(0xa6c5f2, 1.15); fill.position.set(-6, 4, 6); world.add(fill);
    const rim = new THREE.DirectionalLight(0x8ac4ff, 1.55); rim.position.set(-4, 6, -8); world.add(rim);
    const autoExplode=explodeVectors(scene.objects);
    for (const o of scene.objects) {
        const mesh=objectMesh(o,autoExplode.get(o.id),null,preparedGeometry.get(o.id),finishBank);meshes.set(o.id,mesh);world.add(mesh);trackMesh(o.id, mesh);
    }
    for (const a of scene.arrows || []) {
        const fromMesh = meshes.get(a.from), toMesh = meshes.get(a.to);
        if (!fromMesh || !toMesh) { arrows.push(null); continue; }
        const from = fromMesh.position, direction = toMesh.position.clone().sub(from), length = direction.length();
        if (length < 1e-6) { arrows.push(null); continue; }
        const arrow = new THREE.ArrowHelper(direction.normalize(), from, length, 0x9274ff, Math.min(.4, length * .25), Math.min(.2, length * .12));
        world.add(arrow); arrows.push(arrow);
    }

    const bounds = new THREE.Box3(); meshes.forEach(m => bounds.expandByObject(m));
    const center = bounds.getCenter(new THREE.Vector3());let radius = Math.max(.5, bounds.getSize(new THREE.Vector3()).length() / 2), restDistance = 0;
    let contactFloor=null;
    if(scene.profile&&scene.profile!=='light'){
        renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;sun.castShadow=true;
        const shadowRes=scene.profile==='professional'||scene.profile==='maximum'?2048:1024;
        sun.position.set(center.x+radius*1.6,center.y+radius*2.6,center.z+radius*2.1);sun.target.position.copy(center);world.add(sun.target);
        sun.shadow.mapSize.set(shadowRes,shadowRes);sun.shadow.camera.left=sun.shadow.camera.bottom=-radius*1.6;sun.shadow.camera.right=sun.shadow.camera.top=radius*1.6;
        sun.shadow.camera.near=Math.max(.1,radius*.2);sun.shadow.camera.far=radius*12+20;sun.shadow.bias=-.0003;sun.shadow.normalBias=.015;sun.shadow.camera.updateProjectionMatrix();
        for(const m of meshes.values())m.traverse(child=>{if(child.isMesh){child.castShadow=(child.material?.opacity??1)>.8;child.receiveShadow=true;}});
        contactFloor=new THREE.Mesh(new THREE.PlaneGeometry(radius*6,radius*6),new THREE.ShadowMaterial({opacity:.26}));
        contactFloor.rotation.x=-Math.PI/2;contactFloor.position.set(center.x,bounds.min.y-.02,center.z);contactFloor.receiveShadow=true;world.add(contactFloor);
    }
    const view = {target: scene.view?.target?new THREE.Vector3(...scene.view.target):center.clone(), theta: scene.view?.theta??(scene.objects.some(o=>o.shape==='engine_cylinder')?-.95:.7), phi: scene.view?.phi??1.1, distance: scene.view?.distance??radius * 2.0};
    if (initialView && Array.isArray(initialView.target) && initialView.target.length === 3
        && [...initialView.target, initialView.theta, initialView.phi, initialView.distance].every(Number.isFinite)
        && initialView.distance > 0) {
        view.target.fromArray(initialView.target); view.theta = initialView.theta;
        view.phi = Math.min(Math.PI - .15, Math.max(.15, initialView.phi));
        view.distance = Math.min(radius * 8, Math.max(radius * .8, initialView.distance));
    }
    let frame = 0, focused = [], exploded = false, disposed = false;
    // Labels exist for every part; render() shows only what fits (guided/focused first) so complex scenes never saturate.
    const labels=new Map();
    const syncLabels=()=>{annotations.replaceChildren();labels.clear();for(const [index,o] of scene.objects.entries()){
        const label=document.createElement('button');label.type='button';label.className='mp-part-label';label.setAttribute('aria-label','Seleccionar '+o.label);
        const number=document.createElement('span');number.textContent=String(index+1).padStart(2,'0');const name=document.createElement('span');
        const stripped=String(o.label||'').replace(/^(?:0*\d+)(?=[\s.):-])[\s.):-]*/,'').trim();
        name.textContent=stripped||String(o.label||'');
        label.append(number,name);label.onclick=()=>onPick(o.id);label.hidden=true;annotations.append(label);labels.set(o.id,label);
    }};
    syncLabels();
    // Guide layer: connectors from a callout to the part's projected anchor and motion arrows, recomputed every frame.
    const SVGNS='http://www.w3.org/2000/svg',guideLayer=document.createElementNS(SVGNS,'svg');guideLayer.setAttribute('class','mp-scene-guide');guideLayer.setAttribute('aria-hidden','true');
    container.append(guideLayer);
    const guide={targets:new Set(),callouts:new Map(),motions:new Map(),onFrame:null};
    const anchorOf=id=>{const m=meshes.get(id);if(!m?.visible)return null;const box=new THREE.Box3().setFromObject(m);if(box.isEmpty())return null;
        const c=box.getCenter(new THREE.Vector3());c.y=Math.min(box.max.y,c.y+(box.max.y-c.y)*.6);return c;};  // a visible point on the upper body, not the hidden centre
    const projectPoint=p=>{const v=p.clone().project(camera);return {x:(v.x+1)*canvas.clientWidth/2,y:(1-v.y)*canvas.clientHeight/2,depth:v.z,visible:v.z>=-1&&v.z<=1&&Math.abs(v.x)<=1.02&&Math.abs(v.y)<=1.02};};
    const hidden = new Set(), separated = new Set();
    const animations = {};
    const render = () => {
        if (disposed) return;
        const {target, theta, phi, distance} = view;
        camera.position.set(target.x + distance * Math.sin(phi) * Math.sin(theta), target.y + distance * Math.cos(phi), target.z + distance * Math.sin(phi) * Math.cos(theta));
        camera.lookAt(target);camera.updateMatrixWorld();renderer.render(world, camera);
        // Priority: guided targets, then focused parts, then everything else by projected size; only what fits is shown.
        const W=canvas.clientWidth,H=canvas.clientHeight,budget=Math.max(6,Math.min(32,Math.floor(W*H/14000))),placed=[],shown=[];
        const rank=id=>guide.targets.has(id)?0:focused.includes(id)?1:2;
        const candidates=[];
        for(const [id,label] of labels){label.hidden=true;const anchor=anchorOf(id);if(!anchor)continue;const p=projectPoint(anchor);
            if(!p.visible||p.x<0||p.y<0||p.x>W||p.y>H)continue;
            const size=new THREE.Box3().setFromObject(meshes.get(id)).getSize(new THREE.Vector3()).length()/Math.max(.1,camera.position.distanceTo(anchor));
            candidates.push({id,label,p,rank:rank(id),size});}
        candidates.sort((a,b)=>a.rank-b.rank||b.size-a.size);
        for(const c of candidates){
            if(shown.length>=budget&&c.rank===2)break;
            const x=Math.max(76,Math.min(W-76,c.p.x));let y=Math.max(34,c.p.y-(c.rank===0?46:12)),ok=true;
            while(placed.some(o=>Math.abs(o.x-x)<140&&Math.abs(o.y-y)<32)){y-=34;if(y<34){ok=false;break;}}
            if(!ok&&c.rank===2)continue;  // never stack unrelated labels on top of each other
            placed.push({x,y});shown.push(c);c.label.hidden=false;c.label.style.left=x+'px';c.label.style.top=y+'px';
            c.label.style.setProperty('--mp-leader',Math.max(10,c.p.y-y)+'px');c.label.dataset.focused=String(focused.includes(c.id));
            c.label.dataset.guided=String(c.rank===0);c.label.dataset.anchorX=String(Math.round(c.p.x));c.label.dataset.anchorY=String(Math.round(c.p.y));
            const callout=guide.callouts.get(c.id);if(callout)c.label.title=callout;
        }
        drawGuide(shown);
        guide.onFrame?.();
    };
    // Connectors for guided labels (label -> exact projected anchor) and arrows for illustrative motions.
    const drawGuide=shown=>{
        guideLayer.setAttribute('viewBox',`0 0 ${canvas.clientWidth} ${canvas.clientHeight}`);guideLayer.setAttribute('width',canvas.clientWidth);guideLayer.setAttribute('height',canvas.clientHeight);
        const parts=[];
        for(const c of shown)if(c.rank===0){const lx=parseFloat(c.label.style.left),ly=parseFloat(c.label.style.top)+14;
            parts.push(`<line class="mp-guide-leader" x1="${lx}" y1="${ly}" x2="${c.p.x.toFixed(1)}" y2="${c.p.y.toFixed(1)}"/><circle class="mp-guide-dot" cx="${c.p.x.toFixed(1)}" cy="${c.p.y.toFixed(1)}" r="5"/><circle class="mp-guide-pulse" cx="${c.p.x.toFixed(1)}" cy="${c.p.y.toFixed(1)}" r="5"/>`);}
        for(const [id,motion] of guide.motions){const m=meshes.get(id);if(!m?.visible)continue;const a=anchorOf(id);if(!a)continue;const p=projectPoint(a);if(!p.visible)continue;
            if(motion.kind==='rotate'){const r=Math.max(18,Math.min(60,40*motion.scale||40));
                parts.push(`<path class="mp-guide-motion" d="M ${(p.x+r).toFixed(1)} ${p.y.toFixed(1)} A ${r} ${r*.45} 0 1 1 ${(p.x-r*.7).toFixed(1)} ${(p.y-r*.32).toFixed(1)}" marker-end="url(#mp-arrow)"/>`);}
            else{const axis=new THREE.Vector3(...motion.axisVector),q=projectPoint(a.clone().addScaledVector(axis,motion.amplitude||.6));
                parts.push(`<line class="mp-guide-motion" x1="${p.x.toFixed(1)}" y1="${p.y.toFixed(1)}" x2="${q.x.toFixed(1)}" y2="${q.y.toFixed(1)}" marker-end="url(#mp-arrow)" marker-start="url(#mp-arrow-back)"/>`);}}
        guideLayer.innerHTML='<defs><marker id="mp-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="currentColor"/></marker>'
            +'<marker id="mp-arrow-back" viewBox="0 0 10 10" refX="2" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="currentColor"/></marker></defs>'+parts.join('');
    };
    const schedule = () => { if (!frame && !disposed) frame = requestAnimationFrame(() => { frame = 0; render(); }); };
    const tween = (key, apply) => {
        cancelAnimationFrame(animations[key]);
        if (reducedMotion) { apply(1); schedule(); return; }
        const start = performance.now();
        const tick = now => { const t = Math.min(1, (now - start) / 450); apply(t * (2 - t)); render(); if (t < 1) animations[key] = requestAnimationFrame(tick); };
        animations[key] = requestAnimationFrame(tick);
    };
    const moveTarget = goal => { const from = view.target.clone(); tween('target', k => view.target.lerpVectors(from, goal, k)); };
    const resize = () => {
        const width = Math.max(200, container.clientWidth || 300), height = Math.min(Math.round(width * .76),Math.max(220,innerHeight-210));
        renderer.setSize(width, height, false); canvas.style.width = '100%'; canvas.style.height = height + 'px';
        camera.aspect = width / height; camera.updateProjectionMatrix(); schedule();
    };
    const observer = new ResizeObserver(resize); observer.observe(container); resize();

    const abort = new AbortController(), signal = abort.signal;
    const rotate = (dt, dp) => { view.theta += dt; view.phi = Math.min(Math.PI - .15, Math.max(.15, view.phi + dp)); schedule(); };
    const zoom = f => { view.distance = Math.min(radius * 8, Math.max(radius * .8, view.distance * (1 + f))); schedule(); };
    const pan = (dx,dy) => {const unit=2*view.distance*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))/canvas.clientHeight;view.target.addScaledVector(new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,0),-dx*unit).addScaledVector(new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld,1),dy*unit);schedule();};
    const ray = new THREE.Raycaster(), pointer = new THREE.Vector2();
    const hitId=e=>{const r=canvas.getBoundingClientRect();pointer.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);ray.setFromCamera(pointer,camera);const hits=ray.intersectObjects([...meshes.values()],true);for(const hit of hits){let obj=hit.object;while(obj&&!obj.userData?.id&&obj!==world)obj=obj.parent;if(obj?.userData?.id)return obj.userData.id;}return null;};
    let drag = null,hover=null,hoverFrame=0,hoverPoint=null;
    const setHover=id=>{if(id!==hover){hover=id;tooltip.textContent=scene.objects.find(o=>o.id===id)?.label||'';tooltip.hidden=!id;}canvas.style.cursor=id?'pointer':'grab';};
    canvas.addEventListener('contextmenu',e=>e.preventDefault(),{signal});
    canvas.addEventListener('pointerdown', e => { cancelAnimationFrame(hoverFrame);hoverFrame=0;setHover(null);drag = {x: e.clientX, y: e.clientY, moved: 0,pan:e.button===2||e.shiftKey};canvas.style.cursor='grabbing';canvas.setPointerCapture?.(e.pointerId); }, {signal});
    canvas.addEventListener('pointermove', e => {
        if (!drag){const id=hitId(e);setHover(id);return;}
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.moved += Math.abs(dx) + Math.abs(dy); drag.x = e.clientX; drag.y = e.clientY;
        if(drag.pan)pan(dx,dy);else rotate(-dx * .01, -dy * .01);
    }, {signal});
    canvas.addEventListener('pointerup', e => {
        const click = drag && drag.moved < 16 && !drag.pan; drag = null;
        onChange();
        const id=hitId(e);setHover(id);if(click&&id)onPick(id);
    }, {signal});
    canvas.addEventListener('pointerleave',()=>{cancelAnimationFrame(hoverFrame);hoverFrame=0;setHover(null);},{signal});
    canvas.addEventListener('pointercancel',()=>{drag=null;setHover(null);},{signal});
    canvas.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.sign(e.deltaY) * .12); onChange(); }, {signal, passive: false});
    canvas.addEventListener('keydown', e => {
        const keys = {ArrowLeft: () => rotate(-.15, 0), ArrowRight: () => rotate(.15, 0), ArrowUp: () => rotate(0, -.12), ArrowDown: () => rotate(0, .12),
            '+': () => zoom(-.12), '=': () => zoom(-.12), '-': () => zoom(.12)};
        if (keys[e.key]) { e.preventDefault(); e.stopPropagation(); keys[e.key](); onChange(); }
    }, {signal});
    canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); gfx?.notifyContextLost(ownerId); onLost(); }, {signal});

    // Targets come from resting/exploded goals, never from positions caught mid-animation.
    const goal = m => m.userData.base.clone().addScaledVector(m.userData.explode, exploded||separated.has(m.userData.id) ? 1 : 0);
    const showArrows=()=>arrows.forEach((arrow,index)=>{const link=scene.arrows[index];if(arrow)arrow.visible=!exploded&&!hidden.has(link.from)&&!hidden.has(link.to)&&!separated.has(link.from)&&!separated.has(link.to);});
    const goalBox = () => { const box = new THREE.Box3(); for (const m of meshes.values()) box.union(new THREE.Box3().setFromObject(m).translate(goal(m).sub(m.position))); return box; };
    const focusCenter = () => {
        if (!focused.length && !exploded) return center.clone();
        if (!focused.length) return goalBox().getCenter(new THREE.Vector3());
        const chosen = focused.length ? focused.map(id => meshes.get(id)) : [...meshes.values()];
        return chosen.reduce((sum, m) => sum.add(goal(m)), new THREE.Vector3()).divideScalar(chosen.length);
    };

    // Illustrative motion (not a physics simulation): rotation about the part's own axis or a back-and-forth stroke.
    // Pauses RAF scheduling completely when hidden/offscreen and resumes on visibilitychange.
    let motionFrame=0,motionLast=0;
    const AXES={x:new THREE.Vector3(1,0,0),y:new THREE.Vector3(0,1,0),z:new THREE.Vector3(0,0,1)};
    const canRunMotion=()=>!disposed&&guide.motions.size>0&&!document.hidden&&canvas.isConnected&&canvas.getClientRects().length>0;
    const motionTick=now=>{motionFrame=0;if(!canRunMotion())return;
        const dt=Math.min(.05,(now-(motionLast||now))/1000);motionLast=now;
        for(const [id,m] of guide.motions){const mesh=meshes.get(id);if(!mesh)continue;m.t+=dt;
            if(m.kind==='rotate')mesh.quaternion.copy(m.baseQuat).multiply(new THREE.Quaternion().setFromAxisAngle(AXES[m.axis],m.t*m.speed));
            else mesh.position.copy(goal(mesh)).addScaledVector(new THREE.Vector3(...m.axisVector),m.amplitude*Math.sin(m.t*2*Math.PI/m.period));}
        render();
        if(canRunMotion())motionFrame=requestAnimationFrame(motionTick);};
    document.addEventListener('visibilitychange',()=>{
        if(disposed)return;
        if(document.hidden){cancelAnimationFrame(motionFrame);motionFrame=0;gfx?.setOwnerState(ownerId,'SUSPENDED');}
        else{gfx?.setOwnerState(ownerId,'ACTIVE');if(canRunMotion()&&!motionFrame){motionLast=0;motionFrame=requestAnimationFrame(motionTick);}}
    },{signal});
    const stopMotion=id=>{const m=guide.motions.get(id),mesh=meshes.get(id);if(!m)return;guide.motions.delete(id);
        if(mesh){mesh.quaternion.copy(m.baseQuat);mesh.position.copy(goal(mesh));}};

    let buildAbort=null,buildSerial=0,simTime=0,simFrame=0,simLast=0,simRunning=false,simListener=null,simParameters={};
    const setSimulationTime=t=>{
        simTime=Math.max(0,Math.min(scene.simulation?.duration||600,t));
        const state=simulationState(scene.simulation,simTime,simParameters);
        for(const o of scene.objects){const m=meshes.get(o.id);if(!m)continue;
            m.position.copy(goal(m));m.rotation.set(...(o.rotation||[0,0,0]).map(THREE.MathUtils.degToRad));
            const s=state.transforms.get(o.id);if(s){m.position.add(new THREE.Vector3(...s.position));m.rotateX(s.rotation[0]);m.rotateY(s.rotation[1]);m.rotateZ(s.rotation[2]);
                for(const material of m.userData.materials){
                    if(s.heat!==undefined&&material.color){material.userData.simBaseColor??=material.color.clone();material.color.copy(material.userData.simBaseColor).lerp(new THREE.Color('#ff431c'),s.heat*.8);}
                    if(s.signal!==undefined&&material.emissive){material.emissive.copy(material.color);material.emissiveIntensity=s.signal;}
                }
            }}
        const result={...state,transforms:Object.fromEntries(state.transforms)};simListener?.(result);schedule();return result;
    };
    const simTick=now=>{
        simFrame=0;if(disposed||!simRunning)return;
        const fps=scene.profile==='light'?24:scene.profile==='maximum'||scene.profile==='professional'?60:30;
        if(now-simLast<1000/fps){simFrame=requestAnimationFrame(simTick);return;}
        const dt=Math.min(.1,(now-(simLast||now))/1000);simLast=now;
        if(!document.hidden&&canvas.isConnected&&canvas.getClientRects().length)setSimulationTime((simTime+dt)%(scene.simulation?.duration||12));
        simFrame=requestAnimationFrame(simTick);
    };
    const setStyle=style=>{
        if(!['studio','obsidian','photoreal','blueprint','xray','cutaway'].includes(style))throw Error('Estilo no válido.');
        scene.style=style;world.background=style==='obsidian'?new THREE.Color(0x101722):style==='blueprint'?new THREE.Color(0x102c48):null;
        renderer.toneMappingExposure=style==='photoreal'?1.05:style==='obsidian'?1.4:1.3;
        for(const m of meshes.values())for(const material of m.userData.materials){
            if(!material.isMeshStandardMaterial)continue;
            material.wireframe=style==='blueprint';material.opacity=style==='xray'?.22:material.userData.base??1;
            material.depthWrite=style!=='xray'&&material.opacity>=1;material.needsUpdate=true;
        }schedule();
    };
    if(scene.style)setStyle(scene.style);

    const beginInspection=()=>{
        // Audit the assembled master pose, independently of a user's current
        // exploded/hidden/animated view. Restore every display state afterwards.
        const poses=new Map(),finishes=new Map(),savedCenter=center.clone(),savedRadius=radius;
        for(const o of scene.objects){const m=meshes.get(o.id);if(!m)continue;
            poses.set(m,{position:m.position.clone(),quaternion:m.quaternion.clone(),visible:m.visible});
            m.position.copy(m.userData.base);m.rotation.set(...(o.rotation||[0,0,0]).map(THREE.MathUtils.degToRad));m.visible=true;
            for(const material of m.userData.materials){
                finishes.set(material,{opacity:material.opacity,depthWrite:material.depthWrite,emissive:material.emissive?.clone()});
                material.opacity=material.userData.base??1;material.depthWrite=material.opacity>=1;
                if(material.emissive&&!material.userData.glow)material.emissive.set(0);
            }
        }
        const assembledBounds=new THREE.Box3();meshes.forEach(m=>assembledBounds.expandByObject(m));assembledBounds.getCenter(center);radius=Math.max(.5,assembledBounds.getSize(new THREE.Vector3()).length()/2);
        return ()=>{center.copy(savedCenter);radius=savedRadius;for(const [m,s] of poses){m.position.copy(s.position);m.quaternion.copy(s.quaternion);m.visible=s.visible;}
            for(const [m,s] of finishes){m.opacity=s.opacity;m.depthWrite=s.depthWrite;if(s.emissive)m.emissive.copy(s.emissive);}};
    };

    let inspectionMode='normal',savedMatState=null,savedInstColors=null,savedMeshMats=null;
    const normalMat=new THREE.MeshNormalMaterial({side:THREE.DoubleSide});
    const setInspectionMode=mode=>{
        if(!['normal','clay','neutral','wireframe','normals','technical','material'].includes(mode))throw Error('Modo de inspección no válido.');
        if(savedMeshMats){
            for(const [mesh,mat] of savedMeshMats){mesh.material=mat;}
            savedMeshMats=null;
        }
        if(savedMatState){
            for(const [m,s] of savedMatState){
                if(m.color)m.color.copy(s.color);
                m.roughness=s.roughness;m.metalness=s.metalness;m.wireframe=s.wireframe;
                m.opacity=s.opacity;m.depthWrite=s.depthWrite;m.transmission=s.transmission;
                if(m.emissive)m.emissive.copy(s.emissive);
                m.emissiveIntensity=s.emissiveIntensity;m.bumpMap=s.bumpMap;m.roughnessMap=s.roughnessMap;
                m.map=s.map;m.emissiveMap=s.emissiveMap;
                m.needsUpdate=true;
            }
            savedMatState=null;
        }
        if(savedInstColors){
            for(const [mesh,arr] of savedInstColors){mesh.instanceColor.array.set(arr);mesh.instanceColor.needsUpdate=true;}
            savedInstColors=null;
        }
        inspectionMode=mode;
        for(const root of meshes.values())root.traverse(ch=>{if(ch.userData?.contour)ch.visible=(mode==='technical');});
        if(mode==='normals'){
            savedMeshMats=new Map();
            for(const root of meshes.values())root.traverse(ch=>{if(ch.isMesh){savedMeshMats.set(ch,ch.material);ch.material=normalMat;}});
            schedule();return;
        }
        if(mode!=='normal'){
            savedMatState=new Map();savedInstColors=new Map();
            for(const root of meshes.values()){
                if(mode==='clay'||mode==='neutral'||mode==='technical'||mode==='material'){
                    root.traverse(ch=>{if(ch.isInstancedMesh&&ch.instanceColor){savedInstColors.set(ch,ch.instanceColor.array.slice());ch.instanceColor.array.fill(1);ch.instanceColor.needsUpdate=true;}});
                }
                for(const m of root.userData.materials){
                    if(!m.isMeshStandardMaterial){
                        if(m.isLineBasicMaterial&&mode==='technical'){
                            savedMatState.set(m,{color:m.color?.clone(),roughness:0,metalness:0,wireframe:false,opacity:m.opacity,depthWrite:m.depthWrite,transmission:0,emissive:null,emissiveIntensity:0,bumpMap:null,roughnessMap:null});
                            if(m.color)m.color.set(0x162230);m.opacity=0.65;m.needsUpdate=true;
                        }
                        continue;
                    }
                    const isGlass=(m.userData.base??1)<0.7||(m.transmission??0)>0.1;
                    savedMatState.set(m,{color:m.color?.clone(),roughness:m.roughness,metalness:m.metalness,wireframe:m.wireframe,
                        opacity:m.opacity,depthWrite:m.depthWrite,transmission:m.transmission??0,
                        emissive:m.emissive?.clone(),emissiveIntensity:m.emissiveIntensity??0,bumpMap:m.bumpMap,roughnessMap:m.roughnessMap,
                        map:m.map||null,emissiveMap:m.emissiveMap||null});
                    if(m.emissive)m.emissive.set(0x000000);
                    m.emissiveIntensity=0;
                    if(mode==='clay'){
                        if(m.color)m.color.set(isGlass?0xd8e0ea:0xc8ccd2);
                        m.roughness=0.78;m.metalness=0.0;m.transmission=0;m.opacity=isGlass?0.12:1;m.depthWrite=!isGlass;
                        m.bumpMap=null;m.roughnessMap=null;m.map=null;m.emissiveMap=null;
                    }else if(mode==='technical'){
                        if(m.color)m.color.set(isGlass?0xdde6f0:0xe8ecf2);
                        m.roughness=0.65;m.metalness=0.05;m.transmission=0;m.opacity=isGlass?0.16:1;m.depthWrite=!isGlass;
                        m.map=null;m.emissiveMap=null;
                    }else if(mode==='material'){
                        if(m.color)m.color.set(0xd0d4da);
                        m.map=null;m.emissiveMap=null;
                    }else if(mode==='neutral'){
                        if(m.color)m.color.set(isGlass?0xc8d2de:0x9ea4ae);
                        m.roughness=0.55;m.metalness=0.1;m.transmission=0;m.opacity=isGlass?0.18:1;m.depthWrite=!isGlass;
                        m.map=null;m.emissiveMap=null;
                    }else if(mode==='wireframe'){
                        m.wireframe=true;
                    }
                    m.needsUpdate=true;
                }
            }
        }
        schedule();
    };
    const setCameraPreset=preset=>{
        const map={hero:[.7,1.1,2.0],front:[0,Math.PI/2,2.0],rear:[Math.PI,Math.PI/2,2.0],side:[Math.PI/2,Math.PI/2,2.0],
            top:[0,.12,2.0],bottom:[0,Math.PI-.12,2.0],isometric:[Math.PI/4,Math.atan(Math.SQRT2),2.05],macro:[.7,1.1,1.15]};
        const p=map[preset];if(!p)throw Error('Preset de cámara no válido.');
        view.target.copy(center);view.theta=p[0];view.phi=p[1];view.distance=radius*p[2];schedule();
    };
    let rgbEnabled=true,savedRgbInstColors=null;
    const setRgbEnabled=enabled=>{
        rgbEnabled=!!enabled;
        if(rgbEnabled&&savedRgbInstColors){
            for(const [mesh,arr] of savedRgbInstColors){mesh.instanceColor.array.set(arr);mesh.instanceColor.needsUpdate=true;}
            savedRgbInstColors=null;
        }
        if(!rgbEnabled&&!savedRgbInstColors)savedRgbInstColors=new Map();
        for(const root of meshes.values()){
            let hasGlow=false;
            for(const m of root.userData.materials){
                if(!m.userData?.glow)continue;
                hasGlow=true;
                if(rgbEnabled){
                    if(m.userData.rgbGradTex){m.map=m.userData.rgbGradTex;m.emissiveMap=m.userData.rgbGradTex;if(m.color)m.color.set('#20242c');if(m.emissive)m.emissive.set('#ffffff');}
                    else{if(m.color&&m.userData.baseColor)m.color.set(m.userData.baseColor);if(m.emissive&&m.userData.baseColor)m.emissive.set(m.userData.baseColor);}
                    m.emissiveIntensity=m.userData.baseEmissiveIntensity??.9;
                }else{
                    if(m.userData.rgbGradTex){m.map=null;m.emissiveMap=null;}
                    if(m.color)m.color.set(0x64748b);
                    if(m.emissive)m.emissive.set(0x000000);
                    m.emissiveIntensity=0;
                }
                m.needsUpdate=true;
            }
            if(!rgbEnabled&&hasGlow){
                root.traverse(ch=>{
                    if(ch.isInstancedMesh&&ch.instanceColor){
                        if(!savedRgbInstColors.has(ch))savedRgbInstColors.set(ch,ch.instanceColor.array.slice());
                        ch.instanceColor.array.fill(0.55);ch.instanceColor.needsUpdate=true;
                    }
                });
            }
        }
        schedule();
        return rgbEnabled;
    };

    return {
        warmup(){const t=performance.now();renderer.compile(world,camera);return performance.now()-t;},
        async warmupAsync(){
            const t=performance.now();
            if(typeof renderer.compileAsync==='function'){await renderer.compileAsync(world,camera);}
            else{await new Promise(r=>setTimeout(()=>{if(!disposed)renderer.compile(world,camera);r();},0));}
            return performance.now()-t;
        },
        setStyle,
        setInspectionMode,
        setCameraPreset,
        setRgbEnabled,
        studioCapture({preset='hero',rgb=true,exploded:wantExploded=false,section=null,zoom=1,pixelRatio=2,backdrop=null,bloom=true}={}){
            const saved={...view,target:view.target.clone()},prevPR=renderer.getPixelRatio(),prevRgb=rgbEnabled,prevExp=exploded,prevHemi=hemiLight.intensity;
            const prevClip=renderer.localClippingEnabled,clipMap=new Map(),sideMap=new Map();
            for(const m of meshes.values())for(const mat of m.userData.materials){clipMap.set(mat,mat.clippingPlanes);sideMap.set(mat,mat.side);}
            const restore=beginInspection();
            try{
                renderer.setPixelRatio(Math.min(2,Math.max(1,pixelRatio)));
                setRgbEnabled(rgb);
                if(wantExploded){
                    exploded=true;
                    for(const m of meshes.values())m.position.copy(m.userData.base).add(m.userData.explode);
                }
                if(section&&section.axis&&section.axis!=='none'){
                    const ax=section.axis,off=Number.isFinite(section.offset)?section.offset:-center[ax];
                    const plane=new THREE.Plane(new THREE.Vector3(ax==='x'?1:0,ax==='y'?1:0,ax==='z'?1:0),off);
                    renderer.localClippingEnabled=true;
                    hemiLight.intensity=Math.max(prevHemi,1.35);
                    for(const mat of clipMap.keys()){
                        mat.clippingPlanes=[plane];
                        if(mat.depthWrite!==false)mat.side=THREE.DoubleSide;
                    }
                }
                const box=new THREE.Box3();meshes.forEach(m=>{if(m.visible)box.expandByObject(m);});
                const bsize=box.getSize(new THREE.Vector3()),c=box.getCenter(new THREE.Vector3()),r=Math.max(.5,bsize.length()/2);
                const map={hero:[.68,1.12,2.18],front:[0,Math.PI/2,2.15],rear:[Math.PI,Math.PI/2,2.15],side:[Math.PI/2,Math.PI/2,2.15],
                    section_3q:[.72,1.05,2.12],left:[-Math.PI/2,Math.PI/2,2.15],top:[0,.14,2.15],bottom:[0,Math.PI-.14,2.15],bottom_3q:[.55,Math.PI-.85,2.05],
                    isometric:[Math.PI/4,Math.atan(Math.SQRT2),2.15],macro:[.62,1.1,1.15]};
                const p=map[preset]||map.hero;
                const explodeScale=wantExploded?1.18:1.0;
                const halfFov=Math.tan(THREE.MathUtils.degToRad((camera.fov||40)/2));
                const aspect=Math.max(.5,camera.aspect||(canvas.width/Math.max(1,canvas.height))||1);
                const fitVert=(bsize.y*.5/Math.max(.1,halfFov))*1.32+Math.max(bsize.x,bsize.z)*.35;
                const fitHoriz=(Math.hypot(bsize.x,bsize.z)*.5/Math.max(.1,halfFov*aspect))*1.22;
                const fitDist=preset==='macro'?r*p[2]:Math.max(r*p[2],fitVert,fitHoriz);
                view.target.copy(c);view.theta=p[0];view.phi=p[1];view.distance=fitDist*explodeScale*zoom;
                render();
                if(!backdrop&&!(bloom&&rgb))return canvas.toDataURL('image/png');
                // Studio V9 composite: optional studio gradient backdrop + selective emissive-only bloom (never washes out metals/glass!)
                const W=canvas.width,H=canvas.height,comp=document.createElement('canvas');comp.width=W;comp.height=H;
                const ctx=comp.getContext('2d');
                if(backdrop==='dark_studio'){
                    const g=ctx.createRadialGradient(W*.5,H*.45,W*.05,W*.5,H*.5,W*.72);
                    g.addColorStop(0,'#1b2230');g.addColorStop(.6,'#111620');g.addColorStop(1,'#090c12');
                    ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
                }else if(backdrop==='light_studio'){
                    const g=ctx.createRadialGradient(W*.5,H*.42,W*.08,W*.5,H*.5,W*.75);
                    g.addColorStop(0,'#f6f8fb');g.addColorStop(1,'#dfe5ee');
                    ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
                }
                ctx.drawImage(canvas,0,0,W,H);
                if(bloom&&rgb){
                    const visMap=new Map();let anyGlow=false;
                    for(const root of meshes.values()){
                        const isGlow=root.userData.materials.some(m=>m.userData?.glow);
                        if(isGlow)anyGlow=true;
                        visMap.set(root,root.visible);root.visible=root.visible&&isGlow;
                    }
                    if(anyGlow){
                        const prevFloor=contactFloor?contactFloor.visible:false;
                        if(contactFloor)contactFloor.visible=false;
                        render();
                        ctx.save();
                        ctx.globalCompositeOperation='lighter';
                        ctx.filter='blur(12px)';ctx.globalAlpha=0.26;ctx.drawImage(canvas,0,0,W,H);
                        ctx.filter='blur(4px)';ctx.globalAlpha=0.14;ctx.drawImage(canvas,0,0,W,H);
                        ctx.restore();
                        if(contactFloor)contactFloor.visible=prevFloor;
                    }
                    for(const [root,vis] of visMap)root.visible=vis;
                }
                return comp.toDataURL('image/png');
            }finally{
                exploded=prevExp;
                hemiLight.intensity=prevHemi;
                renderer.setPixelRatio(prevPR);
                renderer.localClippingEnabled=prevClip;
                for(const [mat,planes] of clipMap)mat.clippingPlanes=planes;
                for(const [mat,sideVal] of sideMap)mat.side=sideVal;
                setRgbEnabled(prevRgb);
                restore();
                Object.assign(view,saved);
                render();
            }
        },
        setSimulationTime,
        setSimulationParameters(values){simParameters={...simParameters,...values};return setSimulationTime(simTime);},
        setSimulationListener(listener){simListener=listener;},
        simulationState(){return setSimulationTime(simTime);},
        playSimulation(value=true){
            simRunning=!!value&&!reducedMotion&&!!scene.simulation;cancelAnimationFrame(simFrame);simFrame=0;simLast=0;
            if(simRunning){for(const id of [...guide.motions.keys()])stopMotion(id);simFrame=requestAnimationFrame(simTick);}
            return simRunning;
        },
        /** Screen point (CSS px inside the canvas) of a part's visible anchor, or null when it cannot be shown. */
        project(id){const a=anchorOf(id);if(!a)return null;const p=projectPoint(a);return p.visible?{x:p.x,y:p.y,depth:p.depth}:null;},
        flyTo(goalView={}){const from={...view,target:view.target.clone()};const to={theta:goalView.theta??view.theta,phi:Math.min(Math.PI-.15,Math.max(.15,goalView.phi??view.phi)),
            distance:Math.min(radius*8,Math.max(radius*.5,goalView.distance??view.distance)),target:goalView.target?new THREE.Vector3(...goalView.target):view.target.clone()};
            tween('camera',k=>{view.theta=from.theta+(to.theta-from.theta)*k;view.phi=from.phi+(to.phi-from.phi)*k;view.distance=from.distance+(to.distance-from.distance)*k;view.target.lerpVectors(from.target,to.target,k);});},
        /** Frame the given parts: target their centre and back off just enough to fit them. */
        frame(ids){const box=new THREE.Box3();for(const id of ids){const m=meshes.get(id);if(m?.visible)box.union(new THREE.Box3().setFromObject(m));}if(box.isEmpty())return false;
            const size=box.getSize(new THREE.Vector3()).length();this.flyTo({target:box.getCenter(new THREE.Vector3()).toArray(),distance:Math.max(size*1.9,radius*.6)});return true;},
        animateObject(id,motion){const mesh=meshes.get(id);if(!mesh||reducedMotion)return false;stopMotion(id);
            const axis=['x','y','z'].includes(motion.axis)?motion.axis:'y';
            guide.motions.set(id,{kind:motion.kind==='translate'?'translate':'rotate',axis,t:0,baseQuat:mesh.quaternion.clone(),speed:Number(motion.speed)||Math.PI,
                amplitude:Number(motion.amplitude)||.5,period:Number(motion.period)||1.6,scale:Number(motion.scale)||1,
                axisVector:AXES[axis].clone().applyQuaternion(mesh.quaternion).toArray()});
            motionLast=0;if(!motionFrame)motionFrame=requestAnimationFrame(motionTick);return true;},
        stopMotions(){for(const id of [...guide.motions.keys()])stopMotion(id);cancelAnimationFrame(motionFrame);motionFrame=0;schedule();},
        motions(){return [...guide.motions].map(([id,m])=>({id,kind:m.kind,axis:m.axis,illustrative:true}));},
        /** Guided step: anchored callouts on targets (unique ids that exist), optional per-frame hook for external overlays. */
        setGuide({targets=[],callouts={},onFrame=null}={}){guide.targets=new Set(targets.filter(id=>meshes.has(id)));
            guide.callouts=new Map(Object.entries(callouts).filter(([id])=>meshes.has(id)));guide.onFrame=onFrame;schedule();return [...guide.targets];},
        guideState(){return {targets:[...guide.targets],labels:[...labels].filter(([,l])=>!l.hidden).map(([id,l])=>({id,guided:l.dataset.guided==='true',
            x:+l.dataset.anchorX,y:+l.dataset.anchorY})),motions:this.motions()};},
        hasGlb(assetId){return glbRoots.has(assetId);},
        async loadGlb(assetId,content,verification){
            if(glbRoots.has(assetId))return;
            if(disposed)throw Error('Visor cerrado');
            if(glbRoots.size>=8||glbBytes+verification.size_bytes>32*1024*1024||glbTexturePixels+verification.texture_pixels>32*1024*1024)
                throw Error('Presupuesto de GLB/texturas del visor agotado. Cierra y vuelve a abrir la escena.');
            const bytes=Uint8Array.from(atob(content),c=>c.charCodeAt(0));
            const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(v=>v.toString(16).padStart(2,'0')).join('');
            if(digest!==verification.sha256)throw Error('El GLB cambió durante la transferencia.');
            const manager=new THREE.LoadingManager();manager.setURLModifier(url=>{if(!url.startsWith('blob:')&&!url.startsWith('data:'))throw Error('Recurso externo bloqueado en GLB');return url;});
            const result=await new GLTFLoader(manager).parseAsync(bytes.buffer,'');
            if(disposed){releaseGlb(result.scene);throw Error('Visor cerrado durante la carga');}
            glbRoots.set(assetId,result.scene);glbMetadata.set(assetId,verification);glbBytes+=verification.size_bytes;glbTexturePixels+=verification.texture_pixels;
            const glbResId = trackResource('glb', result.scene, verification.size_bytes || 0, assetId);
            if (glbResId) glbResourceIds.set(assetId, glbResId);
        },
        geometrySnapshot(options={}) {
            const encode = array => {
                const bytes=new Uint8Array(array.buffer,array.byteOffset,array.byteLength);let binary='';
                for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
                return btoa(binary);
            };
            const restore=options.assembled?beginInspection():()=>{};
            try{world.updateMatrixWorld(true);const parts=[];
            for(const [id,root] of meshes)root.traverse(mesh=>{
                if(!mesh.isMesh||!mesh.geometry?.attributes?.position)return;
                const attr=mesh.geometry.attributes.position,point=new THREE.Vector3();
                const indices=mesh.geometry.index?new Uint32Array(mesh.geometry.index.array):Uint32Array.from({length:attr.count},(_,i)=>i);
                const mat=Array.isArray(mesh.material)?mesh.material[0]:mesh.material;
                for(let instance=0;instance<(mesh.isInstancedMesh?mesh.count:1);instance++){
                    const matrix=mesh.matrixWorld.clone();if(mesh.isInstancedMesh){const local=new THREE.Matrix4();mesh.getMatrixAt(instance,local);matrix.multiply(local);}
                    const positions=new Float32Array(attr.count*3);for(let i=0;i<attr.count;i++)point.fromBufferAttribute(attr,i).applyMatrix4(matrix).toArray(positions,i*3);
                    const normalAttr=mesh.geometry.attributes.normal,normalMatrix=new THREE.Matrix3().getNormalMatrix(matrix),normals=normalAttr?new Float32Array(normalAttr.count*3):null;
                    if(normals)for(let i=0;i<normalAttr.count;i++){point.fromBufferAttribute(normalAttr,i).applyMatrix3(normalMatrix);if(point.lengthSq()<1e-12)point.set(0,1,0);else point.normalize();point.toArray(normals,i*3);}
                    const uvAttr=mesh.geometry.attributes.uv,uvs=uvAttr?new Float32Array(uvAttr.count*2):null;
                    if(uvs)for(let i=0;i<uvAttr.count;i++){uvs[i*2]=uvAttr.getX(i);uvs[i*2+1]=uvAttr.getY(i);}
                    const color=mat.color.clone();if(mesh.instanceColor){const instColor=new THREE.Color();mesh.getColorAt(instance,instColor);color.multiply(instColor);}
                    parts.push({object_id:id,positions_b64:encode(positions),indices_b64:encode(indices),...(normals?{normals_b64:encode(normals)}:{}),...(uvs?{uvs_b64:encode(uvs)}:{}),material:{
                        color:color.toArray(),roughness:mat.roughness??.5,metalness:mat.metalness??0,opacity:mat.userData.base??mat.opacity,
                        emissive:mat.emissive?.toArray()||[0,0,0],emissive_intensity:mat.emissiveIntensity??0,
                        transmission:mat.transmission??0,ior:mat.ior??1.5,clearcoat:mat.clearcoat??0}});
                }
            });
            return parts;}finally{restore();world.updateMatrixWorld(true);}
        },
        focus(ids,isolated=false) {
            focused = ids.filter(id => meshes.has(id));
            for (const [id, mesh] of meshes) {
                const on = !focused.length || focused.includes(id);
                const shell=mesh.userData.shape==='engine_cylinder';for(const material of mesh.userData.materials){const base=Math.min(material.userData.base??1,scene.style==='xray'?.22:1);material.opacity = shell ? .48 : on ? base : base*.58; material.depthWrite = on&&!shell&&base>=1;
                    if(material.emissive&&!material.userData.glow)material.emissive.set(focused.includes(id) ? 0x11182a : 0x000000);}
                mesh.visible = !hidden.has(id)&&(!isolated||on);
            }
            const visibleFocus = focused.filter(id => !hidden.has(id));
            if (focused.length && !visibleFocus.length) return;
            moveTarget(visibleFocus.length && focused.length
                ? visibleFocus.map(id => meshes.get(id).getWorldPosition(new THREE.Vector3())).reduce((sum, pos) => sum.add(pos), new THREE.Vector3()).divideScalar(visibleFocus.length)
                : focusCenter());
        },
        setHidden(id, value) {
            if (!meshes.has(id)) return;
            if (value) hidden.add(id); else hidden.delete(id);
            meshes.get(id).visible = !value;
            showArrows();
            schedule();
        },
        setExploded(value) {
            exploded = value;
            if(!value)separated.clear();
            // Keep the whole exploded assembly in frame; the resting distance comes back when it is put together again.
            if(value){restDistance=view.distance;const reach=Math.max(.5,goalBox().getSize(new THREE.Vector3()).length()/2);radius=Math.max(radius,reach);view.distance=Math.max(view.distance,reach*2.45);}
            else if(restDistance){view.distance=restDistance;restDistance=0;}
            const starts = new Map([...meshes].map(([id, m]) => [id, m.position.clone()]));
            showArrows(); // Arrows join resting positions only.
            tween('explode', k => { for (const [id, m] of meshes) m.position.lerpVectors(starts.get(id), goal(m), k); });
            moveTarget(focusCenter());
        },
        setObjectExploded(id,value){
            const mesh=meshes.get(id);if(!mesh)return false;
            if(value)separated.add(id);else separated.delete(id);mesh.position.copy(goal(mesh));showArrows();schedule();onChange();return true;
        },
        setSection(axis,offset){
            if(!['x','y','z','none'].includes(axis)||!Number.isFinite(offset))throw Error('Sección no válida');
            const normal=new THREE.Vector3(axis==='x'?1:0,axis==='y'?1:0,axis==='z'?1:0);
            const plane=new THREE.Plane(normal,offset);renderer.localClippingEnabled=axis!=='none';
            for(const mesh of meshes.values())for(const material of mesh.userData.materials)material.clippingPlanes=axis==='none'?[]:[plane];
            schedule();
        },
        async update(next){
            if(disposed)return;
            const serial=++buildSerial;buildAbort?.abort();buildAbort=new AbortController();let nextGeometry=preparedGeometry;
            try{
                if(next.objects.some(o=>o.shape==='procedural'))nextGeometry=await prepareGeometry(next,{signal:buildAbort.signal});
            }catch(error){if(error.name!=='AbortError'&&!disposed)onLost(error.message);return;}
            if(disposed||serial!==buildSerial)return;
            preparedGeometry=nextGeometry;
            simRunning=false;cancelAnimationFrame(simFrame);
            for(const id of [...guide.motions.keys()])stopMotion(id);  // meshes may be rebuilt: motions restart from the new rest pose
            for(const key of Object.keys(animations)){cancelAnimationFrame(animations[key]);delete animations[key];}
            const ids=new Set(next.objects.map(o=>o.id));
            for(const [id,mesh] of meshes)if(!ids.has(id)){untrackMesh(mesh);releaseObject(mesh);meshes.delete(id);hidden.delete(id);separated.delete(id);}
            const nextExplode=explodeVectors(next.objects);
            for(const o of next.objects){
                let mesh=meshes.get(o.id);
                if(!mesh||mesh.userData.shape!==o.shape||mesh.userData.size!==sceneSignature(o)){
                    if(mesh){untrackMesh(mesh);releaseObject(mesh);}
                    let glb=glbRoots.get(o.assetId);
                    if(glb&&o.normalizeGlb){glb=glb.clone(true);const box=new THREE.Box3().setFromObject(glb),extent=box.getSize(new THREE.Vector3());
                        const scale=2/Math.max(extent.x,extent.y,extent.z,1e-6),center=box.getCenter(new THREE.Vector3());
                        glb.scale.multiplyScalar(scale);glb.position.addScaledVector(center,-scale);glb.updateMatrixWorld(true);}
                    mesh=objectMesh(o,nextExplode.get(o.id),glb,preparedGeometry.get(o.id),finishBank);meshes.set(o.id,mesh);world.add(mesh);trackMesh(o.id, mesh);
                    if(renderer.shadowMap.enabled)mesh.traverse(child=>{if(child.isMesh){child.castShadow=(child.material?.opacity??1)>.8;child.receiveShadow=true;}});
                }
                mesh.userData.base.fromArray(o.position);mesh.userData.explode.fromArray(o.explode||nextExplode.get(o.id)||[0,1.5,0]);
                mesh.position.copy(goal(mesh));mesh.rotation.set(...(o.rotation||[0,0,0]).map(THREE.MathUtils.degToRad));
                mesh.scale.fromArray(o.scale||[1,1,1]);
                for(const material of mesh.userData.materials){if(o.color&&!o.preserveColor&&material.color)material.color.set(o.color);
                    if(o.assetId&&o.material&&MATERIALS[o.material]){material.roughness=MATERIALS[o.material].r;material.metalness=MATERIALS[o.material].m;}}
                mesh.visible=!hidden.has(o.id);
            }
            for(const arrow of arrows)if(arrow){arrow.removeFromParent();arrow.dispose();}arrows.length=0;scene={...next};setHover(null);
            renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,{light:1,balanced:1.5,professional:1.75,maximum:2}[scene.profile]||1.5,globalThis.Axx?.performance?.getProfile?.().pixelRatioCap||1.5));
            if(contactFloor){contactFloor.visible=scene.profile!=='light';renderer.shadowMap.enabled=scene.profile!=='light';}
            for(const a of scene.arrows||[]){
                const from=meshes.get(a.from).position,direction=meshes.get(a.to).position.clone().sub(from),length=direction.length();
                if(length<1e-6){arrows.push(null);continue;}
                const arrow=new THREE.ArrowHelper(direction.normalize(),from,length,0x9274ff,Math.min(.4,length*.25),Math.min(.2,length*.12));
                arrow.visible=!exploded&&!hidden.has(a.from)&&!hidden.has(a.to)&&!separated.has(a.from)&&!separated.has(a.to);world.add(arrow);arrows.push(arrow);
            }
            bounds.makeEmpty();meshes.forEach(m=>bounds.expandByObject(m));bounds.getCenter(center);radius=Math.max(.5,bounds.getSize(new THREE.Vector3()).length()/2);syncLabels();if(scene.style)setStyle(scene.style);setSimulationTime(0);schedule();
            const usedAssets=new Set(next.objects.map(o=>o.assetId));for(const [id,root] of glbRoots)if(!usedAssets.has(id)){
                releaseGlb(root);const glbResId=glbResourceIds.get(id);if(glbResId){gfx?.release(glbResId,ownerId);glbResourceIds.delete(id);}glbBytes-=glbMetadata.get(id).size_bytes;glbTexturePixels-=glbMetadata.get(id).texture_pixels;glbMetadata.delete(id);glbRoots.delete(id);}
        },
        qa(){render();return {objects:meshes.size,triangles:renderer.info.render.triangles,draw_calls:renderer.info.render.calls,
            geometries:renderer.info.memory.geometries,profile:scene.profile||'legacy',pixel_ratio:renderer.getPixelRatio(),
            webgl:!renderer.getContext().isContextLost(),finite:[...camera.position.toArray(),...view.target.toArray()].every(Number.isFinite)};},
        getResourceStats(){return {ownerId,liveScenes:live,objects:meshes.size,glbAssets:glbRoots.size,glbBytes,glbTexturePixels,
            memory:{geometries:renderer.info.memory.geometries,textures:renderer.info.memory.textures},
            programs:renderer.info.programs?.length??0,render:{calls:renderer.info.render.calls,triangles:renderer.info.render.triangles}};},
        inspectionViews(){
            const saved={...view,target:view.target.clone()},shots=[],restore=beginInspection();
            try{for(const [name,theta,phi] of [['front',.7,1.1],['rear',Math.PI+.7,1.1],['side',Math.PI/2,Math.PI/2],['top',0,.1]]){
                view.theta=theta;view.phi=phi;view.target.copy(center);view.distance=radius*2.45;render();shots.push({name,image:canvas.toDataURL('image/png')});
            }}finally{restore();Object.assign(view,saved);render();}return shots;
        },
        inspectionParts(ids){
            if(!Array.isArray(ids)||ids.length>8||ids.some(id=>!meshes.has(id)))throw Error('Inspección: hasta ocho piezas existentes.');
            const restore=beginInspection(),saved={...view,target:view.target.clone()},near=camera.near,shots=[];
            try{for(const id of ids){
                for(const [oid,m] of meshes)m.visible=oid===id;
                const box=new THREE.Box3().setFromObject(meshes.get(id)),r=Math.max(.01,box.getSize(new THREE.Vector3()).length()/2);
                view.target.copy(box.getCenter(new THREE.Vector3()));view.distance=r*2.8;view.theta=.7;view.phi=1.1;camera.near=Math.min(.1,r/20);camera.updateProjectionMatrix();
                render();shots.push({object_id:id,image:canvas.toDataURL('image/png')});
            }}finally{restore();Object.assign(view,saved);camera.near=near;camera.updateProjectionMatrix();render();}return shots;
        },
        inspectionSheet(){
            const saved={...view,target:view.target.clone()},restore=beginInspection(),sheet=document.createElement('canvas');sheet.width=960;sheet.height=720;
            const ctx=sheet.getContext('2d');ctx.fillStyle='#e8eaee';ctx.fillRect(0,0,960,720);
            const angles=[['Principal',.7,1.1,1],['Posterior',Math.PI+.7,1.1,1],['Lateral',Math.PI/2,Math.PI/2,1],['Superior',0,.1,1],['Detalle',.7,1.1,.65],['Sección',.7,1.1,1]];
            const clipping=new Map();for(const m of meshes.values())for(const mat of m.userData.materials)clipping.set(mat,mat.clippingPlanes);
            const clippingEnabled=renderer.localClippingEnabled;
            try{for(const [i,[name,theta,phi,zoom]] of angles.entries()){
                view.theta=theta;view.phi=phi;view.target.copy(center);view.distance=radius*2.45*zoom;
                if(i===5){renderer.localClippingEnabled=true;for(const mat of clipping.keys())mat.clippingPlanes=[new THREE.Plane(new THREE.Vector3(1,0,0),-center.x)];}
                render();const x=i%2*480,y=Math.floor(i/2)*240;ctx.drawImage(canvas,x,y,480,216);ctx.fillStyle='#152335';ctx.font='14px Segoe UI';ctx.fillText(name,x+12,y+234);
            }}finally{restore();Object.assign(view,saved);renderer.localClippingEnabled=clippingEnabled;for(const [mat,planes] of clipping)mat.clippingPlanes=planes;render();}
            return sheet.toDataURL('image/png');
        },
        inspectionModeShot(mode='clay'){
            const saved={...view,target:view.target.clone()},prevMode=inspectionMode,restore=beginInspection();
            try{
                setInspectionMode(mode);
                view.theta=.7;view.phi=1.1;view.target.copy(center);view.distance=radius*2.0;
                render();return canvas.toDataURL('image/png');
            }finally{setInspectionMode(prevMode);restore();Object.assign(view,saved);render();}
        },
        inspectionClay(){return this.inspectionModeShot('clay');},
        snapshot(options={}) {
            render();if(!options.maxWidth)return canvas.toDataURL('image/png');
            const scale=Math.min(1,options.maxWidth/canvas.width,(options.maxHeight||1080)/canvas.height),out=document.createElement('canvas');
            out.width=Math.max(2,Math.floor(canvas.width*scale/2)*2);out.height=Math.max(2,Math.floor(canvas.height*scale/2)*2);
            out.getContext('2d').drawImage(canvas,0,0,out.width,out.height);
            const dataUrl=out.toDataURL('image/png');
            out.width=0;out.height=0;
            return dataUrl;
        },
        getView() { return {target: view.target.toArray(), theta: view.theta, phi: view.phi, distance: view.distance}; },
        getSeparated(){return [...separated];},
        dispose() {
            if (disposed) return;
            disposed = true; live--; abort.abort();buildAbort?.abort();cancelAnimationFrame(simFrame);simListener=null;preparedGeometry.clear();clearGeometryCache();observer.disconnect(); cancelAnimationFrame(frame);
            Object.values(animations).forEach(cancelAnimationFrame);cancelAnimationFrame(motionFrame);motionFrame=0;guide.motions.clear();guide.onFrame=null;guideLayer.innerHTML='';guideLayer.remove();
            cancelAnimationFrame(hoverFrame);hoverFrame=0;meshes.forEach(releaseObject);meshes.clear();glbRoots.forEach(releaseGlb);glbRoots.clear();glbMetadata.clear();arrows.forEach(a=>a?.dispose());arrows.length=0;world.environment=null;environment.dispose();finishBank?.dispose();normalMat.dispose();renderer.renderLists?.dispose?.();renderer.dispose();renderer.forceContextLoss();canvas.width=0;canvas.height=0;canvas.remove();labels.clear();annotations.replaceChildren();annotations.remove();tooltip.remove();
            if(contactFloor){contactFloor.geometry.dispose();contactFloor.material.dispose();contactFloor.removeFromParent();}sun.shadow.map?.dispose();
            glbResourceIds.clear();
            gfx?.setOwnerState(ownerId, 'DISPOSED');
        },
    };
}
