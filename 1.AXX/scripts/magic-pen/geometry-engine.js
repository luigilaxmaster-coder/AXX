// Closed procedural geometry compiler. Shared by a disposable module worker and
// deterministic tests; uses the one Three.js revision already shipped by Axx.
import * as THREE from '../three.module.min.js';

const axisIndex={x:0,y:1,z:2},MAX_VERTICES=3000000;
const fail=message=>{throw Error('Magic Pen geometry: '+message);};
const finite=values=>values.every(Number.isFinite);
function mesh(vertices,faces){
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(vertices.flat(),3));
    g.setIndex(faces.flat());g.computeVertexNormals();return g;
}
function polygon(profile){
    const p=new THREE.Shape();profile.forEach(([x,y],i)=>i?p.lineTo(x,y):p.moveTo(x,y));p.closePath();return p;
}
function roundedPath(points,radius){
    const curve=new THREE.CurvePath(),p=points.map(p=>new THREE.Vector3(...p));let last=p[0];
    for(let i=1;i<p.length-1;i++){
        const incoming=p[i].clone().sub(p[i-1]),outgoing=p[i+1].clone().sub(p[i]),lenA=incoming.length(),lenB=outgoing.length();
        if(lenA<1e-8||lenB<1e-8)fail('puntos consecutivos duplicados en conexión');
        const u=incoming.divideScalar(lenA),v=outgoing.divideScalar(lenB),cos=THREE.MathUtils.clamp(u.dot(v),-1,1),angle=Math.acos(cos);
        if(angle<1e-6)continue;
        if(angle>Math.PI-1e-5)fail('la conexión invierte su dirección sin radio disponible');
        const d=radius*Math.tan(angle/2);
        if(d>Math.min(lenA,lenB)*.49)fail('el tramo no admite el radio de curvatura solicitado');
        const entry=p[i].clone().addScaledVector(u,-d),exit=p[i].clone().addScaledVector(v,d),normal=v.clone().addScaledVector(u,-cos).normalize(),center=entry.clone().addScaledVector(normal,radius);
        if(last.distanceTo(entry)>1e-8)curve.add(new THREE.LineCurve3(last.clone(),entry));
        class Arc extends THREE.Curve{getPoint(t,target=new THREE.Vector3()){return target.copy(center).addScaledVector(normal,-radius*Math.cos(t*angle)).addScaledVector(u,radius*Math.sin(t*angle));}}
        curve.add(new Arc());last=exit;
    }
    if(last.distanceTo(p.at(-1))>1e-8)curve.add(new THREE.LineCurve3(last,p.at(-1)));
    if(!curve.curves.length)fail('conexión sin longitud');return curve;
}
function blade(g){
    const rings=g.span_segments||8,n=g.segments||24,vertices=[],faces=[];
    for(let j=0;j<=rings;j++){
        const u=j/rings,r=g.root_radius+g.span*u,chord=THREE.MathUtils.lerp(g.root_chord,g.tip_chord,u),pitch=THREE.MathUtils.degToRad(THREE.MathUtils.lerp(g.root_twist??35,g.tip_twist??12,u));
        for(let i=0;i<n;i++){
            const a=i/n*Math.PI*2,z=Math.cos(a)*chord/2,y=Math.sin(a)*g.thickness/2+(g.camber??.08)*chord*Math.sin(a)**2;
            vertices.push([r,y*Math.cos(pitch)-z*Math.sin(pitch),y*Math.sin(pitch)+z*Math.cos(pitch)+(g.sweep??.2)*u*u]);
        }
    }
    for(let j=0;j<rings;j++)for(let i=0;i<n;i++){
        const a=j*n+i,b=j*n+(i+1)%n;faces.push([a,a+n,b],[b,a+n,b+n]);
    }
    for(const end of [0,rings]){
        const center=vertices.slice(end*n,(end+1)*n).reduce((sum,p)=>sum.map((v,i)=>v+p[i]/n),[0,0,0]),id=vertices.push(center)-1;
        for(let i=0;i<n;i++){const a=end*n+i,b=end*n+(i+1)%n;faces.push(end?[id,a,b]:[id,b,a]);}
    }
    return mesh(vertices,faces);
}
function loft(g){
    const sections=g.sections,n=sections[0].profile.length,vertices=[],faces=[];
    for(const s of sections)for(const [x,z] of s.profile)vertices.push([x,s.y,z]);
    // Derive orientation from the actual contour, so generated clockwise and
    // counterclockwise rings produce the same outward-facing shell.
    const area=sections[0].profile.reduce((sum,a,i)=>{const b=sections[0].profile[(i+1)%n];return sum+a[0]*b[1]-b[0]*a[1];},0);
    const add=(a,b,c)=>faces.push(area>0?[a,c,b]:[a,b,c]);
    for(let j=0;j<sections.length-1;j++)for(let i=0;i<n;i++){
        const a=j*n+i,b=j*n+(i+1)%n,c=b+n,d=a+n;add(a,b,d);add(b,c,d);
    }
    if(g.closed!==false){
        for(const end of [0,sections.length-1]){
            const cap=THREE.ShapeUtils.triangulateShape(sections[end].profile.map(p=>new THREE.Vector2(...p)),[]);
            for(const f of cap){const offset=end*n;faces.push(end?[offset+f[0],offset+f[2],offset+f[1]]:[offset+f[0],offset+f[1],offset+f[2]]);}
        }
    }
    return mesh(vertices,faces);
}

