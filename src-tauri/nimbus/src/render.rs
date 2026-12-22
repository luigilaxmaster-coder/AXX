//! D3D11 renderer over DirectComposition. Same passes for the desktop and for offscreen captures.
use crate::domain::Quality;
use crate::stage::{LedgeColumn, Segment, Stage};
use crate::water::{COT, GpuDrop};
use std::collections::VecDeque;
use windows::Foundation::TypedEventHandler;
use windows::Graphics::Capture::*;
use windows::Graphics::DirectX::Direct3D11::IDirect3DDevice;
use windows::Graphics::DirectX::DirectXPixelFormat;
use windows::Win32::Foundation::*;
use windows::Win32::Graphics::Direct3D::*;
use windows::Win32::Graphics::Direct3D11::*;
use windows::Win32::Graphics::DirectComposition::*;
use windows::Win32::Graphics::Dxgi::Common::*;
use windows::Win32::Graphics::Dxgi::*;
use windows::Win32::Graphics::Gdi::HMONITOR;
use windows::Win32::System::Threading::WaitForSingleObject;
use windows::Win32::System::WinRT::Direct3D11::*;
use windows::Win32::System::WinRT::Graphics::Capture::IGraphicsCaptureItemInterop;
use windows::core::{Interface, Result, factory};

const TILE: f32 = 32.0;

/// Rendering cost, from richest to lightest. Optics, coalescence and alpha never change.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Tier {
    pub name: &'static str,
    pub divisor: u32,
    pub steps: f32,
    pub light_steps: f32,
    pub particles: f32,
    /// Presents every n-th refresh.
    pub interval: u32,
}
pub const TIERS: [Tier; 5] = [
    Tier { name: "alta", divisor: 2, steps: 52.0, light_steps: 6.0, particles: 1.0, interval: 1 },
    Tier { name: "equilibrada", divisor: 3, steps: 40.0, light_steps: 5.0, particles: 1.0, interval: 1 },
    Tier { name: "ligera", divisor: 4, steps: 28.0, light_steps: 4.0, particles: 0.85, interval: 1 },
    Tier { name: "mínima", divisor: 6, steps: 18.0, light_steps: 3.0, particles: 0.65, interval: 1 },
    Tier { name: "eco 30", divisor: 6, steps: 18.0, light_steps: 3.0, particles: 0.65, interval: 2 },
];

