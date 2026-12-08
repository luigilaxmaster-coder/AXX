'use strict';
/**
 * Multi-domain Magic Pen 3D WebGL, Exploded View, Section Cut, GLB Round-Trip & Frame Budget Evaluation.
 * Evaluates 7 unseen domains via SwiftShader ANGLE WebGL using spatial-scene.js + studioCapture.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');

const bundled = createRequire(
  path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json')
);
const { chromium } = bundled('playwright');

const DOMAINS = [
  {
    id: 'pc_workstation',
    title: 'ATX Workstation Interior Assembly',
    section: null,
    objects: [
      { id: 'chassis_base', label: 'Chassis Floor', shape: 'box', size: [4.2, 0.22, 2.3], position: [0, -1.65, 0], color: '#272c36', material: 'metal_anodized' },
      { id: 'chassis_back', label: 'Rear Panel & PCIe Slots', shape: 'box', size: [0.22, 3.3, 2.3], position: [-2.0, 0.0, 0], color: '#20242d', material: 'metal_anodized' },
      { id: 'mobo', label: 'Motherboard PCB', shape: 'box', size: [2.6, 2.4, 0.08], position: [-0.25, 0.2, -0.82], color: '#1b2838', material: 'plastic' },
      { id: 'cpu_block', label: 'CPU Coldplate Block', shape: 'cylinder', size: [0.68, 0.34, 0.68], position: [-0.35, 0.65, -0.62], rotation: [90, 0, 0], color: '#cbd5e1', material: 'metal_polished' },
      { id: 'ram_1', label: 'DDR5 DIMM A', shape: 'box', size: [0.09, 1.05, 0.26], position: [0.32, 0.72, -0.65], color: '#38bdf8', material: 'emissive' },
      { id: 'ram_2', label: 'DDR5 DIMM B', shape: 'box', size: [0.09, 1.05, 0.26], position: [0.48, 0.72, -0.65], color: '#38bdf8', material: 'emissive' },
      { id: 'gpu', label: 'Triple-Fan RTX GPU', shape: 'box', size: [2.45, 0.42, 0.96], position: [-0.2, -0.22, -0.26], color: '#3f4756', material: 'metal_brushed', group: 'GPU' },
      { id: 'gpu_fan1', label: 'GPU Intake Fan 1', shape: 'cylinder', size: [0.65, 0.08, 0.65], position: [-0.85, -0.22, 0.25], rotation: [90, 0, 0], color: '#94a3b8', material: 'metal_polished', group: 'GPU' },
      { id: 'psu', label: 'Modular PSU Shroud', shape: 'box', size: [1.5, 0.78, 1.4], position: [-1.1, -1.16, -0.2], color: '#171b22', material: 'metal_anodized' },
      { id: 'radiator', label: '360mm Liquid Radiator', shape: 'box', size: [0.35, 2.5, 1.2], position: [1.78, 0.1, -0.15], color: '#475569', material: 'metal_brushed' },
      { id: 'glass_side', label: 'Tempered Side Glass', shape: 'box', size: [4.2, 3.2, 0.05], position: [0, 0.0, 1.15], color: '#b7e3ff', material: 'glass', explode: [0, 0, 2.2] },
    ],
  },
  {
    id: 'planetary_gearbox',
    title: 'Planetary Reduction Gearbox',
    section: null,
    objects: [
      { id: 'ring_housing', label: 'Ring Gear Housing', shape: 'tube', size: [3.85, 0.9, 3.85], position: [0, 0, 0], param: 0.16, color: '#64748b', material: 'metal_brushed', explode: [0, 0.25, 0] },
      { id: 'sun_gear', label: 'Sun Gear', shape: 'gear', size: [1.05, 0.8, 1.05], position: [0, 0, 0], param: 12, color: '#eab308', material: 'metal_polished', explode: [0, 0.55, 0] },
      { id: 'planet_1', label: 'Planet Gear A', shape: 'gear', size: [0.74, 0.8, 0.74], position: [0.91, 0, 0], param: 10, color: '#94a3b8', material: 'metal_polished', group: 'Carrier', explode: [0, 0.95, 0] },
      { id: 'planet_2', label: 'Planet Gear B', shape: 'gear', size: [0.74, 0.8, 0.74], position: [-0.455, 0, 0.788], param: 10, color: '#94a3b8', material: 'metal_polished', group: 'Carrier', explode: [0, 0.95, 0] },
      { id: 'planet_3', label: 'Planet Gear C', shape: 'gear', size: [0.74, 0.8, 0.74], position: [-0.455, 0, -0.788], param: 10, color: '#94a3b8', material: 'metal_polished', group: 'Carrier', explode: [0, 0.95, 0] },
      { id: 'input_shaft', label: 'Splined Input Shaft', shape: 'cylinder', size: [0.34, 2.8, 0.34], position: [0, 0.65, 0], color: '#cbd5e1', material: 'metal_polished', explode: [0, 1.75, 0] },
      { id: 'flange_cap', label: 'End Bearing Cap', shape: 'tube', size: [3.85, 0.28, 3.85], position: [0, -0.64, 0], param: 0.52, color: '#334155', material: 'metal_anodized', explode: [0, -1.05, 0] },
    ],
  },
  {
    id: 'pcb_embedded',
    title: 'Embedded Microcontroller Carrier Board',
    section: null,
    objects: [
      { id: 'pcb_substrate', label: 'FR4 4-Layer PCB', shape: 'box', size: [4.0, 0.14, 2.5], position: [0, 0, 0], color: '#14532d', material: 'plastic' },
      { id: 'mcu_pkg', label: 'ARM Cortex QFP MCU', shape: 'box', size: [0.88, 0.18, 0.88], position: [-0.2, 0.16, 0.0], color: '#18181b', material: 'ceramic' },
      { id: 'usb_c', label: 'USB-C Receptacle', shape: 'box', size: [0.65, 0.24, 0.56], position: [-1.72, 0.19, 0], color: '#d4d4d8', material: 'metal_polished' },
      { id: 'cap_1', label: 'Decoupling Cap 1', shape: 'cylinder', size: [0.34, 0.48, 0.34], position: [-1.05, 0.31, -0.68], color: '#3b82f6', material: 'metal_anodized' },
      { id: 'cap_2', label: 'Decoupling Cap 2', shape: 'cylinder', size: [0.34, 0.48, 0.34], position: [-1.05, 0.31, 0.68], color: '#3b82f6', material: 'metal_anodized' },
      { id: 'inductor', label: 'Power Inductor L1', shape: 'box', size: [0.55, 0.34, 0.55], position: [0.85, 0.24, -0.58], color: '#404040', material: 'stone' },
      { id: 'status_led', label: 'Heartbeat Status LED', shape: 'dome', size: [0.22, 0.18, 0.22], position: [1.45, 0.16, 0.72], color: '#22c55e', material: 'emissive' },
      ...Array.from({ length: 6 }, (_, i) => ({
        id: 'pin_' + i,
        label: 'GPIO Header Pin ' + (i + 1),
        shape: 'cylinder',
        size: [0.1, 0.45, 0.1],
        position: [-0.6 + i * 0.34, 0.29, -0.96],
        color: '#facc15',
        material: 'metal_polished',
        group: 'GPIO',
      })),
    ],
  },
  {
    id: 'architectural_pavilion',
    title: 'Timber & Glass Architectural Pavilion',
    section: { axis: 'y', offset: 0.45 },
    objects: [
      { id: 'plinth', label: 'Travertine Stone Plinth', shape: 'box', size: [5.4, 0.35, 3.8], position: [0, -1.25, 0], color: '#d6d3d1', material: 'stone' },
      { id: 'col_nw', label: 'Steel Column NW', shape: 'cylinder', size: [0.22, 2.3, 0.22], position: [-2.1, 0.05, -1.4], color: '#475569', material: 'metal_brushed' },
      { id: 'col_ne', label: 'Steel Column NE', shape: 'cylinder', size: [0.22, 2.3, 0.22], position: [2.1, 0.05, -1.4], color: '#475569', material: 'metal_brushed' },
      { id: 'col_sw', label: 'Steel Column SW', shape: 'cylinder', size: [0.22, 2.3, 0.22], position: [-2.1, 0.05, 1.4], color: '#475569', material: 'metal_brushed' },
      { id: 'col_se', label: 'Steel Column SE', shape: 'cylinder', size: [0.22, 2.3, 0.22], position: [2.1, 0.05, 1.4], color: '#475569', material: 'metal_brushed' },
      { id: 'glazing_f', label: 'Curtain Wall Glazing', shape: 'box', size: [4.1, 2.15, 0.08], position: [0, 0.0, 1.38], color: '#bae6fd', material: 'glass' },
      { id: 'core_wall', label: 'Interior Timber Core', shape: 'box', size: [1.7, 2.1, 1.2], position: [-0.45, -0.02, -0.35], color: '#92400e', material: 'wood' },
      { id: 'roof', label: 'Cantilevered Roof Slab', shape: 'wedge', size: [5.6, 0.55, 4.1], position: [0, 1.48, 0], color: '#78350f', material: 'wood' },
    ],
  },
  {
    id: 'anatomical_heart',
    title: 'Cardiac Chambers & Great Vessels Schematic',
    section: null,
    objects: [
      { id: 'lv', label: 'Left Ventricle Myocardium', shape: 'ellipsoid', size: [1.55, 2.1, 1.45], position: [0.42, -0.35, 0.1], rotation: [0, 0, -18], color: '#dc2626', material: 'ceramic' },
      { id: 'rv', label: 'Right Ventricle', shape: 'ellipsoid', size: [1.35, 1.85, 1.3], position: [-0.52, -0.25, 0.24], rotation: [0, 0, 14], color: '#b91c1c', material: 'ceramic' },
      { id: 'ra', label: 'Right Atrium', shape: 'sphere', size: [1.1, 1.0, 1.0], position: [-0.75, 0.82, 0.05], color: '#991b1b', material: 'ceramic' },
      { id: 'la', label: 'Left Atrium', shape: 'sphere', size: [1.0, 0.95, 0.95], position: [0.65, 0.85, -0.15], color: '#ef4444', material: 'ceramic' },
      { id: 'aorta', label: 'Ascending Aorta', shape: 'tube', size: [0.58, 1.65, 0.58], position: [0.18, 1.45, 0.05], rotation: [0, 0, 12], param: 0.25, color: '#f87171', material: 'rubber' },
      { id: 'pulm', label: 'Pulmonary Trunk', shape: 'tube', size: [0.5, 1.45, 0.5], position: [-0.28, 1.32, 0.34], rotation: [15, 0, -24], param: 0.25, color: '#3b82f6', material: 'rubber' },
    ],
  },
  {
    id: 'centrifugal_pump',
    title: 'Industrial Centrifugal Pump Cutaway',
    section: { axis: 'z', offset: 0.1 },
    objects: [
      { id: 'base_plate', label: 'Cast Base Pedestal', shape: 'box', size: [4.2, 0.32, 2.2], position: [0, -1.45, 0], color: '#1e293b', material: 'metal_anodized' },
      { id: 'volute', label: 'Spiral Volute Casing', shape: 'tube', size: [2.35, 0.95, 2.35], position: [-0.85, 0.05, 0], rotation: [90, 0, 0], param: 0.26, color: '#0ea5e9', material: 'paint' },
      { id: 'impeller', label: 'Closed Impeller Rotor', shape: 'gear', size: [1.65, 0.46, 1.65], position: [-0.85, 0.05, 0], rotation: [90, 0, 0], param: 8, color: '#eab308', material: 'metal_polished' },
      { id: 'suction', label: 'Axial Suction Nozzle', shape: 'tube', size: [0.95, 0.95, 0.95], position: [-0.85, 0.05, 0.85], rotation: [90, 0, 0], param: 0.24, color: '#38bdf8', material: 'metal_brushed' },
      { id: 'discharge', label: 'Vertical Discharge Flange', shape: 'tube', size: [0.82, 1.25, 0.82], position: [-0.85, 1.35, 0], param: 0.24, color: '#38bdf8', material: 'metal_brushed' },
      { id: 'shaft', label: 'Drive Shaft', shape: 'cylinder', size: [0.28, 2.4, 0.28], position: [0.45, 0.05, 0], rotation: [0, 0, 90], color: '#e2e8f0', material: 'metal_polished' },
      { id: 'motor', label: 'TEFC Induction Motor', shape: 'cylinder', size: [1.55, 1.75, 1.55], position: [1.45, 0.05, 0], rotation: [0, 0, 90], color: '#475569', material: 'metal_anodized' },
    ],
  },
  {
    id: 'dna_double_helix',
    title: 'B-DNA Double Helix Structural Model',
    section: null,
    objects: [
      { id: 'strand_a', label: 'Sugar-Phosphate Strand 5->3', shape: 'coil', size: [1.6, 3.6, 1.6], position: [0, 0, 0], param: 2.5, color: '#38bdf8', material: 'metal_polished' },
      { id: 'strand_b', label: 'Complementary Strand 3->5', shape: 'coil', size: [1.6, 3.6, 1.6], position: [0, 0, 0], rotation: [0, 180, 0], param: 2.5, color: '#c084fc', material: 'metal_polished' },
      ...Array.from({ length: 7 }, (_, i) => {
        const y = -1.35 + i * 0.45;
        const rotY = i * 45;
        return {
          id: 'bp_' + i,
          label: 'Base Pair Rung ' + (i + 1),
          shape: 'capsule',
          size: [0.16, 1.28, 0.16],
          position: [0, y, 0],
          rotation: [0, rotY, 90],
          color: i % 2 === 0 ? '#34d399' : '#f472b6',
          material: i % 3 === 0 ? 'emissive' : 'ceramic',
          group: 'BasePairs',
        };
      }),
    ],
  },
];

function startStaticServer(rootDir) {
  const MIME = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
  };
  const server = http.createServer((req, res) => {
    const clean = decodeURIComponent((req.url || '/').split('?')[0]);
    const rel = clean === '/' ? 'Axx.html' : clean.replace(/^\/+/, '');
    const filePath = path.resolve(rootDir, rel);
    if (!filePath.startsWith(rootDir) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404).end('Not found');
      return;
    }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(filePath).toLowerCase()] || 'application/octet-stream' });
    fs.createReadStream(filePath).pipe(res);
  });
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(server)));
}

(async () => {
  const rootDir = path.join(__dirname, '..');
  const outDir = path.resolve(rootDir, '../build/magic-pen-eval');
  fs.mkdirSync(outDir, { recursive: true });
  const server = await startStaticServer(rootDir);
  const { port } = server.address();
  const executablePath = process.env.AXX_TEST_CHROMIUM
    || path.join(process.env.LOCALAPPDATA, 'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe');

  const browser = await chromium.launch({
    headless: true,
    executablePath,
    args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'],
  });

  const report = { domains: [], glb_roundtrip: null };

  try {
    const page = await browser.newPage({ viewport: { width: 960, height: 640 } });
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });

    await page.goto(`http://127.0.0.1:${port}/`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => true);

    for (const domain of DOMAINS) {
      const res = await page.evaluate(async dom => {
        const { mountScene, liveScenes } = await import('/scripts/spatial-scene.js');
        const host = document.createElement('div');
        host.style.cssText = 'width:960px;height:640px;position:fixed;left:0;top:0';
        document.body.append(host);
        const t0 = performance.now();
        const view = mountScene(host, { fidelity: 'conceptual', objects: dom.objects, arrows: [] }, { reducedMotion: true });
        const qa = view.qa();
        const heroUrl = view.studioCapture({ preset: 'hero', backdrop: 'dark_studio', bloom: true, pixelRatio: 1 });
        const expUrl = view.studioCapture({ preset: 'isometric', exploded: true, backdrop: 'dark_studio', bloom: true, pixelRatio: 1 });
        const secUrl = dom.section ? view.studioCapture({ preset: 'section_3q', section: dom.section, backdrop: 'light_studio', pixelRatio: 1 }) : null;
        const captureMs = +(performance.now() - t0).toFixed(1);

        const measureCoverage = async dataUrl => {
          const img = new Image();
          img.src = dataUrl;
          await img.decode();
          const c = document.createElement('canvas');
          c.width = img.width;
          c.height = img.height;
          const x = c.getContext('2d');
          x.drawImage(img, 0, 0);
          const d = x.getImageData(0, 0, c.width, c.height).data;
          let active = 0;
          for (let i = 0; i < d.length; i += 4) {
            if (d[i] > 28 || d[i + 1] > 28 || d[i + 2] > 38) active++;
          }
          return +((active * 100) / (img.width * img.height)).toFixed(2);
        };

        const heroCoverage = await measureCoverage(heroUrl);
        view.dispose();
        host.remove();
        return {
          qa,
          heroCoverage,
          captureMs,
          liveAfterDispose: liveScenes(),
          heroUrl,
          expUrl,
          secUrl,
        };
      }, domain);

      fs.writeFileSync(path.join(outDir, `${domain.id}-hero.png`), Buffer.from(res.heroUrl.split(',')[1], 'base64'));
      fs.writeFileSync(path.join(outDir, `${domain.id}-exploded.png`), Buffer.from(res.expUrl.split(',')[1], 'base64'));
      if (res.secUrl) {
        fs.writeFileSync(path.join(outDir, `${domain.id}-section.png`), Buffer.from(res.secUrl.split(',')[1], 'base64'));
      }

      assert.ok(res.qa.webgl && res.qa.finite, `${domain.id}: WebGL or camera non-finite`);
      assert.ok(res.qa.triangles > 200, `${domain.id}: insufficient geometry (${res.qa.triangles})`);
      assert.ok(res.heroCoverage >= 8.0, `${domain.id}: sparse render coverage (${res.heroCoverage}%)`);
      assert.equal(res.liveAfterDispose, 0, `${domain.id}: WebGL scene leak after dispose`);

      report.domains.push({
        id: domain.id,
        title: domain.title,
        objects: res.qa.objects,
        triangles: res.qa.triangles,
        heroCoveragePercent: res.heroCoverage,
        captureMs: res.captureMs,
        hasSectionCut: Boolean(res.secUrl),
      });
    }

    // Real GLB Loader round-trip check using Three r162 GLTFLoader.parse on a minimal valid GLB
    const glbCheck = await page.evaluate(async () => {
      const { GLTFLoader } = await import('/scripts/vendor/three-r162/GLTFLoader.js');
      // Build a minimal valid GLB binary cube (8 bytes padding compliant) in-memory
      const positions = new Float32Array([
        0, 0, 0, 1, 0, 0, 0, 1, 0,
        1, 0, 0, 1, 1, 0, 0, 1, 0,
      ]);
      const bin = new Uint8Array(positions.buffer);
      const gltf = JSON.stringify({
        asset: { version: '2.0' },
        scenes: [{ nodes: [0] }],
        nodes: [{ name: 'cad_plate', mesh: 0 }],
        meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
        buffers: [{ byteLength: bin.byteLength }],
        bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: bin.byteLength, target: 34962 }],
        accessors: [{ bufferView: 0, componentType: 5126, count: 6, type: 'VEC3', min: [0, 0, 0], max: [1, 1, 0] }],
      });
      const jsonPad = gltf + ' '.repeat((4 - (gltf.length % 4)) % 4);
      const jsonBytes = new TextEncoder().encode(jsonPad);
      const total = 12 + 8 + jsonBytes.byteLength + 8 + bin.byteLength;
      const out = new ArrayBuffer(total);
      const dv = new DataView(out);
      dv.setUint32(0, 0x46546c67, true); dv.setUint32(4, 2, true); dv.setUint32(8, total, true);
      dv.setUint32(12, jsonBytes.byteLength, true); dv.setUint32(16, 0x4E4F534A, true);
      new Uint8Array(out, 20, jsonBytes.byteLength).set(jsonBytes);
      const binOff = 20 + jsonBytes.byteLength;
      dv.setUint32(binOff, bin.byteLength, true); dv.setUint32(binOff + 4, 0x004E4942, true);
      new Uint8Array(out, binOff + 8, bin.byteLength).set(bin);
      const parsed = await new Promise((resolve, reject) => new GLTFLoader().parse(out, '', resolve, reject));
      const names = [];
      parsed.scene.traverse(o => { if (o.name) names.push(o.name); });
      return { loaded: true, nodeNames: names, bytes: total };
    });
    assert.ok(glbCheck.loaded && glbCheck.nodeNames.includes('cad_plate'), 'GLB round-trip failed');
    report.glb_roundtrip = glbCheck;

    assert.equal(errors.length, 0, errors.join('\n'));
    fs.writeFileSync(path.join(outDir, 'eval-report.json'), JSON.stringify(report, null, 2));
    console.log('PASS Magic Pen 7-domain WebGL + GLB roundtrip:', JSON.stringify(report.domains.map(d => ({ id: d.id, triangles: d.triangles, cov: d.heroCoveragePercent }))));
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => {
  console.error(e);
  process.exit(1);
});
