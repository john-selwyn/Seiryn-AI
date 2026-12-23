"""Small Windows API helpers: which window is in front, and switching to one."""
import ctypes
from ctypes import wintypes

from backend import apps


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
        (kernel32.GetCurrentThreadId, [], wintypes.DWORD),
        (user32.OpenClipboard, [wintypes.HWND], wintypes.BOOL),
        (user32.EmptyClipboard, [], wintypes.BOOL),
        (user32.GetClipboardData, [wintypes.UINT], wintypes.HANDLE),
        (user32.CloseClipboard, [], wintypes.BOOL),
        (kernel32.GlobalLock, [wintypes.HANDLE], ctypes.c_void_p),
        (kernel32.GlobalUnlock, [wintypes.HANDLE], wintypes.BOOL),
        (user32.IsWindow, [wintypes.HWND], wintypes.BOOL),
        (user32.BringWindowToTop, [wintypes.HWND], wintypes.BOOL),
        (user32.AttachThreadInput, [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL], wintypes.BOOL),
        (user32.GetClassNameW, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32.SendMessageTimeoutW,
         [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT,
          wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)], ctypes.c_ssize_t),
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
    return {"title": title.value, "process": apps.identify(name, title.value),
            "handle": handle}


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
    return bool(found) and focus_window(found[0])


def focus_window(handle):
    """Ask Windows to bring one window forward. False if it no longer exists.

    Windows may still refuse, so the caller must check what is in front.
    """
    user32, kernel32 = _libraries()
    if not user32.IsWindow(handle):
        return False
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)  # restore a minimised window
    # Windows blocks background programs from switching windows. Joining the
    # front window's input queue and tapping Alt usually lifts that block.
    ours = kernel32.GetCurrentThreadId()
    theirs = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = bool(theirs) and theirs != ours and user32.AttachThreadInput(ours, theirs, True)
    try:
        # Release Alt before switching so Notepad never sees it and opens a menu.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.BringWindowToTop(handle)
        user32.SetForegroundWindow(handle)
    finally:
        if attached:
            user32.AttachThreadInput(ours, theirs, False)
    return True


def read_editor_text(handle):
    """The text in Notepad's visible editor, or None if it cannot be read."""
    user32, _ = _libraries()
    editors = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(child, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(child, name, 64)
        # Windows 11 Notepad uses the first, classic Notepad the second.
        if name.value in ("RichEditD2DPT", "Edit") and user32.IsWindowVisible(child):
            editors.append(child)
            return False
        return True

    user32.EnumChildWindows(handle, visit, 0)
    if not editors:
        return None

    def send(message, size, pointer):
        result = ctypes.c_size_t()
        ok = user32.SendMessageTimeoutW(
            editors[0], message, size, pointer, 0x2, 2000, ctypes.byref(result))
        return result.value if ok else None

    length = send(0x000E, 0, 0)  # WM_GETTEXTLENGTH
    if length is None or length > 1_000_000:
        return None
    text = ctypes.create_unicode_buffer(length + 1)
    if send(0x000D, length + 1, ctypes.addressof(text)) is None:  # WM_GETTEXT
        return None
    return text.value


def clear_clipboard():
    """Empty the clipboard, so an old value cannot pass as a new result."""
    user32, _ = _libraries()
    if not user32.OpenClipboard(None):
        return False
    try:
        return bool(user32.EmptyClipboard())
    finally:
        user32.CloseClipboard()


def read_clipboard():
    """Clipboard text, or None."""
    user32, kernel32 = _libraries()
    if not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(13)  # Unicode text
        pointer = kernel32.GlobalLock(handle) if handle else None
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()




def window_at_point(x, y):
    """Identify the top-level window under a proposed mouse click."""
    user32, kernel32 = _libraries()
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    handle = user32.WindowFromPoint(wintypes.POINT(x, y))
    root = user32.GetAncestor(handle, 2) if handle else None  # GA_ROOT
    if not root:
        return {"title": "", "process": ""}
    return _describe(user32, kernel32, root)