/// Moves between tiers on sustained evidence only.
#[derive(Debug, Clone)]
pub struct Governor {
    pub tier: usize,
    auto: bool,
    window: Vec<f32>,
    elapsed: f32,
    over: u32,
    calm: f32,
    pub changes: u32,
}
impl Governor {
    pub fn new(q: Quality, battery: bool) -> Self {
        let tier = match q {
            Quality::High => 0,
            Quality::Eco => 4,
            Quality::Auto if battery => 2,
            _ => 1,
        };
        Self { tier, auto: q == Quality::Auto, window: vec![], elapsed: 0.0, over: 0, calm: 0.0, changes: 0 }
    }
    pub fn current(&self) -> Tier {
        TIERS[self.tier]
    }
    /// `interval` is the time between presents, `gpu` the measured GPU time; both in ms.
    pub fn observe(&mut self, interval: f32, gpu: f32, refresh: f32) {
        if !self.auto {
            return;
        }
        self.window.push(interval);
        self.elapsed += interval;
        if self.elapsed < 2000.0 {
            return;
        }
        self.window.sort_by(f32::total_cmp);
        let p95 = self.window[(self.window.len() - 1) * 95 / 100];
        let budget = refresh * self.current().interval as f32;
        // Late frames with an idle GPU are somebody else's fault: less detail would not help.
        // GPU time also counts waiting behind other programs: while frames stay on time it only costs detail down to "ligera".
        let late = (p95 > budget * 1.35 && gpu > budget * 0.45) || (gpu > budget * 0.85 && self.tier < 2);
        self.over = if late { self.over + 1 } else { 0 };
        self.calm = if gpu < budget * 0.42 && p95 < budget * 1.25 { self.calm + self.elapsed } else { 0.0 };
        self.window.clear();
        self.elapsed = 0.0;
        if self.over >= 2 && self.tier + 1 < TIERS.len() {
            self.tier += 1;
        } else if self.calm >= 10_000.0 && self.tier > 0 {
            self.tier -= 1;
        } else {
            return;
        }
        (self.over, self.calm) = (0, 0.0);
        self.changes += 1;
    }
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Frame {
    res: [f32; 4],
    clock: [f32; 4],
    env: [f32; 4],
    w0: [f32; 4],
    w1: [f32; 4],
    w2: [f32; 4],
    w3: [f32; 4],
    wind: [f32; 4],
    sun: [f32; 4],
    sunc: [f32; 4],
    key: [f32; 4],
    amb: [f32; 4],
    ldir: [f32; 4],
    flash: [f32; 4],
    moon: [f32; 4],
    glass: [f32; 4],
    filmsz: [f32; 4],
}

struct Target {
    texture: ID3D11Texture2D,
    rtv: ID3D11RenderTargetView,
    srv: ID3D11ShaderResourceView,
    w: u32,
    h: u32,
}

#[derive(Default)]
struct List {
    buffer: Option<ID3D11Buffer>,
    srv: Option<ID3D11ShaderResourceView>,
    capacity: usize,
}

struct Query {
    disjoint: ID3D11Query,
    begin: ID3D11Query,
    end: ID3D11Query,
}

macro_rules! programs {
    ($name:ident, $shader:ident, $create:ident: $($entry:ident),*) => {
        #[allow(non_snake_case)]
        struct $name { $($entry: $shader),* }
        impl $name {
            fn new(d: &ID3D11Device) -> Result<Self> {
                Ok(Self { $($entry: unsafe {
                    let mut s = None;
                    d.$create(include_bytes!(concat!(env!("OUT_DIR"), "/", stringify!($entry))), None, Some(&mut s))?;
                    s.unwrap()
                }),* })
            }
        }
    };
}
programs!(Vertex, ID3D11VertexShader, CreateVertexShader: FullVS, RainVS, SnowVS, LeafVS, MoteVS, SegVS, LedgeVS, DropVS, TileVS);
programs!(Pixel, ID3D11PixelShader, CreatePixelShader:
    CloudPS, FogPS, VortexPS, AuroraPS, ResolvePS, ShaftPS, SkyPS, OceanPS, RainPS, SnowPS, LeafPS, MotePS, SegPS, LedgePS, DropPS, WaterPS);

/// The device and everything that does not depend on the surface size. Kept warm between scenes.
pub struct Gpu {
    device: ID3D11Device,
    ctx: ID3D11DeviceContext,
    vs: Vertex,
    ps: Pixel,
    constants: ID3D11Buffer,
    noise: ID3D11ShaderResourceView,
    wrap: ID3D11SamplerState,
    clamp: ID3D11SamplerState,
    over: ID3D11BlendState,
    add: ID3D11BlendState,
    raster: ID3D11RasterizerState,
    pub adapter: String,
}

impl Gpu {
    pub fn new() -> Result<Self> {
        unsafe {
            let (mut device, mut ctx) = (None, None);
            D3D11CreateDevice(
                None::<&IDXGIAdapter>, D3D_DRIVER_TYPE_HARDWARE, HMODULE::default(), D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                Some(&[D3D_FEATURE_LEVEL_11_0]), D3D11_SDK_VERSION, Some(&mut device), None, Some(&mut ctx),
            )?;
            let (device, ctx): (ID3D11Device, ID3D11DeviceContext) = (device.unwrap(), ctx.unwrap());
            let desc = device.cast::<IDXGIDevice>()?.GetAdapter()?.GetDesc()?;
            let adapter = String::from_utf16_lossy(&desc.Description).trim_end_matches('\0').to_string();
            let mut constants = None;
            device.CreateBuffer(&D3D11_BUFFER_DESC {
                ByteWidth: size_of::<Frame>() as u32, Usage: D3D11_USAGE_DYNAMIC, BindFlags: D3D11_BIND_CONSTANT_BUFFER.0 as u32,
                CPUAccessFlags: D3D11_CPU_ACCESS_WRITE.0 as u32, ..Default::default()
            }, None, Some(&mut constants))?;
            let sampler = |mode| -> Result<ID3D11SamplerState> {
                let mut s = None;
                device.CreateSamplerState(&D3D11_SAMPLER_DESC {
                    Filter: D3D11_FILTER_MIN_MAG_MIP_LINEAR, AddressU: mode, AddressV: mode, AddressW: mode, MaxLOD: f32::MAX,
                    ComparisonFunc: D3D11_COMPARISON_NEVER, ..Default::default()
                }, Some(&mut s))?;
                Ok(s.unwrap())
            };
            let blend = |src, dst| -> Result<ID3D11BlendState> {
                let mut desc = D3D11_BLEND_DESC::default();
                desc.RenderTarget[0] = D3D11_RENDER_TARGET_BLEND_DESC {
                    BlendEnable: true.into(), SrcBlend: src, DestBlend: dst, BlendOp: D3D11_BLEND_OP_ADD,
                    SrcBlendAlpha: src, DestBlendAlpha: dst, BlendOpAlpha: D3D11_BLEND_OP_ADD, RenderTargetWriteMask: 15,
                };
                let mut b = None;
                device.CreateBlendState(&desc, Some(&mut b))?;
                Ok(b.unwrap())
            };
            let mut raster = None;
            device.CreateRasterizerState(&D3D11_RASTERIZER_DESC { FillMode: D3D11_FILL_SOLID, CullMode: D3D11_CULL_NONE, DepthClipEnable: true.into(), ..Default::default() }, Some(&mut raster))?;
            Ok(Self {
                vs: Vertex::new(&device)?,
                ps: Pixel::new(&device)?,
                constants: constants.unwrap(),
                noise: noise_texture(&device, &ctx)?,
                wrap: sampler(D3D11_TEXTURE_ADDRESS_WRAP)?,
                clamp: sampler(D3D11_TEXTURE_ADDRESS_CLAMP)?,
                over: blend(D3D11_BLEND_ONE, D3D11_BLEND_INV_SRC_ALPHA)?,
                add: blend(D3D11_BLEND_ONE, D3D11_BLEND_ONE)?,
                raster: raster.unwrap(),
                adapter,
                device,
                ctx,
            })
        }
    }

    pub fn lost(&self) -> bool {
        unsafe { self.device.GetDeviceRemovedReason() }.is_err()
    }

    fn target(&self, w: u32, h: u32, format: DXGI_FORMAT) -> Result<Target> {
        unsafe {
            let mut texture = None;
            self.device.CreateTexture2D(&D3D11_TEXTURE2D_DESC {
                Width: w, Height: h, MipLevels: 1, ArraySize: 1, Format: format, SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
                Usage: D3D11_USAGE_DEFAULT, BindFlags: (D3D11_BIND_RENDER_TARGET.0 | D3D11_BIND_SHADER_RESOURCE.0) as u32, ..Default::default()
            }, None, Some(&mut texture))?;
            let texture: ID3D11Texture2D = texture.unwrap();
            let (mut rtv, mut srv) = (None, None);
            self.device.CreateRenderTargetView(&texture, None, Some(&mut rtv))?;
            self.device.CreateShaderResourceView(&texture, None, Some(&mut srv))?;
            Ok(Target { texture, rtv: rtv.unwrap(), srv: srv.unwrap(), w, h })
        }
    }

