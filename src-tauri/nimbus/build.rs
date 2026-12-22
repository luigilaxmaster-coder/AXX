//! Compiles the HLSL once, at build time, with the system's d3dcompiler. Playing never waits on it.
fn main() {
    println!("cargo:rerun-if-changed=src/render.hlsl");
    println!("cargo:rerun-if-changed=build.rs");
    #[cfg(windows)]
    windows_shaders();
}

#[cfg(windows)]
fn windows_shaders() {
    use windows::Win32::Graphics::Direct3D::Fxc::{D3DCOMPILE_OPTIMIZATION_LEVEL3, D3DCompile};
    use windows::Win32::Graphics::Direct3D::ID3DInclude;
    use windows::core::{PCSTR, s};
    let source = std::fs::read_to_string("src/render.hlsl").unwrap();
    let out = std::path::PathBuf::from(std::env::var("OUT_DIR").unwrap());
    let entries = "FullVS RainVS SnowVS LeafVS MoteVS SegVS LedgeVS DropVS TileVS CloudPS FogPS VortexPS AuroraPS \
                   ResolvePS ShaftPS SkyPS OceanPS RainPS SnowPS LeafPS MotePS SegPS LedgePS DropPS WaterPS";
    std::thread::scope(|scope| {
        for entry in entries.split_whitespace() {
            let (source, out) = (&source, &out);
            scope.spawn(move || unsafe {
                let name = format!("{entry}\0");
                let target = if entry.ends_with("VS") { s!("vs_5_0") } else { s!("ps_5_0") };
                let (mut code, mut errors) = (None, None);
                let result = D3DCompile(
                    source.as_ptr() as _, source.len(), s!("render.hlsl"), None, None::<&ID3DInclude>,
                    PCSTR(name.as_ptr()), target, D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &mut code, Some(&mut errors),
                );
                if result.is_err() {
                    let e = errors.unwrap();
                    let text = std::slice::from_raw_parts(e.GetBufferPointer() as *const u8, e.GetBufferSize());
                    panic!("{entry}: {}", String::from_utf8_lossy(text));
                }
                let code = code.unwrap();
                let bytes = std::slice::from_raw_parts(code.GetBufferPointer() as *const u8, code.GetBufferSize());
                std::fs::write(out.join(entry), bytes).unwrap();
            });
        }
    });
}
