use std::{fs::{self, File}, io::{BufWriter, Write}, os::windows::{ffi::OsStrExt, process::CommandExt}, path::{Path, PathBuf}, process::Command, sync::{Arc, atomic::{AtomicBool, Ordering}}, time::{Duration, Instant}};
use app_dirs2::*;
use curl::easy::{Easy, List};
use serde::{Deserialize, Serialize};
use tauri::{Emitter, Manager, window::{ProgressBarState, ProgressBarStatus}};
use window_vibrancy::apply_acrylic;
use winreg::{RegKey, enums::HKEY_CURRENT_USER};

const APP_INFO: AppInfo = AppInfo{name: "Armor3D", author: "NMCreator"};

const DOWNLOAD_URL: &str = "https://github.com/NMaster23/Armor3D/releases/latest/download/Armor3D.exe";

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const APP_VER: &str = env!("CARGO_PKG_VERSION");
const UNINSTALL_REG_PATH: &str = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Armor3D";
const MIN_DISK_SPACE: u64 = 1024 * 1024 * 1024;

#[derive(Serialize, Clone)]
pub struct Payload {
    pub progress: f32,
    pub msg: String,
    pub downloaded: u64,
    pub total: u64,
    pub speed_bps: u64,
    pub stage: String,
}

#[derive(Serialize, Clone)]
pub struct LogPayload {
    level: String,
    line: String,
}

#[derive(Serialize, Deserialize, Clone)]
pub struct DefaultStartup {
    pub osnap: bool,
    pub ortho: bool,
    pub grid_snap: bool,
    pub gumball: bool,
    pub default_units: String,
}

#[derive(Serialize, Deserialize, Clone)]
pub struct Config {
    is_dark: bool,
    pub install: PathBuf,
    startup: DefaultStartup,
    pub version: String,
}

pub struct Cancel(Arc<AtomicBool>);

#[derive(Serialize, Deserialize, Clone)]
pub struct InstallPaths {
    pub default_dir: String,
    pub desktop_dir: String,
    pub start_menu_dir: String,
}

#[derive(Serialize, Clone)]
pub struct InstallStatus {
    pub install_dir: String,
    pub version: String,
}

#[derive(Serialize, Clone)]
pub struct DiskSpaceInfo {
    pub free: u64,
    pub required: u64,
    pub enough: bool,
}

unsafe extern "system" {
    fn GetDiskFreeSpaceExW(
        dir: *const u16,
        free_available: *mut u64,
        total: *mut u64,
        total_free: *mut u64,
    ) -> i32;
}

fn set_taskbar_progress(window: &tauri::Window, status: ProgressBarStatus, progress: Option<u64>) {
    let _ = window.set_progress_bar(ProgressBarState {
        status: Some(status),
        progress,
    });
}

pub fn emit_progress(
    window: &tauri::Window,
    progress: f32,
    msg: &str,
    stage: &str,
    downloaded: u64,
    total: u64,
    speed_bps: u64,
) {
    if stage == "download" && total == 0 && progress <= 12.0 {
        set_taskbar_progress(window, ProgressBarStatus::Indeterminate, None);
    } else {
        let clamped = progress.clamp(0.0, 100.0).round() as u64;
        set_taskbar_progress(window, ProgressBarStatus::Normal, Some(clamped));
    }

    let _ = window.emit(
        "install-progress",
        Payload {
            progress,
            msg: msg.to_string(),
            downloaded,
            total,
            speed_bps,
            stage: stage.to_string(),
        },
    );
}

pub fn emit_log(
    window: &tauri::Window,
    level: String,
    line: String,
) {
    let _ = window.emit(
        "install-log",
        LogPayload {
            level,
            line,
        }
    );
}

pub fn payload(
    window: &tauri::Window,
    progress: f32,
    msg: &str,
    stage: &str,
) {
    emit_progress(window, progress, msg, stage, 0, 0, 0);
    emit_log(window, "info".to_string(), msg.to_string());
}

