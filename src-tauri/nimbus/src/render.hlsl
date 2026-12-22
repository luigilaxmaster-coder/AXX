// AXX NIMBUS shaders. Output is display-referred premultiplied alpha: rgb <= a, and 0 where a = 0.
// Space: p = pixel / height, so x runs 0..aspect and y runs 0..1 downward.
cbuffer Frame : register(b0) {
    float4 res;      // w, h, 1/w, 1/h
    float4 clock;    // time, dt, frame, seed
    float4 env;      // sky, fall, glass, intensity
    float4 w0;       // cloud, fog, rain, dust
    float4 w1;       // snow, leaves, sun, moon
    float4 w2;       // stars, aurora, ocean, vortex
    float4 w3;       // veil, rainbow, bolt, cloud dark
    float4 wind;     // integrated drift (heights), current speed, slant, previous drift
    float4 sun;      // x, y, radius, elevation 0..1
    float4 sunc;     // rgb, shafts
    float4 key;      // rgb, cloud reach
    float4 amb;      // rgb, volume steps
    float4 ldir;     // xyz toward light, light steps
    float4 flash;    // x, y, z, strength
    float4 moon;     // x, y, radius, phase
    float4 glass;    // K per pixel, cot, film cell px, scale
    float4 filmsz;   // w, h, desktop texture available, volume divisor
};
Texture3D<float4> Noise : register(t0);
Texture2D<float4> Vol   : register(t1);
Texture2D<float4> Hist  : register(t2);
Texture2D<float4> Field : register(t3);
Texture2D<float>  Film  : register(t4);
Texture2D<float4> Desk  : register(t5);
SamplerState Wrap  : register(s0);
SamplerState Clamp : register(s1);

static const float PI = 3.14159265;

// ---------------------------------------------------------------- helpers
uint pcg(uint v) { v = v * 747796405u + 2891336453u; uint w = ((v >> ((v >> 28u) + 4u)) ^ v) * 277803737u; return (w >> 22u) ^ w; }
float4 h4(uint n) {
    uint a = pcg(n + (uint)clock.w), b = pcg(a), c = pcg(b), d = pcg(c);
    return float4(a, b, c, d) * (1.0 / 4294967296.0);
}
float h2(float2 p) { return frac(sin(dot(p, float2(127.1, 311.7))) * 43758.5453); }
float vnoise(float2 p) {
    float2 i = floor(p), f = p - i; f = f * f * (3 - 2 * f);
    return lerp(lerp(h2(i), h2(i + float2(1, 0)), f.x), lerp(h2(i + float2(0, 1)), h2(i + 1), f.x), f.y);
}
float fbm2(float2 p) { float s = 0, a = .5; [unroll] for (int i = 0; i < 4; i++) { s += a * vnoise(p); p = mul(float2x2(1.6, 1.2, -1.2, 1.6), p) + 3.1; a *= .5; } return s; }
float ign(float2 px, float f) { px += 5.588238 * fmod(f, 64); return frac(52.9829189 * frac(dot(px, float2(.06711056, .00583715)))); }
float remap(float v, float lo, float hi) { return saturate((v - lo) / (hi - lo)); }
float4 fin(float4 c, float2 px) {
    // Dither below one code value: long soft gradients must not band on an 8-bit surface.
    float n = (ign(px, clock.z) - .5) / 255.0;
    c = saturate(c);
    c.a = c.a > .002 ? saturate(c.a + n) : 0;
    c.rgb = c.a > 0 ? clamp(c.rgb + n, 0, c.a) : 0;
    return c;
}
// Light added to the desktop, as a legal premultiplied colour.
float4 glow(float3 c) { return float4(c, max(c.r, max(c.g, c.b))); }
float4 over(float4 top, float4 under) { return top + under * (1 - top.a); }

