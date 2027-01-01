/* Continuous voice turns over the existing capture, chat and speech owners. */
(function(Axx){
 'use strict';if(!Axx?.isNative()||!Axx.symbiosis||Axx.liveConversation)return;
 const s=Axx.symbiosis,c=Axx.companion,$=id=>document.getElementById(id);
 let revision=0,starting=false,lastError='',turnStarted=0,firstAudio=0,turnRecognition=null;
 let pauseMs=600;try{const raw=localStorage.getItem('axx.live.pause'),saved=raw===null?NaN:Number(raw);if([0,350,450,600,700,900,1500,2500].includes(saved))pauseMs=saved;}catch{}
 // On this PC MOSS takes 1.1-1.4 s per second of voice (it stutters); the same voice in Piper takes 0.2 s.
 let fastVoice=true;try{fastVoice=localStorage.getItem('axx.live.fastVoice')!=='0';}catch{}
 let bargeInEnabled=true;try{const raw=localStorage.getItem('axx.live.bargeIn');if(raw!==null)bargeInEnabled=raw!=='0';}catch{}
 const toggle=document.createElement('button');toggle.id='chat-live-toggle';toggle.type='button';toggle.className='chat-live-launch';toggle.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 10v4m4-7v10m4-13v16m4-13v10m4-7v4"/></svg><span>Voz en vivo</span>';toggle.title='Hablar con Axx: escucha, responde y vuelve a escuchar';toggle.setAttribute('aria-label','Voz en vivo: conversar con Axx');toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-controls','chat-live');document.querySelector('#chat-form .composer-bottom > div')?.append(toggle);
 const card=document.createElement('section');card.id='chat-live';card.hidden=true;card.setAttribute('aria-label','Conversación por voz');
 card.innerHTML='<div class="chat-live-heading"><strong>Conversación por voz</strong><button id="chat-live-close" type="button" aria-label="Cerrar conversación por voz">×</button></div><p id="chat-live-status" role="status" aria-live="polite">Habla y deja una pausa. Axx responderá y volverá a escucharte.</p><div class="chat-live-controls"><button id="chat-live-start" type="button">Iniciar</button><button id="chat-live-finish" type="button" hidden>Responder ahora</button><button id="chat-live-interrupt" type="button" hidden>Interrumpir y hablar</button><button id="chat-live-stop" type="button" hidden>Terminar</button></div><small id="chat-live-metrics"></small><details><summary>Voz, ritmo y privacidad</summary><div class="chat-live-settings"><label>Voz<select id="chat-live-voice"></select></label><label>Modelo para voz<select id="chat-live-model"><option value="">Mismo del chat</option></select></label><label>Pausa para responder<select id="chat-live-pause"><option value="350">Instantánea · 0,35 s</option><option value="450">Ultra rápida · 0,45 s</option><option value="600">Ágil · 0,6 s</option><option value="700">Rápida · 0,7 s</option><option value="900">Estándar · 0,9 s</option><option value="1500">Tranquila · 1,5 s</option><option value="2500">Pausada · 2,5 s</option><option value="0">Manual · yo decido</option></select></label><label class="chat-live-check"><input id="chat-live-fast-voice" type="checkbox"> Modo tiempo real sin trabas (Piper rápido en vivo)</label><label class="chat-live-check"><input id="chat-live-barge-in" type="checkbox"> Interrumpir hablando (manos libres)</label></div><p class="chat-live-privacy">Micrófono y transcripción local. El texto y el contexto elegido van al modelo del chat. El micrófono se pausa mientras Axx responde.</p></details>';
 $('chat-workspace').append(card);
 const voiceStatus=document.createElement('p');voiceStatus.id='chat-live-voice-status';voiceStatus.className='chat-live-privacy';voiceStatus.setAttribute('role','status');card.querySelector('.chat-live-settings').after(voiceStatus);
 const style=document.createElement('style');style.textContent=`
 #chat-live{border-radius:20px;padding:20px;background:var(--surface,var(--bg));border:1px solid var(--line);box-shadow:0 12px 36px #0002}
 #chat-live .chat-live-signal{display:flex;align-items:center;gap:5px;height:40px;margin:14px 0}
 #chat-live .chat-live-signal i{width:5px;height:12px;background:var(--accent,#8ec5fc);border-radius:6px;transition:height .2s}
 #chat-live[data-phase="listening"] .chat-live-signal i:nth-child(2n){height:28px}
 #chat-live[data-phase="speaking"] .chat-live-signal i:nth-child(2n+1){height:35px}
 #chat-live[data-phase="processing"] .chat-live-signal i{height:7px;opacity:.5}
 #chat-live .chat-live-route{font-size:11px;line-height:1.5;color:var(--secondary,var(--quiet));margin:10px 0}
 #chat-live .chat-live-controls{flex-wrap:wrap;gap:8px}#chat-live-start{border-radius:24px;min-height:40px}
 `;document.head.append(style);
 const signal=document.createElement('div');signal.className='chat-live-signal';signal.setAttribute('aria-hidden','true');signal.innerHTML='<i></i><i></i><i></i><i></i><i></i><i></i><i></i>';
 $('chat-live-status').before(signal);
 const route=document.createElement('p');route.className='chat-live-route';route.id='chat-live-route';$('chat-live-metrics').after(route);
 $('chat-workspace').append(card);$('chat-live-pause').value=String(pauseMs);
 $('chat-live-fast-voice').checked=fastVoice;$('chat-live-barge-in').checked=bargeInEnabled;
 const inputMonitor=document.createElement('div');inputMonitor.className='chat-live-input';inputMonitor.innerHTML='<div><span id="chat-live-input-label">Entrada de micrófono</span><span id="chat-live-input-state">Apagado</span></div><meter id="chat-live-level" min="0" max="100" value="0" aria-label="Nivel de entrada del micrófono"></meter>';$('chat-live-status').after(inputMonitor);
 const inputSetting=document.createElement('label');inputSetting.textContent='Micrófono';const inputSelect=document.createElement('select');inputSelect.id='chat-live-microphone';inputSetting.append(inputSelect);card.querySelector('.chat-live-settings').prepend(inputSetting);
 const interruptSetting=document.createElement('label'),interruptMode=document.createElement('select');
 interruptSetting.textContent='Interrumpir esta sesión';interruptMode.id='chat-live-interrupt-mode';
 interruptMode.add(new Option('Solo con el botón','manual'));
 interruptMode.add(new Option('También con la voz','voice'));
 interruptSetting.append(interruptMode);card.querySelector('.chat-live-settings').append(interruptSetting);
 const privacy=card.querySelector('details > p:last-child');
 const defaultPrivacy=privacy.textContent;
 let turn=null,monitorTurn=null,voiceEnabled=false,rearmPending=false;
 const foreground=()=>!document.hidden&&!$('panel').hidden&&$('panel').dataset.view==='chat'&&!Axx.designLabPreview&&!c.data.prefs.mutedAll;
 const current=t=>!!t&&turn===t&&t.revision===revision&&t.chat===Axx.chatWorkspace?.active?.id;
 const replying=()=>s.liveBusy||['starting','speaking'].includes(s.reader.state);
 function setMode(enabled){
  voiceEnabled=enabled;
  interruptMode.value=enabled?'voice':'manual';
  privacy.textContent=enabled?'El micrófono sigue activo durante la respuesta. La transcripción es local. Di «Axx, para» o «Axx, corrige…». Solo la corrección y el contexto elegido pasan al chat.':defaultPrivacy;
  if(!enabled)releaseMonitor();
 }
 function releaseMonitor(){
  monitorTurn=null;
  if(Axx.nativeVoice.activeCapture?.owner===interruption)interruption.stop();
 }
 function resumeTurn(){
  if(!rearmPending)return;
  rearmPending=false;
  if(s.liveActive&&foreground()&&!replying()&&!Axx.nativeVoice.activeCapture)s.startListening('live',true);
 }
 // Only an addressed, final local transcript may interrupt. Neither ambient
 // speech nor partial hypotheses become a chat message or an approval.
 function parseInterruption(text){
  const trimmed=text.trim().replace(/[.!?¡¿]+$/u,'').trim();
  const match=/^[¡¿]?(?:oye[\s,]+)?axx[\s,.:!¡-]+(para|detente|cancela|espera|corrige|corrección)(?:[\s,.:!¡-]+(.+))?$/iu.exec(trimmed);
  if(!match)return null;
  const correct=/^(corrige|corrección)$/iu.test(match[1]);
  if(!correct&&match[2]&&!/^(?:la tarea|por favor)$/iu.test(match[2]))return null;
  return {stop:/^(para|detente|cancela)$/iu.test(match[1]),correction:correct&&match[2]?text.trim().slice(trimmed.indexOf(match[1])):''};
 }
 const interruption={
  state:'idle',
  onFinal(text){
   const owner=monitorTurn;
   if(!voiceEnabled||!current(owner)||!s.liveActive||!foreground())return;
   const intent=parseInterruption(text);
   if(!intent)return;
   if(intent.stop)stop();
   else void interrupt(intent.correction);
  },
  onEnded(){monitorTurn=null;queueMicrotask(resumeTurn);},
  onError(message){
   const owner=monitorTurn;monitorTurn=null;
   if(!current(owner))return;
   if(!/^No se reconoció una frase/.test(message)){
    setMode(false);lastError=message+' Puedes interrumpir con el botón.';
   }
   resumeTurn();render();
  }
 };
 function monitor(){
  if(!voiceEnabled||!s.liveActive||!turn?.chat||!current(turn)||!foreground()||!replying()||rearmPending||Axx.nativeVoice.activeCapture)return;
  if(Axx.dictation&&Axx.dictation.status().mode!=='off')return;
  if(!interruption.start)Axx.nativeVoice.attach(interruption,{preempt:false,maxCaptureMs:10000});
  monitorTurn=turn;
  void interruption.start(s.prefs.language);
 }
 interruptMode.onchange=()=>{
  setMode(interruptMode.value==='voice'&&foreground());lastError='';
  if(voiceEnabled)monitor();else resumeTurn();
  render();
 };
 const listen=s.startListening.bind(s);
 s.startListening=function(use,continuing){
  if(use==='live'&&continuing&&current(monitorTurn)&&voiceEnabled&&foreground()&&
     (interruption.state==='stopping'||Axx.nativeVoice.inputLevel?.owner===interruption&&Axx.nativeVoice.inputLevel.heard_speech)){
   rearmPending=true;return;
  }
  rearmPending=false;releaseMonitor();
  if(use!=='live')setMode(false);
  return listen(use,continuing);
 };
 function models(){
  const select=$('chat-live-model'),selected=c.data.prefs.voiceModel||'';
  const available=c.brain.connected&&c.data.prefs.selection_mode!=='automatic_free'?c.brain.models:[];
  select.replaceChildren(new Option('Mismo del chat',''));
  for(const model of available)select.add(new Option(model,model));
  if(selected&&!available.includes(selected)){const missing=new Option(selected+' · no disponible',selected);missing.disabled=true;select.add(missing);}
  select.value=selected;
 }
 function show(){card.hidden=false;toggle.setAttribute('aria-expanded','true');c.openChat();models();void voices();void microphones();render();}
 function stop(){
  const owned=starting||s.liveActive||s.liveBusy,previous=turn;
  const cancelTurn=current(previous),lib=Axx.commandLibrary;
  revision++;turn=null;starting=false;rearmPending=false;setMode(false);Axx.nativeVoice.bargeIn?.stop();
  let cancellation=Promise.resolve(true);
  if(owned){
   s.stopListening();
   if(s.liveBusy&&cancelTurn||c.connecting&& !previous)c.cancelRequest();
   c.stopSpeech();
   if(cancelTurn&&lib){
    const op=lib.operation||lib.lastOperation,id=lib.operation?.operation_id||lib.pendingOperationId;
    if(id&&id!==previous.prior&&op?.operation_id===id&&op.conversation_id===previous.chat&&
       (lib.dispatchOrigin===previous.chat||previous.operationId===id)){
     cancellation=lib.cancel().then(()=>lib.lastOperation?.operation_id===id&&lib.lastOperation.state==='cancelled',()=>false);
    }else if(!id&&lib.busy&&lib.dispatchOrigin===previous.chat){
     // Resolution has no operation ID yet. Invalidate its generation locally,
     // never issue a global executor cancellation for an isolated voice turn.
     void lib.cancel(false);
    }
   }
  }
  render();return cancellation;
 }
 async function start(){
  if(Axx.designLabPreview||document.hidden)return;
  show();if(starting||s.liveActive)return;
  if(!Axx.chatWorkspace?.ready){lastError='El historial todavía se está cargando.';render();return;}
  if(c.data.prefs.mutedAll){lastError='Activa el sonido antes de conversar por voz.';render();return;}
  if(c.pending||s.liveBusy){lastError='Espera a que termine la respuesta actual o pulsa Detener.';render();return;}
  turn=null;rearmPending=false;releaseMonitor();
  const id=++revision;starting=true;lastError='';render();
  try{
   if(!c.brain.connected)await c.connect();
   if(id!==revision)return;
   if(!c.brain.connected)throw Error('Conecta un modelo en IA y vuelve a iniciar.');
   models();
   if(c.data.prefs.voiceModel&&(c.data.prefs.selection_mode==='automatic_free'||!c.brain.models.includes(c.data.prefs.voiceModel)))throw Error('El modelo para voz no está disponible en esta conexión. Elige Mismo del chat o un modelo de la lista.');
   await Axx.prepareSpeechAudio?.();
   Axx.nativeVoice.prepareVoice(Axx.nativeVoice.resolveLiveVoice(s.reader.voiceURI,true));
   if(id!==revision)return;
   s.startListening('live');
  }catch(e){if(id===revision)lastError=e.message||String(e);}
  finally{if(id===revision){starting=false;render();}}
 }
 async function interrupt(correction=''){
  const chat=Axx.chatWorkspace?.active?.id,enabled=voiceEnabled,task=s.liveTask;
  const cancelled=stop(),id=revision;lastError='';starting=true;render();
  const [safe]=await Promise.all([cancelled,Promise.resolve(task).catch(()=>{})]);
  if(id!==revision)return;
  starting=false;
  if(!safe||!foreground()||!chat||chat!==Axx.chatWorkspace?.active?.id||c.pending||c.externalBusy||
     Axx.commandLibrary?.busy||Axx.commandLibrary?.operation||Axx.nativeVoice.activeCapture){
   lastError='Revisa la tarea anterior antes de continuar. No se envió otra instrucción.';render();return;
  }
  setMode(enabled);
  if(correction){
   s.liveActive=true;s.liveText=correction;await s.sendLive();
  }else await start();
 }
 async function voices(){
  try{
   await Axx.nativeVoice.refreshVoices(true);
  }catch(e){lastError=e.message||String(e);render();}
 }
 async function microphones(){
  try{
   const devices=await navigator.mediaDevices.enumerateDevices(),selected=Axx.nativeVoice.liveDeviceId||'',select=$('chat-live-microphone');
   const inputs=devices.filter(d=>d.kind==='audioinput'&&!['default','communications'].includes(d.deviceId));
   select.replaceChildren(new Option('Predeterminado de Windows',''));
   inputs.forEach((d,i)=>select.add(new Option(d.label||'Micrófono '+(i+1),d.deviceId)));
   if(selected&&!inputs.some(d=>d.deviceId===selected))select.add(new Option('Micrófono seleccionado · no disponible',selected));
   select.value=selected;
  }catch{ $('chat-live-input-state').textContent='No se pudieron consultar las entradas'; }
 }
 function render(){
  const active=s.liveActive||starting,listen=s.liveActive&&s.dictation.state==='listening',preparing=s.liveActive&&s.dictation.state==='starting',speaking=s.liveActive&&['speaking','starting'].includes(s.reader.state);
  toggle.setAttribute('aria-pressed',String(active));$('chat-live-start').hidden=active;$('chat-live-stop').hidden=!active;
  const label=active?'Voz activa':'Voz en vivo';const labelNode=toggle.querySelector('span');if(labelNode.textContent!==label)labelNode.textContent=label;
  toggle.title=active?'Terminar conversación por voz':'Iniciar conversación por voz con Axx';
  toggle.setAttribute('aria-label',active?'Terminar conversación por voz':'Voz en vivo: iniciar conversación con Axx');
  $('chat-live-finish').hidden=!listen||s.dictation.state!=='listening';$('chat-live-interrupt').hidden=!s.liveActive||listen;
  $('chat-live-voice').disabled=active;$('chat-live-pause').disabled=active;$('chat-live-microphone').disabled=active;$('chat-live-model').disabled=active;
  if(s.liveActive&&s.reader.state==='speaking'&&turnStarted&&!firstAudio)firstAudio=performance.now()-turnStarted;
  card.dataset.phase=listen?'listening':speaking?'speaking':active?'processing':'idle';
  const monitoring=Axx.nativeVoice.activeCapture?.owner===interruption;
  const hasLivePlayer=!!(s.reader.nativeStream||s.reader.nativeAudio);
  if(s.liveActive&&speaking&&hasLivePlayer&&bargeInEnabled&&!voiceEnabled&&!document.hidden&&!Axx.nativeVoice.activeCapture){
   Axx.nativeVoice.bargeIn?.start(()=>{if(s.liveActive&&['speaking','starting'].includes(s.reader.state))void interrupt();});
  }else if(Axx.nativeVoice.bargeIn?.active){
   Axx.nativeVoice.bargeIn.stop();
  }
  const hint=voiceEnabled?'Di «Axx, para» o «Axx, corrige…»':bargeInEnabled?'habla o pulsa Espacio para interrumpir':'pulsa Espacio o Interrumpir';
  $('chat-live-route').textContent=(c.data.prefs.provider==='chatgpt'?'ChatGPT + voz local de Axx':'Ollama / Modelo en tiempo real + voz local')+(fastVoice?' · Piper rápido':' · MOSS principal')+' · '+hint;
  const status=starting?'Preparando conversación…':lastError||(!s.liveActive?'Pulsa Iniciar para conversar.':preparing?'Preparando y comprobando el micrófono…':listen?'Te escucho. Habla y deja una pausa, o pulsa Responder ahora.':speaking?(s.reader.state==='starting'?'Preparando la voz…':'Axx está hablando. Puedes interrumpir.'):s.liveBusy?'Preparando la respuesta…':'Transcribiendo tu voz localmente…');
  if($('chat-live-status').textContent!==status)$('chat-live-status').textContent=status;
  const input=Axx.nativeVoice.inputLevel,level=(listen&&input?.owner===s.dictation||monitoring&&input?.owner===interruption)?input:null;
  $('chat-live-level').value=level?.rms?Math.max(0,Math.min(100,(20*Math.log10(level.rms)+60)/.6)):0;
  $('chat-live-input-label').textContent=level?.device||'Entrada de micrófono';
  $('chat-live-input-state').textContent=monitoring?(interruption.state==='stopping'?'Transcripción local':'Escucha de interrupciones'):!listen?(preparing?'Comprobando…':'Apagado'):level?.phase==='calibrating'?'Ajustando nivel…':level?.phase==='voice'?'Voz detectada':level?.phase==='noise'?'Mucho ruido de fondo':level?.heard_speech?'Esperando tu pausa…':'Habla y revisa que suba el nivel';
  inputMonitor.title=level?`RMS ${level.rms.toFixed(4)} · umbral ${level.threshold.toFixed(4)} · ruido ${level.noise_floor.toFixed(4)}`:'';
  const recognized=turnRecognition,fromVoice=recognized?.speech_end_at_ms ? firstAudio+turnStarted-recognized.speech_end_at_ms : 0;
  $('chat-live-metrics').textContent=firstAudio?(fromVoice>0?'Fin de voz → audio: '+(fromVoice/1000).toFixed(1)+' s aprox.':'Texto reconocido → audio: '+(firstAudio/1000).toFixed(1)+' s')+(recognized?' · transcripción '+(recognized.duration_ms/1000).toFixed(1)+' s':''):'Modelo: '+(c.data.prefs.voiceModel||c.data.prefs.model||'sin seleccionar');
 }
 const send=s.sendLive.bind(s);s.sendLive=function(){
  if(!s.liveActive||s.liveBusy||!s.liveText.trim())return Promise.resolve();
  turnStarted=performance.now();firstAudio=0;lastError='';
  turnRecognition=Axx.nativeVoice.lastRecognition ? {...Axx.nativeVoice.lastRecognition} : null;
  const owner=turn={revision,chat:Axx.chatWorkspace?.active?.id,prior:Axx.commandLibrary?.lastOperation?.operation_id};
  const task=send().catch(e=>{if(current(owner)){releaseMonitor();s.stopListening();lastError=e.message||String(e);}}).finally(()=>{
   const operation=Axx.commandLibrary?.operation;
   if(current(owner)&&operation?.conversation_id===owner.chat)owner.operationId=operation.operation_id;
   render();
  });s.liveTask=task;monitor();return task;
 };
 const dictError=s.dictation.onError;s.dictation.onError=message=>{if(s.liveActive)lastError=message;dictError?.(message);render();};
 const readerError=s.reader.onError;s.reader.onError=message=>{if(s.liveActive)lastError=message;readerError?.(message);render();};
 s.startLive=start;$('live-start').onclick=start;$('live-stop').onclick=stop;
 toggle.onclick=()=>{if(s.liveActive||starting){stop();}else{void start();}};
 $('chat-live-start').onclick=start;$('chat-live-stop').onclick=stop;$('chat-live-interrupt').onclick=()=>interrupt();
 $('chat-live-finish').onclick=()=>s.dictation.finish();$('chat-live-close').onclick=()=>{stop();card.hidden=true;toggle.setAttribute('aria-expanded','false');toggle.focus();};
  $('chat-live-pause').onchange=e=>{const v=parseInt(e.target.value,10);pauseMs=[0,350,450,600,700,900,1500,2500].includes(v)?v:600;try{localStorage.setItem('axx.live.pause',String(pauseMs));}catch{}};
  $('chat-live-fast-voice').onchange=e=>{fastVoice=e.target.checked;try{localStorage.setItem('axx.live.fastVoice',fastVoice?'1':'0');}catch{}if(fastVoice)Axx.nativeVoice.prepareVoice(Axx.nativeVoice.resolveLiveVoice(s.reader.voiceURI,true));render();};
  $('chat-live-barge-in').onchange=e=>{bargeInEnabled=e.target.checked;try{localStorage.setItem('axx.live.bargeIn',bargeInEnabled?'1':'0');}catch{}if(!bargeInEnabled)Axx.nativeVoice.bargeIn?.stop();render();};
  const onBargeKey=e=>{if(e.code!=='Space'||e.repeat||e.ctrlKey||e.altKey||e.metaKey||!s.liveActive||!['speaking','starting'].includes(s.reader.state))return;const tag=e.target?.tagName;if(['INPUT','TEXTAREA','SELECT','BUTTON'].includes(tag)||e.target?.isContentEditable)return;e.preventDefault();void interrupt();};
  document.addEventListener('keydown',onBargeKey);
  $('chat-live-model').onchange=e=>{const m=e.target.value;if(m&&(!c.brain.connected||c.data.prefs.selection_mode==='automatic_free'||!c.brain.models.includes(m))){lastError='Selecciona un modelo disponible en esta conexión.';models();render();return;}c.data.prefs.voiceModel=m;lastError='';c.save();render();};
 $('chat-live-microphone').onchange=e=>{Axx.nativeVoice.liveDeviceId=e.target.value;try{localStorage.setItem('axx.live.microphone',e.target.value);}catch{lastError='No se pudo guardar el micrófono seleccionado.';}render();};
 const deviceChange=()=>{void microphones();};navigator.mediaDevices?.addEventListener?.('devicechange',deviceChange);
 const poll=setInterval(()=>{
  if((s.liveActive||starting)&&(!foreground()||turn&&!current(turn)))stop();
  if(monitorTurn&&(!s.liveActive||!current(monitorTurn)||!voiceEnabled))releaseMonitor();
  if(!card.hidden){monitor();render();}
 },200);
 document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});window.addEventListener('pagehide',()=>{stop();clearInterval(poll);document.removeEventListener('keydown',onBargeKey);navigator.mediaDevices?.removeEventListener?.('devicechange',deviceChange);});
 Axx.liveConversation={start,stop,interrupt:()=>interrupt(),show,interruption,get active(){return s.liveActive;},get pauseMs(){return pauseMs;},get fastVoice(){return fastVoice;},get bargeIn(){return bargeInEnabled;},get firstAudioMs(){return firstAudio;}};
 render();
})(window.Axx);
