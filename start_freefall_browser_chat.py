"""Start the local Qwen Llama Chat instance with the Freefall browser tool."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
CHAT = "http://127.0.0.1:9932/"
MODEL = "Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M"


def has_connector():
    try:
        with urlopen(CHAT + "tools", timeout=2) as response:
            tools = json.load(response)
    except (URLError, TimeoutError, ValueError):
        return False
    entries = tools if isinstance(tools, list) else tools.get("tools", [])
    names = {item.get("tool") or item.get("name") for item in entries}
    return {"freefall_open_page", "freefall_preview_task"} <= names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not has_connector():
        llama = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WindowsApps" / "llama.exe"
        command = [str(llama), "serve", "--offline", "--host", "127.0.0.1", "--port", "9932",
                   "--hf-repo", MODEL, "--ctx-size", "8192", "--parallel", "1", "--jinja",
                   "--reasoning", "off", "--sleep-idle-seconds", "120", "--log-verbosity", "2",
                   "--mcp-servers-config", str(ROOT / "mcp.json"), "--ui-config", '{"enableMcp":true}']
        with (ROOT / "llama-chat.log").open("ab") as log:
            process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                       stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(100):
            if has_connector():
                break
            if process.poll() is not None:
                raise RuntimeError(f"Llama Chat stopped. See {ROOT / 'llama-chat.log'}")
            time.sleep(1)
        else:
            raise RuntimeError(f"Llama Chat did not become ready. See {ROOT / 'llama-chat.log'}")
    if not args.no_browser:
        os.startfile(CHAT)
    print(CHAT)


if __name__ == "__main__":
    main()
