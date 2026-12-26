"""Shrink text before it reaches the model."""

import re
import unicodedata

_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
MAX_LINE = 500


def clean(raw: str) -> list[str]:
    """Drop colors, redrawn progress bars, blank runs and repeated lines."""
    out: list[str] = []
    repeats = 1
    for line in _ANSI.sub("", raw).replace("\r\n", "\n").split("\n"):
        line = line.rstrip("\r").rsplit("\r", 1)[-1].rstrip()
        if out and line == out[-1]:
            repeats += 1
            continue
        if repeats > 1 and out[-1]:
            out[-1] += f"  (x{repeats})"
        repeats = 1
        out.append(line)
    if repeats > 1 and out[-1]:
        out[-1] += f"  (x{repeats})"
    while out and not out[-1]:
        out.pop()
    while out and not out[0]:
        out.pop(0)
    return [clip(line) for line in out]


def clip(line: str, limit: int = MAX_LINE) -> str:
    return line if len(line) <= limit else f"{line[:limit]}... (+{len(line) - limit} chars)"


def squeeze(lines: list[str], limit: int, more: str) -> str:
    """Keep the start and the end (where errors are) within `limit` characters."""
    if sum(len(line) + 1 for line in lines) <= limit:
        return "\n".join(lines)
    head, tail, used = [], [], 0
    i, j = 0, len(lines)
    while i < j and used + len(lines[i]) < limit * 0.35:
        head.append(lines[i])
        used += len(lines[i]) + 1
        i += 1
    while j > i and used + len(lines[j - 1]) < limit:
        j -= 1
        tail.append(lines[j])
        used += len(lines[j]) + 1
    return "\n".join([*head, f"... {j - i} lines omitted (from line {i + 1}); {more} ...", *reversed(tail)])


def hidden_char(text: str) -> str | None:
    """The first character a person could not see in an approval dialog."""
    for ch in text:
        if ch not in "\n\t" and unicodedata.category(ch) in {"Cc", "Cf", "Co", "Cs", "Zl", "Zp"}:
            return f"U+{ord(ch):04X}"
    return None


def visible(text: str) -> str:
    """Show hidden characters as escapes."""
    return "".join(f"\\u{ord(c):04x}" if hidden_char(c) else c for c in text)
