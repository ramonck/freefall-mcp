"""Talk to the installed Freefall: its running app, or its command-line client."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import ToolError, windows
from .config import Config, private_dir

MODES = ("dry-run", "guide", "background", "drive")
ACTING = ("background", "drive")
INSTALL = "Ask the user to run `freefall-mcp install-freefall` in a terminal."
NO_SESSION = (
    "Open the Freefall app and wait until it says it is connected." if sys.platform == "darwin" else
    "On Windows and Linux Freefall shares the screen only while a task runs. Use run_task, "
    "with mode=guide to ask about the screen."
)
APP_NAME = re.compile(r"[^\W_][\w .+-]{0,99}")

HINTS = (
    (r"missing_key|no key|_API_KEY",
     "Freefall has no key for its model. Ask the user to set the key it names, or a local model with FREEFALL_PROVIDER."),
    (r"another freefall|is already running", "Another Freefall is running. Ask the user to close it, then retry."),
    (r"libpipewire", "Ask the user to install the PipeWire library named above."),
    (r"no visible window of|no (?:running|visible) (?:app|window)|no app with a window|not running",
     "Start that app first with open, then retry. Use the program name, such as notepad."),
    (r"cannot reach the brain|did not start|connection refused",
     "Freefall's brain is not answering. Ask the user to restart Freefall."),
    (r"share picker|portal", "The desktop asked which screen to share. Ask the user to accept it, then retry."),
    (r"Guide mode never acts", "Guide only explains. Use mode=background with app to act, or dry-run to plan."),
    (r"acts on elements only", "This app shows Freefall no usable buttons or fields. Use run_command instead."),
    (r"timed out before the task ended", "Split the task into smaller steps, or raise seconds."),
    (r"confirm|denied|declined",
     "Freefall wanted a confirmation its command-line client cannot show. Let the user do that step."),
)


# What the client prints on every run; the user's dialog already covers it.
_ROUTINE = re.compile(r"(?:brain python|note|brain listening|stop|hosted services|consent): |brain listening on |session s_|"
                      r"brain (?:not )?verified|Freefall is sharing |Starting the bundled brain")


def tidy(line: str) -> str | None:
    """The line, or None when it tells the model nothing."""
    return None if _ROUTINE.match(line) else line


_LIVE_ROUTINE = re.compile(r"freefall \d|note: |provider=|capture: |input tap on|task: |turn \d+: |gate: |Per-action clocks|"
                           r"#  command|-{20,}|\d+\.\d+ .*\d$|log: |$")


def tidy_live(line: str) -> str | None:
    line = re.sub(r"^\[ *\d+\.\d+\] *", "", line).strip()
    return None if _LIVE_ROUTINE.match(line) else line


def explain_live(output: str, code: int) -> str:
    if "KILL SWITCH" in output:
        return "\n[the user stopped the task]"
    if "result: asked" in output:
        return "\nFix: Freefall asked the user something; pass its question on."
    if "result: max_turns" in output:
        return "\nFix: The task is not finished. Check the screen, then start a task for the rest."
    if "(not confirmed)" in output:
        return "\nFix: The user did not allow that step. Do not retry it. Ask the user what they prefer."
    return explain(output, code)


def explain(output: str, code: int) -> str:
    if code == 0:
        return "\n[the user stopped the task]" if "Esc pressed twice" in output else ""
    if code == 3:
        return f"\nFix: {HINTS[1][1]}"
    return next((f"\nFix: {fix}" for pattern, fix in HINTS if re.search(pattern, output, re.I)), "")


class Freefall:
    def __init__(self, config: Config):
        self.config = config

    # Installed program ---------------------------------------------------

    def find(self) -> Path | None:
        """The Windows client, the Mac app, or the Linux client or AppImage."""
        if self.config.freefall_path:
            path = Path(self.config.freefall_path).expanduser()
            return path if path.exists() else None
        if sys.platform == "win32":
            base = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            options = [base / "Freefall" / "bin" / "freefall-windows.exe", shutil.which("freefall-windows")]
        elif sys.platform == "darwin":
            options = [Path("/Applications/Freefall.app"), Path.home() / "Applications" / "Freefall.app"]
        else:
            options = [Path.home() / ".local" / "bin" / "freefall", shutil.which("freefall"),
                       shutil.which("freefall-linux")]
        return next((Path(p) for p in options if p and Path(p).exists()), None)

    def need(self) -> Path:
        if path := self.find():
            return path
        raise ToolError("Freefall is not installed (or freefall_path in the settings is wrong).", INSTALL)

    # Running session -----------------------------------------------------

    def _endpoints(self) -> list[Path]:
        folder = Path.home() / ".freefall"
        suffix = "json" if sys.platform == "win32" else "sock"
        first = folder / f"control-{self.config.freefall_port}.{suffix}"

        def age(path: Path) -> float:
            try:
                return -path.stat().st_mtime
            except OSError:
                return 0

        others = sorted((p for p in folder.glob(f"control-*.{suffix}") if p != first), key=age)
        return [first, *others[:4]]

    def _ask(self, endpoint: Path, request: dict, timeout: float) -> dict | None:
        """One request on Freefall's owner-only control channel; None when nobody listens."""
        try:
            if sys.platform == "win32":
                info = json.loads(endpoint.read_text(encoding="utf-8"))
                request = {**request, "token": info["token"]}
                conn = socket.create_connection(("127.0.0.1", int(info["port"])), 2)
            else:
                conn = socket.socket(socket.AF_UNIX)
                conn.settimeout(2)
                try:
                    conn.connect(str(endpoint))
                except OSError:
                    conn.close()
                    raise
        except (OSError, ValueError, KeyError, TypeError):
            return None
        try:
            with conn, conn.makefile("rb") as reader:
                conn.settimeout(timeout)
                conn.sendall(json.dumps(request).encode() + b"\n")
                reply = json.loads(reader.readline(32 << 20))
        except TimeoutError:
            raise ToolError("Freefall did not answer in time.", "Call status. If it stays busy, use stop.") from None
        except (OSError, ValueError):
            return None
        if not isinstance(reply, dict) or reply.get("offline") or reply.get("error") == "unauthorized":
            return None
        return reply

    def call(self, op: str, timeout: float = 10, **args):
        """The result from the connected Freefall session, or None without one."""
        for endpoint in self._endpoints():
            reply = self._ask(endpoint, {"op": op, **args}, timeout)
            if reply is None:
                continue
            if "error" in reply:
                raise self._error(str(reply["error"]))
            return reply.get("value")
        return None

    def need_session(self, op: str, timeout: float = 10, **args):
        value = self.call(op, timeout, **args)
        if value is None:
            self.need()
            raise ToolError("No Freefall session is connected.", NO_SESSION)
        return value

    @staticmethod
    def _error(message: str) -> ToolError:
        fixes = (
            (r"busy|running", "Wait for the current task with job, or use stop."),
            (r"no screen frame|held", "Freefall has no fresh picture of the screen. Wait a second and retry."),
            (r"drive", "The user must allow Drive mode in Freefall's settings; mode=background needs no consent."),
            (r"mode", f"Use one of: {', '.join(MODES)}."),
            (r"unknown task", "That task is from an earlier run. Check the screen before starting it again."),
            (r"invalid command|batch", 'Write one command per line, such as: click 120 340, or type "hello".'),
            (r"interrupted", "The user or another request stopped it. Ask before trying again."),
        )
        fix = next((f for pattern, f in fixes if re.search(pattern, message, re.I)), "Call status to see Freefall's state.")
        return ToolError(f"Freefall: {message}", fix)

    # Tasks ---------------------------------------------------------------

    def open_app(self) -> bool:
        """macOS: start the app and wait for its session."""
        subprocess.run(["/usr/bin/open", "-g", "-a", str(self.need())], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=20)
        for _ in range(40):
            if self.call("tasks") is not None:
                return True
            time.sleep(0.5)
        return False

    def client_command(self, text: str, mode: str, app: str, seconds: int) -> list[str]:
        """The command that runs one task without the app (Windows and Linux)."""
        if mode == "drive":
            raise ToolError("Freefall has no Drive mode on Linux yet.",
                            "Use mode=background with app set to the program's name, one task per app.")
        if mode == "background" and not app:
            raise ToolError("Background mode works in one app at a time.",
                            "Set app to the program's name, such as notepad, or use mode=dry-run.")
        command = [str(self.need())]
        if sys.platform == "win32":
            # A free port, so the client starts its own brain with our settings.
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                command += ["--brain", f"ws://127.0.0.1:{listener.getsockname()[1]}/v1/session"]
        command += ["--mode", mode]
        if app:
            command += ["--private", app]
        # --yes: the user accepted the same disclosure in our dialog.
        return [*command, "--text", text, "--seconds", str(seconds), "--yes"]

    def drive_command(self, text: str) -> list[str]:
        """Windows: Freefall's own `run --live`, which uses the real mouse and keyboard in every app."""
        python = self.need().parent.parent / "brain" / "python" / "python.exe"
        if not python.is_file():
            raise ToolError("This Freefall installation has no live mode.", INSTALL)
        if titles := windows.password_managers():
            raise ToolError(f"A password manager window is open ({', '.join(titles)}), and Drive mode would see it.",
                            "Ask the user to close that window, then retry.")
        return [str(python), "-I", "-B", "-m", "freefall.cli", "run", "--live", "--yes-live", "--quiet",
                "--max-turns", "25", f"--text={text}"]

    @staticmethod
    def drive_env() -> dict:
        # Freefall must ask: its questions come to us, and we pass deletions and payments to the user.
        return {**os.environ, "FREEFALL_CONFIRMATIONS": "true", "PYTHONUTF8": "1",
                "FREEFALL_RUNS_DIR": str(private_dir() / "runs")}

    @staticmethod
    def model() -> str:
        return os.environ.get("FREEFALL_PROVIDER") or "the AI model chosen in Freefall's settings"