fn start_menu_dir() -> Result<PathBuf, String> {
    Ok(dirs::data_dir()
        .ok_or("Could not find AppData")?
        .join("Microsoft")
        .join("Windows")
        .join("Start Menu")
        .join("Programs"))
}

fn write_uninstall_registry(
    install_dir: &Path,
    exe_path: &Path,
    uninstaller_path: &Path,
) -> Result<(), String> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    let (key, _) = hkcu.create_subkey(UNINSTALL_REG_PATH).map_err(|e| format!("Failed creating the uninstall registry key: {}", e))?;
    let install_str = install_dir.to_string_lossy().to_string();
    let exe_str = exe_path.to_string_lossy().to_string();
    let uninstall_cmd = format!("\"{}\" --uninstall", uninstaller_path.to_string_lossy());
    let size_kb = (fs::metadata(exe_path).map(|m| m.len()).unwrap_or(0) / 1024) as u32;
    key.set_value("DisplayName", &"Armor3D").map_err(|e| e.to_string())?;
    key.set_value("DisplayVersion", &APP_VER).map_err(|e| e.to_string())?;
    key.set_value("Publisher", &"NMCreator").map_err(|e| e.to_string())?;
    key.set_value("InstallLocation", &install_str).map_err(|e| e.to_string())?;
    key.set_value("DisplayIcon", &exe_str).map_err(|e| e.to_string())?;
    key.set_value("UninstallString", &uninstall_cmd).map_err(|e| e.to_string())?;
    key.set_value("NoModify", &1u32).map_err(|e| e.to_string())?;
    key.set_value("NoRepair", &1u32).map_err(|e| e.to_string())?;
    key.set_value("EstimatedSize", &size_kb).map_err(|e| e.to_string())?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            save_config,
            get_default_paths,
            check_disk_space,
            create_desktop_shortcut,
            create_start_menu_shortcut,
            launch_installed_app,
            install_app,
            cancel_install,
            pick_install_dir,
            get_launch_mode,
            get_install_status,
            uninstall_app,
            clear_taskbar_progress,
        ])
        .setup(|app| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = apply_acrylic(&window, Some((18, 18, 24, 125)));
            }
            Ok(())
        })
        .manage(Cancel(Arc::new(AtomicBool::new(false))))
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[tauri::command]
fn save_config(install_dir: String, default_units: String) -> Result<String, String> {
    let dir = get_app_root(AppDataType::UserConfig, &APP_INFO)
        .map_err(|e| format!("Error getting config dir: {}", e))?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let default_startup = DefaultStartup {
        osnap: false,
        ortho: false,
        grid_snap: false,
        gumball: false,
        default_units,
    };
    let default = Config {
        is_dark: true,
        install: PathBuf::from(&install_dir),
        startup: default_startup,
        version: APP_VER.to_string(),
    };

    let file = File::create(dir.join("config.json")).map_err(|e| format!("Error creating file: {}", e))?;
    let mut writer = BufWriter::new(file);
    serde_json::to_writer_pretty(&mut writer, &default)
        .map_err(|e| format!("Error writing default config to json: {}", e))?;
    writer.flush().map_err(|e| e.to_string())?;

    // Seed Armor3D's Python ui_settings.json on first install without overwriting existing user settings
    if let Some(roaming) = dirs::data_dir() {
        let py_dir = roaming.join("Armor3D");
        let ui_settings_path = py_dir.join("ui_settings.json");
        if !ui_settings_path.exists() {
            fs::create_dir_all(&py_dir).map_err(|e| e.to_string())?;
            let ui_defaults = serde_json::json!({
                "grid_snap": default.startup.grid_snap,
                "grid_spacing": 0.1,
                "text_font": "Arial",
                "ortho": default.startup.ortho,
                "osnap": default.startup.osnap,
                "gumball": default.startup.gumball,
                "default_units": default.startup.default_units,
                "snap_modes": {
                    "End": false,
                    "Near": false,
                    "Int": false,
                    "Mid": false,
                    "Cen": false
                },
                "layer_color": "#FFFFFF",
                "panel_ratio": 0.5
            });
            let ui_file = File::create(&ui_settings_path)
                .map_err(|e| format!("Error creating ui_settings.json: {}", e))?;
            let mut ui_writer = BufWriter::new(ui_file);
            serde_json::to_writer_pretty(&mut ui_writer, &ui_defaults)
                .map_err(|e| format!("Error writing ui_settings.json: {}", e))?;
            ui_writer.flush().map_err(|e| e.to_string())?;
        }
    }

    Ok("Config written successfully".to_string())
}

