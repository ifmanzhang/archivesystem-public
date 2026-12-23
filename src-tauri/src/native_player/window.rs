#[cfg(windows)]
use windows::{
    core::w,
    Win32::{
        Foundation::{HINSTANCE, HWND},
        System::LibraryLoader::GetModuleHandleW,
        UI::WindowsAndMessaging::{
            CreateWindowExW, DestroyWindow, MoveWindow, SetWindowPos, ShowWindow, HMENU, HWND_TOP,
            SWP_NOACTIVATE, SW_HIDE, SW_SHOW, WINDOW_EX_STYLE, WINDOW_STYLE, WS_CHILD,
            WS_CLIPSIBLINGS, WS_VISIBLE,
        },
    },
};

#[cfg(windows)]
pub(super) fn create_player_window(parent_hwnd: isize) -> Result<isize, String> {
    unsafe {
        let instance =
            GetModuleHandleW(None).map_err(|err| format!("GetModuleHandleW failed: {err}"))?;
        let hwnd = CreateWindowExW(
            WINDOW_EX_STYLE(0),
            w!("STATIC"),
            w!("ArchiveSystemNativePlayer"),
            WINDOW_STYLE(WS_CHILD.0 | WS_VISIBLE.0 | WS_CLIPSIBLINGS.0),
            0,
            0,
            16,
            16,
            Some(HWND(parent_hwnd as *mut _)),
            Some(HMENU::default()),
            Some(HINSTANCE(instance.0)),
            None,
        )
        .map_err(|err| format!("无法创建 native 播放窗口: {err}"))?;
        let _ = ShowWindow(hwnd, SW_SHOW);
        Ok(hwnd.0 as isize)
    }
}

#[cfg(not(windows))]
pub(super) fn create_player_window(_parent_hwnd: isize) -> Result<isize, String> {
    Err("native mpv player is only supported on Windows in P0".to_string())
}

#[cfg(windows)]
pub(super) fn move_player_window(
    hwnd: isize,
    x: i32,
    y: i32,
    width: i32,
    height: i32,
) -> Result<(), String> {
    unsafe {
        let hwnd = HWND(hwnd as *mut _);
        MoveWindow(hwnd, x, y, width, height, true)
            .map_err(|err| format!("无法移动 native 播放窗口: {err}"))?;
        SetWindowPos(hwnd, Some(HWND_TOP), x, y, width, height, SWP_NOACTIVATE)
            .map_err(|err| format!("无法同步 native 播放窗口: {err}"))?;
    }
    Ok(())
}

#[cfg(not(windows))]
pub(super) fn move_player_window(
    _hwnd: isize,
    _x: i32,
    _y: i32,
    _width: i32,
    _height: i32,
) -> Result<(), String> {
    Ok(())
}

#[cfg(windows)]
pub(super) fn hide_and_destroy(hwnd: Option<isize>) {
    if let Some(hwnd) = hwnd {
        unsafe {
            let hwnd = HWND(hwnd as *mut _);
            let _ = ShowWindow(hwnd, SW_HIDE);
            let _ = DestroyWindow(hwnd);
        }
    }
}

#[cfg(not(windows))]
pub(super) fn hide_and_destroy(_hwnd: Option<isize>) {}
