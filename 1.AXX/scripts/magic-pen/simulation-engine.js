// Deterministic ideal kinematics. This is not a CFD/FEA/engineering solver.
export function simulationState(simulation,t,overrides={}){
    const transforms=new Map(),telemetry=[];
    const parameters=simulation?.parameters||{},valueOf=key=>{
        const p=parameters[key];if(!p)throw Error('Parámetro de simulación inexistente.');
        const v=overrides[key]??p.value;if(!Number.isFinite(v))throw Error('Parámetro no finito.');
        return Math.max(p.min,Math.min(p.max,v));
    };
    for(const c of simulation?.channels||[]){
        const enabled=!c.enabled_parameter||valueOf(c.enabled_parameter)>.5;
        const speed=(c.speed_parameter?valueOf(c.speed_parameter):c.speed)*(c.gain??1);
        const a=(c.phase||0)+speed*(enabled?t:0),axes={x:0,y:1,z:2},axis=axes[c.axis];
        const state=transforms.get(c.object_id)||{position:[0,0,0],rotation:[0,0,0]};let value;
        if(c.kind==='open_differential'){
            if(!['carrier','left','right'].includes(c.differential_role)||!c.speed_parameter||!c.difference_parameter)throw Error('Relación diferencial inválida.');
            const carrier=valueOf(c.speed_parameter),difference=valueOf(c.difference_parameter);
            const omega=carrier+(c.differential_role==='left'?-difference/2:c.differential_role==='right'?difference/2:0);
            value=(c.phase||0)+(enabled?omega*t:0);state.rotation[axis]=value;
        }
        else if(c.kind==='rotate'||c.kind==='gear'){value=a*(c.kind==='gear'?c.ratio:1);state.rotation[axis]=value;}
        else if(c.kind==='slide'){value=c.amplitude*Math.sin(a);state.position[axis]=value;}
        else if(c.kind==='slider_crank'){
            const {radius:r,rod_length:l}=c;
            if(!(l>r&&r>0))throw Error('Relación biela/manivela no válida.');
            value=r+l-r*Math.cos(a)-Math.sqrt(l*l-r*r*Math.sin(a)**2);state.position[axis]=-value;
        }else if(c.kind==='flow'){
            const path=c.path,lengths=path.slice(1).map((p,i)=>Math.hypot(...p.map((v,k)=>v-path[i][k]))),total=lengths.reduce((a,b)=>a+b,0);
            let distance=((a%(Math.PI*2)+Math.PI*2)%(Math.PI*2))/(Math.PI*2)*total,index=0;
            while(index<lengths.length-1&&distance>lengths[index])distance-=lengths[index++];
            const f=lengths[index]>1e-9?distance/lengths[index]:0;
            state.position=path[index].map((v,k)=>v+(path[index+1][k]-v)*f);value=distance;
        }else if(c.kind==='thermal'){
            const p=parameters[c.value_parameter],v=c.value_parameter?valueOf(c.value_parameter):.5;
            state.heat=enabled?Math.max(0,Math.min(1,p?(v-p.min)/(p.max-p.min):v)):0;value=state.heat;
        }else if(c.kind==='signal'){state.signal=enabled?.2+.8*(Math.sin(a)+1)/2:0;value=state.signal;}
        else throw Error('Simulador no soportado.');
        if(!Number.isFinite(value))throw Error('La simulación produjo valores no finitos.');
        transforms.set(c.object_id,state);telemetry.push({object_id:c.object_id,kind:c.kind,axis:c.axis,value,angle:a,
            illustrative:['flow','thermal','signal'].includes(c.kind)});
    }
    return {t,transforms,telemetry,verification:'ideal-kinematics-only; engineering-unverified'};
}