function splineBasis(count,degree,knots,t){
    const value=THREE.MathUtils.lerp(knots[degree],knots[count],t);let span=count-1;
    if(t<1){let low=degree,high=count;span=Math.floor((low+high)/2);let steps=0;
        while(value<knots[span]||value>=knots[span+1]){if(++steps>32)fail('nudos NURBS inválidos');if(value<knots[span])high=span;else low=span;span=Math.floor((low+high)/2);}}
    const n=[1],left=[],right=[];
    for(let j=1;j<=degree;j++){left[j]=value-knots[span+1-j];right[j]=knots[span+j]-value;let saved=0;
        for(let r=0;r<j;r++){const denominator=right[r+1]+left[j-r],temp=denominator?n[r]/denominator:0;n[r]=saved+right[r+1]*temp;saved=left[j-r]*temp;}n[j]=saved;}
    const out=Array(count).fill(0);for(let j=0;j<=degree;j++)out[span-degree+j]=n[j];return out;
}
function splineSurface(g){
    const controls=g.control_points,height=controls.length,width=controls[0].length,bezier=g.op==='bezier';
    // Bézier = single clamped span of degree count-1 (any rectangular net, 2..8 per direction).
    const clamped=n=>[...Array(n).fill(0),...Array(n).fill(1)];
    const du=bezier?width-1:g.degree_u,dv=bezier?height-1:g.degree_v,ku=bezier?clamped(width):g.knots_u,kv=bezier?clamped(height):g.knots_v;
    const nu=g.segments||32,nv=g.v_segments||32,vertices=[],faces=[],uvs=[];
    const us=Array.from({length:nu+1},(_,i)=>splineBasis(width,du,ku,i/nu)),vs=Array.from({length:nv+1},(_,i)=>splineBasis(height,dv,kv,i/nv));
    for(let v=0;v<=nv;v++)for(let u=0;u<=nu;u++){
        const p=[0,0,0];let total=0;
        for(let j=0;j<height;j++)for(let i=0;i<width;i++){
            const w=us[u][i]*vs[v][j]*(g.weights?.[j]?.[i]??1);total+=w;for(let a=0;a<3;a++)p[a]+=controls[j][i][a]*w;
        }
        if(total<1e-12)fail('superficie racional con denominador vacío');vertices.push(p.map(x=>x/total));uvs.push(u/nu,v/nv);
    }
    for(let v=0;v<nv;v++)for(let u=0;u<nu;u++){const a=v*(nu+1)+u;faces.push([a,a+nu+1,a+1],[a+1,a+nu+1,a+nu+2]);}
    const out=mesh(vertices,faces);out.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));return thicken(out,g.thickness);
}

