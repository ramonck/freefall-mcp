"""Small Windows helpers for Drive mode."""

import ctypes
import os
import sys
import threading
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
    """Freefall's own stop: it lets go of any key or mouse button it holds, then ends.

    It finishes a `wait` first, so a long one outlasts this and the caller ends it by force.
    """
    if sys.platform != "win32":
        return
    user32 = ctypes.WinDLL("user32")
    for _ in range(2):
        user32.keybd_event(0x1B, 1, 0, 0)
        user32.keybd_event(0x1B, 1, 2, 0)
        time.sleep(0.15)
    end = time.monotonic() + 3
    while process.poll() is None and time.monotonic() < end:
        time.sleep(0.05)


def release_input() -> None:
    """Let go of every key and mouse button that is still down after Freefall was ended by force."""
    if sys.platform != "win32":
        return
    user32 = ctypes.WinDLL("user32")
    for button, up in ((0x01, 0x04), (0x02, 0x10), (0x04, 0x40)):  # left, right, middle
        if user32.GetAsyncKeyState(button) & 0x8000:
            user32.mouse_event(up, 0, 0, 0, 0)
    for key in range(0x08, 0xFF):
        if user32.GetAsyncKeyState(key) & 0x8000:
            user32.keybd_event(key, 0, 2, 0)


def bring_to_front(title: str) -> None:
    """Give our next dialog the keyboard, so Y and N work without a mouse click.

    Windows lets only the program that got the last input take the front.
    """
    def find() -> None:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.FindWindowW.restype = user32.GetForegroundWindow.restype = wintypes.HWND
        for name in ("SetForegroundWindow", "GetWindowThreadProcessId"):
            getattr(user32, name).argtypes = [wintypes.HWND] + ([ctypes.c_void_p] if name[0] == "G" else [])
        pid = wintypes.DWORD()
        for _ in range(40):
            time.sleep(0.05)
            window = user32.FindWindowW(None, title)
            if not window:
                continue
            user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
            if pid.value != os.getpid():
                continue
            front = user32.GetForegroundWindow()
            if front == window:
                return
            # An unassigned key: no program reacts, but Windows now counts us as the one in use.
            user32.keybd_event(0xE8, 0, 0, 0)
            user32.keybd_event(0xE8, 0, 2, 0)
            user32.SetForegroundWindow(window)

    threading.Thread(target=find, daemon=True).start()
