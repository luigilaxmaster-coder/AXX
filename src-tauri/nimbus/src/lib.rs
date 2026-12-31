//! AXX NIMBUS: a native, click-through atmospheric overlay.
//!
//! `domain`, `world` and `water` are pure and tested without a GPU. `overlay` and `render`
//! own Win32 and D3D11. `service` is the single authority for state, schedule and cancellation.
pub mod domain;
pub mod stage;
pub mod water;
pub mod world;

#[cfg(windows)]
pub mod overlay;
#[cfg(windows)]
pub mod player;
#[cfg(windows)]
pub mod render;
#[cfg(windows)]
pub mod service;