struct Full { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
Full FullVS(uint id : SV_VertexID) {
    Full o; o.uv = float2((id << 1) & 2, id & 2);
    o.pos = float4(o.uv * float2(2, -2) + float2(-1, 1), 0, 1); return o;
}
struct Sprite { float4 pos : SV_Position; float2 uv : TEXCOORD0; nointerpolation float4 a : TEXCOORD1; nointerpolation float4 b : TEXCOORD2; };
float2 corner(uint id) { return float2(id & 1, id >> 1); }
float4 clip(float2 p) { return float4(p.x * res.y * res.z * 2 - 1, 1 - p.y * 2, 0, 1); }
Sprite nothing() { Sprite o = (Sprite)0; o.pos = float4(-9, -9, 0, 1); return o; }

// ---------------------------------------------------------------- volumes (reduced resolution)
float hg(float c, float g) { float k = 1 - g * g; return k / pow(max(1 + g * g - 2 * g * c, 1e-3), 1.5); }

float cloudReach(float2 q) {
    float m = Noise.SampleLevel(Wrap, float3(q.x * .16 + .13, .31, q.y * .22 + clock.x * .0011), 0).a;
    float n = Noise.SampleLevel(Wrap, float3(q.x * .055 + .57, .77, q.y * .1), 0).a;
    // Two scales of coverage: gaps and hanging masses, never a level curtain.
    float cover = lerp(m, n, .5);
    float open = lerp(.44, .22, w0.x) + .10 * (1 - w3.w);
    return key.w * lerp(.10, 1.55, smoothstep(open, open + .46, cover));
}
float cloudDensity(float3 p, bool fine) {
    float3 q = float3(p.x - wind.x * .11, p.y, p.z);
    float reach = cloudReach(q.xz);
    float h = p.y / reach;
    if (h >= 1.25) return 0;
    float3 s = float3(q.x * .95, q.y * 1.25 - clock.x * .0022, q.z * .7 + clock.x * .0034);
    float4 b = Noise.SampleLevel(Wrap, s, 0);
    float shape = b.r * .62 + b.g * .26 + b.b * .12;
    float body = 1 - smoothstep(.05, 1.10, h);
    float d = remap(shape, 1 - body * lerp(.72, 1.02, w0.x), 1.0);
    if (fine && d > 0) {
        float4 e = Noise.SampleLevel(Wrap, s * 4.3 + float3(clock.x * .004, .3, 0), .3);
        float4 g = Noise.SampleLevel(Wrap, s * 11.7 + .37, 1.2);
        float er = e.g * .5 + e.b * .25 + g.g * .25;
        d = remap(d, (1 - er) * .55 * (1 - d * .55), 1.0);
    }
    return d * smoothstep(0, .35, d + .15);
}
float4 CloudPS(Full i) : SV_Target {
    float2 px = i.pos.xy * filmsz.w, p = i.uv * float2(res.x * res.w, 1);
    if (p.y > key.w * 2.6) return 0;
    float cx = .5 * res.x * res.w;
    int n = (int)amb.w; float dz = 1.0 / n, jit = ign(i.pos.xy, clock.z);
    float T = 1; float3 C = 0;
    float sigma = lerp(15, 27, w3.w) ;
    float3 L = normalize(ldir.xyz);
    float mu = dot(float3((p.x - cx) * .5, .18, 1) / length(float3((p.x - cx) * .5, .18, 1)), L);
    float ph = lerp(hg(mu, .62), hg(mu, -.22), .45) * .55 + .42;
    [loop] for (int k = 0; k < n; k++) {
        float z = (k + jit) * dz;
        float3 q = float3(cx + (p.x - cx) * (1 + .55 * z), p.y * (1 + .30 * z), z * 1.1);
        float d = cloudDensity(q, true);
        if (d <= .004) continue;
        // Steps are jittered and cross the top of the screen gradually: a hard test there draws level bands.
        float tau = 0, st = .020; float3 lp = q + L * st * (jit - .5);
        int m = (int)ldir.w;
        [loop] for (int j = 0; j < m; j++) { lp += L * st; tau += lerp(.10 + .22 * w3.w, cloudDensity(lp, false), smoothstep(-.9 * st, .9 * st, lp.y)) * st; st *= 1.7; }
        tau *= sigma * lerp(.75, 1.15, w3.w);
        float powder = 1 - .65 * exp(-d * 9);
        // Beer-Lambert plus a cheap wide lobe standing in for multiple scattering.
        // Local relief: density falling off toward the light is a lit face, growing is a shaded one.
        float relief = saturate(.42 + 1.35 * (d - cloudDensity(q + L * float3(.050, .040, .10), true)));
        float3 lit = key.rgb * (exp(-tau * .72) * (ph * .75 + .62) * (.30 + 1.15 * relief) + .22 * exp(-tau * .18) * (.55 + .8 * relief)) * powder;
        float depth = saturate(q.y / (key.w * 1.6));
        float3 a = amb.rgb * lerp(1.0, .62 - .22 * w3.w, depth) * lerp(1.0, .58, w3.w);
        float3 f = q - flash.xyz; f.z *= .5;
        float3 el = float3(.80, .86, 1.0) * flash.w * (.030 / (dot(f, f) + .012));
        float3 S = lit * (1 - .50 * w3.w) + a * .50 + el * (.35 + d);
        float t = exp(-sigma * d * dz * 1.1);
        C += T * (1 - t) * S; T *= t;
        if (T < .02) break;
    }
    float al = (1 - T) * smoothstep(0, .25, w0.x * env.x * 1.5) * lerp(.80, .93, w3.w);
    // Over-bright light mostly keeps its hue: clipping channels one by one turns gold into olive.
    C /= max(1 - T, 1e-4); C = max(C, 0); C = lerp(C / max(1, max(C.r, max(C.g, C.b))), saturate(C), .45);
    return float4(C * al, al);
}

float fogDensity(float3 p, float dusty) {
    float t = clock.x;
    float3 q = float3(p.x - wind.x * lerp(.22, .85, dusty) * (.7 + .5 * p.z), p.y, p.z);
    float3 warp = Noise.SampleLevel(Wrap, q * float3(.42, .6, .5) + float3(0, t * .007, t * .005), 0).gba - .5;
    q += warp * float3(.34, .20, .2);
    float a = Noise.SampleLevel(Wrap, q * lerp(float3(.55, 1.25, .8), float3(.42, 1.5, .9), dusty) + float3(0, t * .010, 0), 0).a;
    float b = Noise.SampleLevel(Wrap, q * lerp(float3(1.7, 3.1, 2.1), float3(1.6, 5.4, 2.4), dusty) + float3(.4, t * .016, .2), 0).g;
    // Banks have a ragged crest that leaves the centre of the screen readable.
    float bank = Noise.SampleLevel(Wrap, float3(q.x * .21, .62, q.z * .3 + t * .003), 0).a;
    float crest = lerp(.40, .16, dusty) + lerp(.46, .60, dusty) * (1 - bank);
    float low = smoothstep(crest, crest + .55, p.y);
    float plume = lerp(1, smoothstep(.30, .74, Noise.SampleLevel(Wrap, float3(q.x * .33, q.y * .8, .2 + q.z * .4), 0).a) * 1.5, dusty * .8);
    return saturate(a * 1.35 + b * .62 - .66) * low * plume;
}
float4 FogPS(Full i) : SV_Target {
    float2 p = i.uv * float2(res.x * res.w, 1);
    float cx = .5 * res.x * res.w; float jit = ign(i.pos.xy + 17, clock.z);
    float dusty = w0.w / max(w0.y + w0.w, 1e-3), amt = saturate(w0.y + w0.w) * env.x;
    const int n = 12; float T = 1; float3 C = 0;
    [loop] for (int k = 0; k < n; k++) {
        float z = (k + jit) / n;
        float3 q = float3(cx + (p.x - cx) * (1 + .7 * z), p.y, z * 1.3);
        float d = fogDensity(q, dusty); if (d <= .003) continue;
        float up = fogDensity(q + float3(.02, -.07, 0), dusty);
        float3 fogc = lerp(amb.rgb * .85 + .10, amb.rgb * .70, .35 * z) + key.rgb * .42 * exp(-up * 3.2);
        float3 dustc = lerp(float3(.62, .50, .36), float3(.90, .76, .56), exp(-up * 2.6));
        float t = exp(-d * lerp(5.6, 3.2, dusty) / n * 3);
        C += T * (1 - t) * saturate(lerp(fogc, dustc, dusty)); T *= t;
    }
    float al = (1 - T) * amt; return float4(C * amt, al) * .92;
}

float funnelAxis(float y, float t) { return .055 * sin(y * 3.1 + t * .42) * y + .030 * sin(y * 7.3 - t * .71) * y * y; }
float4 VortexPS(Full i) : SV_Target {
    float2 p = i.uv * float2(res.x * res.w, 1); float t = clock.x, asp = res.x * res.w;
    float x0 = asp * .64 + .035 * sin(t * .11) + funnelAxis(p.y, t), ground = .90;
    float y = saturate(p.y / ground);
    float R = lerp(.205, .020, pow(y, .52)) * (1 + .12 * sin(y * 9 - t * 1.1)) + .16 * pow(saturate((.17 - p.y) / .17), 2);
    float skirt = .17 * exp(-pow((p.y - ground) / .070, 2));
    float RR = max(R * 1.5, skirt * 1.9); float dx = p.x - x0;
    if (abs(dx) > RR || p.y > .985) return 0;
    const int n = 22; float jit = ign(i.pos.xy + 31, clock.z), T = 1; float3 C = 0;
    [loop] for (int k = 0; k < n; k++) {
        float z = ((k + jit) / n * 2 - 1) * RR; float r = length(float2(dx, z)), a = atan2(z, dx);
        // Rankine: solid rotation inside the core, 1/r outside.
        float core = max(R * .55, .012), om = 5.2 * (r < core ? 1 : core * core / (r * r)) * (.55 + .9 * y);
        float sp = a - om * t * .55 + p.y * 3.6 + (r / max(R, .01)) * 1.4;
        float2 c = float2(cos(sp), sin(sp)) * r;
        float n1 = Noise.SampleLevel(Wrap, float3(c * 3.1 + .3, p.y * 2.3 + t * .16), 0).r;
        float n2 = Noise.SampleLevel(Wrap, float3(c * 9.5 + .1, p.y * 5.1 + t * .33), 0).g;
        float rag = R * (1 + (n1 - .5) * .75);
        float wall = smoothstep(rag * 1.12, rag * .55, r) * (.35 + .65 * smoothstep(.0, rag * .6, r));
        float d = wall * saturate(n1 * 1.15 + n2 * .55 - .36) * smoothstep(1.02, .72, y + (n2 - .5) * .35);
        float puff = Noise.SampleLevel(Wrap, float3(c * 5.2, p.y * 3.4 - t * .10), 0).g;
        float lift = (p.y - ground + .045 + (n1 - .5) * .16) / lerp(.085, .040, saturate(r / .20));
        float sk = exp(-lift * lift) * smoothstep(skirt * 1.9, skirt * .10, r + (puff - .5) * .10) * saturate(puff * 1.5 + n2 * .6 - .78);
        d = d * 1.25 + sk * .75; if (d < .004) continue;
        float side = saturate(.5 - .5 * (dx * .75 - z * .45) / max(R, .03)), rim = exp(-saturate((rag - r) / rag) * 1.6);
        float3 S = amb.rgb * (.50 + .30 * (1 - y)) + key.rgb * side * (.20 + .50 * rim) * (.6 + .6 * n1);
        S = lerp(S, float3(.52, .44, .35), saturate(sk * 1.6) * .75);
        float q = exp(-d * 34 * (2 * RR / n)); C += T * (1 - q) * S; T *= q; if (T < .02) break;
    }
    float al = (1 - T) * w2.w * env.x; return float4(saturate(C) * w2.w * env.x, al) * .93;
}

float4 AuroraPS(Full i) : SV_Target {
    float2 p = i.uv * float2(res.x * res.w, 1); float t = clock.x, asp = res.x * res.w;
    if (p.y > .80) return 0;
    float jit = ign(i.pos.xy + 7, clock.z); float3 C = 0; const int n = 26;
    [loop] for (int k = 0; k < n; k++) {
        float z = (k + jit) / n; float x = (p.x - asp * .5) * (1 + .9 * z);
        // Folded sheet: how far this depth is from the curtain at this x.
        float2 w = float2(fbm2(float2(x * .85 + t * .021, z * 1.4 + 2.0)), fbm2(float2(x * 1.9 - t * .027, z * 1.1 + t * .013 + 7)));
        float fold = .26 * sin(x * 2.3 + w.y * 5.5 + t * .05) + .15 * sin(x * 5.1 - w.x * 6.0 - t * .07) + .07 * sin(x * 11.0 + w.y * 9.0 + t * .11);
        float near_ = z - (.36 + fold + .35 * (w.x - .48)), far_ = z - (.80 + .5 * fold - .3 * (w.y - .48));
        float dens = exp(-abs(near_) * 19) + .55 * exp(-abs(far_) * 22);
        float foot = .70 - .46 * z + .05 * (w.x - .5);
        float up = foot - p.y;                     // >0 above the lower border
        float ray = vnoise(float2(x * 13 + w.y * 9 + z * 3, t * .11)) * .6 + vnoise(float2(x * 34 + w.x * 12, t * .17 + z * 5)) * .4;
        float len = (.10 + .24 * ray) * (1.15 - .5 * z);
        float v = smoothstep(-.022, .016, up) * exp(-max(up, 0) / len);
        float e = saturate(up / .36);
        float3 col = lerp(float3(.20, 1.0, .56), float3(.16, .74, .78), smoothstep(.0, .42, e));
        col = lerp(col, float3(.62, .30, .90), smoothstep(.32, 1.0, e));
        col += float3(.75, .16, .42) * smoothstep(.030, .0, abs(up)) * .30;
        C += col * dens * v * (.45 + .75 * ray);
    }
    float edge = smoothstep(0, .14, p.x) * smoothstep(0, .14, asp - p.x);
    float pulse = .82 + .18 * vnoise(float2(p.x * .7 - t * .09, t * .13));
    C = 1 - exp(-C * (3.1 / n * 2.2) * pulse); return glow(C * w2.y * env.x * edge * .88);
}

// Temporal resolve: follow the drift, reject history that no longer agrees with its neighbourhood.
float4 ResolvePS(Full i) : SV_Target {
    int2 c = (int2)i.pos.xy, top; Vol.GetDimensions(top.x, top.y); top -= 1; float4 cur = Vol.Load(int3(c, 0)), lo = cur, hi = cur, mean = cur;
    [unroll] for (int k = 0; k < 8; k++) {
        static const int2 o[8] = { {-1,-1},{0,-1},{1,-1},{-1,0},{1,0},{-1,1},{0,1},{1,1} };
        float4 s = Vol.Load(int3(clamp(c + o[k], 0, top), 0)); lo = min(lo, s); hi = max(hi, s); mean += s;
    }
    mean /= 9;
    if (clock.z < 1) return mean;
    float2 uv = i.uv - float2((wind.x - wind.w) * .10 * res.y * res.z, 0);
    float4 h = Hist.SampleLevel(Clamp, uv, 0); float4 pad = (hi - lo) * .30 + .004;
    float inside = all(uv > 0 && uv < 1) ? 1 : 0;
    return lerp(mean, clamp(h, lo - pad, hi + pad), .90 * inside);
}
// Light shafts exist only because cloud blocks part of the sun: march the transmittance toward it.
float4 ShaftPS(Full i) : SV_Target {
    float2 s = sun.xy * float2(res.y * res.z, 1), d = s - i.uv; float jit = ign(i.pos.xy + 3, clock.z), a = 0;
    [loop] for (int k = 0; k < 20; k++) a += 1 - Vol.SampleLevel(Clamp, i.uv + d * ((k + jit) / 20.0) * .96, 0).a;
    a /= 20; return a * a;
}

float4 volume(float2 uv) {
    // Four-tap B-spline: hides the reduced-resolution grid.
    float2 sz; Vol.GetDimensions(sz.x, sz.y); float2 st = uv * sz - .5, f = frac(st); st -= f;
    float2 a = f * f, b = a * f, w0_ = (1 - 3 * f + 3 * a - b) / 6, w1_ = (4 - 6 * a + 3 * b) / 6, w3_ = b / 6, w2_ = 1 - w0_ - w1_ - w3_;
    float2 g0 = w0_ + w1_, g1 = w2_ + w3_, t0 = (st - .5 + w1_ / g0) / sz, t1 = (st + 1.5 + w3_ / g1) / sz;
    return (Vol.SampleLevel(Clamp, float2(t0.x, t0.y), 0) * g0.x + Vol.SampleLevel(Clamp, float2(t1.x, t0.y), 0) * g1.x) * g0.y
         + (Vol.SampleLevel(Clamp, float2(t0.x, t1.y), 0) * g0.x + Vol.SampleLevel(Clamp, float2(t1.x, t1.y), 0) * g1.x) * g1.y;
}

// ---------------------------------------------------------------- sky, composited with the volumes
float3 starfield(float2 p) {
    float3 c = 0;
    [unroll] for (int l = 0; l < 2; l++) {
        float cell = l ? .030 : .072; float2 g = p / cell + l * 31.7, id = floor(g), f = g - id;
        float a = h2(id), b = h2(id + 17.3), m = h2(id + 41.9), k = h2(id + 63.1);
        if (k > (l ? .62 : .55)) continue;
        float2 o = f - (.15 + .7 * float2(a, b));
        float mag = pow(m, l ? 7 : 4), r = length(o) * cell * res.y / glass.w;
        float size = lerp(.80, 1.65, mag), tw = 1 + .22 * sin(clock.x * (1.1 + 2.3 * a) + b * 40) * mag;
        float s = exp(-r * r / (size * size)) * lerp(.34, 1.15, mag) + mag * mag * .16 * exp(-r * .55);
        c += s * tw * lerp(float3(.72, .82, 1), float3(1, .90, .76), a);
    }
    return c;
}
float4 moonDisc(float2 p, float cover) {
    float2 d = (p - moon.xy) / moon.z; float r = length(d), aa = 1.4 / (moon.z * res.y);
    float a = (moon.w - .5) * 2 * PI; float lit = .5 - .5 * cos(moon.w * 2 * PI);
    float3 halo = float3(.62, .72, .95) * (.17 * exp(-r * .72) + .055 * exp(-r * .20)) * lit;
    float4 o = glow(halo);
    if (r < 1 + aa) {
        float3 n = float3(d, sqrt(saturate(1 - r * r)));
        float3 l = float3(sin(a), -.12, cos(a)); float nl = dot(n, normalize(l));
        float maria = smoothstep(.42, .66, fbm2(d * 1.7 + 4.3)), rough = fbm2(d * 7 + 9);
        float crater = 0;
        [unroll] for (int k = 0; k < 7; k++) { float3 q = float3(h2(float2(k, 3)), h2(float2(k, 9)), h2(float2(k, 5))); float2 e = d - (q.xy * 1.5 - .75); float cr = .05 + .11 * q.z; crater += smoothstep(cr, cr * .75, length(e)) * smoothstep(cr * .45, cr * .9, length(e)) * .16; }
        float alb = .90 - .30 * maria + .16 * (rough - .5) + crater;
        float light = smoothstep(-.03, .30, nl) * alb + .030;
        float cov = smoothstep(1 + aa, 1 - aa, r);
        // The dark limb is barely there: it is sky, not a black ball.
        float body = lerp(.04, .97, smoothstep(-.06, .16, nl));
        o = over(float4(float3(1, .975, .93) * light * body, body) * cov, o);
    }
    return o * (1 - cover);
}
float4 SkyPS(Full i) : SV_Target {
    float2 p = i.uv * float2(res.x * res.w, 1); float4 v = volume(i.uv), o = 0;
    float e = env.x;
    if (w3.x > 0) {
        float fall = pow(saturate(1 - p.y / .80), 1.35);
        o = float4(float3(.030, .045, .105), 1) * (w3.x * e * .80 * fall);
    }
    if (w2.x > 0) o = over(glow(saturate(starfield(p)) * w2.x * e * smoothstep(.80, .30, p.y)), o);
    if (w1.w > 0) o = over(moonDisc(p, 0) * (w1.w * e), o);
    if (w1.z > 0) {
        float2 d = p - sun.xy; float r = length(d), amt = w1.z * e;
        float shaft = Hist.SampleLevel(Clamp, i.uv, 0).r;
        float low = 1 - sun.w;
        float3 warm = sunc.rgb, white = lerp(float3(1, .985, .94), float3(1, .80, .52), low * .8);
        // Forward scattering in clear air, elongated along the horizon when the sun is low.
        float2 q = d * float2(lerp(1, .52, low), 1); float rq = length(q);
        float aur = .85 * exp(-max(r - sun.z, 0) * 44) + .50 * exp(-rq * 13) + .26 * exp(-rq * 4.6) + .115 * exp(-rq * 1.75);
        float3 sc = warm * aur * (.35 + .65 * shaft);
        sc += warm * sunc.w * shaft * .20 * exp(-rq * 1.5) * smoothstep(.02, .2, r);
        o = over(glow(1 - exp(-sc * amt * 1.25)), o);
        float disc = smoothstep(sun.z * 1.05, sun.z * .86, r);
        float limb = sqrt(saturate(1 - pow(r / sun.z, 2)));
        o = over(float4(lerp(warm, white, .20 + .80 * limb) , 1) * (disc * amt * .97), o);
    }
    if (w3.y > 0) {
        // Primary bow, 42 degrees from the antisolar point: centred opposite the sun, below the horizon.
        float2 c = float2(res.x * res.w - sun.x, 1.32); float r = length((p - c) * float2(.86, 1)), u = (r - .80) / .078;
        float band = smoothstep(0, .18, u) * smoothstep(1, .82, u);
        float3 h = saturate(float3(1.15 - abs(u - .86) * 3.4, 1.05 - abs(u - .52) * 3.3, 1.1 - abs(u - .20) * 3.6));
        float vis = smoothstep(.96, .60, p.y) * smoothstep(.12, .34, p.y) * smoothstep(0, .25, abs(p.x - sun.x));
        h = lerp(h, dot(h, .333), .30); o = over(glow(h * band * vis * w3.y * env.y * .17), o);
    }
    return fin(over(v, o), i.pos.xy);
}

// ---------------------------------------------------------------- ocean
float3 sea(float2 p, float t) {   // height, d/dx, d/dy
    float3 s = 0; float a = 1, f = .9, sum = 0; float2 w = p; float dir = .35;
    [unroll] for (int i = 0; i < 9; i++) {
        float2 k = float2(sin(dir), cos(dir)); float x = dot(w, k) * f - t * sqrt(9.8 * f) * .34;
        float e = exp(sin(x) - 1), g = e * cos(x) * f;
        s += a * float3(e, g * k); w -= k * g * a * .11; sum += a; a *= .74; f *= 1.36; dir += 2.399;
        dir = i < 4 ? .35 + sin(dir * 3.1) * .75 : dir;
    }
    return s / sum;
}
float4 OceanPS(Full i) : SV_Target {
    float2 p = i.uv * float2(res.x * res.w, 1); float t = clock.x, hz = .66;
    float v = (p.y - hz) / (1 - hz); if (v <= 0) return 0;
    float z = .62 / (v + .055); float2 w = float2((p.x - .5 * res.x * res.w) * z * 2.1, z * 2.6);
    float3 s = sea(w + float2(t * .06, t * .22), t); float flat = saturate(1 - v * 2.2);
    float3 n = normalize(float3(-s.y * 1.5, 1, -s.z * 1.5)); n = normalize(lerp(n, float3(0, 1, 0), flat * .72));
    float3 V = normalize(float3((p.x - .5 * res.x * res.w) * .8, .30 + .5 * v, -1));
    float F = .02 + .98 * pow(1 - saturate(dot(n, V)), 5);
    float3 R = reflect(-V, n); float up = saturate(R.y);
    float3 sky = lerp(float3(.80, .87, .92), float3(.36, .55, .74), pow(up, .6));
    float3 deep = lerp(float3(.020, .110, .165), float3(.045, .240, .275), saturate(s.x * 1.5 - .15));
    float3 c = lerp(deep, sky, F) + float3(.10, .30, .28) * pow(saturate(s.x * 1.35 - .25), 2) * .7;
    c += float3(1, .95, .84) * pow(saturate(dot(R, normalize(float3(.35, .42, .83)))), 260) * 1.6;
    float2 fp = w * 1.7 + float2(t * .10, t * .42) + s.yz * .35;
    float lace = 1 - abs(fbm2(fp * 1.6) * 2 - 1); lace = pow(saturate(lace), 5) + .35 * pow(saturate(1 - abs(fbm2(fp * 4.3 + 7) * 2 - 1)), 6);
    float crest = smoothstep(.50, .78, s.x + (fbm2(fp * .7) - .5) * .42);
    float foam = saturate(crest * (.20 + lace * 1.35)) * smoothstep(.02, .22, v);
    c = lerp(c, float3(.93, .965, .97), foam * .88);
    c = lerp(c, float3(.80, .86, .90), flat * .50);
    float a = smoothstep(0, .42, v + (vnoise(float2(p.x * 3 + t * .05, t * .07)) - .5) * .10) * .90;
    a *= w2.z * env.x; return fin(float4(saturate(c) * a, a), i.pos.xy);
}

// ---------------------------------------------------------------- precipitation and particles
Sprite RainVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    float4 r = h4(id * 2u + 11u); float near = pow(r.x, 2.6), asp = res.x * res.w;
    float speed = lerp(1.05, 2.45, near) * lerp(.88, 1.12, r.y), span = 1.35;
    float u = clock.x * speed / span + r.z, k = floor(u), y = (u - k) * span - .18;
    float4 q = h4(id * 2u + 12u + (uint)k * 40503u);
    float slant = wind.z * lerp(.9, 1.1, r.y), x = q.x * (asp + .9) - .45 + slant * (y - .5);
    // Sheets of rain travel with the gusts instead of an even curtain.
    float sheet = vnoise(float2(x * 1.7 - wind.x * .9, r.x * 2 + clock.x * .06));
    float keep = saturate((w0.z * (.45 + .95 * sheet) - q.y) * 6) * env.y;
    if (keep <= .01) return nothing();
    float len = speed * lerp(.018, .034, near) * lerp(.6, 1.4, q.z), want = lerp(.55, 1.9, near * near) * glass.w, half_ = max(want, 1.25), wid = half_ * res.w;
    float2 d = normalize(float2(slant, 1)), s = float2(d.y, -d.x), c = corner(vid);
    float2 pos = float2(x, y) + d * (c.y - .5) * len + s * (c.x * 2 - 1) * wid;
    Sprite o; o.pos = clip(pos); o.uv = float2(c.x * 2 - 1, c.y);
    float base = w0.x > .05 ? smoothstep(key.w * .15, key.w * 1.1, y) : 1;
    o.a = float4(keep * base * lerp(.30, .46, near) * (.6 + .4 * env.w) * sqrt(want / half_) * lerp(.55, 1, q.w), near, q.w, 0); o.b = 0; return o;
}
float4 RainPS(Sprite i) : SV_Target {
    float x = abs(i.uv.x), core = 1 - x; float along = smoothstep(0, .45, i.uv.y) * smoothstep(1, .80, i.uv.y);
    // A falling drop refracts the sky: bright spine, darker flanks. Reads on white and on black.
    float3 c = lerp(amb.rgb * .55, saturate(amb.rgb * .9 + key.rgb * .55), smoothstep(.25, .85, core));
    float a = core * core * (3 - 2 * core) * along * i.a.x; return fin(float4(c * a, a), i.pos.xy);
}

