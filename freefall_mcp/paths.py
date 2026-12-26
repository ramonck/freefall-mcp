"""Decide which files the tools may touch."""

import difflib
import fnmatch
import os
from pathlib import Path

from . import ToolError
from .config import Config, home_dir

# Compared in lower case on every system.
SECRET_DIRS = {
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store", ".freefall", ".freefall-mcp",
    "keychains", "gcloud", ".mozilla", "google-chrome", "chromium", "bravesoftware", "1password", "bitwarden",
    "keepassxc",
}
SECRET_TRAILS = (("google", "chrome"), ("microsoft", "edge"), ("mozilla", "firefox"),
                 ("application support", "firefox"), ("microsoft", "credentials"), (".config", "gh"),
                 (".config", "freefall"))
SECRET_FILES = (
    ".env", ".env.*", "*.pem", "*.p12", "*.pfx", "*.kdbx", "*.keystore", "*.jks", "id_rsa*", "id_ed25519*",
    "id_ecdsa*", "id_dsa*", ".netrc", "_netrc", ".pgpass", ".npmrc", ".pypirc", ".git-credentials", "credentials",
    "credentials.json", "*_history", "login data", "cookies",
)
SAFE_FILES = {".env.example", ".env.sample", ".env.template"}
PRIVATE_KEY = b"PRIVATE KEY-----"


def is_secret(path: Path) -> bool:
    parts = [p.lower() for p in path.parts]
    if SECRET_DIRS.intersection(parts) or path.is_relative_to(os.path.realpath(home_dir())):
        return True
    if any(trail == tuple(parts[i:i + 2]) for trail in SECRET_TRAILS for i in range(len(parts) - 1)):
        return True
    name = parts[-1]
    return name not in SAFE_FILES and any(fnmatch.fnmatchcase(name, p) for p in SECRET_FILES)


def resolve(config: Config, raw: str, *, must_exist: bool = True) -> Path:
    """Absolute path with links followed, inside the allowed folders and not a secret."""
    raw = raw.strip().strip('"')
    if not raw or "\x00" in raw:
        raise ToolError("The path is empty or invalid.", "Give a path such as ~/Documents/notes.txt.")
    # Before any file call: touching a network path can send Windows credentials.
    if raw.replace("\\", "/").startswith("//"):
        raise ToolError("Network and device paths are not supported.", "Use a local path.")
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = config.root_paths[0] / path
    if os.name == "nt" and ":" in str(path)[2:]:
        raise ToolError("The path contains an invalid ':'.", "Use a plain file path.")
    path = Path(os.path.realpath(path))
    if str(path).startswith("\\\\"):
        raise ToolError("Network and device paths are not supported.", "Use a local path.")
    if not any(path.is_relative_to(root) for root in config.root_paths):
        raise ToolError(f"{path} is outside the allowed folders ({', '.join(map(str, config.root_paths))}).",
                        "Use a path inside them. Only the user can add folders: `freefall-mcp allow-folder PATH`.")
    if is_secret(path):
        raise ToolError(f"{path} may hold passwords or keys, so it is blocked.",
                        "Do not look for another way in. Ask the user for the information you need.")
    if must_exist and not path.exists():
        raise ToolError(f"{path} does not exist.", suggest(path))
    return path


def suggest(path: Path) -> str:
    parent = path.parent
    while not parent.is_dir() and parent != parent.parent:
        parent = parent.parent
    try:
        names = [e.name for e in os.scandir(parent) if not is_secret(parent / e.name)]
    except OSError:
        names = []
    wanted = path.relative_to(parent).parts[0]
    lowered = {n.lower(): n for n in names}
    close = [lowered[n] for n in difflib.get_close_matches(wanted.lower(), lowered, 3, 0.6)]
    if close:
        return f"Did you mean {' or '.join(str(parent / n) for n in close)}?"
    return f"Read {parent} to list it, or use find."
