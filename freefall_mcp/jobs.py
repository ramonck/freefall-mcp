"""Run programs without blocking the chat, and hand back small results."""

import itertools
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import ToolError
from .text import clean, squeeze

MAX_KEPT = 20_000_000  # bytes of output kept per job
MAX_RUNNING = 8
MAX_JOBS = 50
_SECRET_ENV = re.compile(r"TOKEN|SECRET|PASSW|API_?KEY|ACCESS_KEY|PRIVATE_KEY|CREDENTIAL|AUTH(?!OR)", re.I)
_KEEP_ENV = {"SSH_AUTH_SOCK", "XAUTHORITY"}

HINTS = (
    (r"command not found|is not recognized as|: not found$|CommandNotFoundException",
     "The program is not installed or not on PATH. Check status for the system and shell, then use a program "
     "that exists there or offer the user to install it."),
    (r"Permission denied|Access is denied|UnauthorizedAccess|Operation not permitted|EACCES",
     "The user account lacks permission. Choose a location the user owns; do not raise privileges without asking."),
    (r"a (?:terminal|password) is required|no tty present",
     "sudo needs a password, which cannot be typed here. Ask the user to run it in their own terminal."),
    (r"No such file or directory|Cannot find path|cannot find the (?:file|path)",
     "Check the path with read or find."),
    (r"No space left|not enough space", "The disk is full. Tell the user."),
    (r"Could not resolve host|Temporary failure in name resolution|Network is unreachable",
     "The network is unavailable. Tell the user, or retry later."),
    (r"ExecutionPolicy|running scripts is disabled",
     "PowerShell blocks script files here. Run the commands directly."),
    (r"Address already in use|EADDRINUSE", "Another program uses that port. Pick another port."),
)


def hint(output: str) -> str:
    tail = output[-6000:]
    return next((f"\nFix: {fix}" for pattern, fix in HINTS if re.search(pattern, tail, re.I | re.M)), "")


def safe_env(pass_env: list[str], extra: dict | None = None) -> dict:
    """The environment without tokens and passwords, unless the user listed them."""
    env = {k: v for k, v in os.environ.items() if k in _KEEP_ENV or k in pass_env or not _SECRET_ENV.search(k)}
    return {**env, **(extra or {})}


def shell_name() -> str:
    if sys.platform == "win32":
        return "PowerShell"
    shell = os.environ.get("SHELL", "")
    if Path(shell).name in {"bash", "zsh"} and os.access(shell, os.X_OK):
        return shell
    return "/bin/zsh" if sys.platform == "darwin" else shutil.which("bash") or "/bin/sh"


def shell_command(command: str) -> list[str]:
    if sys.platform == "win32":
        exe = shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"
        script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ProgressPreference='SilentlyContinue'\n"
                  f"{command}\nif ($?) {{ exit 0 }} elseif ($LASTEXITCODE) {{ exit $LASTEXITCODE }} else {{ exit 1 }}")
        return [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]
    # Mac apps start with a bare PATH; a login shell restores Homebrew and friends.
    return [shell_name(), "-lc" if sys.platform == "darwin" else "-c", command]


