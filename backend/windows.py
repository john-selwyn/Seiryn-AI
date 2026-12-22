"""Small Windows API helpers: which window is in front, and switching to one."""
import ctypes
from ctypes import wintypes


def _libraries():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # Declaring types stops 64-bit window handles from being cut short.
    signatures = [
        (user32.GetForegroundWindow, [], wintypes.HWND),
        (user32.GetWindowTextW, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32.GetWindowThreadProcessId,
         [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
        (user32.IsWindowVisible, [wintypes.HWND], wintypes.BOOL),
        (user32.IsIconic, [wintypes.HWND], wintypes.BOOL),
        (user32.ShowWindow, [wintypes.HWND, ctypes.c_int], wintypes.BOOL),
        (user32.SetForegroundWindow, [wintypes.HWND], wintypes.BOOL),
        (user32.keybd_event,
         [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t], None),
        (kernel32.OpenProcess, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        (kernel32.QueryFullProcessImageNameW,
         [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
          ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        (kernel32.CloseHandle, [wintypes.HANDLE], wintypes.BOOL),
    ]
    for function, arguments, result in signatures:
        function.argtypes, function.restype = arguments, result
    return user32, kernel32


def _describe(user32, kernel32, handle):
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(handle, title, 256)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    name = ""
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # limited query only
    if process:
        path = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            name = path.value.rsplit("\\", 1)[-1].lower()
        kernel32.CloseHandle(process)
    return {"title": title.value, "process": name}


def foreground():
    """{"title": ..., "process": "notepad.exe"} for the window in front."""
    user32, kernel32 = _libraries()
    handle = user32.GetForegroundWindow()
    if not handle:
        return {"title": "", "process": ""}
    return _describe(user32, kernel32, handle)


def focus_process(name):
    """Bring the topmost window of a program forward. False if it has none yet."""
    user32, kernel32 = _libraries()
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(handle, _):
        if user32.IsWindowVisible(handle):
            info = _describe(user32, kernel32, handle)
            if info["process"] == name and info["title"]:
                found.append(handle)
                return False  # stop searching
        return True

    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows(visit, 0)
    if not found:
        return False
    if user32.IsIconic(found[0]):
        user32.ShowWindow(found[0], 9)  # restore a minimised window
    # Windows blocks background programs from switching windows. A tap of Alt
    # lifts that block. The caller must still verify what is in front.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.SetForegroundWindow(found[0])
    user32.keybd_event(0x12, 0, 2, 0)
    return True
