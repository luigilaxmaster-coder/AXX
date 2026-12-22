/* Atmósfera: controls for the native NIMBUS overlay. Rust owns state, schedule and rendering;
 * this panel only shows what it reports and sends what the user chooses. */
(() => {
  'use strict';
  const A=window.Axx,$=id=>document.getElementById(id);
  if(!A?.companion||A.atmosphere)return;
  const SCENES={sun:'Soleado',cloud:'Nublado',rain:'Lluvia',storm:'Tormenta',fog:'Niebla',wind:'Viento',night:'Noche',snow:'Nieve',sunset:'Atardecer',dawn:'Amanecer',vortex:'Vórtice',drizzle:'Llovizna',sunshower:'Sol y lluvia',goldstorm:'Tormenta dorada',midrain:'Lluvia nocturna',aurora:'Aurora',ocean:'Océano',dust:'Polvo',stars:'Estrellas',custom:'Mi mezcla'};
  const LAYERS={cloud:'Nubes',rain:'Lluvia',wind:'Viento',fog:'Niebla',light:'Luz',particle:'Hojas'};
  const STATES={disabled:'Apagada',idle:'En reposo',pending:'Esperando el momento',preparing:'Preparando…',playing:'En pantalla',fading:'Retirándose…',suspended:'En pausa',recovering:'Recuperando la imagen…',faulted:'Detenida por un fallo'};
  const CODES=c=>c==null?'sin dato':c===0?'despejado':c===1?'casi despejado':c===2?'parcialmente nublado':c===3?'cubierto':c<=48?'niebla':c<=57?'llovizna':c<=67?'lluvia':c<=77?'nieve':c<=82?'chubascos':c<=86?'nevadas':c>=95?'tormenta':'sin dato';
  const check=(key,title,note)=>`<label class="nb-check"><span>${title}<small>${note}</small></span><input type="checkbox" role="switch" data-set="${key}"></label>`;
  const select=(key,title,options)=>`<label>${title}<select data-set="${key}">${Object.entries(options).map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label>`;
  const number=(key,title,min,max)=>`<label>${title}<input type="number" inputmode="numeric" min="${min}" max="${max}" data-set="${key}"></label>`;
  const view=document.createElement('section');view.id='view-nimbus';view.className='panel-view nimbus-view';view.hidden=true;
  view.innerHTML=`<div class="nb-head"><p>El clima pasa por encima de tu escritorio. Tus clics lo atraviesan y nunca toma el foco.</p><label class="nb-check"><span>Activada</span><input type="checkbox" role="switch" id="nb-enabled" data-set="enabled"></label></div>
    <div class="nb-now"><div role="status" aria-live="polite"><strong id="nb-state">Comprobando…</strong><small id="nb-reason"></small></div><button type="button" id="nb-auto">Clima actual</button><button type="button" class="nb-primary" id="nb-stop">Detener</button></div>
    <p id="nb-error" class="nb-error" role="alert" hidden></p>
    <div class="nb-scenes" id="nb-scenes" role="group" aria-label="Escenas"></div>
    <div class="nb-grid" style="margin-top:14px"><label class="nb-range">Intensidad <output id="nb-intensity-out"></output><input type="range" min="10" max="100" step="5" data-set="intensity" data-scale="100" data-out="nb-intensity-out"></label>${number('duration_seconds','Duración (segundos)',5,120)}</div>

    <h3>Tu clima</h3>
    <form id="nb-place-form" class="nb-row" role="search"><label>Ciudad<input id="nb-place" type="search" maxlength="80" autocomplete="off" placeholder="Santo Domingo"></label><button type="submit">Buscar</button></form>
    <div id="nb-places" class="nb-list" aria-label="Ciudades encontradas"></div>
    <p id="nb-weather" class="nb-weather"></p>
    <ul id="nb-hours" class="nb-hours" aria-label="Pronóstico por horas" tabindex="0" hidden></ul>
    <p><small id="nb-credit"></small></p>
    <div class="nb-grid">${select('mode','Aparece',{manual:'Solo cuando la pido',periodic:'Cada cierto tiempo',reactive:'Cuando cambia el clima',live:'Siempre, muy suave'})}${number('interval_minutes','Cada cuántos minutos',1,1440)}</div>
    ${check('change_trigger','Avisar también de los cambios','Una escena cuando empieza o termina la lluvia, por ejemplo.')}

    <details id="nb-studio"><summary>Estudio de capas</summary>
      <p>Mezcla tu propia escena. Una capa en cero no se dibuja.</p>
      <div class="nb-grid">${Object.entries(LAYERS).map(([k,t])=>`<label class="nb-range">${t} <output id="nb-layer-${k}-out"></output><input type="range" min="0" max="100" step="1" data-layer="${k}" data-out="nb-layer-${k}-out"></label>`).join('')}</div>
      <div class="nb-row" style="margin-top:10px"><button type="button" class="nb-primary" id="nb-try">Probar mi mezcla</button><label>Nombre<input id="nb-preset-name" maxlength="60" autocomplete="off"></label><button type="button" id="nb-preset-save">Guardar</button></div>
      <div id="nb-presets" class="nb-list" aria-label="Mezclas guardadas"></div>
      <div class="nb-row"><button type="button" id="nb-export">Exportar mezclas</button><button type="button" id="nb-import">Importar mezclas</button><input id="nb-import-file" type="file" accept="application/json,.json" hidden></div>
    </details>

    <details><summary>Imagen y comportamiento</summary>
      <div class="nb-grid">${select('quality','Calidad',{auto:'Automática (recomendada)',high:'Alta',balanced:'Equilibrada',eco:'Ahorro (30 fps)'})}${select('monitor_policy','Pantalla',{active:'Donde trabajo',primary:'La principal',all:'Todas'})}${select('reduced_motion','Movimiento',{system:'Como Windows',on:'Reducido',off:'Completo'})}</div>
      ${check('geometry_interaction','Tocar tus ventanas','La lluvia salpica y la nieve se posa en sus bordes. Solo usa su posición, nunca su contenido.')}
      ${check('flashes','Destellos de relámpago','Iluminan la nube un instante. Apagado para evitar molestias por parpadeo.')}
      ${check('audio','Sonido ambiental','Lluvia y viento generados en tu equipo.')}
      ${check('voice','Contar el clima en voz alta','Una frase cuando aparece sola.')}
      ${check('capture_desktop','Refracción real en las gotas','Las gotas deforman lo que hay detrás. Para eso Windows debe capturar tu pantalla mientras llueve: la imagen vive solo en la tarjeta gráfica, no se guarda ni se envía. Puedes quitarlo cuando quieras.')}
    </details>
    <details><summary>Cuándo no aparecer</summary>
      ${check('suspend_fullscreen','Pantalla completa y presentaciones','Juegos, vídeos y diapositivas.')}
      ${check('suspend_focus','No molestar','Respeta las horas tranquilas de Windows.')}
      ${check('suspend_locked','Sesión bloqueada','')}
      ${check('suspend_battery_low','Batería baja','Por debajo del 20 %.')}
      <div class="nb-grid"><label>Silencio desde<input type="time" id="nb-quiet-from"></label><label>hasta<input type="time" id="nb-quiet-to"></label></div>
      <label style="margin-top:10px">Aplicaciones excluidas <small>Separadas por comas. Úsalo para reuniones: Axx no puede detectarlas todas.</small><input id="nb-apps" maxlength="600" placeholder="zoom, obs64" autocomplete="off"></label>
    </details>
    <details><summary>Historial del clima</summary>
      ${check('history_opt_in','Guardar lecturas en este equipo','Hasta 7 días. Al apagarlo se borran.')}
      <p id="nb-history"></p><div class="nb-row"><button type="button" id="nb-history-export">Exportar</button><button type="button" id="nb-history-clear">Borrar</button></div>
    </details>
    <details><summary>Rendimiento medido</summary><p id="nb-stats">Reproduce una escena para medir.</p></details>`;
  $('panel').append(view);

  const invoke=(name,args)=>{const core=window.__TAURI__?.core;if(!A.isNative?.()||!core)return Promise.reject(Error('Atmósfera necesita Axx Desktop en Windows.'));return core.invoke(name,args);};
  const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;};
  const button=(text,action,label)=>{const b=el('button',text);b.type='button';b.onclick=()=>void run(action);if(label)b.setAttribute('aria-label',label);return b;};
  let settings=null,status={state:'disabled'},history=[],saving=Promise.resolve();
  const error=text=>{$('nb-error').textContent=text||'';$('nb-error').hidden=!text;};
  async function run(action){error('');try{return await action();}catch(e){error(e?.message||String(e));}}
  const adopt=o=>{settings=o.settings;status=o.status;history=o.history;fill();paint();sound();};
  /* One save at a time over the latest settings, so quick changes never overwrite each other. */
  function save(patch){return saving=saving.then(()=>run(async()=>{if(!settings)throw Error('Atmósfera todavía no está lista.');try{adopt(await invoke('nimbus_configure',{settings:{...settings,...(typeof patch==='function'?patch(settings):patch)}}));}catch(e){fill();throw e;}}));}
  const play=request=>run(async()=>{await invoke('nimbus_play',{request});});
  const stop=()=>run(()=>invoke('nimbus_stop'));
  async function enable(){if(!settings)await load();if(settings&&!settings.enabled)await save({enabled:true});return Boolean(settings?.enabled);}

  Object.entries(SCENES).forEach(([id,title],i)=>{const b=button('',()=>play({scene:id}));b.className='nb-scene';b.dataset.scene=id;b.setAttribute('aria-pressed','false');const image=el('i');image.setAttribute('aria-hidden','true');image.style.backgroundPosition=`${i%5*25}% ${Math.floor(i/5)*100/3}%`;b.append(image,el('span',title));$('nb-scenes').append(b);});

  const clock=m=>m==null?'':String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
  const minutes=v=>{const [h,m]=v.split(':').map(Number);return h*60+m;};
  function fill(){
    if(!settings)return;
    for(const n of view.querySelectorAll('[data-set]')){if(n===document.activeElement&&n.type!=='checkbox')continue;const v=settings[n.dataset.set];if(n.type==='checkbox')n.checked=v;else n.value=n.dataset.scale?Math.round(v*n.dataset.scale):v;}
    for(const n of view.querySelectorAll('[data-layer]'))if(n!==document.activeElement)n.value=Math.round(settings.layers[n.dataset.layer]*100);
    for(const n of view.querySelectorAll('[data-out]'))$(n.dataset.out).textContent=n.value+' %';
    if(![$('nb-quiet-from'),$('nb-quiet-to')].includes(document.activeElement)){$('nb-quiet-from').value=clock(settings.quiet_hours?.[0]);$('nb-quiet-to').value=clock(settings.quiet_hours?.[1]);}
    if($('nb-apps')!==document.activeElement)$('nb-apps').value=settings.quiet_apps.join(', ');
    view.querySelector('[data-set=interval_minutes]').disabled=settings.mode!=='periodic';
    $('nb-presets').replaceChildren(...settings.presets.map(p=>{const row=el('div');row.append(el('span',p.name),button('Probar',()=>play({scene:'custom',layers:p.layers,intensity:p.intensity}),'Probar '+p.name),button('Editar',()=>save({layers:p.layers,intensity:p.intensity}),'Cargar '+p.name+' en el estudio'),button('Eliminar',()=>save(s=>({presets:s.presets.filter(x=>x.name!==p.name)})),'Eliminar '+p.name));return row;}));
    $('nb-history').textContent=settings.history_opt_in?(history.length?history.length+' lecturas desde '+new Date(history[0].at_utc*1000).toLocaleString():'Todavía no hay lecturas.'):'No se guarda nada.';
    $('nb-history-export').disabled=$('nb-history-clear').disabled=!history.length;
  }
  const round=v=>v==null?null:Math.round(v);
  function describe(){
    const w=status.weather,place=settings?.location;
    if(!place)return 'Elige tu ciudad para que Atmósfera siga su clima.';
    const name=[place.name,place.country].filter(Boolean).join(', ');
    if(!w)return name+' · '+(status.fetching?'consultando…':status.weather_error||'sin datos todavía');
    const local=new Date(w.valid_at_utc*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',timeZone:w.timezone});
    const parts=[round(w.temperature_c)!=null?round(w.temperature_c)+' °C':null,CODES(w.weather_code),w.humidity_pct!=null?'humedad '+round(w.humidity_pct)+' %':null,w.wind_ms!=null?'viento '+Math.round(w.wind_ms*3.6)+' km/h':null].filter(Boolean);
    return name+' · '+parts.join(' · ')+' · '+(status.weather_stale?'dato antiguo, de las '+local+'; no se usa':'dato de las '+local+' (hora local)')+(status.weather_error?' · '+status.weather_error:'');
  }
  function paint(){
    const active=['preparing','playing','recovering'].includes(status.state),on=Boolean(settings?.enabled);
    $('nb-state').textContent=(STATES[status.state]||status.state)+(active&&status.scene?' · '+SCENES[status.scene]:'');
    const next=status.next_in_s;
    $('nb-reason').textContent=status.error||(active?'':[status.reason,on&&status.state==='idle'&&settings.mode==='periodic'&&next!=null?(settings.location?'próxima en '+Math.max(1,Math.round(next/60))+' min':'elige una ciudad para que aparezca sola'):null].filter(Boolean).join(' · '));
    $('nb-stop').disabled=!active&&status.state!=='pending'&&status.state!=='suspended';
    $('nb-auto').disabled=!on||!status.weather_scene;
    for(const b of $('nb-scenes').children){b.disabled=!on;b.setAttribute('aria-pressed',String(active&&b.dataset.scene===status.scene));}
    $('nb-try').disabled=!on;
    $('nb-weather').textContent=describe();
    const hours=(status.weather?.hourly||[]).slice(0,12),list=$('nb-hours');list.hidden=!hours.length||status.weather_stale;
    if(!list.hidden)list.replaceChildren(...hours.map(h=>{const li=el('li',new Date(h.at_utc*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',timeZone:status.weather.timezone}));li.append(el('b',h.temperature_c==null?'—':round(h.temperature_c)+'°'),el('span',CODES(h.weather_code)+(h.precipitation_probability?' '+round(h.precipitation_probability)+' %':'')));return li;}));
    $('nb-credit').textContent=(status.attribution||'')+(status.weather?' La hora es un pronóstico, no una observación. Atmósfera no emite alertas oficiales.':'');
    const s=status.stats;if(s)$('nb-stats').textContent=`${s.adapter} · calidad ${s.tier} · intervalo entre fotogramas ${s.p50_ms.toFixed(1)} / ${s.p95_ms.toFixed(1)} / ${s.p99_ms.toFixed(1)} ms (mediana, p95, p99) · GPU ${s.gpu_ms.toFixed(1)} ms · CPU ${s.cpu_ms.toFixed(1)} ms · ${s.memory_mib} MB de texturas · refracción ${s.refraction?'real':'simulada'}`;
  }

  view.addEventListener('change',e=>{const n=e.target,key=n.dataset?.set;
    if(key){const v=n.type==='checkbox'?n.checked:n.tagName==='SELECT'?n.value:n.dataset.scale?Number(n.value)/n.dataset.scale:Number(n.value);void save({[key]:v});}
    else if(n.dataset?.layer)void save(s=>({layers:{...s.layers,[n.dataset.layer]:Number(n.value)/100}}));
    else if(n.id==='nb-quiet-from'||n.id==='nb-quiet-to'){const a=$('nb-quiet-from').value,b=$('nb-quiet-to').value;if(a&&b)void save({quiet_hours:[minutes(a),minutes(b)]});else if(!a&&!b)void save({quiet_hours:null});}
    else if(n.id==='nb-apps')void save({quiet_apps:[...new Set(n.value.split(',').map(v=>v.trim()).filter(Boolean))]});
  });
  view.addEventListener('input',e=>{if(e.target.dataset?.out)$(e.target.dataset.out).textContent=e.target.value+' %';});
  $('nb-stop').onclick=()=>void stop();$('nb-auto').onclick=()=>void play({});$('nb-try').onclick=()=>void saving.then(()=>play({scene:'custom'}));
  $('nb-place-form').onsubmit=e=>{e.preventDefault();void run(async()=>{const list=$('nb-places');list.replaceChildren(el('p','Buscando…'));let found=[];try{found=await invoke('nimbus_places',{query:$('nb-place').value});}catch(x){list.replaceChildren();throw x;}
    list.replaceChildren(...(found.length?found.map(p=>{const row=el('div');row.append(el('span',[p.name,p.region,p.country].filter(Boolean).join(', ')),button('Elegir',async()=>{await save({location:{name:p.name,country:p.country,lat:Math.round(p.lat*100)/100,lon:Math.round(p.lon*100)/100,timezone:p.timezone}});list.replaceChildren();$('nb-place').value='';await invoke('nimbus_refresh');},'Elegir '+p.name+', '+p.country));return row;}):[el('p','Sin resultados. Prueba con otra escritura.')]));});};
  const download=(name,data)=>{const a=el('a'),url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);};
  $('nb-preset-save').onclick=()=>{const name=$('nb-preset-name').value.trim();if(!name){error('Ponle un nombre a la mezcla.');$('nb-preset-name').focus();return;}void save(s=>({presets:[...s.presets.filter(p=>p.name!==name),{name,layers:s.layers,intensity:s.intensity}]})).then(()=>{$('nb-preset-name').value='';});};
  $('nb-export').onclick=()=>{if(settings)download('axx-atmosfera-mezclas.json',{format:'axx-atmosphere-presets',version:1,presets:settings.presets});};
  $('nb-import').onclick=()=>$('nb-import-file').click();
  $('nb-import-file').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)void run(async()=>{if(file.size>65536)throw Error('El archivo es demasiado grande.');let data;try{data=JSON.parse(await file.text());}catch{throw Error('El archivo no es JSON válido.');}
    if(data?.format!=='axx-atmosphere-presets'||data.version!==1||!Array.isArray(data.presets))throw Error('No es un archivo de mezclas de Atmósfera.');
    /* Only known fields travel; ranges and names are validated by the native service. */
    const incoming=data.presets.map(p=>({name:String(p?.name??''),intensity:Number(p?.intensity),layers:Object.fromEntries(Object.keys(LAYERS).map(k=>[k,Number(p?.layers?.[k])]))}));
    if(incoming.some(p=>![p.intensity,...Object.values(p.layers)].every(Number.isFinite)))throw Error('El archivo contiene valores que no son números.');
    await save(s=>({presets:[...s.presets.filter(p=>!incoming.some(i=>i.name===p.name)),...incoming]}));});};
  $('nb-history-export').onclick=()=>download('axx-atmosfera-historial.json',history);
  $('nb-history-clear').onclick=()=>void run(async()=>{if(!window.confirm('¿Borrar el historial del clima guardado en este equipo?'))return;await invoke('nimbus_clear_history');history=[];fill();});

  /* Optional ambience: filtered noise, created only while an audible scene plays. */
  let audio=null;
  function sound(){
    const look={rain:[.5,.12],storm:[.8,.35],drizzle:[.22,.05],sunshower:[.4,.08],goldstorm:[.65,.28],midrain:[.5,.1],wind:[0,.5],snow:[0,.12],dust:[0,.4],vortex:[0,.6],ocean:[0,.4],fog:[0,.06],custom:[settings?.layers.rain*.6,settings?.layers.wind*.4]}[status.scene];
    const want=settings?.audio&&status.state==='playing'&&look&&!$('sound-all-muted')?.checked;
    if(!want){if(audio){const old=audio;audio=null;old.gain.gain.setTargetAtTime(0,old.context.currentTime,.25);setTimeout(()=>void old.context.close(),1200);}return;}
    if(audio?.scene===status.scene)return;
    if(audio){void audio.context.close();audio=null;}
    try{
      const context=new AudioContext(),gain=context.createGain(),noise=context.createBuffer(2,context.sampleRate*4,context.sampleRate);
      for(let c=0;c<2;c++){const d=noise.getChannelData(c);for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;}
      const layer=(type,frequency,q,level)=>{if(!(level>0))return null;const s=context.createBufferSource(),f=context.createBiquadFilter(),g=context.createGain();s.buffer=noise;s.loop=true;f.type=type;f.frequency.value=frequency;f.Q.value=q;g.gain.value=level;s.connect(f).connect(g).connect(gain);s.start(0,Math.random()*4);return g;};
      layer('highpass',2600,.3,look[0]*.09);layer('bandpass',900,.4,look[0]*.10);const wind=layer('lowpass',260,.8,look[1]*.5);
      if(wind){const o=context.createOscillator(),depth=context.createGain();o.frequency.value=.13;depth.gain.value=look[1]*.22;o.connect(depth).connect(wind.gain);o.start();}
      gain.gain.value=0;gain.gain.setTargetAtTime(.5,context.currentTime,1.1);gain.connect(context.destination);
      audio={context,gain,scene:status.scene};void context.resume();
    }catch{audio=null;}
  }
  let spoken=0;
  function narrate(){
    const w=status.weather;if(!settings?.voice||status.state!=='playing'||!['schedule','change'].includes(status.source)||spoken===status.generation||!w||status.weather_stale)return;
    spoken=status.generation;if(A.companion.speaking||A.nativeVoice?.activeCapture)return;
    A.companion.read(`En ${settings.location?.name||'tu ciudad'}: ${CODES(w.weather_code)}${w.temperature_c==null?'':', '+round(w.temperature_c)+' grados'}.`);
  }

  const load=()=>run(async()=>adopt(await invoke('nimbus_get')));
  A.FEATURES.push({id:'atmosphere',family:'settings',title:'Atmósfera',description:'Lluvia, nieve, nubes y cielo sobre tu escritorio, con tu clima real si quieres.',view:'nimbus',availability:'WINDOWS'});
  const previousOpen=A.companion.openFeature.bind(A.companion);A.companion.openFeature=id=>{const result=previousOpen(id);if(id==='atmosphere'){$('panel-title').textContent='Atmósfera';if(!A.designLabPreview)void load().then(()=>{if(settings?.location)void invoke('nimbus_refresh');});}return result;};
  const open=()=>A.flow.select('atmosphere');
  const names=Object.entries(SCENES).map(([id,t])=>[A.plain(t),id]);
  const prior=A.companion.externalCommand;A.companion.externalCommand=raw=>{
    const text=A.plain(raw).trim();
    if(/^(?:deten|quita|para|apaga|cierra) (?:la )?atmosfera$/.test(text))return async()=>{await stop();return 'Atmósfera detenida.';};
    if(/^(?:abre|abrir|muestra)?\s*(?:la )?atmosfera$/.test(text))return async()=>{open();return 'Atmósfera abierta.';};
    const m=text.match(/^(?:pon |muestra |reproduce )?(?:la )?atmosfera (?:de |con )?(.+)$/),scene=m&&(['clima','clima actual','mi clima'].includes(m[1])?'auto':names.find(([n])=>n===m[1])?.[1]);
    if(scene)return async()=>{if(!settings)await load();if(!settings?.enabled)return 'Atmósfera está apagada. Actívala en su panel y vuelve a pedírmelo.';await invoke('nimbus_play',{request:scene==='auto'?{}:{scene}});return 'Atmósfera: '+(scene==='auto'?'clima actual':SCENES[scene])+'.';};
    return prior?.(raw)||null;};
  A.atmosphere={open,stop,play:async request=>await enable()?play(request):undefined,get status(){return status;},get settings(){return settings;},sceneTitle:id=>SCENES[id]||''};
  if(A.isNative?.()){void window.__TAURI__?.event?.listen('axx-nimbus',({payload})=>{status=payload;if(!view.hidden)paint();sound();narrate();});void load();}
  else{$('nb-state').textContent='No disponible aquí';$('nb-reason').textContent='Atmósfera necesita Axx Desktop en Windows.';for(const n of view.querySelectorAll('button,input,select'))n.disabled=true;}
})();