class Job:
    def __init__(self, job_id: str, argv: list[str], cwd: Path, env: dict, folder: Path, timeout: float,
                 explain=None, keep=None, before_stop=None):
        self.id = job_id
        self.started = time.monotonic()
        self.ended: float | None = None
        self.stopped = ""
        self.explain, self.keep, self.before_stop = explain, keep, before_stop
        self._log = folder / f"{job_id}.log"
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        try:
            # stdin must not be ours: it carries the MCP messages.
            self.process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, **options)
        except OSError as exc:
            raise ToolError(f"Could not start {argv[0]}: {exc.strerror or exc}.",
                            "Check that the program and folder exist.") from None
        self._log.touch(mode=0o600)
        self._pump = threading.Thread(target=self._read, daemon=True)
        self._pump.start()
        threading.Thread(target=self._watch, args=(timeout,), daemon=True).start()

    def _read(self) -> None:
        kept = 0
        with self._log.open("ab", buffering=0) as log:
            while chunk := self.process.stdout.read1(65536):
                if kept < MAX_KEPT:
                    log.write(chunk[:MAX_KEPT - kept])
                    kept += len(chunk)

    def _watch(self, timeout: float) -> None:
        try:
            self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.stop(f"stopped after the {timeout:.0f}s time limit")
        self.ended = time.monotonic()

    @property
    def running(self) -> bool:
        return self.process.poll() is None

    def stop(self, reason: str = "stopped") -> None:
        """End the program and everything it started."""
        if not self.running:
            return
        self.stopped = reason
        if self.before_stop:
            self.before_stop(self.process)
            if not self.running:
                return
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], stdin=subprocess.DEVNULL,
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(self.process.pid, sig)
                    self.process.wait(3)
                    break
                except ProcessLookupError:
                    break
                except subprocess.TimeoutExpired:
                    continue
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            pass

    def wait(self, seconds: float, cancelled=None) -> None:
        end = time.monotonic() + seconds
        while self.running and time.monotonic() < end and not (cancelled and cancelled()):
            time.sleep(0.05)
        if not self.running:
            self._pump.join(1)  # a child it left behind may hold the pipe open

    def report(self, limit: int, start: int = 0, grep: str = "") -> str:
        raw = self._log.read_bytes().decode("utf-8", "replace")
        lines = [line for line in clean(raw) if not self.keep or self.keep(line)]
        took = (self.ended or time.monotonic()) - self.started
        code = self.process.poll()
        if code is None:
            state = f"[{self.id} still running, {took:.0f}s; check with job(id=\"{self.id}\")]"
        elif self.stopped:
            state = f"[{self.id} {self.stopped}]"
        elif code == 0:
            state = "" if lines else "[done, no output]"
        else:
            state = f"[{self.id} failed, exit {code}]"
        if grep:
            try:
                pattern = re.compile(grep, re.I)
            except re.error:
                pattern = re.compile(re.escape(grep), re.I)
            found = [f"{n}: {line}" for n, line in enumerate(lines, 1) if pattern.search(line)]
            return "\n".join(filter(None, [state, squeeze(found, limit, "narrow the grep") or "No matching lines."]))
        if start:
            lines = lines[start - 1:]
        body = squeeze(lines, limit, f'see them with job(id="{self.id}", start=N) or grep')
        extra = ""
        if code is not None and not self.stopped:
            extra = (self.explain(raw, code) if self.explain else "") or (hint(raw) if code else "")
        return "\n".join(filter(None, [state, body])) + extra


class Jobs:
    def __init__(self):
        self._ids = itertools.count(1)
        self._jobs: dict[str, Job] = {}
        self._folder = Path(tempfile.mkdtemp(prefix="freefall-mcp-"))  # 0700

    def start(self, argv: list[str], cwd: Path, env: dict, timeout: float, explain=None, keep=None,
              before_stop=None) -> Job:
        if len(self.running()) >= MAX_RUNNING:
            raise ToolError(f"{MAX_RUNNING} jobs are already running: {', '.join(j.id for j in self.running())}.",
                            "Wait for one with job, or stop one with stop.")
        job = Job(f"j{next(self._ids)}", argv, cwd, env, self._folder, timeout, explain, keep, before_stop)
        self._jobs[job.id] = job
        for old in [j for j in self._jobs.values() if not j.running][:max(len(self._jobs) - MAX_JOBS, 0)]:
            self._jobs.pop(old.id)
            old._log.unlink(missing_ok=True)
        return job

    def get(self, job_id: str) -> Job:
        if job := self._jobs.get(job_id):
            return job
        known = ", ".join(list(self._jobs)[-5:]) or "none yet"
        raise ToolError(f"There is no job {job_id!r}.", f"Recent jobs: {known}.")

    def running(self) -> list[Job]:
        return [j for j in list(self._jobs.values()) if j.running]

    def close(self) -> None:
        for job in self.running():
            job.stop()
        shutil.rmtree(self._folder, ignore_errors=True)
