/**
 * Renderiza todas las señales de AXX Resonance a WAV estéreo de 16 bits para
 * escucharlas sin abrir la aplicación.
 *   node 1.AXX/scripts/render-resonance-wavs.cjs [carpeta] [paleta|all]
 * Por defecto escribe en build/resonance-wavs/<paleta>/<señal>.wav.
 * Solo audio sintetizado aquí; no lee micrófono, voz ni archivos del usuario.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const resonance = require('./axx-resonance.js');

function wav(left, right, sampleRate) {
  const frames = left.length, data = frames * 4, out = Buffer.alloc(44 + data);
  out.write('RIFF', 0); out.writeUInt32LE(36 + data, 4); out.write('WAVE', 8); out.write('fmt ', 12);
  out.writeUInt32LE(16, 16); out.writeUInt16LE(1, 20); out.writeUInt16LE(2, 22); out.writeUInt32LE(sampleRate, 24);
  out.writeUInt32LE(sampleRate * 4, 28); out.writeUInt16LE(4, 32); out.writeUInt16LE(16, 34); out.write('data', 36); out.writeUInt32LE(data, 40);
  for (let i = 0; i < frames; i++) {
    out.writeInt16LE(Math.round(Math.max(-1, Math.min(1, left[i])) * 32767), 44 + i * 4);
    out.writeInt16LE(Math.round(Math.max(-1, Math.min(1, right[i])) * 32767), 46 + i * 4);
  }
  return out;
}

const root = path.resolve(__dirname, '..', '..');
const target = path.resolve(process.argv[2] || path.join(root, 'build', 'resonance-wavs'));
const choice = process.argv[3] || 'all';
const palettes = choice === 'all' ? Object.keys(resonance.PALETTES) : [resonance.paletteName(choice)];
const manifest = { kind: 'AXX_RESONANCE_WAVS', sample_rate: 48000, root_hz: resonance.ROOT_HZ, files: [] };
for (const palette of palettes) {
  const dir = path.join(target, palette);
  fs.mkdirSync(dir, { recursive: true });
  for (const [name, cue] of Object.entries(resonance.CUES)) {
    const pcm = resonance.render(name, 48000, palette), file = path.join(dir, name + '.wav');
    fs.writeFileSync(file, wav(pcm.left, pcm.right, 48000));
    manifest.files.push({ palette, name, label: cue.label, channel: cue.channel || 'legacy', seconds: +(pcm.left.length / 48000).toFixed(3), file: path.relative(target, file).replace(/\\/g, '/') });
  }
}
fs.writeFileSync(path.join(target, 'manifest.json'), JSON.stringify(manifest, null, 2));
console.log(`Rendered ${manifest.files.length} WAV files to ${target}`);
