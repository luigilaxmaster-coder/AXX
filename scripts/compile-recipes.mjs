// Compile validated recipes read from a JSON file ([{name, recipe, size}]) and print metrics (used by backend tests).
import fs from 'node:fs';
import {compileGeometry} from '../1.AXX/scripts/magic-pen/geometry-engine.js';
import {analyze} from './audit-magic-pen-geometry-lib.mjs';
const jobs=JSON.parse(fs.readFileSync(process.argv[2],'utf8')),out={};
for(const {name,recipe,size} of jobs){try{out[name]=analyze(compileGeometry(recipe,size||[1,1,1]));}catch(e){out[name]={error:e.message};}}
console.log(JSON.stringify(out));