Sprite SnowVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    float4 r = h4(id * 3u + 101u), q = h4(id * 3u + 102u), g = h4(id * 3u + 103u); float asp = res.x * res.w, t = clock.x;
    float near = pow(r.x, 3.2), size = lerp(.0011, .0100, near) * lerp(.65, 1.5, q.x * q.x), wdt = asp + .3;
    float fall = lerp(.045, .150, near) * lerp(.75, 1.25, r.y), y = frac(r.z + t * fall / 1.12) * 1.12 - .06;
    float sway = .020 * sin(t * (.35 + .6 * q.y) + q.z * 40) + .009 * sin(t * (1.1 + q.w) + q.y * 60);
    float x = frac((q.w * wdt + wind.x * lerp(.35, .95, near) + sway * (1 + near)) / wdt) * wdt - .15;
    float keep = saturate((w1.x - g.x) * 8) * env.y * smoothstep(-.05, .10, y); if (keep <= .01) return nothing();
    float an = g.y * 6.28 + t * (g.z - .5) * 1.5, tilt = lerp(.45, 1, abs(cos(t * (.4 + g.w) + g.y * 9)));
    float2 c = corner(vid) * 2 - 1, e = c * size * 1.5; e.x *= tilt; e = float2(e.x * cos(an) - e.y * sin(an), e.x * sin(an) + e.y * cos(an));
    Sprite o; o.pos = clip(float2(x, y) + e); o.uv = c * 1.5;
    o.a = float4(keep * lerp(.55, .92, saturate(near * 2 + .2)), near, g.y * 6.28, near > .42 && g.x < .16 ? 1 : 0);
    o.b = float4(size * res.y, cos(an), sin(an), g.w); return o;
}
float4 SnowPS(Sprite i) : SV_Target {
    float2 u = i.uv; float r = length(u), px = max(i.b.x, .5), a;
    float th = atan2(u.y, u.x);
    if (i.a.w > .5) {
        // A few near dendrites: six-fold arms with paired branches.
        float s = PI / 3, k = abs(frac(th / s + .5) - .5) * s; float2 q = r * float2(cos(k), sin(k)); float w = .045 + .6 / px;
        float arm = smoothstep(w, w * .3, q.y) * step(q.x, 1);
        float br = 0; [unroll] for (int j = 1; j < 4; j++) { float2 b = q - float2(j * .26, 0); float l = .34 - .075 * j; float d = dot(b, float2(.5, .866)); br = max(br, smoothstep(w, w * .3, abs(dot(b, float2(-.866, .5)))) * step(0, d) * step(d, l)); }
        a = max(max(arm, br), smoothstep(.20, .12, r)) * .92;
    } else {
        // Aggregates: lobed, porous, never a clean disc.
        float edge = .74 + .05 * sin(2 * th + i.a.z) + .06 * sin(5 * th + i.a.z * 2.3) + .05 * sin(7 * th + i.a.z * 4.1) + .15 * (vnoise(u * 2.6 + i.a.z * 7) - .5);
        float soft = lerp(.60, .44, saturate(px / 9)); a = smoothstep(edge, edge - soft - 1 / px, r);
        a *= lerp(1, .72 + .55 * vnoise(u * 3.1 + i.a.z * 9), saturate(px / 6));
    }
    float2 n = float2(u.x * i.b.y - u.y * i.b.z, u.x * i.b.z + u.y * i.b.y);
    float3 c = lerp(float3(.985, .99, 1), float3(.56, .64, .78), saturate(.46 + .60 * n.y + .18 * n.x) * .85);
    c *= lerp(.45, 1, saturate(dot(amb.rgb, .9))); a = saturate(a) * i.a.x;
    // White on a white window is invisible: a thin cool shadow outlines the flake and vanishes on dark ones.
    float halo = smoothstep(1.12, .50, r) * .24 * i.a.x * saturate(px / 3);
    return fin(over(float4(c * a, a), float4(float3(.16, .24, .40) * halo, halo)), i.pos.xy);
}

