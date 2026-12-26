"""Read and write files."""

import base64
import difflib
import hashlib
import os
from pathlib import Path

from . import ToolError
from .config import write_atomic
from .paths import PRIVATE_KEY, is_secret
from .text import clip, visible

MAX_TEXT = 5_000_000
MAX_IMAGE = 3_000_000
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def decode(data: bytes) -> tuple[str, str] | None:
    """(text, encoding), or None for a binary file."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            return None
    if b"\x00" in data[:8192]:
        return None
    encoding = "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        return data.decode(encoding), encoding
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024


def list_dir(path: Path, start: int, count: int) -> str:
    entries = []
    for entry in os.scandir(path):
        if is_secret(path / entry.name):
            continue
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
            entries.append((not is_dir, entry.name.lower(),
                            entry.name + "/" if is_dir else f"{entry.name} {size(entry.stat(follow_symlinks=False).st_size)}"))
        except OSError:
            continue
    names = [text for _, _, text in sorted(entries)]
    shown = names[start - 1:start - 1 + count]
    note = f"\n... {len(names) - start + 1 - len(shown)} more; start={start + len(shown)}" if len(names) > start - 1 + len(shown) else ""
    return f"{path} ({len(names)} items)\n" + "\n".join(shown) + note


def read(path: Path, start: int, count: int, limit: int) -> str | tuple[str, str]:
    """Text, or (base64, mime) for an image."""
    if path.is_dir():
        return list_dir(path, start, count)
    if not path.is_file():
        raise ToolError(f"{path} is not a regular file.", "Choose a normal file or folder.")
    length = path.stat().st_size
    mime = IMAGES.get(path.suffix.lower())
    cap = MAX_IMAGE if mime else MAX_TEXT
    if length > cap:
        raise ToolError(f"{path} is {size(length)}; the limit is {size(cap)}.",
                        "Use find for the part you need, or run_command to extract it.")
    data = path.read_bytes()
    if mime:
        return base64.b64encode(data).decode(), mime
    if PRIVATE_KEY in data:
        raise ToolError(f"{path} contains a private key, so it is blocked.", "Ask the user for what you need.")
    decoded = decode(data)
    if decoded is None:
        raise ToolError(f"{path} is a binary file ({size(length)}).",
                        "Use open to show it to the user, or run_command with a program that converts it to text.")
    lines = decoded[0].splitlines()
    if start > max(len(lines), 1):
        raise ToolError(f"{path} has {len(lines)} lines.", "Use a smaller start.")
    shown, used = [], 0
    for line in lines[start - 1:start - 1 + count]:
        line = clip(line)
        if shown and used + len(line) > limit:
            break
        shown.append(line)
        used += len(line) + 1
    end = start - 1 + len(shown)
    if start == 1 and end == len(lines):
        return "\n".join(shown) or "(empty file)"
    more = f"; next start={end + 1}" if end < len(lines) else ""
    return f"[lines {start}-{end} of {len(lines)}{more}]\n" + "\n".join(shown)


class Change:
    """A write worked out in full before the user is asked about it."""

    def __init__(self, path: Path, content: str, old: str | None, mode: str):
        self.path = path
        before = self._load() if path.exists() else None
        self._hash = self._digest(before)
        if path.exists() and not path.is_file():
            raise ToolError(f"{path} is not a regular file.", "Choose a file path.")
        if mode == "create" and before is not None:
            raise ToolError(f"{path} already exists.",
                            "Use mode=edit with old text, mode=append, or mode=overwrite to replace all of it.")
        if mode == "edit" and before is None:
            raise ToolError(f"{path} does not exist, so there is nothing to edit.", "Use mode=create.")
        if not path.parent.is_dir():
            self.new_parent = True
        else:
            self.new_parent = False
        text, encoding = "", "utf-8"
        if before is not None and mode != "overwrite":
            decoded = decode(before)
            if decoded is None:
                raise ToolError(f"{path} is a binary file.", "It cannot be edited as text.")
            text, encoding = decoded
        if "\r\n" in text:
            content = content.replace("\r\n", "\n").replace("\n", "\r\n")
            old = old.replace("\r\n", "\n").replace("\n", "\r\n") if old else old
        if mode == "edit":
            if not old:
                raise ToolError("mode=edit needs `old`.", "Pass the exact text to replace as old.")
            found = text.count(old)
            if found != 1:
                raise ToolError(f"The old text appears {found} times in {path}; it must appear once.",
                                "Read the file and copy the exact text, with more surrounding lines if it repeats.")
            after = text.replace(old, content, 1)
        elif mode == "append":
            after = text + content
        else:
            after = content
        if after == text and before is not None and mode != "overwrite":
            raise ToolError("The file already has this content.", "No change is needed.")
        try:
            self.data = after.encode(encoding)
        except UnicodeEncodeError:
            raise ToolError(f"{path} uses an old text encoding that cannot hold these characters.",
                            "Use plain characters, or write a new file.") from None
        old_text = text
        if mode == "overwrite" and before is not None:
            old_text = (decode(before) or ("(binary content)", ""))[0]
        diff = list(difflib.unified_diff(old_text.splitlines(), after.splitlines(), lineterm="", n=1))[2:]
        self.added = sum(line.startswith("+") for line in diff)
        self.removed = sum(line.startswith("-") for line in diff)
        preview = [visible(clip(line, 100)) for line in diff[:16]]
        if len(diff) > 16:
            preview.append(f"... {len(diff) - 16} more changed lines not shown")
        self.preview = "\n".join(preview)
        while len(self.preview) > 1300:
            preview.pop(-2)
            preview[-1] = "... more changed lines not shown"
            self.preview = "\n".join(preview)

    def _load(self) -> bytes | None:
        if not self.path.is_file():
            return b""
        if self.path.stat().st_size > MAX_TEXT:
            raise ToolError(f"{self.path} is too large to edit here.", "Use run_command.")
        return self.path.read_bytes()

    @staticmethod
    def _digest(data: bytes | None) -> str | None:
        return None if data is None else hashlib.sha256(data).hexdigest()

    def apply(self) -> str:
        now = self.path.read_bytes() if self.path.exists() else None
        if self._digest(now) != self._hash or os.path.realpath(self.path) != str(self.path):
            raise ToolError(f"{self.path} changed while waiting for approval; nothing was written.",
                            "Read it again and redo the change.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, self.data)
        return f"Saved {self.path} (+{self.added} -{self.removed} lines)."
