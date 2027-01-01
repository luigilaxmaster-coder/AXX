/* AXX LIVE PCM worklet: device-rate mono capture -> mono 16 kHz, 20 ms Int16 frames.
 * Capture runs on the audio thread; nothing is routed to speakers. */
class AxxPcmWorklet extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this.targetRate = opts.targetRate || 16000;
    this.frameSamples = Math.round(this.targetRate * (opts.frameMs || 20) / 1000);
    this.step = sampleRate / this.targetRate;
    this.src = [];
    this.srcBase = 0;
    this.nextOut = 0;
    this.out = [];
    this.seq = 0;
    this.prebuffer = [];
    this.started = false;
  }

  flushFrame() {
    const samples = this.out.splice(0, this.frameSamples);
    if (samples.length < this.frameSamples) return;
    const pcm = new Int16Array(this.frameSamples);
    let sum = 0;
    for (let i = 0; i < samples.length; i++) {
      const v = Math.max(-1, Math.min(1, samples[i]));
      pcm[i] = Math.round(v * 32767);
      sum += v * v;
    }
    const rms = Math.sqrt(sum / samples.length);
    this.port.postMessage({
      type: 'frame', seq: this.seq++, pcm: pcm.buffer, rms,
      sampleRate: this.targetRate, deviceRate: sampleRate,
      monoMs: currentTime * 1000, quantum: this.frameSamples
    }, [pcm.buffer]);
  }

  process(inputs) {
    const input = inputs[0] && inputs[0][0];
    if (!input || !input.length) return true;
    const endAbs = this.srcBase + this.src.length;
    for (let i = 0; i < input.length; i++) this.src.push(input[i]);
    const totalEnd = this.srcBase + this.src.length;
    // Produce while at least two source samples are available for interpolation.
    while (this.out.length < this.frameSamples * 2) {
      const i0 = Math.floor(this.nextOut);
      const i1 = i0 + 1;
      if (i1 >= totalEnd) break;
      const a = this.src[i0 - this.srcBase];
      const b = this.src[i1 - this.srcBase];
      const frac = this.nextOut - i0;
      this.out.push(a + (b - a) * frac);
      this.nextOut += this.step;
    }
    while (this.out.length >= this.frameSamples) this.flushFrame();
    // Keep only source samples still needed; bound memory even under stalls.
    const keepFrom = Math.max(this.srcBase, Math.floor(this.nextOut));
    const drop = Math.min(this.src.length, keepFrom - this.srcBase);
    if (drop > 0) {
      this.src.splice(0, drop);
      this.srcBase += drop;
    }
    if (this.src.length > 8192) {
      const extra = this.src.length - 4096;
      this.src.splice(0, extra);
      this.srcBase += extra;
    }
    return true;
  }
}
registerProcessor('axx-pcm-worklet', AxxPcmWorklet);