    fn upload<T: Copy>(&self, list: &mut List, data: &[T]) -> Result<()> {
        unsafe {
            if list.capacity < data.len() || list.buffer.is_none() {
                let capacity = data.len().next_power_of_two().max(256);
                let stride = size_of::<T>() as u32;
                let mut b = None;
                self.device.CreateBuffer(&D3D11_BUFFER_DESC {
                    ByteWidth: capacity as u32 * stride, Usage: D3D11_USAGE_DYNAMIC, BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32,
                    CPUAccessFlags: D3D11_CPU_ACCESS_WRITE.0 as u32, MiscFlags: D3D11_RESOURCE_MISC_BUFFER_STRUCTURED.0 as u32, StructureByteStride: stride,
                }, None, Some(&mut b))?;
                let mut srv = None;
                self.device.CreateShaderResourceView(b.as_ref().unwrap(), None, Some(&mut srv))?;
                *list = List { buffer: b, srv, capacity };
            }
            let b = list.buffer.as_ref().unwrap();
            let mut m = D3D11_MAPPED_SUBRESOURCE::default();
            self.ctx.Map(b, 0, D3D11_MAP_WRITE_DISCARD, 0, Some(&mut m))?;
            std::ptr::copy_nonoverlapping(data.as_ptr(), m.pData as *mut T, data.len());
            self.ctx.Unmap(b, 0);
            Ok(())
        }
    }
}

enum Output {
    Window { chain: IDXGISwapChain2, waitable: HANDLE, _comp: (IDCompositionDevice, IDCompositionTarget, IDCompositionVisual) },
    Offscreen,
}

/// Surfaces for one scene at one size.
pub struct Canvas {
    pub w: u32,
    pub h: u32,
    output: Output,
    back: Target,
    volume: Option<[Target; 4]>,
    history: usize,
    old_history: Option<Target>,
    field: Option<Target>,
    film: Option<(ID3D11Texture2D, ID3D11ShaderResourceView)>,
    drops: List,
    tiles: List,
    segments: List,
    ledges: List,
    queries: VecDeque<Query>,
    pub gpu_ms: f32,
    frame: u32,
    scratch: Scratch,
}
#[derive(Default)]
struct Scratch {
    drops: Vec<GpuDrop>,
    film: Vec<u16>,
    segments: Vec<Segment>,
    ledges: Vec<LedgeColumn>,
    wet: Vec<bool>,
    tiles: Vec<[u32; 2]>,
}

impl Canvas {
    fn build(w: u32, h: u32, output: Output, back: Target) -> Self {
        Self {
            w, h, output, back, volume: None, history: 0, old_history: None, field: None, film: None, drops: List::default(),
            tiles: List::default(), segments: List::default(), ledges: List::default(), queries: VecDeque::new(), gpu_ms: 0.0,
            frame: 0, scratch: Scratch::default(),
        }
    }

    pub fn offscreen(gpu: &Gpu, w: u32, h: u32) -> Result<Self> {
        Ok(Self::build(w, h, Output::Offscreen, gpu.target(w, h, DXGI_FORMAT_B8G8R8A8_UNORM)?))
    }

    pub fn window(gpu: &Gpu, hwnd: HWND, w: u32, h: u32) -> Result<Self> {
        unsafe {
            let dxgi: IDXGIDevice = gpu.device.cast()?;
            let factory: IDXGIFactory2 = dxgi.GetAdapter()?.GetParent()?;
            let chain: IDXGISwapChain2 = factory.CreateSwapChainForComposition(&dxgi, &DXGI_SWAP_CHAIN_DESC1 {
                Width: w, Height: h, Format: DXGI_FORMAT_B8G8R8A8_UNORM, SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
                BufferUsage: DXGI_USAGE_RENDER_TARGET_OUTPUT, BufferCount: 2, Scaling: DXGI_SCALING_STRETCH,
                SwapEffect: DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL, AlphaMode: DXGI_ALPHA_MODE_PREMULTIPLIED,
                Flags: DXGI_SWAP_CHAIN_FLAG_FRAME_LATENCY_WAITABLE_OBJECT.0 as u32, ..Default::default()
            }, None)?.cast()?;
            chain.SetMaximumFrameLatency(1)?;
            let waitable = chain.GetFrameLatencyWaitableObject();
            let comp: IDCompositionDevice = DCompositionCreateDevice(&dxgi)?;
            let target = comp.CreateTargetForHwnd(hwnd, true)?;
            let visual = comp.CreateVisual()?;
            visual.SetContent(&chain)?;
            target.SetRoot(&visual)?;
            // Buffer 0 is always the next one to draw in D3D11 flip chains.
            let texture: ID3D11Texture2D = chain.GetBuffer(0)?;
            let mut rtv = None;
            gpu.device.CreateRenderTargetView(&texture, None, Some(&mut rtv))?;
            let rtv: ID3D11RenderTargetView = rtv.unwrap();
            // First committed frame is fully transparent: no flash.
            gpu.ctx.ClearRenderTargetView(&rtv, &[0.0; 4]);
            chain.Present(0, DXGI_PRESENT(0)).ok()?;
            comp.Commit()?;
            let back = Target { srv: gpu.noise.clone(), texture, rtv, w, h };
            Ok(Self::build(w, h, Output::Window { chain, waitable, _comp: (comp, target, visual) }, back))
        }
    }

    /// Sleeps until the compositor wants another frame.
    pub fn wait(&self) {
        if let Output::Window { waitable, .. } = &self.output {
            unsafe { WaitForSingleObject(*waitable, 200) };
        }
    }

    pub fn present(&self, interval: u32) -> Result<()> {
        match &self.output {
            Output::Window { chain, .. } => unsafe { chain.Present(interval, DXGI_PRESENT(0)).ok() },
            Output::Offscreen => Ok(()),
        }
    }