// Bounded polygon BSP for constructive solids. Work accounting and explicit
// stack/depth caps turn pathological CSG into a recoverable error in the worker.
const EPS=1e-5;
const sub=(a,b)=>a.map((x,i)=>x-b[i]),dot=(a,b)=>a.reduce((n,x,i)=>n+x*b[i],0);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
function planeOf(vertices){
    const n=cross(sub(vertices[1],vertices[0]),sub(vertices[2],vertices[0])),length=Math.hypot(...n);
    return length<EPS?null:{n:n.map(x=>x/length),w:dot(n,vertices[0])/length};
}
const reverse=p=>p.slice().reverse();
class SolidTree{
    constructor(polygons,work,depth=0){
        if(depth>96)fail('CSG demasiado profundo');
        this.work=work;this.plane=null;this.polygons=[];this.front=null;this.back=null;
        if(polygons.length)this.build(polygons,depth);
    }
    split(p,coplanarFront,coplanarBack,front,back){
        if(++this.work.steps>250000)fail('presupuesto de particiones CSG excedido');
        const types=p.map(v=>{const t=dot(this.plane.n,v)-this.plane.w;return t>EPS?1:t< -EPS?2:0;}),type=types.reduce((a,b)=>a|b,0);
        if(!type){const plane=planeOf(p);if(plane)(dot(this.plane.n,plane.n)>0?coplanarFront:coplanarBack).push(p);}
        else if(type===1)front.push(p);
        else if(type===2)back.push(p);
        else{
            const f=[],b=[];
            for(let i=0;i<p.length;i++){
                const j=(i+1)%p.length,a=p[i],v=p[j],ta=types[i],tb=types[j];
                if(ta!==2)f.push(a);if(ta!==1)b.push(a);
                if((ta|tb)===3){const delta=sub(v,a),t=(this.plane.w-dot(this.plane.n,a))/dot(this.plane.n,delta),point=a.map((x,k)=>x+t*delta[k]);f.push(point);b.push(point);}
            }
            if(f.length>=3&&planeOf(f))front.push(f);if(b.length>=3&&planeOf(b))back.push(b);
        }
    }
    build(polygons,depth=0){
        if(depth>96)fail('CSG demasiado profundo');
        if(!this.plane){const p=polygons.find(p=>planeOf(p));if(!p)return;this.plane=planeOf(p);}
        const f=[],b=[];for(const p of polygons)this.split(p,this.polygons,this.polygons,f,b);
        if(f.length){this.front??=new SolidTree([],this.work);this.front.build(f,depth+1);}
        if(b.length){this.back??=new SolidTree([],this.work);this.back.build(b,depth+1);}
    }
    all(){return [...this.polygons,...(this.front?.all()||[]),...(this.back?.all()||[])];}
    invert(){this.polygons=this.polygons.map(reverse);if(this.plane){this.plane.n=this.plane.n.map(v=>-v);this.plane.w=-this.plane.w;}this.front?.invert();this.back?.invert();[this.front,this.back]=[this.back,this.front];}
    clip(polygons){
        if(!this.plane)return polygons;
        let f=[],b=[];for(const p of polygons)this.split(p,f,b,f,b);
        if(this.front)f=this.front.clip(f);b=this.back?this.back.clip(b):[];return f.concat(b);
    }
    clipTo(other){this.polygons=other.clip(this.polygons);this.front?.clipTo(other);this.back?.clipTo(other);}
}
function polygonsOf(geometry){
    const g=geometry.index?geometry.toNonIndexed():geometry.clone(),p=g.getAttribute('position'),out=[];
    if(p.count>18000){g.dispose();fail('CSG requiere entradas de hasta 6000 triángulos');}
    for(let i=0;i<p.count;i+=3){const poly=[0,1,2].map(k=>[p.getX(i+k),p.getY(i+k),p.getZ(i+k)]);if(planeOf(poly))out.push(poly);}
    g.dispose();return out;
}
function csgGeometries(left,right,operation){
    const work={steps:0},a=new SolidTree(polygonsOf(left),work),b=new SolidTree(polygonsOf(right),work);left.dispose();right.dispose();
    if(operation==='union'){a.clipTo(b);b.clipTo(a);b.invert();b.clipTo(a);b.invert();a.build(b.all());}
    else if(operation==='difference'){a.invert();a.clipTo(b);b.clipTo(a);b.invert();b.clipTo(a);b.invert();a.build(b.all());a.invert();}
    else if(operation==='intersection'){a.invert();b.clipTo(a);b.invert();a.clipTo(b);b.clipTo(a);a.build(b.all());a.invert();}
    else fail('operación CSG desconocida');
    const positions=[];for(const p of a.all())for(let i=2;i<p.length;i++){positions.push(...p[0],...p[i-1],...p[i]);if(positions.length>450000)fail('salida CSG demasiado grande');}
    if(!positions.length)fail('CSG produjo un sólido vacío');
    const out=new THREE.BufferGeometry();out.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));out.computeVertexNormals();return out;
}
function csg(g,depth){
    const left=construct(g.left,depth+1),right=construct(g.right,depth+1);right.translate(...(g.right_position||[0,0,0]));
    return csgGeometries(left,right,g.operation);
}

