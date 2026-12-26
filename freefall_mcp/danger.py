"""Spot deleting and paying, the two things that ask the user by default.

This reads commands as text. It catches the usual ways to delete or pay, not
every possible one: a program can delete files without its command saying so.
"""

import re
import sys
from pathlib import Path

DELETE_WORDS = re.compile(
    r"\b(?:delet\w*|remov(?:e|es|ing|al)|eras(?:e|es|ing)|trash|recycle|discard\w*|wipe|clear all|empty|uninstall\w*|"
    r"destroy|format (?:disk|drive)|apag\w+|exclu(?:ir|a|i|são|sao)|remover|remova|elimin\w+|lixeira|descart\w+|"
    r"esvazi\w+|desinstal\w+|borr(?:ar|a)|papelera)\b", re.I)
PAY_WORDS = re.compile(
    r"\b(?:pay|pays|paying|payments?|payouts?|buy|buying|purchas\w+|check ?out|place (?:the |your |my )?order|order now|"
    r"subscri(?:be|ption)|donat\w+|transfer (?:money|funds)|send money|wire|refund|credit card|card number|cvv|"
    r"pag(?:ar|ue|amento|amentos|o)|compr(?:ar|e|a)|finalizar (?:compra|pedido)|fazer (?:o )?pedido|assinar|assinatura|"
    r"transferir|transferência|pix|cartão|boleto|doar|comprar ahora)\b", re.I)

# Command names, as whole words that do not follow a dash (docker run --rm deletes no file).
_DELETE_COMMAND = re.compile(
    r"(?:^|[\s(){}/\\\"'`$=])(?:rm|rmdir|unlink|shred|srm|trash(?:-put|-empty)?|truncate|wipefs|mkfs(?:\.\w+)?|diskpart|"
    r"fdisk|remove-\w+|clear-(?:content|recyclebin|disk|item\w*)|format-volume)(?:\.exe)?(?=$|[\s)}\"'`;])|"
    r"\b(?:delete\w*|destroy|purge|prune|unpublish|uninstall|rmtree|rmsync|rmdirsync|unlinksync|autoremove)\b|"
    r"\bdrop\s+(?:table|database|schema|index|view|user|role|column)\b|\btruncate\s+table\b|"
    r"\bos\.(?:remove|unlink|rmdir|removedirs)\b|\.unlink\(|\.rmdir\(|\bfs\.rm|"
    r"\bgit\b.*\b(?:clean|reset\s+--hard|stash\s+(?:drop|clear)|branch\s+-d|push\s.*(?:\s:\S|--mirror))|"
    r"\b(?:docker|podman|nerdctl|kubectl|helm|aws|az|gcloud|gsutil|rclone|brew|apt|apt-get|dnf|yum|pip|pip3|npm|yarn|pnpm|snap|"
    r"flatpak|winget|choco|scoop|gem|cargo)\b.*\s(?:rm|rb|rmi|remove|un|down\s.*-v|delete\w*)(?=$|\s)|"
    r"\bdd\b.*\bof=|(?:^|\s):?\s*>\s*[^\s&>|]+\s*$(?<!/dev/null)", re.I | re.M)
_DELETE_WINDOWS = re.compile(r"(?:^|[\s(){}\"'`])(?:del|erase|rd|ri|format)(?:\.com)?(?=$|[\s\"'`/])", re.I | re.M)
_HIDDEN = re.compile(
    r"\|\s*(?:sudo\s+)?(?:\S*/)?(?:sh|bash|zsh|dash|python\d?|node|perl|ruby|iex|invoke-expression|pwsh|powershell)\b|"
    r"\beval\b|\biex\b|invoke-expression|\s-e(?:nc|ncodedcommand)?\s+[A-Za-z0-9+/=]{16,}|frombase64string|"
    r"(?:ba|z|da)?sh\s+<\(", re.I)
_READ_ONLY = re.compile(
    r"\s*(?:grep|egrep|fgrep|rg|ag|echo|printf|findstr|select-string|sls|write-(?:host|output)|man|which|get-help|"
    r"git\s+(?:grep|log|commit|show|diff|status))\b", re.I)
