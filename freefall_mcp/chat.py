"""Start llama.cpp's chat page with these tools and a local model."""

import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from .config import private_dir, write_atomic

CHAT = "http://127.0.0.1:9932/"
MODEL = "Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M"
LOCAL_MODEL_ENV = {
    "FREEFALL_PROVIDER": f"openai-compatible:{MODEL}",
    "FREEFALL_OPENAI_COMPATIBLE_BASE_URL": "http://127.0.0.1:9931/v1",
    "FREEFALL_DECIDER": "local",
    "FREEFALL_STT": "off",
    "FREEFALL_POINTER": "off",
    "FREEFALL_GROUNDER": "",
}


def connected() -> bool:
    try:
        with urlopen(CHAT + "tools", timeout=2) as response:
            tools = json.load(response)
    except (URLError, TimeoutError, ValueError, OSError):
        return False
    entries = tools if isinstance(tools, list) else tools.get("tools", [])
    names = {item.get("tool") or item.get("name") for item in entries}
    return {"freefall_status", "freefall_run_command"} <= names


def find_llama() -> str:
    options = [shutil.which("llama")]
    if sys.platform == "win32":
        options.append(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "llama.exe"))
    for path in options:
        if path and Path(path).exists():
            return path
    raise SystemExit("llama was not found on PATH. Install llama.cpp (https://github.com/ggml-org/llama.cpp), then retry.")


def start(command: list[str], browser: bool = True) -> None:
    folder = private_dir()
    if not connected():
        servers = {"freefall": {"command": command[0], "args": command[1:], "env": LOCAL_MODEL_ENV, "timeout_ms": 300000}}
        write_atomic(folder / "mcp.json", json.dumps({"mcpServers": servers}, indent=2).encode())
        log_path = folder / "llama-chat.log"
        args = [find_llama(), "serve", "--offline", "--host", "127.0.0.1", "--port", "9932", "--hf-repo", MODEL,
                "--ctx-size", "8192", "--parallel", "1", "--jinja", "--reasoning", "off", "--sleep-idle-seconds", "120",
                "--log-verbosity", "2", "--mcp-servers-config", str(folder / "mcp.json"),
                "--ui-config", '{"enableMcp":true}']
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        with log_path.open("ab") as log:
            process = subprocess.Popen(args, cwd=folder, stdin=subprocess.DEVNULL, stdout=log,
                                       stderr=subprocess.STDOUT, **options)
        print("Starting the chat...")
        for _ in range(100):
            if connected():
                break
            if process.poll() is not None:
                raise SystemExit(f"The chat stopped. See {log_path}")
            time.sleep(1)
        else:
            raise SystemExit(f"The chat did not become ready. See {log_path}")
    if browser:
        webbrowser.open(CHAT)
    print(CHAT)