    /// (presents shown, refreshes elapsed) as counted by DXGI, when the compositor reports them.
    pub fn displayed(&self) -> Option<(u32, u32)> {
        let Output::Window { chain, .. } = &self.output else { return None };
        let mut s = DXGI_FRAME_STATISTICS::default();
        let ok = unsafe { chain.GetFrameStatistics(&mut s) }.is_ok()
            || chain.cast::<IDXGISwapChainMedia>().is_ok_and(|m| {
                let mut x = DXGI_FRAME_STATISTICS_MEDIA::default();
                let ok = unsafe { m.GetFrameStatisticsMedia(&mut x) }.is_ok();
                (s.PresentCount, s.PresentRefreshCount) = (x.PresentCount, x.PresentRefreshCount);
                ok
            });
        (ok && s.PresentRefreshCount > 0).then_some((s.PresentCount, s.PresentRefreshCount))
    }

    /// Bytes of explicit textures and buffers.
    pub fn memory(&self) -> usize {
        let px = |t: &Target, b: usize| t.w as usize * t.h as usize * b;
        px(&self.back, 4) * if matches!(self.output, Output::Offscreen) { 1 } else { 2 }
            + self.volume.iter().flatten().map(|t| px(t, 8)).sum::<usize>()
            + self.field.iter().map(|t| px(t, 8)).sum::<usize>()
            + 64 * 64 * 64 * 4 * 8 / 7
    }