#[tauri::command]
fn get_default_paths() -> Result<InstallPaths, String> {
    let local = dirs::data_local_dir().ok_or("Could not find LocalAppData")?;
    let default_dir = local.join("Programs").join("Armor3D");
    let desktop_dir  = dirs::desktop_dir().ok_or("Could not find desktop")?;
    Ok(InstallPaths {
        default_dir: default_dir.to_string_lossy().to_string(),
        desktop_dir: desktop_dir.to_string_lossy().to_string(),
        start_menu_dir: start_menu_dir()?.to_string_lossy().to_string(),
    })
}

#[tauri::command]
fn check_disk_space(target_path: String) -> Result<DiskSpaceInfo, String> {
    let path = Path::new(&target_path).ancestors().find(|p| p.exists()).ok_or("Could not find existing directory")?;
    let wide: Vec<u16> = path.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    let mut free: u64 = 0;
    let ret = unsafe {
        GetDiskFreeSpaceExW(wide.as_ptr(), &mut free, std::ptr::null_mut(), std::ptr::null_mut())
    };
    if ret == 0 {
        return Err("Could not query free disk space".to_string())
    };
    Ok(DiskSpaceInfo {
        free,
        required: MIN_DISK_SPACE,
        enough: free >= MIN_DISK_SPACE,
    })
}

