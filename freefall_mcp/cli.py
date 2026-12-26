"""The freefall-mcp command."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

from . import __version__, config as settings

SOURCE = "https://github.com/ramonck/freefall-mcp/archive/refs/heads/main.zip"
FREEFALL_SH = "https://walidboulanouar.github.io/freefall/install.sh"
FREEFALL_RELEASE = "https://github.com/walidboulanouar/freefall/releases/latest/download"
NAME = "freefall-mcp"  # Freefall's own MCP server registers itself as "freefall"
CLIENTS = ("claude-code", "claude-desktop", "cursor", "codex", "vscode")


def server_command() -> list[str]:
    """How an MCP client should start this server, as absolute paths."""
    found = shutil.which("freefall-mcp") or shutil.which(sys.argv[0])
    if found and Path(found).stem == "freefall-mcp":
        return [str(Path(found).absolute()), "serve"]
    return [sys.executable, "-m", "freefall_mcp.cli", "serve"]


def client_file(client: str) -> Path:
    home = Path.home()
    if client == "cursor":
        return home / ".cursor" / "mcp.json"
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return home / ".config" / "Claude" / "claude_desktop_config.json"


def add_to_file(path: Path, command: list[str]) -> None:
    """Add our entry to a client's JSON settings, keeping the rest and a backup."""
    data = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8-sig")
        try:
            data = json.loads(raw) if raw.strip() else {}
            servers = data.setdefault("mcpServers", {})
            if not isinstance(servers, dict):
                raise ValueError("mcpServers is not an object")
        except (ValueError, AttributeError) as exc:
            raise SystemExit(f"{path} could not be read ({exc}). Nothing was changed. Fix it, then retry.") from None
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    path.parent.mkdir(parents=True, exist_ok=True)
    data.setdefault("mcpServers", {})[NAME] = {"command": command[0], "args": command[1:]}
    settings.write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False).encode() + b"\n")


def setup(client: str | None) -> None:
    command = server_command()
    entry = {"command": command[0], "args": command[1:]}
    if client in ("claude-desktop", "cursor"):
        path = client_file(client)
        add_to_file(path, command)
        print(f"Added to {path}. Restart {client} to load it.")
        return
    calls = {
        "claude-code": ("claude", ["mcp", "add", "--scope", "user", NAME, "--", *command]),
        "codex": ("codex", ["mcp", "add", NAME, "--", *command]),
        "vscode": ("code", ["--add-mcp", json.dumps({"name": NAME, **entry})]),
    }
    if client in calls:
        program, args = calls[client]
        found = shutil.which(program)
        if not found:
            raise SystemExit(f"The {program} command was not found. Install it, or add this by hand:\n{json.dumps(entry)}")
        if client != "vscode":  # `add` refuses an existing name
            subprocess.run([found, "mcp", "remove", *(["--scope", "user"] if client == "claude-code" else []), NAME], capture_output=True, stdin=subprocess.DEVNULL)
        raise SystemExit(subprocess.run([found, *args]).returncode)
    print("Pick your app:")
    for name in CLIENTS:
        print(f"  freefall-mcp setup {name}")
    print("\nAny other MCP client takes this entry:")
    print(json.dumps({"mcpServers": {NAME: entry}}, indent=2))


def find_uv() -> str:
    exe = "uv.exe" if os.name == "nt" else "uv"
    for path in (shutil.which("uv"), Path.home() / ".local" / "bin" / exe, Path.home() / ".cargo" / "bin" / exe):
        if path and Path(path).exists():
            return str(path)
    raise SystemExit("uv was not found. Run the install command from the README again; it also updates.")


def update() -> None:
    source = os.environ.get("FREEFALL_MCP_SOURCE", SOURCE)
    command = [find_uv(), "tool", "install", "--python", "3.12", "--force", "--refresh", "--reinstall", source]
    if os.name != "nt":
        raise SystemExit(subprocess.run(command).returncode)
    # Windows cannot replace a program that is running, so a new window does it after we exit.
    script = (f"Wait-Process -Id {os.getpid()},{os.getppid()} -Timeout 20 -ErrorAction SilentlyContinue; & "
              + " ".join("'" + part.replace("'", "''") + "'" for part in command)
              + "; if ($LASTEXITCODE) { Write-Host 'Close the chat apps that use Freefall MCP, then run the update again.' }"
              + "; Read-Host 'Press Enter to close'")
    subprocess.Popen(["powershell", "-NoProfile", "-Command", script], creationflags=subprocess.CREATE_NEW_CONSOLE)
    print("The update runs in a new window. Close chat apps that use Freefall MCP first.")


