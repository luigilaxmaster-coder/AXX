// Mesh topology/metrics used by the geometry acceptance tests and audits.
export function analyze(buf){
  const p=buf.positions, idx=buf.indices||Array.from({length:p.length/3},(_,i)=>i), tri=idx.length/3;
  let vol=0, area=0; const key=(i)=>`${Math.round(p[i*3]*1e4)},${Math.round(p[i*3+1]*1e4)},${Math.round(p[i*3+2]*1e4)}`;
  const edges=new Map(); let degenerate=0;
  const ids=new Map(), weld=i=>{const k=key(i); if(!ids.has(k)) ids.set(k,ids.size); return ids.get(k);};
  for(let t=0;t<tri;t++){
    const a=idx[t*3],b=idx[t*3+1],c=idx[t*3+2];
    const A=[p[a*3],p[a*3+1],p[a*3+2]],B=[p[b*3],p[b*3+1],p[b*3+2]],C=[p[c*3],p[c*3+1],p[c*3+2]];
    const u=[B[0]-A[0],B[1]-A[1],B[2]-A[2]],v=[C[0]-A[0],C[1]-A[1],C[2]-A[2]];
    const n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
    const ar=Math.hypot(...n)/2; area+=ar; if(ar<1e-12) degenerate++;
    vol+=(A[0]*(B[1]*C[2]-B[2]*C[1])-A[1]*(B[0]*C[2]-B[2]*C[0])+A[2]*(B[0]*C[1]-B[1]*C[0]))/6;
    const w=[weld(a),weld(b),weld(c)];
    for(let e=0;e<3;e++){const x=w[e],y=w[(e+1)%3]; if(x===y) continue; const k=x<y?`${x}_${y}`:`${y}_${x}`; const d=x<y?1:-1; const r=edges.get(k)||{n:0,d:0}; r.n++; r.d+=d; edges.set(k,r);}
  }
  let open=0,nonManifold=0,inconsistent=0;
  for(const r of edges.values()){ if(r.n===1) open++; else if(r.n>2) nonManifold++; else if(r.d!==0) inconsistent++; }
  const min=[1e9,1e9,1e9],max=[-1e9,-1e9,-1e9]; for(let i=0;i<p.length;i+=3) for(let k=0;k<3;k++){min[k]=Math.min(min[k],p[i+k]);max[k]=Math.max(max[k],p[i+k]);}
  const nrm=buf.normals; let unit=true; for(let i=0;i<nrm.length;i+=3){const l=Math.hypot(nrm[i],nrm[i+1],nrm[i+2]); if(Math.abs(l-1)>1e-3&&l>1e-6){unit=false;break;}}
  return {tri,vol,area,open,nonManifold,inconsistent,degenerate,min,max,unitNormals:unit,hasUV:!!buf.uvs};
}
