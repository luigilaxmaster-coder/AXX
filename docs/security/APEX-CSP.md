# Renderer CSP (0.37.1 candidate)

`src-tauri/tauri.conf.json` enables a restrictive CSP while retaining
`withGlobalTauri: true` for the installed legacy bridge. No JavaScript eval,
inline event handlers, arbitrary remote scripts or blob workers are allowed.
Tauri adds hashes/nonces for bundled scripts automatically; do not disable that
processing or add a separate `script-src-elem` that omits its hashes.

Exceptions follow existing renderer routes:

- YouTube's API script and iframe use exactly `https://www.youtube.com`.
  This is remote code in the main renderer, not an isolation guarantee.
- Spotify artwork uses `https://i.scdn.co` and `https://mosaic.scdn.co`.
- Existing styles, including generated styles and style attributes, require
  explicit inline style allowances. They do not permit inline JavaScript.
- Module workers, fonts and AudioWorklet load from bundled assets; audio and
  images also use data/blob URLs. No Wasm exception is currently needed.
- IPC uses `ipc:` / `http://ipc.localhost`. Legacy local model discovery/chat
  use HTTP(S) localhost/127.0.0.1 on configurable ports. LIVE uses a dynamically
  assigned `ws://127.0.0.1` port. Cloud provider traffic and LRCLIB stay behind
  the existing Rust/backend bridge and need no renderer origin exception.

## IPv6 legacy connections through the native bridge

A mocked Chromium probe rejected `http://[::1]:*` as an invalid CSP source.
There is no IPv6 host-source exception in this candidate, and no broad `http:`
or `https:` allowance. Legacy direct `ollama/compat` renderer fetches to an IPv6
literal are therefore blocked in the renderer. Native `BrainClient` now uses
the existing typed backend discovery/chat contracts for that origin, preserving
endpoint, model and saved preferences. It does not save a connection or select a
different provider. The per-request backend configuration uses the existing
router, budget, cancellation and worker; no fallback, credential forwarding or
ambient proxy is permitted. HTTP redirects remain disabled.

The existing native connection UI can discover IPv6 through
`POST /axx-api/providers/discover` with, for example,
`{"provider":"ollama","base_url":"http://[::1]:11434/v1"}`. Discovery returns
`{"models":[...]}` without inference. Saving/selecting that connection uses
the existing `bridge` path; any migration must preserve explicit user choice.
The focused test exercises both legacy `ollama` and `compat` client paths with
inert IPC responses, and separately proves raw IPv6 fetch remains blocked.
This is browser fixture evidence for routing; native WebView2 and a real local
model connection remain separate acceptance gates. No new inference is run by
the test. Publication must not claim native compatibility from CSP alone.

## Focused validation

With existing dependencies only:

```powershell
node scripts/prepare-monaco.cjs
python scripts/test-renderer-csp.py --output build/renderer-csp.json
```

The test serves real renderer assets with their correct MIME types and the
configured CSP header, adding per-document inline hashes with browser newline
normalization to emulate Tauri codegen. It uses mock IPC/OS/network and blocks
all exterior requests. It requires real generated Monaco assets, exercises the
actual editor, local workers, widget controls, QuickLiquid presence, diagnostic
close, AudioWorklet and blob audio metadata. Negative payloads run from an
ordinary external script through DOM insertion; DevTools evaluation only reads
the recorded results. Inline scripts, onerror, Function construction, unapproved
remote scripts and blob workers must be blocked with recorded violations.

Browser acceptance is not native acceptance: WebView2, Tauri injection/IPC,
native workers, media and the YouTube exception remain pending installed
verification. No native build, install, provider inference or Defender changes
are part of this test.

Sources: [Tauri CSP](https://v2.tauri.app/security/csp/),
[Tauri CSP hashing](https://github.com/tauri-apps/tauri/blob/dev/crates/tauri-utils/src/html2.rs),
[Monaco ESM integration](https://github.com/microsoft/monaco-editor/blob/main/docs/integrate-esm.md).