    pub fn draw(&mut self, gpu: &Gpu, stage: &Stage, tier: &Tier, desktop: Option<&ID3D11ShaderResourceView>) -> Result<()> {
        let (w, h) = (self.w as f32, self.h as f32);
        let (look, env, plan) = (stage.plan.look, stage.envelope(), &stage.plan);
        let aspect = w / h;
        let i = plan.intensity;
        // Intensity moves the amount of weather, not a global alpha.
        let strength = 0.55 + 0.6 * i;
        let volumetric = look.volumetric();
        let (vw, vh) = (self.w.div_ceil(tier.divisor), self.h.div_ceil(tier.divisor));
        if volumetric && self.volume.as_ref().is_none_or(|v| v[0].w != vw || v[0].h != vh) {
            let make = || gpu.target(vw, vh, DXGI_FORMAT_R16G16B16A16_FLOAT);
            let next = [make()?, make()?, make()?, make()?];
            // The old history survives one frame so that a tier change does not flicker.
            self.old_history = self.volume.replace(next).map(|v| { let mut v = Vec::from(v); v.swap_remove(1 + self.history) });
            self.history = 0;
        }
        if stage.water.is_some() && self.field.is_none() {
            self.field = Some(gpu.target(self.w, self.h, DXGI_FORMAT_R16G16B16A16_FLOAT)?);
        }
        let sun_low = ((look.sun_pos[1] - 0.12) / 0.74).clamp(0.0, 1.0);
        let sx = look.sun_pos[0] * aspect;
        // The sun drifts slowly, rising at dawn and sinking at sunset.
        let travel = stage.t / plan.duration.max(1.0) * 0.045;
        let sy = look.sun_pos[1] + if look.sun > 0.0 && sun_low > 0.5 { if look.sun_pos[0] < 0.5 { 0.03 - travel } else { travel - 0.02 } } else { -travel * 0.3 };
        let light = if look.sun > 0.0 {
            let n = |v: [f32; 3]| { let l = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt(); [v[0] / l, v[1] / l, v[2] / l] };
            n([(look.sun_pos[0] - 0.5) * 1.6, (sy - 0.42) * 1.8, if sun_low > 0.5 { 0.15 } else { -0.55 }])
        } else if look.moon > 0.0 { [0.60, -0.50, -0.30] } else { [0.50, -0.52, -0.69] };
        let (k, scale, cell, fw, fh) = stage.water.as_ref().map_or((0.6, h / 1080.0, 6.0, 1.0, 1.0), |w| (w.k(), w.scale, w.film_cell(), w.film_w as f32, w.film_h as f32));
        let c3 = |c: [f32; 3], a: f32| [c[0], c[1], c[2], a];
        let frame = Frame {
            res: [w, h, 1.0 / w, 1.0 / h],
            clock: [stage.t + 40.0 + (plan.seed % 512) as f32, 1.0 / 60.0, self.frame as f32, (plan.seed % 100_003) as f32],
            env: [env.sky, env.fall, env.glass, i],
            w0: [(look.cloud * (0.72 + 0.37 * i)).min(1.0), look.fog * strength, (look.rain * strength).min(1.0), look.dust * strength],
            w1: [(look.snow * strength).min(1.0), (look.leaves * strength).min(1.0), look.sun, look.moon],
            w2: [look.stars, look.aurora * strength.min(1.0), look.ocean, look.vortex],
            w3: [look.veil * (0.5 + 0.5 * i), look.rainbow, look.lightning, look.cloud_dark],
            wind: [stage.drift, stage.gust, stage.gust * 0.42, stage.drift_prev],
            sun: [sx, sy, 0.034 + 0.008 * sun_low, 1.0 - sun_low],
            sunc: c3(look.sun_color, look.cloud.min(1.0)),
            key: c3(look.key, look.cloud_reach * (0.25 + 0.75 * env.sky)),
            amb: c3(look.ambient, tier.steps),
            ldir: c3(light, tier.light_steps),
            flash: stage.flash,
            moon: [0.80 * aspect, 0.205, 0.060, look.moon_phase],
            glass: [k, COT, cell, scale],
            filmsz: [fw, fh, desktop.is_some() as u32 as f32, tier.divisor as f32],
        };
        unsafe {
            let ctx = &gpu.ctx;
            let mut m = D3D11_MAPPED_SUBRESOURCE::default();
            ctx.Map(&gpu.constants, 0, D3D11_MAP_WRITE_DISCARD, 0, Some(&mut m))?;
            *(m.pData as *mut Frame) = frame;
            ctx.Unmap(&gpu.constants, 0);
            let query = self.begin_timing(gpu)?;
            let constants = [Some(gpu.constants.clone())];
            ctx.VSSetConstantBuffers(0, Some(&constants));
            ctx.PSSetConstantBuffers(0, Some(&constants));
            let samplers = [Some(gpu.wrap.clone()), Some(gpu.clamp.clone())];
            ctx.PSSetSamplers(0, Some(&samplers));
            ctx.RSSetState(&gpu.raster);
            ctx.PSSetShaderResources(0, Some(&[Some(gpu.noise.clone())]));
            let into = |t: &Target, blend: Option<&ID3D11BlendState>, clear: bool| {
                ctx.PSSetShaderResources(1, Some(&[None, None, None]));
                if clear {
                    ctx.ClearRenderTargetView(&t.rtv, &[0.0; 4]);
                }
                ctx.OMSetRenderTargets(Some(&[Some(t.rtv.clone())]), None);
                ctx.OMSetBlendState(blend, None, u32::MAX);
                ctx.RSSetViewports(Some(&[D3D11_VIEWPORT { Width: t.w as f32, Height: t.h as f32, MaxDepth: 1.0, ..Default::default() }]));
            };
            let full = |ps: &ID3D11PixelShader| {
                ctx.IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
                ctx.VSSetShader(&gpu.vs.FullVS, None);
                ctx.PSSetShader(ps, None);
                ctx.Draw(3, 0);
            };
            let sprites = |vs: &ID3D11VertexShader, ps: &ID3D11PixelShader, n: u32| {
                ctx.IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
                ctx.VSSetShader(vs, None);
                ctx.PSSetShader(ps, None);
                ctx.DrawInstanced(4, n, 0, 0);
            };
            let mut sky_volume = None;
            if let Some(v) = self.volume.as_ref().filter(|_| volumetric) {
                into(&v[0], Some(&gpu.over), true);
                for (on, ps) in [(look.aurora, &gpu.ps.AuroraPS), (look.vortex, &gpu.ps.VortexPS), (look.cloud, &gpu.ps.CloudPS), (look.fog + look.dust, &gpu.ps.FogPS)] {
                    if on > 0.0 {
                        full(ps);
                    }
                }
                let (past, next) = (&v[1 + self.history], &v[2 - self.history]);
                let old = self.old_history.take();
                into(next, None, false);
                ctx.PSSetShaderResources(1, Some(&[Some(v[0].srv.clone()), Some(old.as_ref().unwrap_or(past).srv.clone())]));
                full(&gpu.ps.ResolvePS);
                self.history = 1 - self.history;
                if look.sun > 0.0 {
                    into(&v[3], None, false);
                    ctx.PSSetShaderResources(1, Some(&[Some(next.srv.clone())]));
                    full(&gpu.ps.ShaftPS);
                }
                sky_volume = Some((next.srv.clone(), v[3].srv.clone()));
            }
            // Water surface first, while no target depends on it.
            let mut tiles = 0;
            if let (Some(water), Some(field)) = (&stage.water, &self.field) {
                water.snapshot(&mut self.scratch.drops);
                tiles = wet_tiles(water, &self.scratch.drops, self.w, self.h, &mut self.scratch.wet, &mut self.scratch.tiles);
                if tiles > 0 {
                    gpu.upload(&mut self.drops, &self.scratch.drops)?;
                    gpu.upload(&mut self.tiles, &self.scratch.tiles)?;
                    if self.film.is_none() || water.film_live() {
                        water.film_texture(&mut self.scratch.film);
                        if self.film.is_none() {
                            let mut t = None;
                            gpu.device.CreateTexture2D(&D3D11_TEXTURE2D_DESC {
                                Width: water.film_w as u32, Height: water.film_h as u32, MipLevels: 1, ArraySize: 1, Format: DXGI_FORMAT_R16_UNORM,
                                SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 }, Usage: D3D11_USAGE_DEFAULT, BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32, ..Default::default()
                            }, None, Some(&mut t))?;
                            let t: ID3D11Texture2D = t.unwrap();
                            let mut s = None;
                            gpu.device.CreateShaderResourceView(&t, None, Some(&mut s))?;
                            self.film = Some((t, s.unwrap()));
                        }
                        ctx.UpdateSubresource(&self.film.as_ref().unwrap().0, 0, None, self.scratch.film.as_ptr() as _, water.film_w as u32 * 2, 0);
                    }
                    into(field, Some(&gpu.add), true);
                    ctx.VSSetShaderResources(8, Some(&[self.drops.srv.clone()]));
                    ctx.PSSetShaderResources(8, Some(&[self.drops.srv.clone()]));
                    sprites(&gpu.vs.DropVS, &gpu.ps.DropPS, self.scratch.drops.len() as u32);
                }
            }
            into(&self.back, Some(&gpu.over), true);
            if let Some((v, shaft)) = &sky_volume {
                ctx.PSSetShaderResources(1, Some(&[Some(v.clone()), Some(shaft.clone())]));
            }
            if volumetric || look.stars + look.moon + look.sun + look.veil + look.rainbow > 0.0 {
                full(&gpu.ps.SkyPS);
            }
            if look.ocean > 0.0 {
                full(&gpu.ps.OceanPS);
            }
            let count = |n: f32| (n * tier.particles * (aspect / 1.777).max(0.4)) as u32;
            if look.vortex + look.dust + look.leaves > 0.0 || (look.sun > 0.0 && look.rain == 0.0) {
                sprites(&gpu.vs.MoteVS, &gpu.ps.MotePS, count(900.0));
            }
            if look.leaves > 0.0 {
                ctx.IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
                ctx.VSSetShader(&gpu.vs.LeafVS, None);
                ctx.PSSetShader(&gpu.ps.LeafPS, None);
                ctx.DrawInstanced(96, count(46.0), 0, 0);
            }
            if look.rain > 0.0 {
                sprites(&gpu.vs.RainVS, &gpu.ps.RainPS, count(1500.0));
            }
            if look.snow > 0.0 {
                sprites(&gpu.vs.SnowVS, &gpu.ps.SnowPS, count(850.0));
                stage.ledge_columns(&mut self.scratch.ledges);
                if !self.scratch.ledges.is_empty() {
                    gpu.upload(&mut self.ledges, &self.scratch.ledges)?;
                    ctx.VSSetShaderResources(7, Some(&[self.ledges.srv.clone()]));
                    sprites(&gpu.vs.LedgeVS, &gpu.ps.LedgePS, self.scratch.ledges.len() as u32);
                }
            }
            stage.segments(&mut self.scratch.segments);
            if !self.scratch.segments.is_empty() {
                gpu.upload(&mut self.segments, &self.scratch.segments)?;
                ctx.VSSetShaderResources(6, Some(&[self.segments.srv.clone()]));
                sprites(&gpu.vs.SegVS, &gpu.ps.SegPS, self.scratch.segments.len() as u32);
            }
            if tiles > 0 {
                let field = self.field.as_ref().unwrap();
                ctx.PSSetShaderResources(3, Some(&[Some(field.srv.clone()), Some(self.film.as_ref().unwrap().1.clone()), desktop.cloned()]));
                ctx.VSSetShaderResources(9, Some(&[self.tiles.srv.clone()]));
                sprites(&gpu.vs.TileVS, &gpu.ps.WaterPS, tiles);
            }
            ctx.PSSetShaderResources(1, Some(&[None, None, None, None, None]));
            ctx.End(&query.end);
            ctx.End(&query.disjoint);
            self.queries.push_back(query);
        }
        self.frame += 1;
        Ok(())
    }

