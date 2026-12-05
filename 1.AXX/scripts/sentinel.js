/* One perception inspector over the existing chat, router and voice owners. */
(function (Axx) {
 'use strict';
 if (!Axx?.isNative() || !Axx.chatWorkspace || !Axx.companion) return;
 const $ = id => document.getElementById(id);
 const paths = {
  context:'<rect x="3" y="4" width="18" height="13" rx="3"/><path d="M8 21h8m-4-4v4M7 8v2m5-2v2m5-2v2"/>',
  window:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 9h18M7 6.5h.01m3 0h.01"/>',
  shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
  pulse:'<path d="M3 12h4l3-7 4 14 3-7h4"/>', refresh:'<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7 0 0 0 12-1"/>',
  close:'<path d="m6 6 12 12M18 6 6 18"/>',stop:'<rect x="6" y="6" width="12" height="12" rx="3"/>',arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>',
  settings:'<path d="M4 7h16M4 17h16"/><rect x="7" y="4" width="4" height="6" rx="1.5"/><rect x="13" y="14" width="4" height="6" rx="1.5"/>'
 };
 const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name]}</svg>`;
 const bar = document.createElement('section'); bar.id='sentinel-panel'; bar.setAttribute('aria-label','Contexto en vivo');
 bar.innerHTML=`<button id="slc-open" class="slc-launch" type="button" aria-controls="slc-inspector" aria-expanded="false"><span class="slc-mark">${icon('context')}</span><span class="slc-bar-copy"><strong>Live Context</strong><span id="slc-bar-source">Conecta una ventana a este chat</span></span></button>
  <span id="slc-bar-state" class="slc-state"><i></i><span>Desactivado</span></span>
  <label id="slc-use-label" class="slc-chat-toggle" hidden><input id="slc-use" type="checkbox" role="switch" disabled><span class="slc-switch" aria-hidden="true"></span><span>Usar en chat</span></label>
  <button id="slc-stop" class="slc-icon-button" type="button" aria-label="Detener Sentinel y revocar la fuente" title="Detener y revocar" hidden>${icon('stop')}</button>
  <button id="slc-settings" class="slc-icon-button" type="button" aria-label="Configurar contexto en vivo" title="Configurar">${icon('settings')}</button>`;
 const sheet=document.createElement('section');sheet.id='slc-inspector';sheet.hidden=true;
 sheet.setAttribute('role','dialog');sheet.setAttribute('aria-modal','false');sheet.setAttribute('aria-labelledby','slc-title');
 sheet.innerHTML=`<header class="slc-heading"><div><p class="slc-eyebrow">AXX · SENTINEL</p><h2 id="slc-title">Contexto en vivo</h2><p>Elige qué observa AXX y qué puede compartir.</p></div><button id="slc-close" class="slc-icon-button" type="button" aria-label="Volver al chat">${icon('close')}</button></header>
  <nav class="slc-tabs" role="tablist" aria-label="Configuración de Sentinel">${[['source','window','Fuente'],['permissions','shield','Permisos'],['evidence','pulse','Evidencia']].map(([key,glyph,label],i)=>`<button id="slc-tab-${key}" type="button" role="tab" aria-controls="slc-${key}-page" aria-selected="${i===0}" tabindex="${i===0?0:-1}">${icon(glyph)}${label}</button>`).join('')}</nav>
  <div class="slc-body">
   <section id="slc-source-page" class="slc-page" role="tabpanel" aria-labelledby="slc-tab-source">
    <div class="slc-intro"><h3>Una fuente precisa.</h3><p>AXX lee únicamente la ventana que autorices.</p></div>
    <div class="slc-source-preview"><span class="slc-source-icon">${icon('window')}</span><div><strong id="slc-source-name">Selecciona una ventana</strong><span>Acceso limitado a esta aplicación</span></div><span class="slc-local-tag">Local</span></div>
    <label class="slc-field" for="slc-window">Ventana</label><div class="slc-picker"><select id="slc-window" aria-label="Ventana autorizada"><option value="">Elige una ventana…</option></select><button id="slc-refresh" type="button" class="slc-icon-button" aria-label="Actualizar ventanas" title="Actualizar ventanas">${icon('refresh')}</button></div>
    <label class="slc-field" for="slc-mode">Cuándo observar</label><select id="slc-mode"><option value="ON_DEMAND">Al preguntar</option><option value="ADAPTIVE">Adaptativo</option><option value="FOCUSED">Enfocado</option><option value="LIVE_GUIDANCE">Guía activa</option></select>
    <p id="slc-cadence-help" class="slc-caption">Prepara una observación nueva con cada consulta.</p>
    <details id="slc-engine-field" class="slc-technical" hidden><summary>Motor de accesibilidad</summary><select id="slc-observer" aria-label="Motor de accesibilidad"><option value="native">Windows UI Automation</option><option value="cua">CUA Driver 0.70.2 · solo lectura</option></select></details>
    <div class="slc-note">${icon('shield')}<span>La autorización dura 15 minutos. Puedes revocarla en cualquier momento.</span></div>
   </section>
   <section id="slc-permissions-page" class="slc-page" role="tabpanel" aria-labelledby="slc-tab-permissions" hidden>
    <div class="slc-intro"><h3>El control sigue siendo tuyo.</h3><p>Cada permiso tiene un alcance independiente.</p></div>
    <div class="slc-permission-list">
     <label class="slc-permission"><span><strong>Observar esta ventana</strong><small>Leer su contenido durante 15 minutos.</small></span><input id="slc-observe" type="checkbox" role="switch"><span class="slc-switch" aria-hidden="true"></span></label>
     <label class="slc-permission"><span><strong>Conservar los cambios</strong><small>Guardar metadatos. Las capturas se descartan.</small></span><input id="slc-retain" type="checkbox" role="switch"><span class="slc-switch" aria-hidden="true"></span></label>
     <label class="slc-permission"><span><strong>Compartir con el modelo</strong><small>Enviar texto observado al destinatario elegido.</small></span><input id="slc-send" type="checkbox" role="switch"><span class="slc-switch" aria-hidden="true"></span></label>
     <label class="slc-permission"><span><strong>Incluir misiones supervisadas</strong><small>Compartir también sus objetivos y requisitos pendientes.</small></span><input id="slc-missions" type="checkbox" role="switch"><span class="slc-switch" aria-hidden="true"></span></label>
    </div>
    <div id="slc-recipient-field" hidden><label class="slc-field" for="slc-destination">Proveedor y modelo autorizados</label><select id="slc-destination" aria-label="Modelo autorizado"><option value="">Elige un destinatario…</option></select><p class="slc-caption">El envío requiere también permiso para conservar metadatos. Las respuestas siguen el historial de este chat.</p></div>
    <div class="slc-note">${icon('shield')}<span>Sin acceso al mouse ni al teclado. No se comparten imágenes.</span></div>
   </section>
   <section id="slc-evidence-page" class="slc-page" role="tabpanel" aria-labelledby="slc-tab-evidence" hidden>
    <div class="slc-evidence-heading"><div><p class="slc-eyebrow">ESTADO DE LA FUENTE</p><h3 id="slc-evidence-title">Sin observaciones</h3><p id="slc-evidence">Autoriza una ventana para preparar su contexto.</p></div><span id="slc-coverage" class="slc-coverage" hidden>Completa</span></div>
    <div class="slc-metrics"><div><strong id="slc-observation-count">—</strong><span>Observaciones</span></div><div><strong id="slc-change-count">—</strong><span>Cambios detectados</span></div><div><strong id="slc-expiry">—</strong><span>Autorización restante</span></div></div>
    <div class="slc-facts"><div><span>Contenido disponible</span><strong>Texto de accesibilidad</strong></div><div><span>Imágenes</span><strong>Descartadas · no enviadas</strong></div><div><span>Ámbito</span><strong>Solo la ventana autorizada</strong></div></div>
    <button id="slc-observe-now" class="slc-secondary" type="button" hidden>${icon('refresh')}Observar ahora</button>
    <details class="slc-technical"><summary>Detalles técnicos</summary><dl><dt>Observación</dt><dd id="slc-observation-id">Sin evidencia</dd><dt>Evento</dt><dd id="slc-event-id">Sin evento</dd><dt>Fuente</dt><dd>Windows UI Automation</dd><dt>Última respuesta</dt><dd id="slc-answer-source">Aún no se ha usado una observación</dd></dl></details>
   </section>
   <p id="slc-status" class="slc-availability" role="status" aria-live="polite">Comprobando disponibilidad…</p><p id="slc-error" class="slc-error" role="alert" hidden></p>
  </div>
  <footer class="slc-footer"><p id="slc-footer-hint">Solo para esta conversación</p><button id="slc-next" class="slc-primary" type="button">Revisar permisos ${icon('arrow')}</button><button id="slc-start" class="slc-primary" type="button" hidden>Activar Sentinel ${icon('arrow')}</button><button id="slc-stop-sheet" class="slc-revoke" type="button" hidden>Detener y revocar</button></footer>`;
 const css=document.createElement('link');css.rel='stylesheet';css.href='scripts/sentinel.css';document.head.append(css);
 $('chat-form').before(bar);$('cw-main').append(sheet);
 let windows=[],destinations=[],grant=null,owner=null,busy=false,enabled=false,revision=0,tab='source',returnFocus=null,lastAnswer=null;
 const states={READY:'Lista',OBSERVING:'Observando',DEGRADED:'Parcial',PAUSED:'En pausa',STALE:'Sin actualizar'};
 const api=(action,body)=>Axx.backendRequest(body===undefined?'GET':'POST','/axx-api/agents/v1/sentinel/'+action,body);
 const put=(id,text)=>{$(id).textContent=text;};
 const error=e=>{put('slc-error',e.message||String(e));$('slc-error').hidden=false;};
 const consentReset=()=>{for(const id of ['observe','retain','send','missions','use'])$('slc-'+id).checked=false;};
 const run=fn=>async()=>{if(busy)return;busy=true;$('slc-error').hidden=true;render();try{await fn();}catch(e){error(e);}finally{busy=false;render();}};
 function selectTab(name,focus=false){
  tab=name;
  for(const key of ['source','permissions','evidence']){const selected=key===tab,button=$('slc-tab-'+key);button.setAttribute('aria-selected',String(selected));button.tabIndex=selected?0:-1;$('slc-'+key+'-page').hidden=!selected;}
  if(focus)$('slc-tab-'+tab).focus();render();
 }
 async function open(name=grant?.active?'evidence':'source'){
  if(sheet.hidden)returnFocus=document.activeElement;
  sheet.hidden=false;$('slc-open').setAttribute('aria-expanded','true');selectTab(name);$('slc-close').focus({preventScroll:true});
  try{await capabilities();}catch(e){error(e);}
 }
 function close(){sheet.hidden=true;$('slc-open').setAttribute('aria-expanded','false');if(returnFocus?.isConnected&&!returnFocus.disabled)returnFocus.focus({preventScroll:true});}
 function render(){
  const active=grant?.active===true,evidence=grant?.evidence,row=windows[$('slc-window').value];
  const name=row?.title||(active?'Ventana autorizada':'Selecciona una ventana');
  bar.dataset.state=active?grant.state:'OFF';put('slc-bar-source',active?name:'Conecta una ventana a este chat');$('slc-bar-source').title=active?name:'';
  $('slc-bar-state').lastElementChild.textContent=active?states[grant.state]||'En espera':'Desactivado';put('slc-source-name',name);$('slc-source-name').title=name;
  for(const id of ['window','mode','observer','observe','retain','send','missions','destination','refresh'])$('slc-'+id).disabled=busy||active||!enabled;
  if(active){$('slc-observe').checked=true;$('slc-retain').checked=grant.retain;$('slc-send').checked=grant.send_to_provider;$('slc-missions').checked=grant.send_mission_context===true;}
  if(!$('slc-send').checked){$('slc-missions').checked=false;$('slc-missions').disabled=true;}
  $('slc-recipient-field').hidden=!$('slc-send').checked;$('slc-use-label').hidden=!active||!grant.send_to_provider;
  $('slc-use').disabled=!active||!grant.send_to_provider||['PAUSED','STALE'].includes(grant.state);if($('slc-use').disabled)$('slc-use').checked=false;
  $('slc-stop').hidden=$('slc-stop-sheet').hidden=!active;$('slc-stop').disabled=$('slc-stop-sheet').disabled=false;
  $('slc-observe-now').hidden=!active;$('slc-observe-now').disabled=busy;
  $('slc-next').hidden=active||tab!=='source';$('slc-next').disabled=busy||!enabled||!row;$('slc-start').hidden=active||tab!=='permissions';
  const recipient=destinations[$('slc-destination').value],permitted=$('slc-observe').checked&&(!$('slc-send').checked||($('slc-retain').checked&&recipient));
  $('slc-start').disabled=busy||!enabled||!row||!permitted||!Axx.chatWorkspace.active?.id;
  put('slc-footer-hint',active?'Puedes detener la observación cuando quieras.':!row?'Selecciona una ventana para continuar.':'Solo para esta conversación');
  put('slc-cadence-help',{ON_DEMAND:'Prepara una observación nueva con cada consulta.',ADAPTIVE:'Ajusta las pausas según los cambios: de 2 a 8 segundos.',FOCUSED:'Observación continua con pausas mínimas de 2 segundos.',LIVE_GUIDANCE:'Observación continua con pausas mínimas de 1 segundo.'}[$('slc-mode').value]);
  $('slc-status').hidden=enabled;if(!enabled)put('slc-status','Sentinel todavía no está habilitado en esta instalación. No hay ninguna ventana observada.');
  put('slc-evidence-title',active?states[grant.state]||'En espera':'Sin observaciones');
  put('slc-evidence',evidence?`Actualizado hace ${(evidence.age_ms/1000).toFixed(1)} s · texto de la ventana autorizada`:active?'Esperando una observación vigente de la fuente.':'Autoriza una ventana para preparar su contexto.');
  $('slc-coverage').hidden=!evidence;put('slc-coverage',evidence?.truncated?'Parcial':'Completa');
  put('slc-observation-count',active?String(grant.observation_count):'—');put('slc-change-count',active?String(grant.change_count):'—');
  const seconds=active?grant.expires_in:0;put('slc-expiry',active?`${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`:'—');
  put('slc-observation-id',evidence?.observation_id||'Sin evidencia');put('slc-event-id',evidence?.event_id||'Sin cambio nuevo registrado');put('slc-answer-source',lastAnswer?lastAnswer.observation_id:'Aún no se ha usado una observación');
  if(grant?.error){put('slc-error','La ventana no está disponible. Vuelve a abrirla y observa de nuevo.');$('slc-error').hidden=false;}
 }
 async function capabilities(){
  const result=await api('capabilities');enabled=result.enabled;
  $('slc-engine-field').hidden=!(result.cua?.available&&result.cua?.enabled);
  if($('slc-engine-field').hidden)$('slc-observer').value='native';
  const previous=destinations[$('slc-destination').value];destinations=result.destinations.filter(row=>row.available);
  $('slc-destination').replaceChildren(new Option('Elige un destinatario…',''));destinations.forEach((row,i)=>$('slc-destination').add(new Option(`${row.provider_name} · ${row.model}`,String(i))));
  const recipient=grant?.destination||previous,index=destinations.findIndex(row=>row.provider_name===recipient?.provider_name&&row.model===recipient?.model);if(index>=0)$('slc-destination').value=String(index);render();
 }
 async function refresh(){
  const result=await api('targets');if(!Array.isArray(result.windows))throw Error('No se confirmó la lista de ventanas.');
  const previous=windows[$('slc-window').value];windows=result.windows;$('slc-window').replaceChildren(new Option('Elige una ventana…',''));
  windows.forEach((row,i)=>$('slc-window').add(new Option(row.title||`Ventana ${row.pid}`,String(i))));
  const index=windows.findIndex(row=>row.window_id===previous?.window_id&&row.pid===previous?.pid);if(index>=0)$('slc-window').value=String(index);
 }
 async function stop(){
  const previous=grant,cid=owner;++revision;$('slc-use').checked=false;if(!previous||!cid)return;
  const result=await api('stop',{conversation_id:cid,grant_id:previous.grant_id});if(result.active!==false)throw Error('No se confirmó la revocación.');
  if(grant===previous){grant=null;owner=null;consentReset();$('slc-error').hidden=true;render();}
 }
 async function start(){
  const currentRevision=++revision,cid=Axx.chatWorkspace.active?.id,row=windows[$('slc-window').value],destination=destinations[$('slc-destination').value];
  if(!cid||!row||!$('slc-observe').checked)throw Error('Selecciona un chat, una ventana y su permiso de observación.');
  const result=await api('begin',{conversation_id:cid,window_id:row.window_id,pid:row.pid,mode:$('slc-mode').value,observer:$('slc-observer').value,observe:$('slc-observe').checked,retain:$('slc-retain').checked,send_to_provider:$('slc-send').checked,send_mission_context:$('slc-missions').checked,...($('slc-send').checked&&destination?{destination:{provider_name:destination.provider_name,model:destination.model}}:{})});
  grant=result;owner=cid;if(revision!==currentRevision||Axx.chatWorkspace.active?.id!==cid){await stop();return;}close();
 }
 function contextFor(cid){return grant?.active&&owner===cid&&$('slc-use').checked?{grant_id:grant.grant_id}:null;}
 function prepare(prefs,cid){
  const context=contextFor(cid);if(!context)return;
  if(prefs.provider!=='bridge'||prefs.selection_mode==='automatic_free'||prefs.model!==grant.destination.model||prefs.apiConnection!==grant.destination.provider_name)throw Error('Selecciona en Conectar IA el proveedor y modelo autorizados, en modo manual.');
  prefs.live_context=context;prefs.axx_tools=false;
 }
 function received(receipt){if(!grant||!receipt)return;lastAnswer=receipt;close();render();}
 $('slc-open').onclick=()=>{void open();};$('slc-settings').onclick=()=>{void open('source');};$('slc-close').onclick=close;
 for(const key of ['source','permissions','evidence'])$('slc-tab-'+key).onclick=()=>selectTab(key);
 sheet.querySelector('[role=tablist]').addEventListener('keydown',event=>{const keys=['source','permissions','evidence'],index=keys.indexOf(tab),next=event.key==='ArrowRight'?(index+1)%3:event.key==='ArrowLeft'?(index+2)%3:event.key==='Home'?0:event.key==='End'?2:null;if(next!==null){event.preventDefault();selectTab(keys[next],true);}});
 sheet.addEventListener('keydown',event=>{if(event.key==='Escape'){event.stopPropagation();close();}});
 $('slc-next').onclick=()=>selectTab('permissions',true);for(const id of ['window','mode','observe','retain','send','missions','destination','use'])$('slc-'+id).onchange=render;
 $('slc-refresh').onclick=run(refresh);$('slc-start').onclick=run(start);$('slc-stop').onclick=$('slc-stop-sheet').onclick=()=>{void stop().catch(error);};
 $('slc-observe-now').onclick=run(async()=>{const currentRevision=revision,cid=owner,gid=grant.grant_id,result=await api('observe',{conversation_id:cid,grant_id:gid});if(revision===currentRevision&&owner===cid)grant=result.status;});
 setInterval(async()=>{if(!grant?.active||busy)return;if(owner!==Axx.chatWorkspace.active?.id){await stop().catch(error);return;}const currentRevision=revision,cid=owner;try{const result=await api('status?conversation_id='+encodeURIComponent(cid));if(currentRevision===revision&&owner===cid){if(!result.active)consentReset();grant=result;render();}}catch(e){$('slc-use').checked=false;error(e);}},2000);
 function sourceForGuidance(window){return grant?.active&&grant.mode==='LIVE_GUIDANCE'&&owner===Axx.chatWorkspace.active?.id&&grant.window_id===window?.window_id&&grant.pid===window?.pid?{conversation_id:owner,grant_id:grant.grant_id}:null;}
 Axx.sentinel={contextFor,prepare,received,stop,open,close,sourceForGuidance,
  snapshot:()=>grant?.active?{state:grant.state,grant_id:grant.grant_id,mode:grant.mode,observation_count:grant.observation_count,evidence:grant.evidence}:null};render();void capabilities().catch(error);
})(window.Axx);