_NETWORK = re.compile(r"\b(?:curl|wget|https?|xh|invoke-(?:webrequest|restmethod)|irm|iwr|stripe|paypal)\b", re.I)
_PAY_COMMAND = re.compile(
    r"\b(?:pay|payments?|payment_intents?|payment_links?|payouts?|purchases?|buy|checkout|charges?|orders?|subscriptions?|"
    r"transfers?|refunds?)\b", re.I)
_SHELL_FILES = {".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".command"}


def in_text(text: str) -> str:
    """'delete', 'pay' or '' for words a person would read (buttons, requests)."""
    return "delete" if DELETE_WORDS.search(text) else "pay" if PAY_WORDS.search(text) else ""


def _in_shell(command: str, windows: bool) -> str:
    # Quotes, carets and backslashes inside a word (r\m, r"m") do not change what runs.
    plain = re.sub(r"(?<=\w)(?:[\"'^`\\]+)(?=\w)", "", command)
    for text in dict.fromkeys((command, plain)):
        for part in re.split(r"[;\n]|&&|\|\|?|&(?!\d)", text):
            if _READ_ONLY.match(part) and "$(" not in part and "`" not in part and "<(" not in part:
                continue
            if _DELETE_COMMAND.search(part) or (windows or "cmd" in text.lower()) and _DELETE_WINDOWS.search(part):
                return "delete"
            if _NETWORK.search(part) and _PAY_COMMAND.search(part):
                return "pay"
    return ""


def in_command(command: str, folder: Path, written: set[Path] = frozenset(), windows: bool = sys.platform == "win32") -> tuple[str, str]:
    """(kind, why): kind is 'delete', 'pay' or ''.

    Also reads the shell scripts the command names, and any script the AI
    wrote through these tools. Commands that hide what they run count as
    deleting, because nobody can tell.
    """
    if kind := _in_shell(command, windows):
        return kind, "It deletes something." if kind == "delete" else "It looks like a payment."
    if _HIDDEN.search(command):
        return "delete", "It runs hidden or downloaded code, which could delete files."
    for word in re.findall(r"\"([^\"]+)\"|'([^']+)'|([^\s\"';|&<>()]+)", command):
        name = next(filter(None, word))
        try:
            path = (folder / Path(name).expanduser()).resolve()
            if not path.is_file() or path.stat().st_size > 1_000_000:
                continue
            if path.suffix.lower() not in _SHELL_FILES and path not in written:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError, RuntimeError):
            continue
        if kind := _in_shell(text, windows):
            what = "deletes something" if kind == "delete" else "seems to make a payment"
            return kind, f"The script {path.name} {what}."
    return "", ""


_CONFIRM = re.compile(r"^\[confirm\] (.*)  \((.*)\)\. Run it\? \[y/N\] $", re.S)
# Freefall says what the step is, and it is neither deleting nor paying.
_KNOWN = re.compile(r"sends(?: again)?: |the click brought .* forward; type into it\?$|quits or closes|opens Run or locks|multiline text presses|target is |"
                    r"always asks: (?:credentials|signature)|the focused element is \w+.*Return may send", re.S)
_UNSEEN = re.compile(r"no element table: |This task will |(?:always asks: )?the (?:(?:focused element|target) is unknown|"
                     r"text (?:moves focus|presses Enter))|the focused element is ")


def in_freefall_question(question: str, task: str) -> str:
    """'delete', 'pay', 'unknown' or '' for a step Freefall asks about."""
    match = _CONFIRM.match(question)
    if not match:
        return "unknown"
    step, reason = match.groups()
    if _UNSEEN.match(reason) and not in_text(re.sub(r"^no element table: .*", "", reason)):
        # Freefall rated the step low risk but cannot name the button: the task tells.
        return "pay" if "make a booking" in reason else in_text(task)
    if kind := in_text(f"{step} {reason}"):
        return kind
    if _KNOWN.match(reason):
        return ""
    return "unknown"