    /// GPU time of a frame already finished; never stalls waiting for one.
    fn begin_timing(&mut self, gpu: &Gpu) -> Result<Query> {
        unsafe {
            let ready = self.queries.len() >= 4 && {
                let q = &self.queries[0];
                let (mut d, mut a, mut b) = (D3D11_QUERY_DATA_TIMESTAMP_DISJOINT::default(), 0u64, 0u64);
                let no_flush = D3D11_ASYNC_GETDATA_DONOTFLUSH.0 as u32;
                let get = |q: &ID3D11Query, p: *mut core::ffi::c_void, n: usize| {
                    // S_FALSE means "not yet" and still counts as success, so check the value too.
                    gpu.ctx.GetData(q, Some(p), n as u32, no_flush).is_ok()
                };
                let ok = get(&q.disjoint, &mut d as *mut _ as _, size_of_val(&d)) && get(&q.begin, &mut a as *mut _ as _, 8) && get(&q.end, &mut b as *mut _ as _, 8);
                if ok && !d.Disjoint.as_bool() && d.Frequency > 0 && b > a {
                    let ms = (b - a) as f32 * 1000.0 / d.Frequency as f32;
                    self.gpu_ms = if self.gpu_ms == 0.0 { ms } else { self.gpu_ms + (ms - self.gpu_ms) * 0.1 };
                }
                true
            };
            let q = if ready { self.queries.pop_front().unwrap() } else {
                let make = |kind| -> Result<ID3D11Query> {
                    let mut q = None;
                    gpu.device.CreateQuery(&D3D11_QUERY_DESC { Query: kind, MiscFlags: 0 }, Some(&mut q))?;
                    Ok(q.unwrap())
                };
                Query { disjoint: make(D3D11_QUERY_TIMESTAMP_DISJOINT)?, begin: make(D3D11_QUERY_TIMESTAMP)?, end: make(D3D11_QUERY_TIMESTAMP)? }
            };
            gpu.ctx.Begin(&q.disjoint);
            gpu.ctx.End(&q.begin);
            Ok(q)
        }
    }

    /// Laboratory only: premultiplied BGRA of an offscreen canvas.
    pub fn read(&self, gpu: &Gpu) -> Result<Vec<u8>> {
        unsafe {
            let mut desc = D3D11_TEXTURE2D_DESC::default();
            self.back.texture.GetDesc(&mut desc);
            (desc.Usage, desc.BindFlags, desc.CPUAccessFlags) = (D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ.0 as u32);
            let mut t = None;
            gpu.device.CreateTexture2D(&desc, None, Some(&mut t))?;
            let t: ID3D11Texture2D = t.unwrap();
            gpu.ctx.CopyResource(&t, &self.back.texture);
            let mut m = D3D11_MAPPED_SUBRESOURCE::default();
            gpu.ctx.Map(&t, 0, D3D11_MAP_READ, 0, Some(&mut m))?;
            let row = self.w as usize * 4;
            let mut out = Vec::with_capacity(row * self.h as usize);
            for y in 0..self.h as usize {
                out.extend_from_slice(std::slice::from_raw_parts((m.pData as *const u8).add(y * m.RowPitch as usize), row));
            }
            gpu.ctx.Unmap(&t, 0);
            Ok(out)
        }
    }
}

impl Drop for Canvas {
    fn drop(&mut self) {
        if let Output::Window { waitable, .. } = &self.output {
            unsafe {
                let _ = CloseHandle(*waitable);
            }
        }
    }
}

