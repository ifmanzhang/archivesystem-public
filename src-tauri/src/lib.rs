use std::sync::Mutex;

use tauri::{webview::PageLoadEvent, Manager, WebviewUrl, WebviewWindowBuilder, WindowEvent};

mod commands;
mod desktop_config;
mod desktop_paths;
mod desktop_window;
mod native_player;
mod process_runtime;
mod service_runtime;

use native_player::NativePlayerState;
use service_runtime::ServiceState;

pub fn run() {
    tauri::Builder::default()
        .on_page_load(|webview, payload| {
            if webview.label() == "main" && matches!(payload.event(), PageLoadEvent::Finished) {
                let window = webview.window();
                let _ = window.show();
                let _ = window.set_focus();
            }
        })
        .manage(Mutex::new(ServiceState::default()))
        .manage(Mutex::new(NativePlayerState::default()))
        .setup(|app| {
            desktop_paths::start_desktop_heartbeat(desktop_paths::repo_root());
            let state = app.state::<Mutex<ServiceState>>();
            service_runtime::start_services(state.inner())
                .map_err(|err| -> Box<dyn std::error::Error> { err.into() })?;
            let url = desktop_window::desktop_ui_url()
                .map_err(|err| -> Box<dyn std::error::Error> { err.into() })?;
            if let Some(window) = app.get_webview_window("main") {
                window.set_background_color(Some(desktop_config::WINDOW_BACKGROUND))?;
                window.navigate(url)?;
            } else {
                WebviewWindowBuilder::new(app, "main", WebviewUrl::External(url))
                    .title("ArchiveSystem")
                    .inner_size(1440.0, 940.0)
                    .min_inner_size(1120.0, 720.0)
                    .resizable(true)
                    .center()
                    .visible(false)
                    .background_color(desktop_config::WINDOW_BACKGROUND)
                    .build()?;
            }
            desktop_window::schedule_window_show_fallback(app.handle().clone());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
                let app = window.app_handle().clone();
                let state = app.state::<Mutex<ServiceState>>();
                if service_runtime::begin_shutdown(state.inner()) {
                    service_runtime::cleanup_services_async(app);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            commands::start_services,
            commands::stop_services,
            commands::service_status,
            commands::pick_directory,
            commands::pick_directories,
            commands::open_log_folder,
            commands::open_reports_folder,
            commands::reveal_asset_in_explorer,
            commands::open_folder_in_explorer,
            commands::native_player_open,
            commands::native_player_set_bounds,
            commands::native_player_play,
            commands::native_player_pause,
            commands::native_player_seek,
            commands::native_player_set_volume,
            commands::native_player_set_muted,
            commands::native_player_set_lut,
            commands::native_player_status,
            commands::native_player_close
        ])
        .run(tauri::generate_context!())
        .expect("error while running ArchiveSystem desktop shell");
}
