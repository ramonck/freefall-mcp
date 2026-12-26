"""Small Windows helpers for Drive mode."""

import ctypes
import sys
import time
from pathlib import PureWindowsPath

PASSWORD_MANAGERS = {"1password", "bitwarden", "keepassxc", "keepass", "dashlane", "lastpass", "protonpass",
                     "proton pass", "credentialuibroker"}


def password_managers() -> list[str]:
    """Password manager programs with a visible window."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    found: set[str] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(window, _):
        if user32.IsWindowVisible(window) and not user32.IsIconic(window):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
            process = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
            if process:
                name, length = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                if kernel32.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(length)):
                    program = PureWindowsPath(name.value).stem
                    if program.lower() in PASSWORD_MANAGERS:
                        found.add(program)
                kernel32.CloseHandle(process)
        return True

    user32.EnumWindows(visit, 0)
    return sorted(found)


def press_escape_twice(process) -> None:
    """Freefall's own stop: it lets go of any key or mouse button it holds, then ends."""
    if sys.platform != "win32":
        return
    user32 = ctypes.WinDLL("user32")
    for _ in range(2):
        user32.keybd_event(0x1B, 1, 0, 0)
        user32.keybd_event(0x1B, 1, 2, 0)
        time.sleep(0.15)
    end = time.monotonic() + 5
    while process.poll() is None and time.monotonic() < end:
        time.sleep(0.05)
