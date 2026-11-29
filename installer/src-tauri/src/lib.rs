use std::{fs::File, io::{BufWriter, Write}, os::windows::ffi::OsStrExt, path::{Path, PathBuf}, sync::{Arc, atomic::AtomicBool}};
use app_dirs2::*;
use curl::easy::{Easy, List};
use serde::{Deserialize, Serialize};
use tauri::{Emitter, Manager};
use window_vibrancy::apply_acrylic;

const APP_INFO: AppInfo = AppInfo{name: "Armor3D", author: "NMCreator"};

const DOWNLOAD_URL: &str = "https://github.com/NMaster23/Armor3D/releases/latest/download/Armor3D.exe";

const APP_VER: &str = "0.8.0";
const UNINSTALL_REG_PATH: &str = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Armor3D";

#[derive(Serialize, Clone)]
pub struct Payload {
    pub progress: f32,
    pub msg: String,
    pub downloaded: u64,
    pub total: u64,
    pub speed_bps: u64,
    pub stage: String,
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

unsafe extern "system" {
    fn GetDiskFreeSpaceExW(
        dir: *const u16,
        free_avalable: *mut u64,
        total: *mut u64,
        total_free: *mut u64,
    ) -> i32;
}

pub fn payload(window: &tauri::Window, progress: f32, msg: &str, stage: &str) {
    let _ = window.emit("install-progress", Payload {
        progress,
        msg: msg.to_string(),
        total: 0,
        downloaded: 0,
        speed_bps: 0,
        stage: stage.to_string(),
    });
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![save_config, get_default_paths, check_disk_space, create_desktop_shortcut, launch_installed_app, install_app, create_start_menu_shortcut, cancel_install, pick_install_dir, get_launch_mode, get_install_status, uninstall_app])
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
fn save_config(install_dir: String) -> Result<String, String> {
    let dir = get_app_root(AppDataType::UserConfig, &APP_INFO)
        .map_err(|e| format!("Error getting config dir: {}", e))?;
    let _ = std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let default_startup = DefaultStartup {
        osnap: false,
        ortho: false,
        grid_snap: false,
        gumball: false,
        default_units: "mm".to_string(),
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
    Ok("Config written succesfully".to_string())
}

#[tauri::command]
fn get_default_paths() -> Result<InstallPaths, String> {
    let local = dirs::data_local_dir().ok_or("Could not find LocalAppData")?;
    let default_dir = local.join("Programs").join("Armor3D");
    let desktop_dir  = dirs::desktop_dir().ok_or("Could not find desktop")?;
    let start_menu_dir = dirs::data_dir().ok_or("Could not find AppData")?.join("Microsoft").join("Windows").join("Start Menu").join("Programs");
    Ok(InstallPaths {
        default_dir: default_dir.to_string_lossy().to_string(),
        desktop_dir: desktop_dir.to_string_lossy().to_string(),
        start_menu_dir: start_menu_dir.to_string_lossy().to_string(),
    })
}

#[tauri::command]
fn check_disk_space(target_path: String) -> Result<u64, String> {
    let path = Path::new(&target_path).ancestors().find(|p| p.exists()).ok_or("Could not find existing directory")?;
    let wide: Vec<u16> = path.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    let mut free_bytes: u64 = 0;
    let ret = unsafe {
        GetDiskFreeSpaceExW(wide.as_ptr(), &mut free_bytes, std::ptr::null_mut(), std::ptr::null_mut())
    };
    if ret == 0 {
        return Err("Error unknown".to_string())
    };
    if free_bytes < 1024 * 1024 * 1024 {
        return Err("Not enough disk space. Please free space and then try again.".to_string())
    }
    Ok(free_bytes)
}

#[tauri::command]
fn create_desktop_shortcut(exe_path: String) -> Result<(), String> {
    let desktop = dirs::desktop_dir().ok_or("Could not find the desktop directory")?;
    let shortcut_path = desktop.join("Armor3D.lnk");
    let mut sl = mslnk::ShellLink::new(&exe_path).map_err(|e| format!("Error creating shell link: {}", e))?;
    sl.set_name(Some("Armor3D CAD".to_string()));
    sl.set_working_dir(Path::new(&exe_path).parent().map(|p| p.to_string_lossy().to_string()));
    sl.create_lnk(&shortcut_path).map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
fn create_start_menu_shortcut(exe_path: String) -> Result<(), String> {
    let path = dirs::data_dir().ok_or("Could not find AppData")?.push("Microsoft").push("Windows").push("Start Menu").push("Programs");
    let mut sl = mslnk::ShellLink::new(&exe_path).map_err(|e| format!("Error creating shell link: {}", e))?;
    std::fs::create_dir_all(&path).map_err(|e| e.to_string())?;
    sl.set_name(Some("Armor3D CAD".to_string()));
    sl.set_working_dir(Path::new(&exe_path).parent().map(|p| p.to_string_lossy().to_string()));
    sl.create_lnk(&path).map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
fn launch_installed_app(exe_path: String) -> Result<(), String> {
    std::process::Command::new(exe_path)
        .spawn()
        .map_err(|e| format!("Error starting application: {}", e))?;
    Ok(())
}

#[tauri::command]
fn install_app(window: tauri::Window, target_dir: String, create_shortcut: bool) -> Result<(), String> {
    payload(&window, 10.0, "Preparing Installation", "prepare");
    let dest = PathBuf::from(&target_dir);
    std::fs::create_dir_all(&dest).map_err(|e| e.to_string())?;
    let file = File::create(&dest.join("Armor3D.exe")).map_err(|e| e.to_string())?;
    let mut writer = BufWriter::new(file);
    let mut easy = Easy::new();
    easy.url(DOWNLOAD_URL).map_err(|e| e.to_string())?;
    easy.follow_location(true).map_err(|e| e.to_string())?;
    let mut headers = List::new();
    let _ = headers.append("User-Agent: Armor3D-Installer ");
    easy.http_headers(headers).map_err(|e| e.to_string())?;
    let mut transfer = easy.transfer();
    transfer.write_function(|d| {
        writer.write_all(d).map_err(|_| curl::easy::WriteError::Pause)?;
        Ok(d.len())
    }).map_err(|e| e.to_string())?;
    transfer.perform().map_err(|e| e.to_string())?;
    drop(transfer);
    let response_code = easy.response_code().map_err(|e| e.to_string())?;
    if response_code != 200 {
        return Err(format!("Error downloading EXE with error code: {}", response_code));
    }
    payload(&window, 50.0, "Finished Application Download", "download");
    save_config(target_dir.clone())?;
    if create_shortcut {
        payload(&window, 95.0, "Creating Desktop Shortcut", "shortcuts");
        create_desktop_shortcut(dest.join("Armor3D.exe").to_string_lossy().to_string())?;
    }
    payload(&window, 100.0, "Installation Complete", "finished");
    Ok(())
}