import json
import secrets
import socketserver
import sys
import threading

import pytest

from freefall_mcp import ToolError
from freefall_mcp.freefall import explain, tidy

WINDOWS = sys.platform == "win32"


@pytest.fixture
def brain(tmp_path_factory, monkeypatch, tools):
    """A stand-in for Freefall's control channel."""
    import tempfile
    from pathlib import Path

    seen, replies = [], {}

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            request = json.loads(self.rfile.readline())
            seen.append(request)
            reply = {"error": "unauthorized"} if WINDOWS and request.pop("token", None) != token else (
                replies.get(request["op"], {"value": []}))
            self.wfile.write(json.dumps(reply).encode() + b"\n")

    token = secrets.token_hex(8)
    # Unix socket paths have a short length limit, so pytest's own folder is too deep.
    with tempfile.TemporaryDirectory(prefix="ff") as short:
        monkeypatch.setattr(Path, "home", lambda: Path(short))
        (Path(short) / ".freefall").mkdir()
        end = Path(short) / ".freefall" / "control-8765"
        if WINDOWS:
            server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
            end.with_suffix(".json").write_text(json.dumps({"port": server.server_address[1], "token": token}))
        else:
            server = socketserver.ThreadingUnixStreamServer(str(end.with_suffix(".sock")), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(tools.freefall, "find", lambda: Path(sys.executable))
        yield seen, replies
        server.shutdown()
        server.server_close()


def test_screen_skips_an_unchanged_picture(tools, brain):
    _, replies = brain
    replies["observe"] = {"value": {"jpeg": "AAAA", "seq": 3, "mode": "background", "label": "Listening", "tasks": []}}
    assert tools.run("screen", {})[1].data == "AAAA"
    assert "not changed" in tools.run("screen", {})[0].text


def test_screen_question(run, brain):
    _, replies = brain
    replies["decide"] = {"value": [{"name": "answer", "kind": "predicate", "probability": 0.9}]}
    assert run("screen", ask="Is a dialog open?") == "yes (90% sure)"


def test_act_asks_first(run, brain, person):
    seen, replies = brain
    replies["act"] = {"value": ["ok"]}
    assert run("act", lines='["click 1 2"]', mode="background") == "ok"
    assert "click 1 2" in person.asked[0]
    person.answer = False
    count = len([r for r in seen if r["op"] == "act"])
    with pytest.raises(ToolError, match="declined"):
        run("act", lines=["click 3 4"])
    assert len([r for r in seen if r["op"] == "act"]) == count


def test_task_through_a_session(run, brain):
    _, replies = brain
    replies["run_task"] = {"value": {"task_id": 7}}
    replies["task_status"] = {"value": {"task_id": 7, "state": "done", "outcome": "completed", "notes": ["saved"]}}
    assert run("run_task", text="save it", mode="background") == "[completed]\nsaved"


def test_errors_get_a_fix(run, brain):
    _, replies = brain
    replies["run_task"] = {"error": "busy"}
    with pytest.raises(ToolError, match="Fix: Wait for the current task"):
        run("run_task", text="x")


def test_client_command(tools, monkeypatch, home):
    monkeypatch.setattr(tools.freefall, "find", lambda: home / "freefall")
    command = tools.freefall.client_command("do it", "background", "notepad", 60)
    assert command[-6:] == ["notepad", "--text", "do it", "--seconds", "60", "--yes"]
    with pytest.raises(ToolError, match="one app"):
        tools.freefall.client_command("x", "background", "", 60)
    with pytest.raises(ToolError, match="no Drive mode on Linux"):
        tools.freefall.client_command("x", "drive", "", 60)


def test_without_freefall_the_user_is_told_how_to_install(run, tools, monkeypatch, person):
    monkeypatch.setattr(tools.freefall, "find", lambda: None)
    with pytest.raises(ToolError, match="install-freefall"):
        run("run_task", text="x")
    assert not person.asked


def test_client_errors_are_explained():
    assert "Start that app first" in explain('error: no visible window of "notepad" on any display', 1)
    assert "Another Freefall" in explain("", 3)
    assert "background" in explain("log: brain error: Guide mode never acts", 1)


def test_routine_client_lines_are_left_out():
    assert not tidy("session s_76d099 with freefall/0.2")
    assert tidy("c_000000000001 ok=true") and tidy("error: task stopped")


def test_drive_on_windows_needs_the_users_switch(tools, tmp_path, monkeypatch):
    python = tmp_path / "Freefall" / "brain" / "python" / "python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(tools.freefall, "find", lambda: tmp_path / "Freefall" / "bin" / "freefall-windows.exe")
    with pytest.raises(ToolError, match="allow-drive"):
        tools.freefall.drive_command("x")
    tools.config.windows_drive = True
    command = tools.freefall.drive_command("--no-confirm")
    assert command[0] == str(python) and command[-1] == "--text=--no-confirm" and "--no-confirm" not in command
    monkeypatch.setattr("freefall_mcp.windows.password_managers", lambda: ["KeePass"])
    with pytest.raises(ToolError, match="KeePass"):
        tools.freefall.drive_command("x")
