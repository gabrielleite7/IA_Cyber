// Prevents additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use tauri::{Manager, State};
use tauri_plugin_shell::ShellExt;
use tauri_plugin_shell::process::CommandChild;

struct Backend(Mutex<Option<CommandChild>>);

#[tauri::command]
fn backend_url() -> String {
    std::env::var("VENOM_BACKEND_URL").unwrap_or_else(|_| "http://127.0.0.1:8787".into())
}

#[tauri::command]
fn restart_backend(app: tauri::AppHandle, state: State<Backend>) -> Result<(), String> {
    let mut guard = state.0.lock().map_err(|e| e.to_string())?;
    if let Some(child) = guard.take() {
        let _ = child.kill();
    }
    *guard = Some(spawn_backend(&app)?);
    Ok(())
}

fn spawn_backend(app: &tauri::AppHandle) -> Result<CommandChild, String> {
    // `sidecar` resolve o `venom-backend` empacotado como external binary.
    let (_, child) = app
        .shell()
        .sidecar("venom-backend")
        .map_err(|e| format!("sidecar não encontrado: {e}"))?
        .args(["--port", "8787"])
        .spawn()
        .map_err(|e| format!("falha ao iniciar backend: {e}"))?;
    Ok(child)
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .manage(Backend(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![backend_url, restart_backend])
        .setup(|app| {
            if let Some(win) = app.get_webview_window("main") {
                let _ = win.set_always_on_top(true);
            }
            // Spawn backend sidecar at startup; UI tolera falha e mostra "offline".
            match spawn_backend(&app.handle()) {
                Ok(child) => {
                    if let Some(state) = app.try_state::<Backend>() {
                        if let Ok(mut guard) = state.0.lock() {
                            *guard = Some(child);
                        }
                    }
                }
                Err(e) => eprintln!("[venom] backend sidecar: {e}"),
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("falha ao iniciar o VENOM AI");
}
