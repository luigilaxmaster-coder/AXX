/** Run via node 1.AXX/scripts/test-dictation-runtime.cjs --interruptions.
 * Real Web Audio, MediaRecorder, VAD and Axx turn handling, with synthetic input
 * and controlled ASR/command replies. No physical microphone or provider calls.
 */
const assert = require('node:assert/strict');

module.exports = async function checkLiveInterruptions(page) {
  await page.evaluate(()=>{
    window.MediaRecorder=window.browserRecorder;
    window.fixtureEcho=true;
    window.sentTurns=[];window.abortTimes=[];
    Axx.chatWorkspace={ready:true,active:{id:'voice-a'}};
    const c=Axx.companion;
    c.brain.connected=true;c.data.prefs.mutedAll=false;
    c.send=async (text,meta)=>{
      sentTurns.push({text,source:meta.source});
      const controller=c.pending=new AbortController();
      await new Promise(resolve=>{
        window.finishRequest=resolve;
        controller.signal.addEventListener('abort',()=>{
          abortTimes.push(performance.now()-window.asrReleasedAt);
          resolve();
        },{once:true});
      });
      if(c.pending===controller)c.pending=null;
    };
    Axx.liveConversation.show();
    document.querySelector('#chat-live details').open=true;
    window.beginTurn=()=>{
      const s=Axx.symbiosis;
      s.liveActive=true;s.use='live';s.liveText='Explica esta tabla';
      void s.sendLive();
    };
    window.recognize=text=>{
      const release=window.releaseTranscript;
      window.releaseTranscript=null;window.asrReleasedAt=performance.now();release(text);
    };
  });
  const mode=page.getByLabel('Interrumpir esta sesión');
  assert.equal(await mode.inputValue(),'manual');
  await page.evaluate(()=>beginTurn());
  await page.waitForTimeout(260);
  assert.equal(await page.evaluate(()=>micRequests),0,'No simultaneous capture by default');
  await page.evaluate(()=>{window.fixtureInput='quiet-voice';});
  await mode.selectOption('voice');
  const waitAsr=()=>page.waitForFunction(()=>typeof window.releaseTranscript==='function');
  await waitAsr();
  assert.match(await page.evaluate(()=>pendingAsrId),/^barge-/);
  await page.evaluate(()=>recognize('Para comprar un billete…'));
  await waitAsr();
  assert.deepEqual(await page.evaluate(()=>[sentTurns.length,abortTimes.length]),[1,0]);
  await page.evaluate(()=>recognize('Axx, corrige el idioma a inglés.'));
  await page.waitForFunction(()=>sentTurns.length===2);
  assert.deepEqual(await page.evaluate(()=>sentTurns[1]),{text:'corrige el idioma a inglés.',source:'voice'});
  assert.equal(await page.evaluate(()=>abortTimes.length),1);
  await waitAsr();
  await page.evaluate(()=>recognize('¡Axx, para!'));
  await page.waitForFunction(()=>!Axx.symbiosis.liveBusy);
  assert.deepEqual(await page.evaluate(()=>[sentTurns.length,abortTimes.length,Axx.liveConversation.active,Axx.nativeVoice.activeCapture]),[2,2,false,null]);
  assert.equal(await mode.inputValue(),'manual');

  // A late final transcript after revocation cannot stop or edit the answer.
  await page.evaluate(()=>beginTurn());await mode.selectOption('voice');await waitAsr();
  await mode.selectOption('manual');
  await page.waitForFunction(()=>window.cancelAsrId===window.pendingAsrId);
  await page.evaluate(()=>recognize('Axx, corrige la fecha.'));
  await page.waitForTimeout(300);
  assert.deepEqual(await page.evaluate(()=>[sentTurns.length,abortTimes.length,Axx.nativeVoice.activeCapture]),[3,2,null]);

  // Simultaneous monitoring is unavailable unless the track reports echo cancellation.
  await page.evaluate(()=>{window.fixtureEcho=false;});await mode.selectOption('voice');
  await page.waitForFunction(()=>document.getElementById('chat-live-interrupt-mode').value==='manual');
  assert.match(await page.locator('#chat-live-status').textContent(),/eco/);
  assert.equal(await page.evaluate(()=>fixtureTracks.every(t=>t.readyState==='ended')),true);

  // Bind command cancellation to this conversation and the observed operation.
  await page.evaluate(()=>{
    const lib=Axx.commandLibrary;
    lib.dispatchOrigin='voice-a';lib.busy=true;
    lib.operation=lib.lastOperation={operation_id:'unrelated',conversation_id:'voice-b',state:'running'};
    Axx.liveConversation.stop();
  });
  assert.equal(await page.evaluate(()=>window.cancelCommandId),undefined);
  await page.waitForFunction(()=>!Axx.symbiosis.liveBusy);
  await page.evaluate(()=>{
    const lib=Axx.commandLibrary;
    lib.operation=null;lib.busy=false;
    window.fixtureEcho=true;window.fixtureOperationState='running';
    beginTurn();
    lib.dispatchOrigin='voice-a';lib.busy=true;
    lib.operation=lib.lastOperation={operation_id:'command-a',conversation_id:'voice-a',state:'running'};
  });
  await mode.selectOption('voice');await waitAsr();
  await page.evaluate(()=>recognize('Axx, corrige el destino.'));
  await page.waitForFunction(()=>window.cancelCommandId==='command-a');
  await page.waitForFunction(()=>document.getElementById('chat-live-status').textContent.includes('Revisa la tarea anterior'));
  assert.deepEqual(await page.evaluate(()=>[sentTurns.length,requests.includes('/axx-api/actions/cancel'),Axx.liveConversation.active]),[4,false,false]);
  const latency=await page.evaluate(()=>abortTimes.slice(0,2));
  console.log('PASS live interruption, scoped cancellation, revocation, echo fallback and unresolved action. Browser ms from ASR fixture release to AbortSignal:', latency);
};
