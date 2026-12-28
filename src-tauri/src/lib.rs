use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::sync::Mutex;

use ngom_api::config::AppConfig;
use serde::Serialize;
use tauri::{Manager, RunEvent};
use tracing::{error, info, warn};

struct DesktopState {
    api_url: String,
    worker_url: String,
    media_dir: PathBuf,
    sqlite_path: PathBuf,
    worker_child: Mutex<Option<Child>>,
    local_worker_spawned: bool,
}

#[derive(Serialize)]
struct DesktopInfo {
    api_url: String,
    worker_url: String,
    media_dir: String,
    sqlite_path: String,
    local_worker_spawned: bool,
}

#[tauri::command]
fn get_desktop_info(state: tauri::State<DesktopState>) -> DesktopInfo {
    DesktopInfo {
        api_url: state.api_url.clone(),
        worker_url: state.worker_url.clone(),
        media_dir: state.media_dir.to_string_lossy().to_string(),
        sqlite_path: state.sqlite_path.to_string_lossy().to_string(),
        local_worker_spawned: state.local_worker_spawned,
    }
}

fn find_worker_dir(app: &tauri::App) -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join("worker"));
        if let Some(parent) = cwd.parent() {
            candidates.push(parent.join("worker"));
        }
    }
    if let Ok(res_dir) = app.path().resource_dir() {
        candidates.push(res_dir.join("worker"));
        candidates.push(res_dir);
    }
    candidates
        .into_iter()
        .find(|p| p.join("app").join("main.py").exists())
}

fn find_python_executable(worker_dir: &Path) -> Option<PathBuf> {
    let venv_candidates = [
        worker_dir.join(".venv").join("bin").join("python3"),
        worker_dir.join(".venv").join("bin").join("python"),
        worker_dir.join(".venv").join("Scripts").join("python.exe"),
    ];
    for candidate in venv_candidates {
        if candidate.exists() {
            return Some(candidate);
        }
    }
    for bin in ["python3.12", "python3", "python"] {
        if Command::new(bin)
            .arg("--version")
            .output()
            .is_ok_and(|o| o.status.success())
        {
            return Some(PathBuf::from(bin));
        }
    }
    None
}

fn spawn_local_worker(worker_dir: &Path, media_dir: &Path) -> Option<Child> {
    let python = find_python_executable(worker_dir)?;
    info!(
        "Starting local Ngom Python worker from {:?} using {:?}",
        worker_dir, python
    );
    match Command::new(&python)
        .args([
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ])
        .current_dir(worker_dir)
        .env("MEDIA_DIR", media_dir)
        .spawn()
    {
        Ok(child) => Some(child),
        Err(err) => {
            warn!("Failed to spawn local Python worker: {}", err);
            None
        }
    }
}

pub fn run() {
    let _ = tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "info".into()),
        )
        .try_init();

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .setup(|app| {
            let data_dir = app
                .path()
                .app_data_dir()
                .unwrap_or_else(|_| PathBuf::from("./ngom_data"));
            let media_dir = data_dir.join("media");
            let sqlite_path = data_dir.join("ngom.db");
            let _ = std::fs::create_dir_all(&media_dir);

            let worker_url = std::env::var("NGOM_WORKER_URL")
                .or_else(|_| std::env::var("WORKER_URL"))
                .unwrap_or_else(|_| "http://127.0.0.1:8000".to_string());

            let auto_start = std::env::var("NGOM_AUTO_START_WORKER")
                .map(|v| v != "0" && !v.eq_ignore_ascii_case("false"))
                .unwrap_or(true);

            let is_local_worker = worker_url.contains("127.0.0.1") || worker_url.contains("localhost");
            let worker_child = if auto_start && is_local_worker {
                find_worker_dir(app).and_then(|dir| spawn_local_worker(&dir, &media_dir))
            } else {
                None
            };
            let local_worker_spawned = worker_child.is_some();

            let api_port: u16 = std::env::var("PORT")
                .ok()
                .and_then(|v| v.parse().ok())
                .unwrap_or(8080);

            let config = AppConfig {
                port: api_port,
                media_dir: media_dir.clone(),
                sqlite_path: sqlite_path.clone(),
                worker_urls: vec![worker_url.trim_end_matches('/').to_string()],
                max_concurrent_jobs: 1,
                redis_url: std::env::var("REDIS_URL").ok().filter(|s| !s.trim().is_empty()),
                default_translation_provider: std::env::var("TRANSLATION_PROVIDER")
                    .unwrap_or_else(|_| "local".to_string()),
                allow_private_urls: true,
                sentry_dsn: std::env::var("SENTRY_DSN").ok().filter(|s| !s.trim().is_empty()),
                sentry_environment: "desktop".to_string(),
            };

            app.manage(DesktopState {
                api_url: format!("http://127.0.0.1:{}", api_port),
                worker_url,
                media_dir,
                sqlite_path,
                worker_child: Mutex::new(worker_child),
                local_worker_spawned,
            });

            tauri::async_runtime::spawn(async move {
                if let Err(err) = ngom_api::start_server(config, [127, 0, 0, 1]).await {
                    error!("Embedded Ngom API server exited with error: {}", err);
                }
            });

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_desktop_info])
        .build(tauri::generate_context!())
        .expect("error while building Ngom Desktop Tauri application");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<DesktopState>() {
                if let Ok(mut guard) = state.worker_child.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}