/// Laboratory only: a synthetic picture standing in for the desktop.
pub fn picture(gpu: &Gpu, w: u32, h: u32, bgra: &[u8]) -> Result<ID3D11ShaderResourceView> {
    assert_eq!(bgra.len(), (w * h * 4) as usize);
    let t = gpu.target(w, h, DXGI_FORMAT_B8G8R8A8_UNORM)?;
    unsafe { gpu.ctx.UpdateSubresource(&t.texture, 0, None, bgra.as_ptr() as _, w * 4, 0) };
    Ok(t.srv)
}

fn wet_tiles(water: &crate::water::Water, drops: &[GpuDrop], w: u32, h: u32, wet: &mut Vec<bool>, out: &mut Vec<[u32; 2]>) -> u32 {
    let (tw, th) = ((w as f32 / TILE).ceil() as i32, (h as f32 / TILE).ceil() as i32);
    wet.clear();
    wet.resize((tw * th) as usize, false);
    let mut mark = |x0: f32, y0: f32, x1: f32, y1: f32| {
        for y in ((y0 / TILE) as i32).max(0)..=((y1 / TILE) as i32).min(th - 1) {
            for x in ((x0 / TILE) as i32).max(0)..=((x1 / TILE) as i32).min(tw - 1) {
                wet[(y * tw + x) as usize] = true;
            }
        }
    };
    for d in drops {
        let side = d.a * (1.14 + d.lean.abs() * d.up) + 4.0;
        mark(d.x - side, d.y - d.a * d.up * 1.12 - 4.0, d.x + side, d.y + d.a * d.down * 1.12 + 4.0);
    }
    let cell = water.film_cell();
    if water.film_live() {
        for (i, _) in water.film().iter().enumerate().filter(|(_, m)| **m > 0.02 * (cell * cell) as f64) {
            let (x, y) = ((i % water.film_w) as f32 * cell, (i / water.film_w) as f32 * cell);
            mark(x - cell, y - cell, x + 2.0 * cell, y + 2.0 * cell);
        }
    }
    out.clear();
    out.extend(wet.iter().enumerate().filter(|(_, w)| **w).map(|(i, _)| [i as u32 % tw as u32, i as u32 / tw as u32]));
    out.len() as u32
}

/// Tileable 64^3 noise: R Perlin-Worley, G and B Worley octaves, A smooth low frequency.
fn noise_texture(device: &ID3D11Device, ctx: &ID3D11DeviceContext) -> Result<ID3D11ShaderResourceView> {
    const N: usize = 64;
    fn hash(x: i32, y: i32, z: i32, s: u32) -> [f32; 3] {
        let mut n = (x as u32).wrapping_mul(1597334677) ^ (y as u32).wrapping_mul(3812015801) ^ (z as u32).wrapping_mul(2798796415) ^ s.wrapping_mul(1183186591);
        std::array::from_fn(|_| {
            n = n.wrapping_mul(747796405).wrapping_add(2891336453);
            let w = ((n >> ((n >> 28) + 4)) ^ n).wrapping_mul(277803737);
            ((w >> 22) ^ w) as f32 / u32::MAX as f32
        })
    }
    fn worley(p: [f32; 3], f: i32, s: u32) -> f32 {
        let q = p.map(|v| v * f as f32);
        let c = q.map(|v| v.floor() as i32);
        let mut best = 9.0f32;
        for z in -1..=1 { for y in -1..=1 { for x in -1..=1 {
            let o = [c[0] + x, c[1] + y, c[2] + z];
            let h = hash(o[0].rem_euclid(f), o[1].rem_euclid(f), o[2].rem_euclid(f), s);
            best = best.min((0..3).map(|i| (o[i] as f32 + h[i] - q[i]).powi(2)).sum());
        } } }
        1.0 - best.sqrt().min(1.0)
    }
    fn perlin(p: [f32; 3], f: i32, s: u32) -> f32 {
        let q = p.map(|v| v * f as f32);
        let c = q.map(|v| v.floor() as i32);
        let t: [f32; 3] = std::array::from_fn(|i| q[i] - c[i] as f32);
        let e = t.map(|v| v * v * v * (v * (v * 6.0 - 15.0) + 10.0));
        let mut sum = 0.0;
        for i in 0..8 {
            let o = [i & 1, i >> 1 & 1, i >> 2];
            let g = hash((c[0] + o[0]).rem_euclid(f), (c[1] + o[1]).rem_euclid(f), (c[2] + o[2]).rem_euclid(f), s).map(|v| v * 2.0 - 1.0);
            let w: f32 = (0..3).map(|k| if o[k] == 1 { e[k] } else { 1.0 - e[k] }).product();
            sum += w * (0..3).map(|k| g[k] * (t[k] - o[k] as f32)).sum::<f32>();
        }
        sum
    }
    let mut raw = vec![[0f32; 4]; N * N * N];
    std::thread::scope(|scope| {
        for (z, slab) in raw.chunks_mut(N * N).enumerate() {
            scope.spawn(move || for (i, out) in slab.iter_mut().enumerate() {
                let p = [(i % N) as f32 + 0.5, (i / N) as f32 + 0.5, z as f32 + 0.5].map(|v| v / N as f32);
                let fp = |f: i32, s: u32| perlin(p, f, s) + 0.5 * perlin(p, f * 2, s + 1) + 0.25 * perlin(p, f * 4, s + 2);
                let fw = |f: i32, s: u32| 0.625 * worley(p, f, s) + 0.25 * worley(p, f * 2, s + 1) + 0.125 * worley(p, f * 4, s + 2);
                let w = fw(4, 11);
                *out = [w + (fp(4, 3) * 0.75 + 0.25) * (1.0 - w) * 0.9, fw(6, 21), fw(10, 31), fp(3, 41)];
            });
        }
    });
    // Stretch every channel to its 1-99 percentile so shader thresholds mean the same thing.
    let mut bytes = vec![0u8; N * N * N * 4];
    for ch in 0..4 {
        let mut v: Vec<f32> = raw.iter().map(|t| t[ch]).collect();
        v.sort_by(f32::total_cmp);
        let (lo, hi) = (v[v.len() / 100], v[v.len() * 99 / 100]);
        for (i, t) in raw.iter().enumerate() {
            bytes[i * 4 + ch] = (((t[ch] - lo) / (hi - lo)).clamp(0.0, 1.0) * 255.0) as u8;
        }
    }
    unsafe {
        let mut t = None;
        device.CreateTexture3D(&D3D11_TEXTURE3D_DESC {
            Width: N as u32, Height: N as u32, Depth: N as u32, MipLevels: 4, Format: DXGI_FORMAT_R8G8B8A8_UNORM, Usage: D3D11_USAGE_DEFAULT,
            BindFlags: (D3D11_BIND_SHADER_RESOURCE.0 | D3D11_BIND_RENDER_TARGET.0) as u32, CPUAccessFlags: 0, MiscFlags: D3D11_RESOURCE_MISC_GENERATE_MIPS.0 as u32,
        }, None, Some(&mut t))?;
        let t: ID3D11Texture3D = t.unwrap();
        ctx.UpdateSubresource(&t, 0, None, bytes.as_ptr() as _, N as u32 * 4, (N * N) as u32 * 4);
        let mut srv = None;
        device.CreateShaderResourceView(&t, None, Some(&mut srv))?;
        let srv: ID3D11ShaderResourceView = srv.unwrap();
        ctx.GenerateMips(&srv);
        Ok(srv)
    }
}

