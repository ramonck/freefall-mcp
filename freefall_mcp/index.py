"""Search files by name and content through a small local index.

The index holds word positions, not file text (a contentless FTS5 table), and
stays in the user's private folder. Matching lines are read from the files
themselves, so results are never stale copies.
"""

import os
import re
import sqlite3
import stat
import threading
import time
import unicodedata
from pathlib import Path

from .config import private_dir
from .files import decode
from .paths import PRIVATE_KEY, is_secret
from .text import clip

MAX_BODY = 512_000
MAX_FILES = 300_000
FRESH_S = 30
SKIP_DIRS = {
    "node_modules", "__pycache__", "venv", "site-packages", "library", "appdata", "$recycle.bin", "target",
    "system volume information", "windows", "program files", "program files (x86)", "programdata", "build", "dist",
}
TEXT_TYPES = set(
    "txt md rst org tex csv tsv json jsonl yaml yml toml ini cfg conf xml html htm css scss less js jsx ts tsx vue "
    "svelte py pyi ipynb rb php java kt kts scala go rs c h cc cpp hpp cs swift m mm sh bash zsh fish ps1 bat cmd sql "
    "r jl lua pl ex exs erl hs clj dart gradle make mk cmake dockerfile tf proto graphql log srt vtt eml ics vcf".split())
TEXT_NAMES = {"makefile", "dockerfile", "readme", "license", "changelog", "todo"}


def is_junction(entry: os.DirEntry) -> bool:
    return os.name == "nt" and entry.stat(follow_symlinks=False).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT


def skipped(name: str) -> bool:
    return name.startswith(".") or name.lower() in SKIP_DIRS


def words(query: str) -> list[str]:
    return re.findall(r"\w+", query, re.UNICODE)[:12]


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