Sprite LeafVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    // A 4x4 strip so the blade can bend; vid addresses 6 vertices per cell.
    uint cell = vid / 6u, v6 = vid % 6u; float2 cc = float2(cell % 4u, cell / 4u);
    static const float2 quad[6] = { {0,0},{1,0},{0,1},{1,0},{1,1},{0,1} };
    float2 c = (cc + quad[v6]) / 4 * 2 - 1;
    float4 r = h4(id * 3u + 301u), q = h4(id * 3u + 302u), g = h4(id * 3u + 303u); float t = clock.x, asp = res.x * res.w, dirx = wind.y < 0 ? -1 : 1;
    float near = pow(r.x, 1.8), size = lerp(.007, .028, near) * lerp(.7, 1.3, q.x), wdt = asp + .5;
    float adv = wind.x * lerp(.55, 1.25, near) * lerp(.85, 1.15, r.y);
    float cyc = (q.w * wdt + adv) / wdt, x = frac(cyc) * wdt - .25; float4 z = h4(id * 3u + 304u + (uint)(int)floor(cyc) * 7919u);
    float u = x / asp, lift = .10 * sin(u * 5 + z.y * 6.28) + .035 * sin(u * 13 + t * .9 + z.z * 6.28);
    float y = lerp(.05, .98, z.x) + lift + .10 * u * dirx;
    float keep = saturate((w1.y - g.x) * 8) * env.y; if (keep <= .01) return nothing();
    // Tumble is tied to travel and slip, each leaf with its own rhythm.
    float a1 = z.y * 6.28 + adv * lerp(3, 9, g.y) + .9 * sin(t * (1.3 + 2 * g.z) + g.w * 6.28);
    float a2 = z.z * 6.28 + adv * lerp(2, 6, g.z) * (g.w > .5 ? 1 : -1), a3 = z.w * 6.28 + .8 * sin(t * (.8 + g.w) + z.x * 6);
    float bend = lerp(.25, .75, g.y); float3 v = float3(c.x, c.y * .56, bend * (c.x * c.x - .3) + .22 * c.y * c.y), nn = normalize(float3(-2 * bend * c.x, -.7 * c.y, 1));
    float3x3 X = float3x3(1, 0, 0, 0, cos(a1), -sin(a1), 0, sin(a1), cos(a1)), Y = float3x3(cos(a2), 0, sin(a2), 0, 1, 0, -sin(a2), 0, cos(a2)), Z = float3x3(cos(a3), -sin(a3), 0, sin(a3), cos(a3), 0, 0, 0, 1);
    float3x3 M = mul(Z, mul(Y, X)); v = mul(M, v); nn = mul(M, nn);
    Sprite o; o.pos = clip(float2(x, y) + v.xy * size * (1 + .18 * v.z)); o.uv = c;
    float3 L = normalize(float3(-.35, -.75, .55)); float nl = dot(nn, L);
    o.a = float4(keep * lerp(.72, .97, near), nl, g.w, near); o.b = float4(z.x, z.y, size * res.y, nn.z); return o;
}
float4 LeafPS(Sprite i) : SV_Target {
    float2 u = i.uv; float px = max(i.b.z, 1), x = u.x * .5 + .5;
    float half_ = pow(saturate(4 * x * (1 - x)), .75) * lerp(1.0, .72, x) * (.90 + .05 * sin(x * 60 + i.b.y * 9) * step(.5, i.b.x));
    float a = smoothstep(0, 1.6 / px + .02, half_ - abs(u.y)); a = max(a, step(abs(u.y), .06) * step(x, .06));
    float3 A = float3(.44, .54, .20), B = float3(.78, .56, .18), C = float3(.62, .29, .13), D = float3(.40, .27, .16);
    float k = i.a.z * 3; float3 c = k < 1 ? lerp(A, B, k) : k < 2 ? lerp(B, C, k - 1) : lerp(C, D, k - 2);
    c *= .82 + .36 * fbm2(u * 3.5 + i.b.xy * 20);
    float vein = smoothstep(.05, .0, abs(u.y)) + .45 * smoothstep(.10, .0, abs(frac(x * 6 + abs(u.y) * 1.1) - .5) * .5) * step(abs(u.y), half_);
    c = lerp(c, c * 1.35 + .05, saturate(vein) * .45);
    float nl = i.a.y; float3 lit = c * (.52 + .62 * saturate(nl)) + c * float3(1.1, 1.0, .5) * saturate(-nl) * .42;
    lit += .10 * pow(saturate(nl), 12); a *= i.a.x; return fin(float4(saturate(lit) * a, a), i.pos.xy);
}

