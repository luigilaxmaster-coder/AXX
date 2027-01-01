//! Native Windows OLE file-drop registration for the resident Notch window.
//!
//! wry/Tauri 2.12 only registers its drop target when a pre-existing OLE target
//! can be revoked on a child HWND. With current WebView2 runtimes the child
//! windows have no target yet, so drag-and-drop silently receives nothing.
//! This module registers a small IDropTarget on the main window and every
//! WebView2 child HWND and emits the standard Tauri drag events consumed by
//! notch-coordinator.js.
#![cfg(windows)]

use serde_json::json;
use std::{
    collections::HashSet,
    os::windows::ffi::OsStringExt,
    ptr,
    sync::{
        atomic::{AtomicBool, AtomicU32, Ordering},
        Mutex, OnceLock,
    },
    time::Duration,
};
use tauri::{AppHandle, Emitter, Manager};
use windows::{
    core::{implement, BOOL},
    Win32::{
        Foundation::{HWND, LPARAM, POINT, POINTL},
        Graphics::Gdi::ScreenToClient,
        System::{
            Com::{IDataObject, DVASPECT_CONTENT, FORMATETC, TYMED_HGLOBAL},
            Ole::{
                IDropTarget, IDropTarget_Impl, OleInitialize, RegisterDragDrop, RevokeDragDrop,
                CF_HDROP, DROPEFFECT, DROPEFFECT_COPY, DROPEFFECT_NONE,
            },
            SystemServices::MODIFIERKEYS_FLAGS,
        },
        UI::{
            Shell::{DragFinish, DragQueryFileW, HDROP},
            WindowsAndMessaging::EnumChildWindows,
        },
    },
};

static REGISTERED: OnceLock<Mutex<HashSet<isize>>> = OnceLock::new();
static OLE_READY: OnceLock<()> = OnceLock::new();

#[implement(IDropTarget)]
struct NativeDropTarget {
    app: AppHandle,
    main_hwnd: HWND,
    enter_valid: AtomicBool,
    effect: AtomicU32,
}

impl NativeDropTarget {
    fn new(app: AppHandle, main_hwnd: HWND) -> Self {
        Self {
            app,
            main_hwnd,
            enter_valid: AtomicBool::new(false),
            effect: AtomicU32::new(DROPEFFECT_NONE.0 as u32),
        }
    }

    unsafe fn paths_from(data: windows_core::Ref<'_, IDataObject>) -> Option<(HDROP, Vec<String>)> {
        let format = FORMATETC {
            cfFormat: CF_HDROP.0,
            ptd: ptr::null_mut(),
            dwAspect: DVASPECT_CONTENT.0,
            lindex: -1,
            tymed: TYMED_HGLOBAL.0 as u32,
        };
        let data_obj = data.as_ref()?;
        let medium = unsafe { data_obj.GetData(&format) }.ok()?;
        let hdrop = HDROP(unsafe { medium.u.hGlobal.0 as _ });
        let count = unsafe { DragQueryFileW(hdrop, 0xFFFF_FFFF, None) };
        let mut paths = Vec::new();
        for index in 0..count {
            let len = unsafe { DragQueryFileW(hdrop, index, None) } as usize;
            if len == 0 {
                continue;
            }
            let mut buffer = vec![0u16; len + 1];
            unsafe {
                DragQueryFileW(hdrop, index, Some(&mut buffer));
            }
            let os = std::ffi::OsString::from_wide(&buffer[..len]);
            paths.push(os.to_string_lossy().into_owned());
        }
        Some((hdrop, paths))
    }

    fn client_position(&self, pt: &POINTL) -> (i32, i32) {
        let mut point = POINT { x: pt.x, y: pt.y };
        unsafe {
            let _ = ScreenToClient(self.main_hwnd, &mut point);
        }
        (point.x, point.y)
    }

    fn emit(&self, event: &str, payload: serde_json::Value) {
        let _ = self.app.emit(event, payload);
    }
}

