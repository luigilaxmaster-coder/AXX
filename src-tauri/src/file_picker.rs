//! The Windows dialog to choose files or a folder. It only returns paths: nothing is opened, copied or run.
use tauri::{AppHandle, Manager};
use windows::{
    core::HRESULT,
    Win32::{
        Foundation::{ERROR_CANCELLED, HWND},
        System::Com::{
            CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize, CLSCTX_INPROC_SERVER,
            COINIT_APARTMENTTHREADED,
        },
        UI::Shell::{
            FileOpenDialog, IFileOpenDialog, FOS_ALLOWMULTISELECT, FOS_FORCEFILESYSTEM,
            FOS_PICKFOLDERS, SIGDN_FILESYSPATH,
        },
    },
};

unsafe fn choose(owner: isize, folder: bool) -> windows::core::Result<Vec<String>> {
    let dialog: IFileOpenDialog =
        unsafe { CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER) }?;
    let kind = if folder { FOS_PICKFOLDERS } else { FOS_ALLOWMULTISELECT };
    unsafe {
        dialog.SetOptions(dialog.GetOptions()? | FOS_FORCEFILESYSTEM | kind)?;
        if let Err(error) = dialog.Show(Some(HWND(owner as _))) {
            // Closing the dialog is an answer, not a failure.
            return if error.code() == HRESULT::from_win32(ERROR_CANCELLED.0) {
                Ok(Vec::new())
            } else {
                Err(error)
            };
        }
        let items = dialog.GetResults()?;
        let mut paths = Vec::new();
        for index in 0..items.GetCount()? {
            let name = items.GetItemAt(index)?.GetDisplayName(SIGDN_FILESYSPATH)?;
            paths.push(String::from_utf16_lossy(name.as_wide()));
            CoTaskMemFree(Some(name.0 as _));
        }
        Ok(paths)
    }
}

#[tauri::command]
pub async fn pick_files(app: AppHandle, folder: bool) -> Result<Vec<String>, String> {
    let owner = app
        .get_webview_window("main")
        .and_then(|window| window.hwnd().ok())
        .ok_or("La ventana de AXX no está lista.")?
        .0 as isize;
    // The dialog runs its own message loop: a thread of its own keeps AXX alive behind it.
    tauri::async_runtime::spawn_blocking(move || {
        std::thread::spawn(move || unsafe {
            CoInitializeEx(None, COINIT_APARTMENTTHREADED).ok()?;
            let chosen = choose(owner, folder);
            CoUninitialize();
            chosen
        })
        .join()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|_| "No se pudo abrir el selector de archivos.".to_string())?
    .map_err(|e| format!("No se pudo elegir: {}", e.message()))
}