def install_freefall() -> None:
    """Install or update Freefall itself from its official release, checksum verified."""
    with tempfile.TemporaryDirectory(prefix="freefall-setup-") as folder:
        if sys.platform != "win32":
            script = Path(folder) / "install.sh"
            with urlopen(FREEFALL_SH, timeout=60) as response:
                script.write_bytes(response.read())
            raise SystemExit(subprocess.run(["/bin/sh", str(script)]).returncode)
        name = "Freefall-windows-x64.msi"
        with urlopen(f"{FREEFALL_RELEASE}/SHA256SUMS", timeout=60) as response:
            sums = response.read().decode()
        wanted = checksum_for(sums, name)
        print(f"Downloading {name}...")
        installer, digest = Path(folder) / name, hashlib.sha256()
        with urlopen(f"{FREEFALL_RELEASE}/{name}", timeout=60) as response, installer.open("wb") as out:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != wanted:
            raise SystemExit("The download does not match its checksum. Nothing was installed.")
        code = subprocess.run(["msiexec", "/i", str(installer), "/passive"]).returncode
        if code not in (0, 3010):
            raise SystemExit(f"The Freefall installer ended with code {code}. Close Freefall and try again.")
        print("Freefall is installed." + (" Restart Windows to finish." if code == 3010 else ""))


def checksum_for(sums: str, name: str) -> str:
    match = re.search(rf"^([0-9a-fA-F]{{64}})\s+\*?{re.escape(name)}\s*$", sums, re.M)
    if not match:
        raise SystemExit(f"{name} is not in the release's checksum list. Nothing was installed.")
    return match[1].lower()


def doctor() -> int:
    from .approve import dialog_kind
    from .freefall import Freefall
    from .index import Index

    config = settings.load()
    freefall = Freefall(config)
    ok = True

    def check(good: bool, text: str, fix: str = "") -> None:
        nonlocal ok
        ok = ok and good
        print(f"[{'ok' if good else '!!'}] {text}" + (f"\n     Fix: {fix}" if fix and not good else ""))

    check(True, f"freefall-mcp {__version__}, Python {sys.version.split()[0]}")
    check(not config.problem, config.problem or f"Settings: {settings.home_dir() / 'config.json'}")
    kind = dialog_kind()
    check(bool(kind), f"Approval dialogs: {kind or 'none'}",
          "install zenity (for example `sudo apt install zenity`) and run this inside your desktop session.")
    try:
        Index()._connect().close()
        check(True, "File search index")
    except Exception as exc:
        check(False, f"File search index: {exc}", "check the disk and the permissions of the settings folder.")
    found = freefall.find()
    check(bool(found), f"Freefall: {found or 'not found'}",
          "run `freefall-mcp install-freefall`. Commands and files work without it.")
    if found:
        try:
            connected = freefall.call("tasks") is not None
        except Exception:
            connected = True
        print(f"     Session: {'connected' if connected else 'not running (it starts with a task)'}")
    print(f"     Started by chat apps as: {' '.join(server_command())}")
    return 0 if ok else 1


def allow(key: str, value: str) -> None:
    current = getattr(settings.load(), key)
    if value not in current:
        path = settings.save({key: [*current, value]})
        print(f"Saved in {path}. Restart your chat app to use it.")
    else:
        print("Already allowed.")


def drive(on: bool) -> None:
    if on:
        if sys.platform != "win32":
            raise SystemExit("This setting is only for Windows. On a Mac, allow Drive mode in Freefall's settings; "
                             "Freefall has no Drive mode on Linux yet.")
        print("Drive mode lets an approved task use your real mouse and keyboard in every app, and see your whole screen.\n"
              "Each task still asks first. Password manager windows are NOT hidden from it. Esc twice stops it.")
        if input("Type yes to turn it on: ").strip().lower() != "yes":
            raise SystemExit("Drive mode stays off.")
    settings.save({"windows_drive": on})
    print(f"Drive mode is {'on' if on else 'off'}. Restart your chat app to use the change.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="freefall-mcp", description="Safe MCP access to your computer and Freefall.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("serve", help="run the MCP server (chat apps do this)")
    commands.add_parser("setup", help="connect a chat app").add_argument("client", nargs="?", choices=CLIENTS)
    commands.add_parser("doctor", help="check this computer and say what to fix")
    commands.add_parser("update", help="update Freefall MCP")
    commands.add_parser("install-freefall", help="install or update the Freefall app")
    commands.add_parser("allow", help="always run one exact command without asking").add_argument("text")
    commands.add_parser("allow-folder", help="let the AI use another folder").add_argument("path")
    commands.add_parser("allow-drive", help="Windows: let approved tasks use the real mouse in every app").add_argument(
        "--off", action="store_true", help="turn it off again")
    commands.add_parser("chat", help="open a local llama.cpp chat").add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.command == "serve" or (not args.command and not sys.stdin.isatty()):
        from .server import main as serve
        serve()
    elif args.command == "setup":
        setup(args.client)
    elif args.command == "doctor":
        raise SystemExit(doctor())
    elif args.command == "update":
        update()
    elif args.command == "install-freefall":
        install_freefall()
    elif args.command == "allow":
        allow("allow_commands", args.text.strip())
    elif args.command == "allow-folder":
        folder = Path(args.path).expanduser().resolve()
        if not folder.is_dir():
            raise SystemExit(f"{folder} is not a folder.")
        allow("roots", str(folder))
    elif args.command == "allow-drive":
        drive(not args.off)
    elif args.command == "chat":
        from .chat import start
        start(server_command(), browser=not args.no_browser)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
