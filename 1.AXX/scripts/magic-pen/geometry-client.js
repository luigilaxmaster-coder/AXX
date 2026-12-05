// One bounded worker per build. No heavy fallback on the UI thread. Content-keyed
// reuse is limited to 32 MiB of CPU buffers, independent of renderer-owned clones.
const cache=new Map();let bytes=0;
function displayRecipe(recipe,profile){
    const g=structuredClone(recipe),cap={light:24,balanced:48,professional:64,maximum:96}[profile]||48;
    const apply=r=>{if(r.segments)r.segments=Math.min(r.segments,r.op==='helix'?Math.max(cap,Math.ceil(r.turns*12)):cap);
        if(r.v_segments)r.v_segments=Math.min(r.v_segments,cap);
        if(r.radial_segments)r.radial_segments=Math.min(r.radial_segments,profile==='light'?8:profile==='maximum'?24:12);
        if(r.left)apply(r.left);if(r.right)apply(r.right);if(r.child)apply(r.child);};apply(g);return g;
}
const keyOf=(o,profile)=>JSON.stringify([displayRecipe(o.geometry,profile),o.size]);
const byteSize=r=>r.positions.byteLength+r.normals.byteLength+(r.uvs?.byteLength||0)+(r.indices?.byteLength||0);
export async function prepareGeometry(scene,{signal}={}){
    const result=new Map(),pending=new Map();
    for(const o of scene.objects||[])if(o.shape==='procedural'){
        const key=keyOf(o,scene.profile);if(cache.has(key))result.set(o.id,cache.get(key));else{const ids=pending.get(key)||[];ids.push(o.id);pending.set(key,ids);}
    }
    if(signal?.aborted)throw new DOMException('Cancelado','AbortError');
    if(!pending.size)return result;
    const worker=new Worker(new URL('./geometry-worker.js',import.meta.url),{type:'module'});
    try{
        for(const [key,ids] of pending){
            const object=scene.objects.find(o=>o.id===ids[0]);
            const data=await new Promise((resolve,reject)=>{
                let timer;
                const cleanup=()=>{clearTimeout(timer);signal?.removeEventListener('abort',abort);worker.onmessage=worker.onerror=null;};
                const abort=()=>{cleanup();reject(new DOMException('Cancelado','AbortError'));};
                timer=setTimeout(()=>{cleanup();reject(Error('La geometría excedió 15 segundos de compilación.'));},15000);
                worker.onmessage=({data})=>{cleanup();data.error?reject(Error(data.error)):resolve(data);};
                worker.onerror=event=>{cleanup();reject(Error(event.message||'No se pudo iniciar el worker geométrico.'));};
                signal?.addEventListener('abort',abort,{once:true});
                if(signal?.aborted)return abort();
                worker.postMessage({key,geometry:displayRecipe(object.geometry,scene.profile),size:object.size});
            });
            const size=byteSize(data);
            while(cache.size&&bytes+size>32*1024*1024){const old=cache.keys().next().value;bytes-=byteSize(cache.get(old));cache.delete(old);}
            if(size<=32*1024*1024){cache.set(key,data);bytes+=size;}
            for(const id of ids)result.set(id,data);
        }
        return result;
    }finally{worker.terminate();}
}
export const clearGeometryCache=()=>{cache.clear();bytes=0;};
