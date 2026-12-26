"""Drive mode for real: the official Freefall on a Windows desktop, with a scripted model.

Run by .github/workflows/drive.yml on a throwaway machine; it moves the mouse.
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

folder = Path(tempfile.mkdtemp())
os.environ["FREEFALL_MCP_HOME"] = str(folder / "settings")
WINDOW = """
import sys, tkinter as tk
name, x, out = sys.argv[1], sys.argv[2], sys.argv[3]
root = tk.Tk(); root.title(name); root.geometry(f"300x120+{x}+100")
text = tk.StringVar(); entry = tk.Entry(root, textvariable=text); entry.place(x=20, y=20, width=250, height=40)
text.trace_add("write", lambda *a: open(out, "w").write(text.get()))
root.mainloop()
"""
script: list[str] = []
seen: list[str] = []


class Model(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        seen.append(body.decode())
        reply = script.pop(0) if script else 'done "finished"\n'
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for part in ({"choices": [{"delta": {"content": reply}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}):
            self.wfile.write(f"data: {json.dumps(part)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ.update(FREEFALL_PROVIDER="openai-compatible:scripted", FREEFALL_DECIDER="local",
                      FREEFALL_COORDINATE_SPACE="pixels", FREEFALL_STT="off",
                      FREEFALL_OPENAI_COMPATIBLE_BASE_URL=f"http://127.0.0.1:{server.server_address[1]}/v1")

    from freefall_mcp import ToolError, config
    from freefall_mcp.server import Tools

    config.save({"auto_approve": ["task"]})
    tools = Tools()
    try:
        tools.run("run_task", {"text": "x", "mode": "drive"})
        raise SystemExit("Drive mode ran while it was off")
    except ToolError as exc:
        assert "allow-drive" in str(exc), exc
    config.save({"windows_drive": True})
    tools = Tools()

    (folder / "window.py").write_text(WINDOW)
    windows = [subprocess.Popen([sys.executable, str(folder / "window.py"), name, str(x), str(folder / name)])
               for name, x in (("one", 50), ("two", 450))]
    time.sleep(4)

    # One task types in two different programs, then tries to close one.
    script[:] = ['click 150 170\ntype "first app"\n', 'click 550 170\ntype "second app"\n', "press alt+f4\n"]
    out = tools.run("run_task", {"text": "fill in both windows", "mode": "drive"})[0].text
    print("--- two apps\n" + out, flush=True)
    typed = [(folder / n).read_text() if (folder / n).exists() else None for n in ("one", "two")]
    print("typed:", typed, "model calls:", len(seen), flush=True)
    raw = tools.jobs.get("j1")._log.read_text("utf-8", "replace")
    print("--- raw output\n" + raw, flush=True)
    assert typed == ["first app", "second app"]
    assert all(w.poll() is None for w in windows), "alt+f4 was not blocked"

    # Stopping lets go of a held key.
    script[:] = ["hold shift\nwait 10000\nwait 10000\n"]
    threading.Thread(target=lambda: print("--- stopped\n" + tools.run("run_task", {"text": "hold", "mode": "drive"})[0].text),
                     daemon=True).start()
    down = lambda: bool(ctypes.windll.user32.GetAsyncKeyState(0x10) & 0x8000)
    end = time.time() + 30
    while not down() and time.time() < end:
        time.sleep(0.1)
    assert down(), "the key was never held"
    print(tools.run("stop", {})[0].text, flush=True)
    time.sleep(1)
    assert not down(), "shift is still held after stop"
    for w in windows:
        w.kill()
    tools.close()
    print("OK")


main()
