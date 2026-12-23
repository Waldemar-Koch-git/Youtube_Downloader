// Thin shell: starts the bundled Python backend and forwards JSON lines.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager, RunEvent, State};

/// The running Python process. `generation` counts starts and intentional stops.
#[derive(Default)]
struct Backend {
    process: Mutex<Option<(Child, ChildStdin)>>,
    generation: AtomicU64,
}

/// Folder containing backend/, python/ and tools/.
fn app_root() -> Result<PathBuf, String> {
    let mut candidates = Vec::new();
    if let Some(root) = std::env::var_os("YTD_APP_ROOT") {
        candidates.push(PathBuf::from(root));
    }
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let dir = exe.parent().ok_or("executable has no folder")?;
    candidates.push(dir.to_path_buf()); // portable folder
    candidates.push(dir.join("../Resources")); // macOS bundle
    candidates.push(dir.join("../lib/yt-downloader")); // AppImage
    candidates.extend(dir.ancestors().skip(1).map(PathBuf::from)); // development tree
    candidates
        .into_iter()
        .find(|c| c.join("backend/worker.py").is_file())
        .ok_or_else(|| "backend/worker.py not found".to_string())
}

/// Ask the backend to shut down and kill it if it has not ended after 2 s.
fn stop(mut child: Child, mut stdin: ChildStdin) {
    // Give the backend a moment to end its FFmpeg/Node children.
    let _ = writeln!(stdin, r#"{{"cmd":"shutdown"}}"#);
    drop(stdin);
    for _ in 0..20 {
        if matches!(child.try_wait(), Ok(Some(_))) {
            return;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// (Re)starts Python; stdout and stderr are forwarded to the UI as events.
#[tauri::command]
async fn start_backend(app: AppHandle, backend: State<'_, Backend>) -> Result<(), String> {
    let generation = backend.generation.fetch_add(1, Ordering::SeqCst) + 1;
    if let Some((child, stdin)) = backend.process.lock().unwrap().take() {
        stop(child, stdin);
    }
    let root = app_root()?;
    // Only the bundled interpreter is ever used; PATH is not consulted.
    let python = root.join(if cfg!(windows) { "python/python.exe" } else { "python/bin/python3" });
    if !python.is_file() {
        return Err(format!("Bundled Python not found: {}. Run the setup script.", python.display()));
    }
    let mut command = Command::new(python);
    command
        .args(["-I", "-B", "-u", "-X", "utf8"])
        .arg(root.join("backend/worker.py"))
        .env("YTD_APP_ROOT", &root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if std::env::var_os("APPIMAGE").is_some() {
        command.env_remove("LD_LIBRARY_PATH");
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = command.spawn().map_err(|e| format!("Cannot start Python: {e}"))?;
    let stdin = child.stdin.take().ok_or("no stdin")?;
    let stdout = child.stdout.take().ok_or("no stdout")?;
    let stderr = child.stderr.take().ok_or("no stderr")?;

    let log_app = app.clone();
    std::thread::spawn(move || {
        let mut reader = BufReader::new(stderr);
        let mut line = Vec::new();
        while reader.read_until(b'\n', &mut line).map(|n| n > 0).unwrap_or(false) {
            let _ = log_app.emit("backend-log", String::from_utf8_lossy(&line).trim_end().to_string());
            line.clear();
        }
    });
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let _ = app.emit("backend", line);
        }
        // Report only unexpected exits, not a deliberate restart.
        if app.state::<Backend>().generation.load(Ordering::SeqCst) == generation {
            let _ = app.emit("backend-exit", ());
        }
    });
    *backend.process.lock().unwrap() = Some((child, stdin));
    Ok(())
}

/// Writes one JSON command line to the backend.
#[tauri::command]
fn send(line: String, backend: State<'_, Backend>) -> Result<(), String> {
    let mut guard = backend.process.lock().unwrap();
    let (_, stdin) = guard.as_mut().ok_or("backend is not running")?;
    writeln!(stdin, "{line}").and_then(|_| stdin.flush()).map_err(|e| e.to_string())
}

/// Opens the file manager with `file` selected. Returns false if that is not possible.
fn reveal(file: &std::path::Path) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // Explorer needs backslashes and quotes around the path only.
        let path = file.to_string_lossy().replace('/', "\\");
        return Command::new("explorer")
            .raw_arg(format!("/select,\"{path}\""))
            .spawn()
            .map(|mut child| std::thread::spawn(move || child.wait()))
            .is_ok();
    }
    #[cfg(target_os = "macos")]
    {
        return Command::new("open").arg("-R").arg(file).status().is_ok_and(|s| s.success());
    }
    #[cfg(not(any(windows, target_os = "macos")))]
    {
        use std::os::unix::ffi::OsStrExt;
        let uri: String = file.as_os_str().as_bytes().iter().map(|&b| {
            if b.is_ascii_alphanumeric() || b"/-._~".contains(&b) {
                (b as char).to_string()
            } else {
                format!("%{b:02X}")
            }
        }).collect();
        let mut command = Command::new("dbus-send");
        command.args([
            "--session", "--print-reply", "--reply-timeout=3000",
            "--dest=org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
            "org.freedesktop.FileManager1.ShowItems",
        ]);
        command.arg(format!("array:string:file://{uri}")).arg("string:");
        if std::env::var_os("APPIMAGE").is_some() {
            command.env_remove("LD_LIBRARY_PATH");
        }
        command.stdout(Stdio::null()).status().is_ok_and(|s| s.success())
    }
}

/// Reveals a file, or opens a folder (created if missing).
#[tauri::command]
fn open_folder(path: String) -> Result<(), String> {
    let mut folder = PathBuf::from(path);
    if folder.is_file() {
        if reveal(&folder) {
            return Ok(());
        }
        folder.pop();
    }
    std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    let openers: &[&str] = if cfg!(windows) {
        &["explorer"]
    } else if cfg!(target_os = "macos") {
        &["open"]
    } else {
        &["xdg-open", "gvfs-open", "exo-open", "nautilus", "dolphin", "thunar"]
    };
    for opener in openers {
        let mut command = Command::new(opener);
        command.arg(&folder);
        if std::env::var_os("APPIMAGE").is_some() {
            command.env_remove("LD_LIBRARY_PATH");
        }
        if let Ok(mut child) = command.spawn() {
            std::thread::spawn(move || child.wait());
            return Ok(());
        }
    }
    Err("no file manager".into())
}

/// Registers plugins and commands; stops the backend when the app exits.
fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .manage(Backend::default())
        .invoke_handler(tauri::generate_handler![start_backend, send, open_folder])
        .build(tauri::generate_context!())
        .expect("cannot start the application")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                let backend = app.state::<Backend>();
                backend.generation.fetch_add(1, Ordering::SeqCst);
                let process = backend.process.lock().unwrap().take();
                if let Some((child, stdin)) = process {
                    stop(child, stdin);
                }
            }
        });
}
