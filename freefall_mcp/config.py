"""User-owned settings. The tools never write this file; only the user and the CLI do."""

import json
import os
from dataclasses import dataclass, field, fields
from pathlib import Path

ASK_DEFAULT = ("delete", "pay")
CATEGORIES = (*ASK_DEFAULT, "read", "screen", "write", "command", "open", "task", "act")


def home_dir() -> Path:
    """Folder for the settings, search index and audit log."""
    override = os.environ.get("FREEFALL_MCP_HOME")
    return Path(override).expanduser() if override else Path.home() / ".freefall-mcp"


def private_dir() -> Path:
    path = home_dir()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        path.chmod(0o700)
    return path


@dataclass
class Config:
    roots: list[str] = field(default_factory=lambda: ["~"])
    allow_commands: list[str] = field(default_factory=list)
    ask: list[str] = field(default_factory=lambda: list(ASK_DEFAULT))
    pass_env: list[str] = field(default_factory=list)
    approval_timeout: int = 90
    max_output: int = 4000
    freefall_path: str = ""
    freefall_port: int = 8765
    problem: str = ""

    @property
    def root_paths(self) -> list[Path]:
        return [Path(os.path.realpath(os.path.expanduser(r))) for r in self.roots]


def _strict(path: Path, exc: Exception) -> Config:
    return Config(ask=list(CATEGORIES), problem=f"{path} was ignored ({exc}); every action asks until it is fixed.")


def load() -> Config:
    """Read the settings. A broken file asks about everything and sets `problem`."""
    path = home_dir() / "config.json"
    config = Config()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return config
    except (OSError, ValueError) as exc:
        return _strict(path, exc)
    try:
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        data.pop("auto_approve", None)  # version 1.0.0; `ask` replaced it
        known = {f.name: f for f in fields(Config) if f.name != "problem"}
        for key, value in data.items():
            if key not in known:
                raise ValueError(f"unknown setting {key!r}; valid: {', '.join(known)}")
            default = getattr(config, key)
            if type(value) is not type(default):
                raise ValueError(f"{key} must be a {type(default).__name__}")
            if isinstance(value, list) and not all(isinstance(v, str) for v in value):
                raise ValueError(f"{key} must be a list of strings")
        if bad := set(data.get("ask", [])) - set(CATEGORIES):
            raise ValueError(f"ask has {sorted(bad)}; valid: {', '.join(CATEGORIES)}")
    except ValueError as exc:
        return _strict(path, exc)
    for key, value in data.items():
        setattr(config, key, value)
    config.approval_timeout = min(max(config.approval_timeout, 10), 600)
    config.max_output = min(max(config.max_output, 500), 50_000)
    return config


def save(changes: dict) -> Path:
    """Merge settings into the file (CLI only)."""
    path = private_dir() / "config.json"
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    data.update(changes)
    write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False).encode() + b"\n")
    return path


def write_atomic(path: Path, data: bytes) -> None:
    """Replace a file in one step, keeping its permissions; new files are private to umask."""
    import stat
    import tempfile

    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".freefall-mcp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if os.name == "posix":
            if path.exists():
                mode = stat.S_IMODE(path.stat().st_mode)
            else:
                umask = os.umask(0)
                os.umask(umask)
                mode = 0o666 & ~umask
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