#[allow(non_snake_case)]
impl IDropTarget_Impl for NativeDropTarget_Impl {
    fn DragEnter(
        &self,
        data: windows_core::Ref<'_, IDataObject>,
        _key_state: MODIFIERKEYS_FLAGS,
        pt: &POINTL,
        effect: *mut DROPEFFECT,
    ) -> windows::core::Result<()> {
        let parsed = unsafe { NativeDropTarget::paths_from(data) };
        let Some((_hdrop, paths)) = parsed else {
            self.enter_valid.store(false, Ordering::Relaxed);
            self.effect.store(DROPEFFECT_NONE.0 as u32, Ordering::Relaxed);
            if !effect.is_null() {
                unsafe { *effect = DROPEFFECT_NONE };
            }
            return Ok(());
        };
        // Do not call DragFinish here: the OLE drag source still owns the HDROP
        // during DragEnter/DragOver. Only Drop finishes it.
        self.enter_valid.store(true, Ordering::Relaxed);
        self.effect.store(DROPEFFECT_COPY.0 as u32, Ordering::Relaxed);
        if !effect.is_null() {
            unsafe { *effect = DROPEFFECT_COPY };
        }
        let (x, y) = self.client_position(pt);
        let payload = json!({
            "paths": paths,
            "position": {"x": x, "y": y},
        });
        self.emit("tauri://drag-enter", payload);
        Ok(())
    }

    fn DragOver(
        &self,
        _key_state: MODIFIERKEYS_FLAGS,
        pt: &POINTL,
        effect: *mut DROPEFFECT,
    ) -> windows::core::Result<()> {
        let value = self.effect.load(Ordering::Relaxed);
        if !effect.is_null() {
            unsafe { *effect = DROPEFFECT(value) };
        }
        if self.enter_valid.load(Ordering::Relaxed) {
            let (x, y) = self.client_position(pt);
            self.emit("tauri://drag-over", json!({"position": {"x": x, "y": y}}));
        }
        Ok(())
    }

    fn DragLeave(&self) -> windows::core::Result<()> {
        if self.enter_valid.swap(false, Ordering::Relaxed) {
            self.emit("tauri://drag-leave", json!(null));
        }
        Ok(())
    }

    fn Drop(
        &self,
        data: windows_core::Ref<'_, IDataObject>,
        _key_state: MODIFIERKEYS_FLAGS,
        pt: &POINTL,
        _effect: *mut DROPEFFECT,
    ) -> windows::core::Result<()> {
        if !self.enter_valid.swap(false, Ordering::Relaxed) {
            return Ok(());
        }
        let parsed = unsafe { NativeDropTarget::paths_from(data) };
        let Some((hdrop, paths)) = parsed else {
            return Ok(());
        };
        let (x, y) = self.client_position(pt);
        let payload = json!({
            "paths": paths,
            "position": {"x": x, "y": y},
        });
        self.emit("tauri://drag-drop", payload);
        unsafe { DragFinish(hdrop) };
        Ok(())
    }
}

unsafe extern "system" fn collect_child(hwnd: HWND, lparam: LPARAM) -> BOOL {
    let list = unsafe { &mut *(lparam.0 as *mut Vec<HWND>) };
    list.push(hwnd);
    true.into()
}

pub fn install(app: AppHandle) {
    std::thread::spawn(move || {
        let registry = REGISTERED.get_or_init(|| Mutex::new(HashSet::new()));
        for _ in 0..60 {
            let app_for_main = app.clone();
            let _ = app.run_on_main_thread(move || {
                OLE_READY.get_or_init(|| {
                    let _ = unsafe { OleInitialize(None) };
                });
                let Some(window) = app_for_main.get_webview_window("main") else {
                    return;
                };
                let Ok(raw_hwnd) = window.hwnd() else {
                    return;
                };
                let main_hwnd = HWND(raw_hwnd.0 as _);
                let mut targets = vec![main_hwnd];
                unsafe {
                    let _ = EnumChildWindows(
                        Some(main_hwnd),
                        Some(collect_child),
                        LPARAM((&mut targets as *mut Vec<HWND>) as isize),
                    );
                }
                let mut registered = registry.lock().unwrap();
                for hwnd in targets {
                    let key = hwnd.0 as isize;
                    if registered.contains(&key) {
                        continue;
                    }
                    // Revoke any previous target (including a wry target for which
                    // RevokeDragDrop would otherwise report DRAGDROP_E_INVALIDHWND).
                    let _ = unsafe { RevokeDragDrop(hwnd) };
                    let target: IDropTarget =
                        NativeDropTarget::new(app_for_main.clone(), main_hwnd).into();
                    if unsafe { RegisterDragDrop(hwnd, &target) }.is_ok() {
                        // RegisterDragDrop holds a COM reference; leak our wrapper
                        // for the resident lifetime of the window.
                        std::mem::forget(target);
                        registered.insert(key);
                    }
                }
            });
            std::thread::sleep(Duration::from_millis(500));
        }
    });
}