// ---- Topology helpers: welding, offset shells, patterns, section, UV, crease-aware normals ----
const AXES={x:0,y:1,z:2};
function weldedMesh(geometry){
    const pos=geometry.getAttribute('position'),remap=new Uint32Array(pos.count),map=new Map(),verts=[];
    for(let i=0;i<pos.count;i++){
        const p=[pos.getX(i),pos.getY(i),pos.getZ(i)],key=p.map(v=>Math.round(v*1e5)).join(',');
        let id=map.get(key);if(id===undefined){id=verts.length;map.set(key,id);verts.push(p);}remap[i]=id;
    }
    const src=geometry.index?geometry.index.array:Array.from({length:pos.count},(_,i)=>i),tris=[];
    for(let t=0;t<src.length;t+=3){const a=remap[src[t]],b=remap[src[t+1]],c=remap[src[t+2]];if(a!==b&&b!==c&&a!==c)tris.push([a,b,c]);}
    return {verts,tris};
}
function faceNormal(v,t){
    const a=v[t[0]],b=v[t[1]],c=v[t[2]],u=sub(b,a),w=sub(c,a);return cross(u,w);// length = 2*area
}
// Offset every welded vertex so each distinct incident plane moves by exactly `distance`
// (least-squares miter, ridge-regularised): flat walls keep exact thickness at corners and edges.
function offsetVertices(verts,tris,distance){
    const units=tris.map(t=>{const n=faceNormal(verts,t),l=Math.hypot(...n)||1;return n.map(x=>x/l);}),incident=verts.map(()=>[]);
    tris.forEach((t,i)=>t.forEach(k=>incident[k].push(i)));
    return verts.map((v,k)=>{
        const planes=[];for(const i of incident[k])if(!planes.some(p=>dot(p,units[i])>.9999))planes.push(units[i]);
        if(!planes.length)return v.slice();
        // Minimum-norm displacement d with n_i·d = distance for every plane: d = Nᵀ(NNᵀ+λI)⁻¹·distance.
        const P=planes.slice(0,12),K=P.length,A=P.map((a,i)=>[...P.map((b,j)=>dot(a,b)+(i===j?1e-10:0)),distance]);
        for(let c=0;c<K;c++){let pivot=c;for(let r=c+1;r<K;r++)if(Math.abs(A[r][c])>Math.abs(A[pivot][c]))pivot=r;[A[c],A[pivot]]=[A[pivot],A[c]];
            for(let r=c+1;r<K;r++){const f=A[r][c]/A[c][c];for(let q=c;q<=K;q++)A[r][q]-=f*A[c][q];}}
        const w=Array(K).fill(0);for(let r=K-1;r>=0;r--){let s=A[r][K];for(let q=r+1;q<K;q++)s-=A[r][q]*w[q];w[r]=s/A[r][r];}
        const d=[0,0,0];P.forEach((n,i)=>{for(let a=0;a<3;a++)d[a]+=n[a]*w[i];});
        const l=Math.hypot(...d),cap=3*distance;if(!Number.isFinite(l))return v.map((x,a)=>x-planes[0][a]*distance);if(l>cap)for(let a=0;a<3;a++)d[a]*=cap/l;
        return v.map((x,a)=>x-d[a]);
    });
}
// Shell/hollow/thicken: outer surface + inward offset surface + bridges on every open boundary.
function shellGeometry(geometry,thickness,open){
    if(!(thickness>0))return geometry;
    geometry.computeBoundingBox();
    const ext=geometry.boundingBox.getSize(new THREE.Vector3());
    const minNonZero=Math.min(...[ext.x,ext.y,ext.z].filter(v=>v>1e-5));
    if(Number.isFinite(minNonZero)&&thickness>=minNonZero*0.49&&open){
        geometry.dispose();fail(`shell: espesor (${thickness}) excede la mitad de la dimensión mínima (${minNonZero.toFixed(4)}) y causaría autointersección`);
    }
    const {verts,tris}=weldedMesh(geometry);geometry.dispose();
    if(!tris.length)fail('shell sin triángulos');
    let keep=tris;
    if(open){
        const tryFace=(ax,sg)=>{
            const vals=verts.map(v=>v[ax]*sg),extMax=Math.max(...vals),extSpan=extMax-Math.min(...vals);
            const filtered=tris.filter(t=>!t.every(k=>vals[k]>extMax-Math.max(1e-4*extSpan,1e-6)));
            return filtered.length<tris.length&&filtered.length>0?filtered:null;
        };
        const axis=AXES[open[0]],sign=open[1]==='-'?-1:1;
        keep=tryFace(axis,sign)||tryFace(1,sign)||tryFace(1,-sign);
        if(!keep)fail('shell: no se encontró una cara abierta en '+open);
    }
    const inner=offsetVertices(verts,keep,thickness),n=verts.length,all=[...verts,...inner],faces=[];
    for(const t of keep)faces.push(t);
    for(const t of keep)faces.push([t[0]+n,t[2]+n,t[1]+n]);
    const edges=new Map();for(const t of keep)for(let e=0;e<3;e++){const a=t[e],b=t[(e+1)%3],k=a<b?a+'_'+b:b+'_'+a,r=edges.get(k)||{c:0,a,b};r.c++;r.a=a;r.b=b;edges.set(k,r);}
    for(const {c,a,b} of edges.values())if(c===1)faces.push([b,a,a+n],[b,a+n,b+n]);
    const out=mesh(all,faces);return out;
}
function thicken(geometry,thickness){return thickness>0?shellGeometry(geometry,thickness,null):geometry;}
function mergeGeometries(parts){
    let vertexCount=0,indexCount=0;for(const g of parts){vertexCount+=g.getAttribute('position').count;indexCount+=g.index?g.index.count:g.getAttribute('position').count;}
    if(vertexCount>MAX_VERTICES||indexCount>1500000)fail('patrón demasiado grande');
    const hasUv=parts.every(g=>g.getAttribute('uv')),position=new Float32Array(vertexCount*3),normal=new Float32Array(vertexCount*3),uv=hasUv?new Float32Array(vertexCount*2):null,index=new Uint32Array(indexCount);
    let v=0,i=0;
    for(const g of parts){
        const p=g.getAttribute('position'),n=g.getAttribute('normal'),u=g.getAttribute('uv');position.set(p.array,v*3);normal.set(n.array,v*3);if(hasUv)uv.set(u.array,v*2);
        if(g.index)for(let k=0;k<g.index.count;k++)index[i++]=g.index.array[k]+v;else for(let k=0;k<p.count;k++)index[i++]=v+k;
        v+=p.count;
    }
    const out=new THREE.BufferGeometry();out.setAttribute('position',new THREE.BufferAttribute(position,3));out.setAttribute('normal',new THREE.BufferAttribute(normal,3));
    if(hasUv)out.setAttribute('uv',new THREE.BufferAttribute(uv,2));out.setIndex(new THREE.BufferAttribute(index,1));return out;
}
function patternGeometry(g,depth){
    const child=construct(g.child,depth+1);child.computeVertexNormals();const copies=[];
    for(let k=0;k<g.count;k++){
        const copy=child.clone(),m=new THREE.Matrix4();
        if(g.mode==='linear')m.makeTranslation(...g.step.map(s=>s*k));
        else{
            const total=g.angle??360,step=total>=360?total/g.count:total/Math.max(1,g.count-1),axis=new THREE.Vector3(...[0,0,0].map((_,a)=>a===AXES[g.axis||'y']?1:0)),c=new THREE.Vector3(...(g.center||[0,0,0]));
            m.makeTranslation(c.x,c.y,c.z).multiply(new THREE.Matrix4().makeRotationAxis(axis,THREE.MathUtils.degToRad(step*k))).multiply(new THREE.Matrix4().makeTranslation(-c.x,-c.y,-c.z));
        }
        copy.applyMatrix4(m);copies.push(copy);
    }
    child.dispose();const out=mergeGeometries(copies);copies.forEach(c=>c.dispose());return out;
}
function sectionGeometry(g,depth){
    const body=construct(g.child,depth+1);body.computeBoundingBox();const box=body.boundingBox,pad=box.getSize(new THREE.Vector3()).length()+1,axis=AXES[g.axis];
    const min=box.min.toArray().map(v=>v-pad),max=box.max.toArray().map(v=>v+pad);
    if(g.keep==='above')min[axis]=g.offset;else max[axis]=g.offset;
    const cutter=new THREE.BoxGeometry(max[0]-min[0],max[1]-min[1],max[2]-min[2]);
    cutter.translate((max[0]+min[0])/2,(max[1]+min[1])/2,(max[2]+min[2])/2);return csgGeometries(body,cutter,'intersection');
}
function roundContour(profile,radius,segments=6){
    const out=[],n=profile.length;
    for(let i=0;i<n;i++){
        const p=profile[i],a=profile[(i+n-1)%n],b=profile[(i+1)%n],u=[a[0]-p[0],a[1]-p[1]],w=[b[0]-p[0],b[1]-p[1]],lu=Math.hypot(...u),lw=Math.hypot(...w);
        if(lu<1e-9||lw<1e-9)fail('contorno con vértices duplicados');
        const cu=[u[0]/lu,u[1]/lu],cw=[w[0]/lw,w[1]/lw],cos=Math.max(-1,Math.min(1,cu[0]*cw[0]+cu[1]*cw[1])),angle=Math.acos(cos);
        if(angle>Math.PI-1e-4||angle<1e-4){out.push(p);continue;}
        const maxT=Math.min(lu,lw)*.4999,t=Math.min(radius/Math.tan(angle/2),maxT),effR=t*Math.tan(angle/2);
        const start=[p[0]+cu[0]*t,p[1]+cu[1]*t],end=[p[0]+cw[0]*t,p[1]+cw[1]*t],bis=[cu[0]+cw[0],cu[1]+cw[1]],lb=Math.hypot(...bis),dist=effR/Math.sin(angle/2),center=[p[0]+bis[0]/lb*dist,p[1]+bis[1]/lb*dist];
        const a0=Math.atan2(start[1]-center[1],start[0]-center[0]);let da=Math.atan2(end[1]-center[1],end[0]-center[0])-a0;while(da>Math.PI)da-=2*Math.PI;while(da<-Math.PI)da+=2*Math.PI;
        for(let s=0;s<=segments;s++){const f=a0+da*s/segments;out.push([center[0]+effR*Math.cos(f),center[1]+effR*Math.sin(f)]);}
    }
    return out;
}
function holePatternContours(h){
    const circle=(cx,cy)=>Array.from({length:h.segments||16},(_,i)=>{const a=i/(h.segments||16)*Math.PI*2;return [cx+h.radius*Math.cos(a),cy+h.radius*Math.sin(a)];}),out=[];
    if(h.grid)for(let j=0;j<h.grid.ny;j++)for(let i=0;i<h.grid.nx;i++)out.push(circle(h.grid.origin[0]+i*h.grid.dx,h.grid.origin[1]+j*h.grid.dy));
    if(h.radial)for(let i=0;i<h.radial.count;i++){const a=(h.radial.start_angle||0)*Math.PI/180+i/h.radial.count*Math.PI*2;out.push(circle(h.radial.center[0]+h.radial.radius*Math.cos(a),h.radial.center[1]+h.radial.radius*Math.sin(a)));}
    return out;
}
// Chord-error driven segment count: flat or low-curvature parts stay coarse, small tight curves refine.
export function adaptiveSegments(radius,tolerance,angleDegrees=360,min=8,max=96){
    if(!(radius>0)||!(tolerance>0))return min;
    const step=2*Math.acos(Math.max(-1,Math.min(1,1-Math.min(tolerance/radius,1))));
    return Math.max(min,Math.min(max,Math.ceil(THREE.MathUtils.degToRad(angleDegrees)/Math.max(step,1e-3))));
}
function addCaps(tube,radial,segments,closed){
    if(closed)return tube;
    const pos=tube.getAttribute('position'),idx=Array.from(tube.index.array),positions=Array.from(pos.array),uvs=Array.from(tube.getAttribute('uv').array),ring=radial+1;
    const centers=[0,segments].map(end=>{const c=[0,0,0];for(let i=0;i<radial;i++)for(let a=0;a<3;a++)c[a]+=positions[(end*ring+i)*3+a]/radial;return c;});
    [0,segments].forEach((end,which)=>{
        const c=centers[which],centerId=positions.length/3;positions.push(...c);uvs.push(.5,.5);const first=centerId+1;
        for(let i=0;i<radial;i++){positions.push(positions[(end*ring+i)*3],positions[(end*ring+i)*3+1],positions[(end*ring+i)*3+2]);uvs.push(.5+.5*Math.cos(i/radial*Math.PI*2),.5+.5*Math.sin(i/radial*Math.PI*2));}
        // Orient each cap by the actual geometry: its normal must point away from the opposite end.
        const away=sub(c,centers[1-which]),p0=positions.slice(first*3,first*3+3),p1=positions.slice((first+1)*3,(first+1)*3+3),n=cross(sub(p0,c),sub(p1,c)),flip=dot(n,away)<0;
        for(let i=0;i<radial;i++){const a=first+i,b=first+(i+1)%radial;idx.push(...(flip?[centerId,b,a]:[centerId,a,b]));}
    });
    const out=new THREE.BufferGeometry();out.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));out.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));out.setIndex(idx);
    tube.dispose();return out;
}
function dropDegenerate(g,epsilon=1e-12){
    if(!g.index)return g;const p=g.getAttribute('position'),idx=g.index.array,keep=[];
    for(let t=0;t<idx.length;t+=3){
        const a=idx[t],b=idx[t+1],c=idx[t+2],u=[p.getX(b)-p.getX(a),p.getY(b)-p.getY(a),p.getZ(b)-p.getZ(a)],w=[p.getX(c)-p.getX(a),p.getY(c)-p.getY(a),p.getZ(c)-p.getZ(a)];
        if(Math.hypot(...cross(u,w))/2>epsilon)keep.push(a,b,c);
    }
    if(keep.length===idx.length)return g;if(!keep.length)fail('geometría sin triángulos válidos');g.setIndex(keep);return g;
}
// Shared-vertex normals limited by a crease angle: smooth fillets and curved bodies, crisp hard edges.
function creaseNormals(source,crease=40){
    const g=source.index?source.toNonIndexed():source,pos=g.getAttribute('position'),count=pos.count,tris=count/3,limit=Math.cos(THREE.MathUtils.degToRad(crease)),area=new Float32Array(tris*3),unit=new Float32Array(tris*3);
    for(let t=0;t<tris;t++){
        const a=[pos.getX(t*3),pos.getY(t*3),pos.getZ(t*3)],b=[pos.getX(t*3+1),pos.getY(t*3+1),pos.getZ(t*3+1)],c=[pos.getX(t*3+2),pos.getY(t*3+2),pos.getZ(t*3+2)],n=cross(sub(b,a),sub(c,a)),l=Math.hypot(...n);
        for(let k=0;k<3;k++){area[t*3+k]=n[k];unit[t*3+k]=l>1e-20?n[k]/l:0;}
    }
    const buckets=new Map();for(let i=0;i<count;i++){const key=Math.round(pos.getX(i)*1e5)+','+Math.round(pos.getY(i)*1e5)+','+Math.round(pos.getZ(i)*1e5);let list=buckets.get(key);if(!list)buckets.set(key,list=[]);list.push(i);}
    const normals=new Float32Array(count*3);
    for(const list of buckets.values())for(const i of list){
        const t=Math.floor(i/3),own=[unit[t*3],unit[t*3+1],unit[t*3+2]],sum=[0,0,0];
        for(const j of list){const u=Math.floor(j/3),other=[unit[u*3],unit[u*3+1],unit[u*3+2]];if(dot(own,other)>=limit)for(let k=0;k<3;k++)sum[k]+=area[u*3+k];}
        const l=Math.hypot(...sum),ol=Math.hypot(...own);
        for(let k=0;k<3;k++)normals[i*3+k]=l>1e-20?sum[k]/l:ol>1e-20?own[k]/ol:(k===1?1:0);
    }
    g.setAttribute('normal',new THREE.BufferAttribute(normals,3));return g;
}
// Box-projected UV where the operator provides none (per face dominant axis, 1 unit = 1 texture tile of the part bounds).
function projectUV(g){
    if(g.getAttribute('uv'))return g;const src=g.index?g.toNonIndexed():g,pos=src.getAttribute('position');src.computeBoundingBox();const size=src.boundingBox.getSize(new THREE.Vector3()),min=src.boundingBox.min,uv=new Float32Array(pos.count*2);
    for(let t=0;t<pos.count;t+=3){
        const a=new THREE.Vector3().fromBufferAttribute(pos,t),b=new THREE.Vector3().fromBufferAttribute(pos,t+1),c=new THREE.Vector3().fromBufferAttribute(pos,t+2),n=b.clone().sub(a).cross(c.clone().sub(a)),ax=Math.abs(n.x),ay=Math.abs(n.y),az=Math.abs(n.z),major=ax>=ay&&ax>=az?0:ay>=az?1:2,[du,dv]=major===0?[1,2]:major===1?[0,2]:[0,1];
        for(let k=0;k<3;k++){const q=[a,b,c][k].toArray();uv[(t+k)*2]=(q[du]-min.getComponent(du))/Math.max(size.getComponent(du),1e-9);uv[(t+k)*2+1]=(q[dv]-min.getComponent(dv))/Math.max(size.getComponent(dv),1e-9);}
    }
    src.setAttribute('uv',new THREE.BufferAttribute(uv,2));return src;
}