#[tauri::command]
fn create_desktop_shortcut(exe_path: String) -> Result<(), String> {
    let desktop = dirs::desktop_dir().ok_or("Could not find the desktop directory")?;
    let shortcut_path = desktop.join("Armor3D.lnk");
    let mut sl = mslnk::ShellLink::new(&exe_path).map_err(|e| format!("Error creating shell link: {}", e))?;
    sl.set_name(Some("Armor3D CAD".to_string()));
    sl.set_icon_location(Some(exe_path.clone()));
    sl.set_working_dir(Path::new(&exe_path).parent().map(|p| p.to_string_lossy().to_string()));
    sl.create_lnk(&shortcut_path).map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
fn create_start_menu_shortcut(exe_path: String) -> Result<(), String> {
    let dir = start_menu_dir()?;
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let short_path = dir.join("Armor3D.lnk");
    let mut sl = mslnk::ShellLink::new(&exe_path).map_err(|e| format!("Error creating shell link: {}", e))?;
    sl.set_name(Some("Armor3D CAD".to_string()));
    sl.set_icon_location(Some(exe_path.clone()));
    sl.set_working_dir(Path::new(&exe_path).parent().map(|p| p.to_string_lossy().to_string()));
    sl.create_lnk(&short_path).map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
fn launch_installed_app(exe_path: String) -> Result<(), String> {
    let mut cmd = Command::new(&exe_path);
    if let Some(parent) = Path::new(&exe_path).parent() {
        cmd.current_dir(parent);
    }
    cmd.spawn().map_err(|e| format!("Error starting app: {}", e))?;
    Ok(())
}

#[tauri::command]
async fn install_app(window: tauri::Window, target_dir: String, state: tauri::State<'_, Cancel>, create_desktop: bool, create_start: bool, default_units: String) -> Result<(), String> {
    let cancel_flag = Arc::clone(&state.0);
    let cancel_check = Arc::clone(&state.0);
    let taskbar_win = window.clone();
    cancel_flag.store(false, Ordering::SeqCst);
    let result = tauri::async_runtime::spawn_blocking(move || -> Result<(), String> {
        payload(&window, 5.0, "Checking disk space...", "prepare");
        let space = check_disk_space(target_dir.clone())?;
        emit_log(&window, "disk".to_string(), format!("Free Space: {}", space.free));
        emit_log(&window, "disk".to_string(), format!("Required Space: {}", space.required));
        if !space.enough {
            return Err("Not enough disk space. Minimum 1GB Free required".to_string());
        }
        emit_log(&window, "disk".to_string(), "Enough Free Space".to_string());
        payload(&window, 10.0, "Preparing Installation", "prepare");
        let dest = PathBuf::from(&target_dir);
        fs::create_dir_all(&dest).map_err(|e| e.to_string())?;
        let part_path = dest.join("Armor3D.exe.part");
        let exe_path = dest.join("Armor3D.exe");
        let file = File::create(&part_path).map_err(|e| e.to_string())?;
        let mut writer = BufWriter::new(file);
        let mut easy = Easy::new();
        easy.url(DOWNLOAD_URL).map_err(|e| e.to_string())?;
        easy.follow_location(true).map_err(|e| e.to_string())?;
        easy.progress(true).map_err(|e| e.to_string())?;
        easy.connect_timeout(Duration::from_secs(15)).map_err(|e| e.to_string())?;
        easy.low_speed_limit(1024).map_err(|e| e.to_string())?;
        easy.low_speed_time(Duration::from_secs(30)).map_err(|e| e.to_string())?;
        let mut headers = List::new();
        headers.append("User-Agent: Armor3D-Installer").map_err(|e| e.to_string())?;
        easy.http_headers(headers).map_err(|e| e.to_string())?;
        let mut write_err: Option<String> = None;
        let mut last_emit = Instant::now().checked_sub(Duration::from_secs(1)).unwrap_or_else(Instant::now);
        let mut last_bytes: u64 = 0;
        let mut last_log = Instant::now();
        let mut last_run = 0;
        payload(&window, 12.0, "Connecting to Github for Download", "download");
        let perform_res = {
            let mut transfer = easy.transfer();
            transfer.write_function(|d| {
                if let Err(e) = writer.write_all(d) {
                    write_err = Some(e.to_string());
                    return Ok(0);
                }
                Ok(d.len())
            }).map_err(|e| e.to_string())?;
            transfer.progress_function(|dltotal, dlnow, _ultotal, _ulnow| {
                if cancel_flag.load(Ordering::SeqCst) {
                    return false;
                }
                let now = Instant::now();
                let elapsed = now.duration_since(last_emit);
                if elapsed >= Duration::from_millis(120) {
                    let downloaded = dlnow as u64;
                    let total = dltotal as u64;
                    let secs = elapsed.as_secs_f64();
                    let speed_bps = if secs > 0.0 && downloaded >= last_bytes {
                        ((downloaded - last_bytes) as f64 / secs) as u64
                    } else {
                        0
                    };
                    let pct = if total > 0 {
                        12.0 + ((downloaded as f32 / total as f32) * 73.0).min(73.0)
                    } else {
                        30.0
                    };
                    emit_progress(&window, pct, "Downloading Armor3D...", "download", downloaded, total, speed_bps);
                    if now.duration_since(last_log) >= Duration::from_secs(1) {
                        emit_log(&window, "download".to_string(), format!("{} bytes downloaded", downloaded));
                        last_log = now;
                    }
                    last_emit = now;
                    last_bytes = downloaded;
                }
                true
            }).map_err(|e| e.to_string())?;
            transfer.perform()
        };
        let flush_res = writer.flush();
        drop(writer);
        if let Err(e) = perform_res {
            let _ = fs::remove_file(&part_path);
            if e.is_aborted_by_callback() || cancel_flag.load(Ordering::SeqCst) {
                return Err("Installation cancelled".to_string());
            }
            if let Some(io_err) = write_err {
                return Err(format!("Failed writing file to disk: {}", io_err));
            }
            return Err(format!("Download failed: {}", e));
        }
        if let Err(e) = flush_res {
            let _ = fs::remove_file(&part_path);
            return Err(format!("Failed saving downloaded file: {}", e));
        }
        let response_code = easy.response_code().map_err(|e| e.to_string())?;
        if response_code != 200 {
            let _ = fs::remove_file(&part_path);
            return Err(format!("Error downloading EXE with error code: {}", response_code));
        }
        payload(&window, 87.0, "Finalizing application...", "install");
        if let Err(e) = fs::rename(&part_path, &exe_path) {
            let _ = fs::remove_file(&part_path);
            return Err(format!("Could not install Armor3D.exe. If Armor3D is open please close: {}", e));
        }
        payload(&window, 89.0, "Writing configuration...", "config");
        save_config(target_dir.clone(), default_units.clone())?;
        payload(&window, 91.0, "Registering with Windows...", "register");
        let uninstaller_path = dest.join("Uninstall.exe");
        if let Ok(current_exe) = std::env::current_exe() {
            if !current_exe.as_os_str().eq_ignore_ascii_case(uninstaller_path.as_os_str()) {
                let _ = fs::copy(&current_exe, &uninstaller_path);
            }
        }
        write_uninstall_registry(&dest, &exe_path, &uninstaller_path)?;
        if create_desktop {
            payload(&window, 94.0, "Creating Desktop Shortcut", "shortcuts");
            create_desktop_shortcut(dest.join("Armor3D.exe").to_string_lossy().to_string())?;
        }
        if create_start {
            payload(&window, 97.0, "Creating Start Menu Shortcut", "shortcuts");
            create_start_menu_shortcut(dest.join("Armor3D.exe").to_string_lossy().to_string())?;
        }
        payload(&window, 100.0, "Installation Complete", "finished");
        Ok(())
    })
    .await
    .map_err(|e| format!("Install task failed: {}", e))
    .and_then(|r| r);

    match &result {
        Ok(()) => emit_log(&taskbar_win, "ok".to_string(), "Install Finished Successfully".to_string()),
        Err(e) => {    
            emit_log(&taskbar_win, "err".to_string(), format!("Install Failed with Error: {}", e));
            if cancel_check.load(Ordering::SeqCst) {
                set_taskbar_progress(&taskbar_win, ProgressBarStatus::None, None);
            } else {
                set_taskbar_progress(&taskbar_win, ProgressBarStatus::Error, Some(100));
            }
        }
    }
    result
}

#[tauri::command]
fn cancel_install(state: tauri::State<'_, Cancel>) {
    state.0.store(true, Ordering::SeqCst);
}

#[tauri::command]
async fn pick_install_dir(window: tauri::Window, current_dir: Option<String>) -> Result<Option<String>, String> {
    let mut dialog = rfd::AsyncFileDialog::new().set_title("Choose Armor3D Install Location").set_parent(&window);
    if let Some(dir) = current_dir {
        if let Some(existing) = Path::new(&dir).ancestors().find(|p| p.exists()) {
            dialog = dialog.set_directory(existing);
        }
    }
    let picked = dialog.pick_folder().await;
    Ok(picked.map(|handle| {
        let mut chosen = handle.path().to_path_buf();
        let is_armor = chosen.file_name().map(|n| n.eq_ignore_ascii_case("Armor3D")).unwrap_or(false);
        if !is_armor {
            chosen = chosen.join("Armor3D");
        }
        chosen.to_string_lossy().to_string()
    }))
}

#[tauri::command]
fn get_launch_mode() -> String {
    if std::env::args().any(|arg| arg.eq_ignore_ascii_case("--uninstall")) {
        "uninstall".to_string()
    } else {
        "install".to_string()
    }
}

#[tauri::command]
fn get_install_status() -> Option<InstallStatus> {
    let hkcu = RegKey::predef(HKEY_CURRENT_USER);
    if let Ok(key) = hkcu.open_subkey(UNINSTALL_REG_PATH) {
        if let Ok(install_dir) = key.get_value::<String, _>("InstallLocation") {
            if Path::new(&install_dir).join("Armor3D.exe").exists() {
                let version = key.get_value::<String, _>("DisplayVersion").unwrap_or_else(|_| "unknown".to_string());
                return Some(InstallStatus { install_dir, version });
            }
        }
    }
    if let Ok(dir) = get_app_root(AppDataType::UserConfig, &APP_INFO) {
        if let Ok(raw) = fs::read_to_string(dir.join("config.json")) {
            if let Ok(cfg) = serde_json::from_str::<Config>(&raw) {
                if cfg.install.join("Armor3D.exe").exists() {
                    return Some(InstallStatus {
                        install_dir: cfg.install.to_string_lossy().to_string(),
                        version: cfg.version,
                    });
                }
            }
        }
    }
    None
}

#[tauri::command]
async fn uninstall_app(window: tauri::Window, rem_user_data: bool) -> Result<(), String> {
    let taskbar_win = window.clone();
    let result = tauri::async_runtime::spawn_blocking(move || -> Result<(), String> {
        payload(&window, 15.0, "Locating Armor3D...", "prepare");
        let install_dir = if let Some(status) = get_install_status() {
            PathBuf::from(status.install_dir)
        } else {
            PathBuf::from(get_default_paths()?.default_dir)
        };
        payload(&window, 35.0, "Removing Armor3D.exe...", "remove");
        let exe_path = install_dir.join("Armor3D.exe");
        if exe_path.exists() {
            fs::remove_file(&exe_path).map_err(|e| format!("Could not remove Armor3D.exe. Close Armor3D first: {}", e))?;
        }
        let _ = fs::remove_file(install_dir.join("Armor3D.exe.part"));
        payload(&window, 55.0, "Removing shortcuts...", "shortcuts");
        if let Some(desktop) = dirs::desktop_dir() {
            let _ = fs::remove_file(desktop.join("Armor3D.lnk"));
        }
        if let Ok(start_menu) = start_menu_dir() {
            let _ = fs::remove_file(start_menu.join("Armor3D.lnk"));
        }

        payload(&window, 75.0, "Removing Windows registration...", "register");
        let hkcu = RegKey::predef(HKEY_CURRENT_USER);
        let _ = hkcu.delete_subkey_all(UNINSTALL_REG_PATH);

        payload(&window, 88.0, "Cleaning up config...", "config");
        if let Ok(cfg_dir) = get_app_root(AppDataType::UserConfig, &APP_INFO) {
            if rem_user_data {
                let _ = fs::remove_dir_all(cfg_dir);
            } else {
                let _ = fs::remove_file(cfg_dir.join("config.json"));
            }
        }
        if rem_user_data {
            let _ = fs::remove_file(install_dir.join(".env"));
            if let Some(roaming) = dirs::data_dir() {
                let _ = fs::remove_dir_all(roaming.join("Armor3D"));
            }
        }

        payload(&window, 95.0, "Cleaning up uninstaller...", "cleanup");
        let uninstaller_path = install_dir.join("Uninstall.exe");
        let running_self = std::env::current_exe()
            .ok()
            .map(|p| p.as_os_str().eq_ignore_ascii_case(uninstaller_path.as_os_str()))
            .unwrap_or(false);

        if running_self {
            let script = format!(
                "/C ping 127.0.0.1 -n 3 > nul & del /f /q \"{}\" & rmdir \"{}\"",
                uninstaller_path.display(),
                install_dir.display()
            );
            let _ = Command::new("cmd").raw_arg(script).creation_flags(CREATE_NO_WINDOW).spawn();
        } else {
            let _ = fs::remove_file(&uninstaller_path);
            let _ = fs::remove_dir(&install_dir);
        }

        payload(&window, 100.0, "Armor3D has been uninstalled", "finished");
        Ok(())
    })
    .await
    .map_err(|e| format!("Uninstall task failed: {}", e))
    .and_then(|r| r);
    match &result {
        Ok(()) => emit_log(&taskbar_win, "ok".to_string(), "Uninstall Finished Successfully".to_string()),
        Err(e) => {    
            emit_log(&taskbar_win, "err".to_string(), format!("Uninstall Failed with Error: {}", e));
            set_taskbar_progress(&taskbar_win, ProgressBarStatus::Error, Some(100));
        }
    }
    result
}

#[tauri::command]
fn clear_taskbar_progress(window: tauri::Window) {
    set_taskbar_progress(&window, ProgressBarStatus::None, None);
}