/// Optional real refraction: Windows Graphics Capture of one monitor, only while a scene with glass
/// plays and only after the user turned it on. Windows draws its own capture border. Frames stay on
/// the GPU and are replaced by the next one; nothing is read back, stored or sent.
pub struct Desktop {
    session: GraphicsCaptureSession,
    pool: Direct3D11CaptureFramePool,
    current: Option<(Direct3D11CaptureFrame, ID3D11ShaderResourceView)>,
}
impl Desktop {
    pub fn new(gpu: &Gpu, monitor: HMONITOR) -> Result<Self> {
        unsafe {
            let dxgi: IDXGIDevice = gpu.device.cast()?;
            let device: IDirect3DDevice = CreateDirect3D11DeviceFromDXGIDevice(&dxgi)?.cast()?;
            let item: GraphicsCaptureItem = factory::<GraphicsCaptureItem, IGraphicsCaptureItemInterop>()?.CreateForMonitor(monitor)?;
            let pool = Direct3D11CaptureFramePool::CreateFreeThreaded(&device, DirectXPixelFormat::B8G8R8A8UIntNormalized, 2, item.Size()?)?;
            let session = pool.CreateCaptureSession(&item)?;
            session.SetIsCursorCaptureEnabled(false)?;
            // Without a handler the pool still queues frames; this only avoids a missing-delegate stall.
            pool.FrameArrived(&TypedEventHandler::new(|_, _| Ok(())))?;
            session.StartCapture()?;
            Ok(Self { session, pool, current: None })
        }
    }
    pub fn latest(&mut self, gpu: &Gpu) -> Option<&ID3D11ShaderResourceView> {
        while let Ok(frame) = self.pool.TryGetNextFrame() {
            let view = || -> Result<ID3D11ShaderResourceView> {
                unsafe {
                    let t: ID3D11Texture2D = frame.Surface()?.cast::<IDirect3DDxgiInterfaceAccess>()?.GetInterface()?;
                    let mut s = None;
                    gpu.device.CreateShaderResourceView(&t, None, Some(&mut s))?;
                    Ok(s.unwrap())
                }
            };
            match view() {
                Ok(v) => self.current = Some((frame, v)),
                Err(_) => break,
            }
        }
        self.current.as_ref().map(|c| &c.1)
    }
}
impl Drop for Desktop {
    fn drop(&mut self) {
        self.current = None;
        let _ = self.session.Close();
        let _ = self.pool.Close();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn feed(g: &mut Governor, seconds: f32, interval: f32, gpu: f32) {
        for _ in 0..(seconds * 1000.0 / interval) as u32 {
            g.observe(interval, gpu, 16.67);
        }
    }

    #[test]
    fn a_busy_gpu_with_punctual_frames_keeps_the_picture() {
        let mut g = Governor::new(Quality::Auto, false);
        feed(&mut g, 30.0, 16.7, 16.3);
        assert_eq!(g.tier, 2);
        feed(&mut g, 30.0, 33.3, 16.3);
        assert_eq!(g.tier, 4, "late frames still give way");
    }
    #[test]
    fn quality_drops_after_two_bad_windows_and_recovers_slowly() {
        let mut g = Governor::new(Quality::Auto, false);
        feed(&mut g, 2.1, 25.0, 20.0);
        assert_eq!(g.tier, 1, "one bad window is not evidence");
        feed(&mut g, 2.5, 25.0, 20.0);
        assert_eq!(g.tier, 2);
        feed(&mut g, 8.0, 16.67, 4.0);
        assert_eq!(g.tier, 2);
        feed(&mut g, 6.0, 16.67, 4.0);
        assert_eq!(g.tier, 1);
    }

    #[test]
    fn a_busy_machine_is_not_blamed_on_the_gpu() {
        let mut g = Governor::new(Quality::Auto, false);
        feed(&mut g, 12.0, 34.0, 3.0);
        assert_eq!(g.tier, 1);
        let mut fixed = Governor::new(Quality::High, false);
        feed(&mut fixed, 12.0, 40.0, 38.0);
        assert_eq!(fixed.tier, 0, "an explicit choice is respected");
    }
}