Sprite MoteVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    // Fine grain: airborne dust, pollen in wind, sunlit motes, and debris orbiting a vortex.
    float4 r = h4(id * 2u + 701u), q = h4(id * 2u + 702u); float asp = res.x * res.w, t = clock.x, near = pow(r.x, 3), wdt = asp + .2;
    float dusty = w0.w, sunny = w1.z * (1 - w0.z) * step(w0.w, .01) * step(w1.y, .01) * .22, windy = w1.y * .5, amt = max(dusty, max(sunny, windy)); float2 p; float al, stretch = 0;
    bool orbit = w2.w > 0 && id < 260u;
    if (orbit) {
        float y = lerp(.30, .93, pow(r.y, .55)), rad = lerp(.05, .20, r.z) * (.55 + .9 * pow(y, 3)), a = q.x * 6.28 + t * lerp(2.6, .9, r.z);
        y -= frac(t * .05 + q.y) * .22 * (1 - r.z); p = float2(asp * .64 + .035 * sin(t * .11) + funnelAxis(y, t) + cos(a) * rad, y + sin(a) * rad * .16);
        al = w2.w * env.y * (.45 + .3 * sin(a)); amt = 1; near *= .55; stretch = abs(sin(a)) * .5;
    } else {
        float adv = wind.x * lerp(.7, 1.6, near) * (dusty + windy > 0 ? 1 : .12);
        float sw = .012 * sin(t * (.5 + q.z) + q.w * 30);
        p = float2(frac((q.x * wdt + adv + sw) / wdt) * wdt - .1, frac(r.z + .03 * sin(t * .3 + q.y * 20) + t * .006 * (q.z - .3)));
        float place = dusty > 0 ? smoothstep(.12, .85, p.y) : windy > 0 ? .7 : exp(-length(p - sun.xy) * 1.6);
        al = saturate((amt - r.y) * 6) * env.y * place; stretch = saturate(abs(wind.y) * 1.2) * (dusty + windy);
    }
    if (al <= .01) return nothing();
    float size = lerp(.0007, .0027, near); float2 c = corner(vid) * 2 - 1;
    Sprite o; o.pos = clip(p + c * size * float2(1 + 3.2 * stretch, 1) * 1.6); o.uv = c * 1.6; o.a = float4(al * lerp(.65, .42, near), near, orbit ? 1 : dusty, sunny > 0 ? 1 : 0); o.b = q; return o;
}
float4 MotePS(Sprite i) : SV_Target {
    float r = length(i.uv), a = exp(-r * r * 1.9) * smoothstep(1.6, 1.1, r) * i.a.x;
    float3 c = i.a.z > .5 ? lerp(float3(.55, .44, .31), float3(.86, .73, .54), i.b.x) : float3(.80, .78, .70);
    if (i.a.w > .5) { c = sunc.rgb; a *= .75; } return fin(float4(c * a, a), i.pos.xy);
}

