// Terminated after compilation/cancellation. Model text is data, never executable.
import {compileGeometry} from './geometry-engine.js';
self.onmessage=({data})=>{
    try{
        const {key,geometry,size}=data,result=compileGeometry(geometry,size);
        self.postMessage({key,...result},[result.positions.buffer,result.normals.buffer,...(result.uvs?[result.uvs.buffer]:[]),...(result.indices?[result.indices.buffer]:[])]);
    }catch(error){self.postMessage({key:data.key,error:String(error.message).slice(0,500)});}
};
