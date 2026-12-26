"""Ask the person at the computer. By default only deleting and paying ask (`ask` in the settings)."""

import ctypes
import html
import json
import os
import shutil
import subprocess
import sys
import threading
import time

from . import ToolError
from .config import Config, private_dir
from .text import hidden_char
from .windows import bring_to_front

MAX_CHARS = 2000
MAX_LINES = 30
DENY_MEMORY_S = 60
SESSION_CATEGORIES = {"read", "screen"}  # one yes covers this server run

_OSASCRIPT = """on run argv
  tell current application to activate
  set r to display dialog (item 2 of argv) with title (item 1 of argv) buttons {"Deny", "Allow"} ¬
    default button "Deny" cancel button "Deny" with icon caution giving up after (item 3 of argv as integer)
  if gave up of r then return "timeout"
  return button returned of r
end run"""


def dialog_kind() -> str | None:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "osascript"
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return next((name for name in ("zenity", "kdialog") if shutil.which(name)), None)
    return None


def show_dialog(kind: str, title: str, message: str, timeout: int) -> bool | None:
    """True for Allow, False for Deny, None when nobody answered."""
    if kind == "windows":
        # Yes/No, default No, topmost.
        flags = 0x00040000 | 0x00010000 | 0x100 | 0x20 | 4
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        bring_to_front(title)
        answer = user32.MessageBoxTimeoutW(None, message, title, flags, 0, timeout * 1000)
        return None if answer == 32000 else answer == 6
    if kind == "osascript":
        command = ["/usr/bin/osascript", "-e", _OSASCRIPT, title, message, str(timeout)]
    elif kind == "zenity":
        command = ["zenity", "--question", "--no-markup", "--default-cancel", "--width=560", "--ok-label=Allow",
                   "--cancel-label=Deny", f"--timeout={timeout}", f"--title={title}", f"--text={message}"]
    else:
        body = "<qt>" + html.escape(message).replace("\n", "<br>") + "</qt>"
        command = ["kdialog", "--title", title, "--yes-label", "Allow", "--no-label", "Deny", "--warningyesno", body]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout + 5)
    except subprocess.TimeoutExpired:
        return None
    if kind == "osascript":
        reply = result.stdout.strip()
        return None if reply == "timeout" else reply == "Allow"
    if kind == "zenity" and result.returncode == 5:
        return None
    return result.returncode == 0


class Approver:
    def __init__(self, config: Config, show=show_dialog, kind=dialog_kind):
        self.config = config
        self._show, self._kind = show, kind
        self._lock = threading.Lock()  # one dialog at a time
        self._granted: set[tuple[str, str]] = set()
        self._denied: dict[tuple[str, str], float] = {}

    def require(self, category: str, title: str, message: str, *, scope: str = "", elicit=None, cancelled=None,
                timeout: int = 0):
        """Return when no question is needed or the user allows this; raise ToolError otherwise."""
        if category not in self.config.ask:
            self._audit(category, message, "not asked")
            return
        if bad := hidden_char(message):
            raise ToolError(f"The request contains an invisible character ({bad}).", "Send plain visible text.")
        if len(message) > MAX_CHARS or message.count("\n") >= MAX_LINES:
            raise ToolError("The request is too long for the user to review.",
                            f"Stay under {MAX_CHARS - 200} characters and {MAX_LINES - 5} lines; split it, "
                            "or put a long script in a file with write and run the file.")
        key = (category, scope if category in SESSION_CATEGORIES else message)
        with self._lock:
            if cancelled and cancelled():
                raise ToolError("The request was cancelled.")
            if key in self._granted:
                return
            if time.monotonic() - self._denied.get(key, -DENY_MEMORY_S) < DENY_MEMORY_S:
                raise ToolError("The user already declined this.", "Do not retry. Ask the user what they prefer.")
            answer = self._ask(title, message, elicit, timeout or self.config.approval_timeout)
            if cancelled and cancelled():
                raise ToolError("The request was cancelled.")
            self._audit(category, message, {True: "allowed", False: "denied", None: "no answer"}[answer])
            if answer:
                if category in SESSION_CATEGORIES:
                    self._granted.add(key)
                return
            if answer is None:
                raise ToolError("Nobody answered the approval dialog, so nothing was done.",
                                "Tell the user a dialog will appear on their screen, then try again when they are ready.")
            self._denied[key] = time.monotonic()
        raise ToolError("The user declined. Nothing was done.", "Do not retry. Ask the user what they prefer.")

    def _ask(self, title: str, message: str, elicit, timeout: int) -> bool | None:
        kind = self._kind()
        if kind:
            try:
                return self._show(kind, title, message, timeout)
            except (OSError, AttributeError):
                pass  # the dialog program is broken: ask through the chat client
        if elicit:
            return elicit(f"{title}\n\n{message}", timeout)
        raise ToolError("There is no way to ask the user for approval here, so nothing was done.",
                        "Ask the user to install zenity (Linux), or to run `freefall-mcp allow \"COMMAND\"` "
                        "in a terminal for a command they trust.")

    @staticmethod
    def _audit(category: str, message: str, result: str) -> None:
        """Local record of every decision, private to the user."""
        try:
            path = private_dir() / "audit.jsonl"
            if path.exists() and path.stat().st_size > 1_000_000:
                os.replace(path, path.with_suffix(".old.jsonl"))
            entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kind": category, "result": result, "what": message}
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass
