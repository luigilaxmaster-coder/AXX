const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const elements = new Map(), calls = []; let interval, processor, micStarts = 0, micStops = 0;
  class Element {
    constructor() { this.disabled = false; this.hidden = false; this.textContent = ''; }
    set innerHTML(value) { for (const match of value.matchAll(/id="([^"]+)"/g)) elements.set(match[1], new Element()); }
    append() {}
  }
  for (const id of ['view-settings', 'speech-indicator', 'speech-status']) elements.set(id, new Element());
  const document = {hidden: false, createElement: () => new Element(), getElementById: id => elements.get(id), body: new Element()};
  const remote = {session_id: 'a'.repeat(32), device_id: 'phone', direction: 'pc_to_phone', state: 'requested'};
  const voice = {activeCapture: null, acquireCapture(owner) { if (this.activeCapture) return false; this.activeCapture = owner; return true; }};
  const Axx = {isNative: () => true, companion: {}, nativeVoice: voice, backendRequest: async (method, route, body) => {
    calls.push({method, route, body});
    if (route === '/axx-api/mobile/status') return {devices: [{device_id: 'phone', name: 'Teléfono', revoked: false}]};
    if (route.endsWith('/status')) return {...remote};
    if (route.endsWith('/approve')) { remote.state = 'approved'; return {...remote}; }
    if (route.endsWith('/heartbeat')) return {...remote};
    if (route.endsWith('/audio')) return {accepted: true};
    if (route.endsWith('/speech/transcribe')) return {text: 'Texto local'};
    if (route.endsWith('/ambient/transcript')) return {sequence: 0};
    if (route.endsWith('/stop')) { remote.state = 'stopped'; return {...remote}; }
    throw Error('Unexpected route ' + route);
  }};
  class AudioContext {
    constructor() { this.sampleRate = 16000; }
    async resume() {} async close() {}
    createMediaStreamSource() { return {connect() {}, disconnect() {}}; }
    createScriptProcessor() { processor = {connect() {}, disconnect() {}, onaudioprocess: null}; return processor; }
  }
  const window = {Axx, addEventListener() {}};
  const navigator = {mediaDevices: {async getUserMedia() { micStarts++; return {getTracks: () => [{stop: () => micStops++}]}; }}};
  const context = vm.createContext({window, document, navigator, AudioContext, Uint8Array, DataView, Math, Promise,
    setInterval: fn => { interval = fn; }, setTimeout, btoa, atob, crypto: require('node:crypto').webcrypto});
  vm.runInContext(fs.readFileSync(require('node:path').join(__dirname, 'ambient-audio.js'), 'utf8'), context);
  const settle = () => new Promise(resolve => setTimeout(resolve, 0));
  await settle();
  assert.equal(micStarts, 0, 'a request cannot start the PC microphone');
  await elements.get('ambient-pc-approve').onclick();
  assert.equal(micStarts, 0, 'PC approval alone cannot start the microphone');
  remote.state = 'active'; interval(); await settle(); await settle();
  assert.equal(micStarts, 1, 'capture starts only after both endpoints activate');
  const callback = processor.onaudioprocess;
  callback({inputBuffer: {getChannelData: () => new Float32Array(8192)}}); await settle();
  assert.equal(calls.filter(call => call.route.endsWith('/audio')).length, 1);
  for (let i = 0; i < 10; i++) { callback({inputBuffer: {getChannelData: () => new Float32Array(8192).fill(.1)}}); await settle(); }
  const asr = calls.filter(call => call.route.endsWith('/speech/transcribe'));
  assert.equal(asr.length, 1, 'speech is transcribed by the local backend in bounded segments');
  assert.equal(asr[0].body.mime, 'audio/wav');
  assert.equal(calls.filter(call => call.route.endsWith('/ambient/transcript'))[0].body.text, 'Texto local');
  const sent = calls.filter(call => call.route.endsWith('/audio')).length;
  elements.get('ambient-pc-stop').onclick(); await settle();
  assert.equal(micStops, 1);
  callback({inputBuffer: {getChannelData: () => new Float32Array(8192)}}); await settle();
  assert.equal(calls.filter(call => call.route.endsWith('/audio')).length, sent, 'late callbacks must not transmit');
  assert.equal(voice.activeCapture, null);
  const secondElements = new Map(); let secondInterval, played = 0, releaseRead, pcMicUsed = false, reads = 0;
  class SecondElement extends Element {
    set innerHTML(value) { for (const match of value.matchAll(/id="([^"]+)"/g)) secondElements.set(match[1], new SecondElement()); }
  }
  for (const id of ['view-settings', 'speech-indicator', 'speech-status']) secondElements.set(id, new SecondElement());
  const secondDocument = {hidden: false, createElement: () => new SecondElement(), getElementById: id => secondElements.get(id), body: new SecondElement()};
  const inbound = {session_id: 'b'.repeat(32), device_id: 'phone', direction: 'phone_to_pc', state: 'requested'};
  const secondAxx = {isNative: () => true, companion: {}, nativeVoice: {activeCapture: null}, backendRequest: async (method, route) => {
    if (route === '/axx-api/mobile/status') return {devices: [{device_id: 'phone', name: 'Teléfono', revoked: false}]};
    if (route.endsWith('/status') || route.endsWith('/heartbeat')) return {...inbound};
    if (route.endsWith('/approve')) { inbound.state = 'approved'; return {...inbound}; }
    if (route.endsWith('/stop')) { inbound.state = 'stopped'; return {...inbound}; }
    if (route.endsWith('/read')) {
      if (reads++ === 0) return {sequence: 0, pcm: btoa('\x00\x10')};
      return await new Promise(resolve => { releaseRead = resolve; });
    }
    throw Error('Unexpected route ' + route);
  }};
  class PlaybackContext extends AudioContext {
    constructor() { super(); this.currentTime = 0; this.destination = {}; }
    createBuffer(_, size) { return {duration: size / 16000, getChannelData: () => new Float32Array(size)}; }
    createBufferSource() { return {connect() {}, start() { played++; }}; }
  }
  const secondWindow = {Axx: secondAxx, addEventListener() {}};
  const second = vm.createContext({window: secondWindow, document: secondDocument,
    navigator: {mediaDevices: {getUserMedia() { pcMicUsed = true; throw Error('unexpected microphone'); }}},
    AudioContext: PlaybackContext, Uint8Array, DataView, Math, Promise, setInterval: fn => { secondInterval = fn; },
    setTimeout, btoa, atob, crypto: require('node:crypto').webcrypto});
  vm.runInContext(fs.readFileSync(require('node:path').join(__dirname, 'ambient-audio.js'), 'utf8'), second);
  await settle(); await secondElements.get('ambient-pc-approve').onclick();
  inbound.state = 'active'; secondInterval(); await settle(); await settle();
  assert.equal(played, 1, 'authorized phone audio reaches PC playback');
  assert.equal(pcMicUsed, false, 'phone-to-PC listening must not open the PC microphone');
  secondElements.get('ambient-pc-stop').onclick(); await settle();
  if (releaseRead) releaseRead({sequence: 1, pcm: btoa('\x00\x10')});
  await settle(); assert.equal(played, 1, 'late phone audio is discarded after stop');
  process.stdout.write('PASS: explicit PC microphone approval, transmission and stop fencing\n');
})().catch(error => { process.stderr.write(String(error.stack || error) + '\n'); process.exitCode = 1; });
