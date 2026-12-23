/* node render.cjs <film> --still 1.5,3 [--dir D] | --range a,b --out seg.mp4 | (all) --out film.mp4 [--jobs 2] [--size WxH] [--step n: keep 1 of n frames, with --range] */
const fs=require('node:fs'),path=require('node:path'),{spawn,spawnSync}=require('node:child_process');
const {start,film:root,browserType,gl}=require('./server.cjs');
const [id,...rest]=process.argv.slice(2),opt={};for(let i=0;i<rest.length;i+=2)opt[rest[i].slice(2)]=rest[i+1];
const dataFile=path.join(root,'build',id+'.json'),data=fs.existsSync(dataFile)?JSON.parse(fs.readFileSync(dataFile,'utf8')):{};
async function open(){
  const {server,base}=await start(),b=await browserType().launch({headless:true,channel:'chrome',args:gl});
  const p=await b.newPage({viewport:{width:1920,height:2250}});p.on('pageerror',e=>console.error('PAGE',e.message));p.on('console',m=>m.type()==='error'&&console.error('PAGE',m.text()));
  await p.goto(base+'/stage.html');const info=await p.evaluate(([i,d])=>boot(i,d),[id,data]);
  return{p,info,close:async()=>{await b.close();server.close();}};
}
async function segment(a,b,out,step=1){
  a=Math.round(a/step);b=Math.round(b/step);const rate=String(60/step);
  const s=await open(),t0=Date.now();
  const ff=spawn('ffmpeg',['-v','error','-y','-f','image2pipe','-c:v','mjpeg','-r',rate,'-i','-','-an','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-c:v','libx264','-preset','veryfast','-crf','14','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-g','60','-r',rate,out],{stdio:['pipe','inherit','inherit']});
  const batch=12;
  for(let f=a;f<b;f+=batch){
    const list=await s.p.evaluate(async([f,n,step])=>{const r=[];for(let i=0;i<n;i++){stage.seek((f+i)*step);const u=new Uint8Array(await(await stage.blob()).arrayBuffer());let x='';for(let k=0;k<u.length;k+=32768)x+=String.fromCharCode(...u.subarray(k,k+32768));r.push(btoa(x));}return r;},[f,Math.min(batch,b-f),step]);
    for(const x of list)if(!ff.stdin.write(Buffer.from(x,'base64')))await new Promise(r=>ff.stdin.once('drain',r));
  }
  ff.stdin.end();const code=await new Promise(r=>ff.on('close',r));await s.close();if(code)throw new Error('ffmpeg '+code);console.log(path.basename(out),b-a,'fotogramas',((Date.now()-t0)/1000).toFixed(1)+'s');
}
(async()=>{
  if(opt.still||opt.info){const s=await open();if(opt.info)return console.log(JSON.stringify(s.info)),s.close();
    const dir=opt.dir||path.join(root,'build','stills');fs.mkdirSync(dir,{recursive:true});
    for(const t of opt.still.split(',').map(Number).sort((a,b)=>a-b)){const x=await s.p.evaluate(async f=>{const t0=performance.now();stage.seek(f);const b=await stage.blob(.93);const u=new Uint8Array(await b.arrayBuffer());let x='';for(let k=0;k<u.length;k+=32768)x+=String.fromCharCode(...u.subarray(k,k+32768));return btoa(x);},Math.round(t*60));fs.writeFileSync(path.join(dir,`${id}-${t.toFixed(2).padStart(6,'0')}.jpg`),Buffer.from(x,'base64'));}
    return s.close();}
  if(opt.range){const[a,b]=opt.range.split(',').map(Number);return segment(Math.round(a*60),Math.round(b*60),opt.out,+(opt.step||1));}
  if(opt.sfx){const s=await open();fs.writeFileSync(path.join(root,'build',id+'.sfx.json'),JSON.stringify(s.info));return s.close();}
  const s=await open(),dur=s.info.duration;await s.close();const N=Math.round(dur*60),jobs=+(opt.jobs||2),dir=path.join(root,'build','seg');fs.mkdirSync(dir,{recursive:true});
  fs.writeFileSync(path.join(root,'build',id+'.sfx.json'),JSON.stringify(s.info));
  const parts=Array.from({length:jobs},(_,i)=>[Math.round(N*i/jobs),Math.round(N*(i+1)/jobs),path.join(dir,`${id}-${i}.mp4`)]);await Promise.all(parts.map(x=>segment(...x)));
  const list=path.join(dir,id+'.txt');fs.writeFileSync(list,parts.map(x=>`file '${x[2].replaceAll('\\','/')}'`).join('\n'));
  const r=spawnSync('ffmpeg',['-v','error','-y','-f','concat','-safe','0','-i',list,'-c','copy',opt.out||path.join(root,'build',id+'.silent.mp4')],{stdio:'inherit'});if(r.status)throw new Error('concat');
})().catch(e=>{console.error(e.message);process.exit(1)});