class Index:
    def __init__(self):
        self._lock = threading.Lock()  # one scan at a time
        self._scans: dict[str, float] = {}  # folder -> when its last full scan ended
        self._running: dict[str, threading.Thread] = {}
        self._stop = threading.Event()
        self.problem = ""

    def _connect(self) -> sqlite3.Connection:
        path = private_dir() / "index-v1.sqlite3"
        if not path.exists():
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.executescript(
            "CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT UNIQUE, stamp TEXT);"
            "CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(name, body, content='', detail=column, "
            "tokenize='unicode61 remove_diacritics 2');")
        return db

    def refresh(self, folder: Path, wait: float) -> bool:
        """Bring `folder` up to date in the background; True when it finished within `wait` seconds."""
        key = str(folder)
        for scanned, ended in list(self._scans.items()):
            if (time.monotonic() - ended < FRESH_S and folder.is_relative_to(scanned)
                    and not any(map(skipped, folder.relative_to(scanned).parts))):
                return True
        thread = self._running.get(key)
        if not thread or not thread.is_alive():
            thread = threading.Thread(target=self._scan, args=(folder,), daemon=True)
            self._running[key] = thread
            thread.start()
        thread.join(wait)
        return not thread.is_alive()

    def outdated(self) -> None:
        """Files may have changed: look again at the next search."""
        self._scans.clear()

    def _scan(self, folder: Path) -> None:
        try:
            with self._lock:
                db = self._connect()
                try:
                    self._scan_into(db, folder)
                finally:
                    db.close()
            self.problem = ""
        except sqlite3.DatabaseError as exc:
            self.problem = str(exc)
            if "malformed" in str(exc) or "not a database" in str(exc):
                for suffix in ("", "-wal", "-shm"):  # only a cache: rebuild it next time
                    (private_dir() / f"index-v1.sqlite3{suffix}").unlink(missing_ok=True)
        except OSError as exc:
            self.problem = str(exc)

    def _scan_into(self, db: sqlite3.Connection, folder: Path) -> None:
        prefix = str(folder).rstrip(os.sep) + os.sep
        known = {p: (i, s) for i, p, s in db.execute(
            "SELECT id, path, stamp FROM files WHERE substr(path, 1, ?) = ?", (len(prefix), prefix))}
        # Contentless rows cannot be removed one by one: start over when most are dead.
        live, top = db.execute("SELECT count(*), coalesce(max(id), 0) FROM files").fetchone()
        if top > 5000 and top > live * 3:
            db.executescript("DELETE FROM files; DELETE FROM sqlite_sequence WHERE name='files';"
                             "INSERT INTO words(words) VALUES('delete-all');")
            known = {}
        stack, seen, last = [folder], 0, time.monotonic()
        while stack and seen < MAX_FILES:
            if self._stop.is_set():
                db.commit()
                return
            try:
                entries = list(os.scandir(stack.pop()))
            except OSError:
                continue
            for entry in entries:
                try:
                    path = Path(entry.path)
                    if entry.is_symlink() or is_junction(entry):
                        continue  # it could lead out of the folder
                    if entry.is_dir(follow_symlinks=False):
                        if not skipped(entry.name) and not is_secret(path):
                            stack.append(path)
                        continue
                    if not entry.is_file(follow_symlinks=False) or is_secret(path):
                        continue
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                seen += 1
                stamp = f"{info.st_mtime_ns}:{info.st_size}"
                old = known.pop(entry.path, None)
                if old and old[1] == stamp:
                    continue
                online_only = getattr(info, "st_file_attributes", 0) & 0x401000  # reading would download it
                body = "" if online_only else self._body(path, info.st_size)
                try:
                    if old:
                        db.execute("DELETE FROM files WHERE id = ?", (old[0],))
                    row = db.execute("INSERT INTO files(path, stamp) VALUES(?, ?)", (entry.path, stamp)).lastrowid
                    name = re.sub(r"[_\W]+|(?<=[a-z])(?=[A-Z])", " ", entry.name)
                    db.execute("INSERT INTO words(rowid, name, body) VALUES(?, ?, ?)", (row, name, body))
                except UnicodeEncodeError:  # a file name that is not valid text
                    continue
            if time.monotonic() - last > 0.5:  # let searches see progress
                db.commit()
                last = time.monotonic()
        if not stack:
            db.executemany("DELETE FROM files WHERE id = ?", [(i,) for i, _ in known.values()])
        db.commit()
        self._scans[str(folder)] = time.monotonic()

    @staticmethod
    def _body(path: Path, length: int) -> str:
        if not 0 < length <= MAX_BODY:
            return ""
        if path.suffix[1:].lower() not in TEXT_TYPES and path.name.lower() not in TEXT_NAMES:
            return ""
        try:
            data = path.read_bytes()
        except OSError:
            return ""
        decoded = None if PRIVATE_KEY in data else decode(data)
        return decoded[0].replace("_", " ") if decoded else ""

    def search(self, query: str, folder: Path, kind: str, count: int, wait: float = 8) -> str:
        terms = words(query)
        finished = self.refresh(folder, wait)
        prefix = str(folder).rstrip(os.sep) + os.sep
        # `_` splits words in the index, so split it here too.
        tokens = [t for w in terms for t in w.split("_") if t]
        match = " AND ".join(f'"{t}"*' for t in tokens)
        if kind == "name":
            match = f"name : ({match})"
        rows: list[tuple[str]] = []
        db = self._connect()
        try:
            for expression in dict.fromkeys([match, match.replace(" AND ", " OR ")]):
                rows = db.execute(
                    "SELECT f.path FROM words JOIN files f ON f.id = words.rowid WHERE words MATCH ? "
                    "AND substr(f.path, 1, ?) = ? ORDER BY bm25(words, 8.0, 1.0) LIMIT ?",
                    (expression, len(prefix), prefix, count + 1)).fetchall()
                if rows:
                    break
        finally:
            db.close()
        out = []
        for (name,) in rows[:count]:
            path = Path(name)
            if not path.is_file() or is_secret(path):
                continue
            line = "" if kind == "name" else self._best_line(path, tokens)
            out.append(name[len(prefix):] + line)
        notes = []
        if len(rows) > count:
            notes.append("more matches exist; add words or a narrower path")
        if not finished:
            notes.append("the index is still building, so results are partial; search again in a moment")
        if self.problem:
            notes.append(f"index problem: {self.problem}")
        head = f"in {folder}:" if out else f"No match for {query!r} in {folder}."
        tail = f"[{'; '.join(notes)}]" if notes else ("" if out else "Try fewer or different words, or another path.")
        return "\n".join(filter(None, [head, *out, tail]))

    @staticmethod
    def _best_line(path: Path, tokens: list[str]) -> str:
        """`:line: text` for the line with the most query words."""
        try:
            if path.stat().st_size > MAX_BODY:
                return ""
            decoded = decode(path.read_bytes())
        except OSError:
            return ""
        wanted = [fold(t) for t in tokens]
        best, at, text = 0, 0, ""
        for number, line in enumerate(decoded[0].splitlines() if decoded else [], 1):
            folded = fold(line)
            score = sum(t in folded for t in wanted)
            if score > best:
                best, at, text = score, number, line
                if score == len(wanted):
                    break
        return f":{at}: {clip(text.strip(), 160)}" if best else ""

    def close(self) -> None:
        self._stop.set()
