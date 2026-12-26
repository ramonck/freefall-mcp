"""Open web pages, files and apps with the system's own handler."""

import ipaddress
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import ToolError
from .jobs import safe_env

RUNS = {".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".js", ".jse", ".wsf", ".scr", ".lnk", ".reg", ".hta",
        ".app", ".command", ".tool", ".workflow", ".pkg", ".dmg", ".desktop", ".sh", ".appimage", ".run", ".jar", ".py"}


def validate_url(url: str) -> str:
    if len(url) > 1500 or not url.isascii() or not url.isprintable() or " " in url or "\\" in url:
        raise ToolError("That is not a valid web address.", "Send one complete http or https URL.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ToolError("That is not a valid web address.", "Send one complete http or https URL.") from None
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme not in {"http", "https"} or not host or parts.username is not None:
        raise ToolError("Only http and https addresses without a user name can be opened.", "Correct the URL.")
    if port not in {None, 80, 443}:
        raise ToolError("Only the standard web ports can be opened.", "Ask the user to open this address themselves.")
    private = ToolError("Local and private network addresses are blocked.",
                        "Ask the user to open this address themselves.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        if len(labels) < 2 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels):
            raise ToolError("That web address has no valid public host name.", "Correct the URL.") from None
        if labels[-1].isdigit() or labels[-1] in {"localhost", "local", "internal", "lan", "test", "invalid"}:
            raise private from None
    else:
        if not address.is_global or address.is_multicast:
            raise private
    return url


def _run(command: list[str], what: str, env: dict | None = None) -> None:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    try:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, env=env or safe_env([]), **options)
    except OSError as exc:
        raise ToolError(f"Could not open {what}: {exc.strerror or exc}.", "Check the name, or use run_command.") from None
    try:
        code = process.wait(10)
    except subprocess.TimeoutExpired:
        return  # some handlers stay open with the app
    if code:
        raise ToolError(f"The system could not open {what}.", "Check that it exists and that an app can open it.")


def open_path(target: str) -> None:
    """A checked URL or path."""
    if sys.platform == "win32":
        try:
            os.startfile(target)
        except OSError as exc:
            raise ToolError(f"Windows could not open {target}: {exc.strerror or exc}.", "Check that an app can open it.") from None
    elif sys.platform == "darwin":
        _run(["/usr/bin/open", target], target)
    elif opener := shutil.which("xdg-open"):
        _run([opener, target], target)
    else:
        raise ToolError("This Linux system has no xdg-open.", "Ask the user to install xdg-utils.")


_START_APP = """$n = $env:FREEFALL_MCP_APP
$a = Get-StartApps | Where-Object { $_.Name -eq $n } | Select-Object -First 1
if (-not $a) { $a = Get-StartApps | Where-Object { $_.Name.ToLower().Contains($n.ToLower()) } | Select-Object -First 1 }
if ($a) { Start-Process explorer.exe ('shell:AppsFolder\\' + $a.AppID); exit 0 }
Start-Process $n -ErrorAction Stop"""


def desktop_entries() -> dict[str, str]:
    """Linux app names and ids, in lower case, to desktop entry ids."""
    found: dict[str, str] = {}
    data = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
            *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"),
            "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
    for folder in data:
        for path in sorted(Path(folder, "applications").glob("*.desktop")):
            found.setdefault(path.stem.lower(), path.stem)
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for name in re.findall(r"^Name(?:\[\w+\])?=(.+)$", text.split("\n[", 1)[0], re.M):
                found.setdefault(name.strip().lower(), path.stem)
    return found


def open_app(name: str) -> None:
    if sys.platform == "darwin":
        _run(["/usr/bin/open", "-a", name], name)
    elif sys.platform == "win32":
        shell = shutil.which("powershell") or "powershell.exe"
        _run([shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _START_APP], name,
             safe_env([], {"FREEFALL_MCP_APP": name}))
    else:
        entry, launcher = desktop_entries().get(name.lower()), shutil.which("gtk-launch")
        if entry and launcher:
            _run([launcher, entry], name)
        elif program := shutil.which(name.lower()) or shutil.which(name):
            _run([program], name)
        else:
            raise ToolError(f"No app named {name!r} was found.", "Use the name shown in the applications menu.")