function variableSweep(curve,segments,r0,r1,radial,closed){
    const frames=curve.computeFrenetFrames(segments,closed),verts=[],faces=[],uvs=[];
    for(let i=0;i<=segments;i++){
        const u=i/segments,r=THREE.MathUtils.lerp(r0,r1,u),P=curve.getPointAt(u),N=frames.normals[i],B=frames.binormals[i];
        for(let j=0;j<=radial;j++){
            const a=(j/radial)*Math.PI*2,sin=Math.sin(a),cos=-Math.cos(a);
            verts.push([P.x+r*(cos*N.x+sin*B.x),P.y+r*(cos*N.y+sin*B.y),P.z+r*(cos*N.z+sin*B.z)]);
            uvs.push(u,j/radial);
        }
    }
    const ring=radial+1;
    for(let i=0;i<segments;i++)for(let j=0;j<radial;j++){
        const a=i*ring+j,b=(i+1)*ring+j,c=(i+1)*ring+j+1,d=i*ring+j+1;
        faces.push([a,b,d],[b,c,d]);
    }
    const g=mesh(verts,faces);g.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));return g;
}
function construct(g,depth=0){
    if(depth>3||!g||typeof g!=='object')fail('receta no válida');
    let out;
    switch(g.op){
        case 'extrude':{
            const outline=g.corner_radius>0?roundContour(g.profile,g.corner_radius,g.corner_segments||6):g.profile,shape=polygon(outline),holes=[...(g.holes||[]),...(g.hole_pattern?holePatternContours(g.hole_pattern):[])];
            for(const hole of holes){const p=new THREE.Path();hole.forEach(([x,y],i)=>i?p.lineTo(x,y):p.moveTo(x,y));p.closePath();shape.holes.push(p);}
            // bevel_segments=1 is a chamfer; more segments describe a true quarter-round fillet.
            out=new THREE.ExtrudeGeometry(shape,{depth:g.depth,steps:1,bevelEnabled:g.bevel>0,bevelSize:g.bevel||0,bevelThickness:g.bevel_thickness??Math.min(g.bevel||0,g.depth/3),bevelSegments:g.bevel_segments||3,curveSegments:g.segments||24});break;
        }
        case 'revolve':{
            const radius=Math.max(...g.profile.map(p=>p[0])),segments=g.segments||(g.tolerance?adaptiveSegments(radius,g.tolerance,g.angle??360):48);
            out=new THREE.LatheGeometry(g.profile.map(p=>new THREE.Vector2(...p)),segments,0,THREE.MathUtils.degToRad(g.angle??360));break;
        }
        case 'loft':out=loft(g);break;
        case 'sweep':{
            const curve=g.corner_radius?roundedPath(g.path,g.corner_radius):new THREE.CatmullRomCurve3(g.path.map(p=>new THREE.Vector3(...p)),!!g.closed,'centripetal');
            const radial=g.radial_segments||(g.tolerance?adaptiveSegments(g.radius,g.tolerance,360,6,48):12),segments=g.segments||48;
            out=(g.radius_end!==undefined&&Math.abs(g.radius_end-g.radius)>1e-6)
                ?variableSweep(curve,segments,g.radius,g.radius_end,radial,!!g.closed)
                :new THREE.TubeGeometry(curve,segments,g.radius,radial,!!g.closed);
            if(g.caps!==false)out=addCaps(out,radial,segments,!!g.closed);break;
        }
        case 'helix':{
            const count=g.segments||96,pts=Array.from({length:count+1},(_,i)=>{const u=i/count,a=u*g.turns*Math.PI*2;return new THREE.Vector3(g.radius*Math.cos(a),u*g.height,g.radius*Math.sin(a));});
            const radial=g.radial_segments||8;out=addCaps(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts),count,g.wire,radial,false),radial,count,false);break;
        }
        case 'mesh':out=mesh(g.vertices,g.faces);break;
        case 'blade':out=blade(g);break;
        case 'bezier':case 'nurbs':out=splineSurface(g);break;
        case 'surface':{
            const width=g.rows[0].length,faces=[],uvs=[];
            for(let j=0;j<g.rows.length-1;j++)for(let i=0;i<width-1;i++){const a=j*width+i;faces.push([a,a+width,a+1],[a+1,a+width,a+width+1]);}
            out=mesh(g.rows.flat(),faces);for(let j=0;j<g.rows.length;j++)for(let i=0;i<width;i++)uvs.push(i/(width-1),j/(g.rows.length-1));
            out.setAttribute('uv',new THREE.Float32BufferAttribute(uvs,2));out=thicken(out,g.thickness);break;
        }
        case 'csg':out=csg(g,depth);break;
        case 'shell':out=shellGeometry(construct(g.child,depth+1),g.thickness,g.open);break;
        case 'pattern':out=patternGeometry(g,depth);break;
        case 'section':out=sectionGeometry(g,depth);break;
        default:fail('operación no soportada');
    }
    if(g.mirror){const scale=[1,1,1];scale[axisIndex[g.mirror]]=-1;out.scale(...scale);
        // Reflection changes winding; reverse indices to retain outward normals.
        if(out.index){const idx=out.index.array;for(let i=0;i<idx.length;i+=3)[idx[i],idx[i+2]]=[idx[i+2],idx[i]];}
        else{for(const attr of Object.values(out.attributes)){const n=attr.itemSize;for(let i=0;i<attr.count;i+=3)for(let k=0;k<n;k++)[attr.array[i*n+k],attr.array[(i+2)*n+k]]=[attr.array[(i+2)*n+k],attr.array[i*n+k]];}}
        out.computeVertexNormals();
    }
    return out;
}

// Fitted, UV-bearing, crease-smoothed, re-indexed buffers. `diagnostics` reports what the compiler really produced.
function reindex(g){
    const pos=g.getAttribute('position'),nor=g.getAttribute('normal'),uv=g.getAttribute('uv'),map=new Map(),P=[],N=[],U=[],I=[];
    for(let i=0;i<pos.count;i++){
        const key=[pos.getX(i),pos.getY(i),pos.getZ(i),Math.round(nor.getX(i)*1e3),Math.round(nor.getY(i)*1e3),Math.round(nor.getZ(i)*1e3),uv?Math.round(uv.getX(i)*1e5):0,uv?Math.round(uv.getY(i)*1e5):0].join(',');
        let id=map.get(key);if(id===undefined){id=P.length/3;map.set(key,id);P.push(pos.getX(i),pos.getY(i),pos.getZ(i));N.push(nor.getX(i),nor.getY(i),nor.getZ(i));if(uv)U.push(uv.getX(i),uv.getY(i));}I.push(id);
    }
    const out=new THREE.BufferGeometry();out.setAttribute('position',new THREE.Float32BufferAttribute(P,3));out.setAttribute('normal',new THREE.Float32BufferAttribute(N,3));if(uv)out.setAttribute('uv',new THREE.Float32BufferAttribute(U,2));out.setIndex(I);return out;
}
export function compileGeometry(recipe,size=[1,1,1]){
    let g=construct(recipe);
    try{
        g=dropDegenerate(g);
        let positions=g.getAttribute('position');
        if(!positions||!positions.count||positions.count>MAX_VERTICES||!finite(positions.array))fail('salida no finita o demasiado grande');
        g.computeBoundingBox();const extent=g.boundingBox.getSize(new THREE.Vector3()),center=g.boundingBox.getCenter(new THREE.Vector3());
        if(recipe.fit!=='none')g.translate(-center.x,-center.y,-center.z);
        // A surface may be planar; never divide a zero extent into infinity.
        if(recipe.fit!=='none')g.scale(...size.map((s,i)=>extent.getComponent(i)>1e-8?s/extent.getComponent(i):1));
        let final=projectUV(g);if(final!==g){g.dispose();g=final;}
        final=creaseNormals(g,recipe.crease??40);if(final!==g){g.dispose();g=final;}
        final=reindex(g);g.dispose();g=final;
        const result={positions:new Float32Array(g.attributes.position.array),normals:new Float32Array(g.attributes.normal.array),
            uvs:new Float32Array(g.attributes.uv.array),indices:new Uint32Array(g.index.array)};
        if(!finite(result.normals)||!finite(result.uvs))fail('normales o UV no finitas');
        return result;
    }finally{g.dispose();}
}

export function geometryFromBuffers(data){
    const g=new THREE.BufferGeometry();
    g.setAttribute('position',new THREE.BufferAttribute(data.positions.slice(),3));
    g.setAttribute('normal',new THREE.BufferAttribute(data.normals.slice(),3));if(data.uvs)g.setAttribute('uv',new THREE.BufferAttribute(data.uvs.slice(),2));if(data.indices)g.setIndex(new THREE.BufferAttribute(data.indices.slice(),1));
    g.computeBoundingBox();g.computeBoundingSphere();return g;
}