// ---------------------------------------------------------------- lightning, splashes, settled snow
struct Seg { float2 a, b; float width, bright, u, kind; };
StructuredBuffer<Seg> Segs : register(t6);
Sprite SegVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    Seg s = Segs[id]; float2 c = corner(vid), d = s.b - s.a; float l = max(length(d), 1e-5); d /= l; float2 n = float2(-d.y, d.x);
    float w = s.kind < .5 ? s.width * 9 : s.width * 1.6; Sprite o;
    o.pos = clip(lerp(s.a - d * w * .25, s.b + d * w * .25, c.y) + n * (c.x * 2 - 1) * w); o.uv = float2(c.x * 2 - 1, c.y);
    o.a = float4(s.bright, s.kind, s.u, w); o.b = 0; return o;
}
float4 SegPS(Sprite i) : SV_Target {
    float x = abs(i.uv.x);
    if (i.a.y < .5) {
        float cov = Vol.SampleLevel(Clamp, i.pos.xy * res.zw, 0).a;
        float3 c = float3(.95, .97, 1) * smoothstep(.16, .05, x) + float3(.46, .58, 1) * (.42 * exp(-x * 7.5)) * smoothstep(1, .6, x);
        return fin(glow(saturate(c) * i.a.x * (1 - .62 * cov)), i.pos.xy);
    }
    float a = smoothstep(1, .3, x) * smoothstep(0, .3, i.uv.y) * smoothstep(1, .7, i.uv.y) * i.a.x;
    return fin(float4(saturate(amb.rgb * .7 + key.rgb * .45) * a, a), i.pos.xy);
}
struct Ledge { float x, w, y, h0, h1, seed; float2 pad; };
StructuredBuffer<Ledge> Ledges : register(t7);
Sprite LedgeVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    Ledge s = Ledges[id]; float2 c = corner(vid); float h = lerp(s.h0, s.h1, c.x), top = h * 1.35 + .002; Sprite o;
    o.pos = clip(float2(s.x + c.x * s.w, s.y + .0012 - c.y * top)); o.uv = float2(s.x + c.x * s.w, c.y * top); o.a = s.seed; o.b = 0;
    // Interpolated profile height travels in uv2 via b as endpoints.
    o.b = float4(s.x, s.w, s.h0, s.h1); return o;
}
float4 LedgePS(Sprite i) : SV_Target {
    float f = saturate((i.uv.x - i.b.x) / i.b.y), h = lerp(i.b.z, i.b.w, f); if (h < .0004) return 0;
    float n = (vnoise(float2(i.uv.x * 190, i.a.x)) - .5) * .22 + (vnoise(float2(i.uv.x * 60, i.a.x + 5)) - .5) * .28; float top = h * (1 + n);
    float a = smoothstep(0, max(1.6 * res.w, h * .22), top - i.uv.y) * .95 * env.x; float k = saturate(i.uv.y / top);
    float3 c = lerp(float3(.70, .78, .90), float3(.985, .99, 1), smoothstep(.0, .85, k)); c *= .96 + .06 * vnoise(i.uv * 900);
    return fin(float4(saturate(c) * a, a), i.pos.xy);
}

