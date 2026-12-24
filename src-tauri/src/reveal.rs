//! Opens the file manager with the given files (all in one folder) selected.

use std::path::PathBuf;

/// Windows: the shell reuses an Explorer window that already shows the folder.
/// Returns false if that is not possible.
#[cfg(windows)]
pub fn reveal(files: &[PathBuf]) -> bool {
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::System::Com::{CoInitializeEx, CoUninitialize, COINIT_APARTMENTTHREADED};
    use windows_sys::Win32::UI::Shell::Common::ITEMIDLIST;
    use windows_sys::Win32::UI::Shell::{
        ILCreateFromPathW, ILFindLastID, ILFree, SHOpenFolderAndSelectItems,
    };
    use windows_sys::Win32::UI::WindowsAndMessaging::{AllowSetForegroundWindow, ASFW_ANY};

    /// Shell ID list of a path; null if the shell cannot resolve it.
    unsafe fn id_list(path: &std::path::Path) -> *mut ITEMIDLIST {
        let wide: Vec<u16> = path.as_os_str().encode_wide()
            .map(|c| if c == u16::from(b'/') { u16::from(b'\\') } else { c })
            .chain(Some(0))
            .collect();
        ILCreateFromPathW(wide.as_ptr())
    }

    let files = files.to_vec();
    // Own thread, so COM can be initialised the way the shell needs it.
    std::thread::spawn(move || unsafe {
        let Some(folder) = files.first().and_then(|file| file.parent()) else {
            return false;
        };
        if CoInitializeEx(std::ptr::null(), COINIT_APARTMENTTHREADED as u32) < 0 {
            return false;
        }
        let parent = id_list(folder);
        let full: Vec<*mut ITEMIDLIST> = files.iter()
            .filter(|file| file.parent() == Some(folder))
            .map(|file| id_list(file))
            .filter(|id| !id.is_null())
            .collect();
        let children: Vec<*const ITEMIDLIST> =
            full.iter().map(|&id| ILFindLastID(id) as *const ITEMIDLIST).collect();
        let mut done = false;
        if !parent.is_null() && !children.is_empty() {
            // Let Explorer bring its window to the front.
            AllowSetForegroundWindow(ASFW_ANY);
            done = SHOpenFolderAndSelectItems(parent, children.len() as u32, children.as_ptr(), 0) >= 0;
        }
        for id in full.into_iter().chain(Some(parent)) {
            if !id.is_null() {
                ILFree(id);
            }
        }
        CoUninitialize();
        done
    })
    .join()
    .unwrap_or(false)
}

/// macOS: Finder reuses its windows and selects all files.
#[cfg(target_os = "macos")]
pub fn reveal(files: &[PathBuf]) -> bool {
    std::process::Command::new("open").arg("-R").args(files).status().is_ok_and(|s| s.success())
}

/// Linux: the FileManager1 D-Bus interface; window reuse depends on the file manager.
#[cfg(not(any(windows, target_os = "macos")))]
pub fn reveal(files: &[PathBuf]) -> bool {
    use std::os::unix::ffi::OsStrExt;
    use std::process::{Command, Stdio};

    let uris: Vec<String> = files.iter().map(|file| {
        let path: String = file.as_os_str().as_bytes().iter().map(|&b| {
            if b.is_ascii_alphanumeric() || b"/-._~".contains(&b) {
                (b as char).to_string()
            } else {
                format!("%{b:02X}")
            }
        }).collect();
        format!("file://{path}")
    }).collect();
    let mut command = Command::new("dbus-send");
    command.args([
        "--session", "--print-reply", "--reply-timeout=3000",
        "--dest=org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
        "org.freedesktop.FileManager1.ShowItems",
    ]);
    // Commas are percent-encoded above, so they only separate the entries.
    command.arg(format!("array:string:{}", uris.join(","))).arg("string:");
    if std::env::var_os("APPIMAGE").is_some() {
        command.env_remove("LD_LIBRARY_PATH");
    }
    command.stdout(Stdio::null()).status().is_ok_and(|s| s.success())
}