// ---------------------------------------------------------------- water on the glass
struct Drop { float2 p; float a, fac, up, down, tail, lean, seed, irr; float2 pad; };
StructuredBuffer<Drop> Drops : register(t8);
struct DropV { float4 pos : SV_Position; float2 q : TEXCOORD0; nointerpolation uint id : TEXCOORD1; };
DropV DropVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    Drop d = Drops[id]; float2 c = corner(vid); float m = 7 * glass.w, side = d.a * 1.14;
    float2 lo = float2(-side - m, -side * d.up - m), hi = float2(side + m, side * d.down + m), q = lerp(lo, hi, c); q.x += d.lean * q.y;
    DropV o; o.q = q; o.id = id; float2 p = (d.p + q) * res.zw; o.pos = float4(p.x * 2 - 1, 1 - p.y * 2, 0, 1); return o;
}
// Same field as water.rs `field`.
float4 DropPS(DropV i) : SV_Target {
    Drop d = Drops[i.id]; float v = i.q.y, u = i.q.x - d.lean * v;
    if (v < 0) { u *= 1 + d.tail * -v / d.a; v /= d.up; } else v /= d.down;
    float t = atan2(v, u + 1e-6), w = d.irr * (.050 * sin(2 * t + d.seed) + .040 * sin(3 * t + 1.7 * d.seed) + .022 * sin(5 * t + 2.3 * d.seed));
    float r2 = (u * u + v * v) / ((1 + w) * (1 + w)), s = (d.a * d.a - r2) / (2 * d.a);
    float ks = glass.x * s; if (ks < -5) discard; float e = exp(min(ks, 10.5)); return float4(e, e * d.a, e * d.fac, 0);
}
struct TileV { float4 pos : SV_Position; };
StructuredBuffer<uint2> Tiles : register(t9);
TileV TileVS(uint vid : SV_VertexID, uint id : SV_InstanceID) {
    float2 p = (Tiles[id] + corner(vid)) * 32 * res.zw; TileV o; o.pos = float4(p.x * 2 - 1, 1 - p.y * 2, 0, 1); return o;
}
float2 dropHeight(int2 c) {      // height px, field px
    float4 f = Field.Load(int3(c, 0)); if (f.r < 1e-3) return float2(0, -9);
    float s = log(f.r) / glass.x, a = f.g / f.r, k = a * glass.y; return float2(s > 0 ? f.b / f.r * (sqrt(k * k + 2 * a * s) - k) : 0, s);
}
float filmHeight(float2 px) {
    float2 uv = px / (glass.z * filmsz.xy), st = uv * filmsz.xy - .5, f = frac(st); st -= f;
    float2 a = f * f, b = a * f, x0 = (1 - 3 * f + 3 * a - b) / 6, x1 = (4 - 6 * a + 3 * b) / 6, x3 = b / 6, x2 = 1 - x0 - x1 - x3, g0 = x0 + x1, g1 = x2 + x3;
    float2 t0 = (st - .5 + x1 / g0) / filmsz.xy, t1 = (st + 1.5 + x3 / g1) / filmsz.xy;
    return ((Film.SampleLevel(Clamp, t0, 0) * g0.x + Film.SampleLevel(Clamp, float2(t1.x, t0.y), 0) * g1.x) * g0.y + (Film.SampleLevel(Clamp, float2(t0.x, t1.y), 0) * g0.x + Film.SampleLevel(Clamp, t1, 0) * g1.x) * g1.y) * 2 * glass.w;
}
// Surroundings seen through or off the water: bright overcast above, dim ground below, soft window band.
float3 around(float3 d) {
    float up = -d.y; float3 sky = lerp(saturate(amb.rgb * .75 + key.rgb * .55), saturate(amb.rgb * 1.05 + key.rgb * .18), saturate(up * 1.3)), ground = amb.rgb * .20 + .010;
    float3 c = lerp(ground, sky, smoothstep(-.22, .30, up));
    if (w1.z > 0) c += sunc.rgb * .5 * w1.z * smoothstep(.55, 1.0, dot(normalize(d.xy + 1e-4), normalize(sun.xy - float2(.5 * res.x * res.w, .62)))) * saturate(length(d.xy) * 1.4);
    return c;
}
float4 WaterPS(TileV i) : SV_Target {
    int2 c = (int2)i.pos.xy; float2 px = i.pos.xy; float2 m = dropHeight(c), l = dropHeight(c - int2(1, 0)), r = dropHeight(c + int2(1, 0)), u = dropHeight(c - int2(0, 1)), d = dropHeight(c + int2(0, 1));
    float aa = .55 + .10 * glass.w, cov = smoothstep(-aa, aa, m.y), film = 0; float2 g = float2(r.x - l.x, d.x - u.x) * .5; float h = m.x; float4 o = 0; float2 e = env.zz;
    float fh = filmHeight(px);
    if (fh > .02 * glass.w && cov < 1) {
        float2 fg = float2(filmHeight(px + float2(1.5, 0)) - filmHeight(px - float2(1.5, 0)), filmHeight(px + float2(0, 1.5)) - filmHeight(px - float2(0, 1.5))) / 3;
        // The film breaks up as it thins, so its border follows the glass instead of a stripe.
        float br = vnoise(px / (3.4 * glass.w)) * .55 + vnoise(px / (9 * glass.w) + 7) * .45; film = smoothstep(.05, .22, fh / glass.w - .16 * br);
        float3 n = normalize(float3(-fg * 5.5, 1)); float side = saturate(length(fg) * 6);
        float3 w = around(refract(float3(0, 0, -1), n, .75) * float3(1, 1, 1)); float a = film * (.045 + .30 * side); o = float4(w * a, a);
    }
    if (cov > 0) {
        float3 n = normalize(float3(-g, 1)), V = float3(0, 0, 1); float cosv = saturate(n.z), F = .0204 + .9796 * pow(1 - cosv, 5);
        float3 T = refract(-V, n, 1 / 1.333), R = reflect(-V, n);
        // Exit through the flat glass bends the ray again; total reflection at the steep rim is what darkens it.
        float2 bend = T.xy * 1.333; float tilt = length(bend); float3 D = float3(bend * min(1, .98 / max(tilt, 1e-3)), 0);
        float3 through = around(D); float thick = h / glass.w;
        float3 refl = around(float3(R.xy, 0)) * F; float3 H = normalize(normalize(float3(ldir.x * .8 - .25, -.72, .75)) + V);
        float nh = saturate(dot(n, H)); float spec = pow(nh, 420) * 1.25 + pow(nh, 60) * .10;
        // A dim opposite glint: light focused on the far wall of the drop.
        float ca = pow(saturate(dot(normalize(float3(-g * 1.15, 1)), normalize(float3(.18, .62, .82)))), 26) * .30;
        float3 sc = saturate(key.rgb * 1.05 + .12) * spec + key.rgb * ca; float4 w;
        if (filmsz.z > .5) {
            float2 off = bend * (h * .55 + 9 * glass.w * saturate(thick / 6));
            float3 bg = Desk.SampleLevel(Clamp, (px + off * 1.6) * res.zw, 0).rgb; bg *= exp(-float3(.018, .007, .005) * thick);
            float rim = smoothstep(.62, .96, tilt); bg = lerp(bg, through, rim * .55); w = float4(saturate(bg * (1 - F) + refl + sc), 1);
        } else {
            // Without the desktop's pixels we only claim what we know: where rays bend a lot, you see the
            // surroundings; where they barely bend, you still see the desktop itself.
            float a = smoothstep(.05, .80, tilt) * .74 + .035; w = float4(through * a, a) * (1 - F); w += float4(refl, F * .9); w.rgb += sc; w.a = max(w.a, max(w.r, max(w.g, w.b)));
        }
        w = saturate(w); o = o * (1 - cov) + w * cov;
    }
    return fin(o * e.x, px);
}
