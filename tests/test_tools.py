import json
import os
import sys
import time

import pytest

from freefall_mcp import ToolError, cli, config, text
from freefall_mcp.opener import validate_url
from freefall_mcp.server import TOOLS, Call, tool_list

WINDOWS = sys.platform == "win32"


def fails(run, match, name, **args):
    with pytest.raises(ToolError, match=match) as info:
        run(name, **args)
    return str(info.value)


# Commands ------------------------------------------------------------------


def test_command_runs_after_approval(run, person):
    assert run("run_command", command="echo hello") == "hello"
    assert "echo hello" in person.asked[0]


def test_declined_command_does_not_run_and_is_not_asked_twice(run, person, home):
    person.answer = False
    command = "echo x > made.txt"
    fails(run, "declined", "run_command", command=command)
    fails(run, "already declined", "run_command", command=command)
    assert len(person.asked) == 1
    assert not (home / "made.txt").exists()


def test_no_answer_is_a_no(run, person):
    person.answer = None
    fails(run, "Nobody answered", "run_command", command="echo hi")


def test_cancelled_while_the_dialog_is_open_does_not_run(tools, person, home):
    call = Call()

    def answer():
        call.cancel()
        return True

    person.answer = answer
    with pytest.raises(ToolError, match="cancelled"):
        tools.run("run_command", {"command": "echo x > made.txt"}, call)
    assert not (home / "made.txt").exists()


def test_failed_command_reports_code_and_fix(run):
    out = run("run_command", command="no-such-program-xyz")
    assert "failed, exit" in out and "Fix: The program is not installed" in out
    assert "exit 3" in run("run_command", command="cmd /c exit 3" if WINDOWS else "exit 3")


def test_secrets_are_not_passed_to_commands(run, monkeypatch):
    monkeypatch.setenv("MY_API_KEY", "s3cret")
    assert "s3cret" not in run("run_command", command="$env:MY_API_KEY" if WINDOWS else 'echo "[$MY_API_KEY]"')


def test_unicode_output(run):
    assert run("run_command", command="echo 'ação'") == "ação"


def test_hidden_or_huge_commands_are_refused(run, person):
    fails(run, "invisible", "run_command", command="echo a\u202eb")
    fails(run, "invisible", "run_command", command="echo a\rb")
    fails(run, "too long", "run_command", command="echo " + "a" * 3000)
    fails(run, "too long", "run_command", command="echo a\n" + "\n" * 40 + "echo b")
    assert not person.asked


def test_only_the_exact_allowed_command_skips_the_dialog(run, tools, person):
    tools.config.allow_commands = ["echo hello"]
    person.answer = False
    assert run("run_command", command="echo hello") == "hello"
    fails(run, "declined", "run_command", command="echo hello; echo more")


def test_long_output_is_shortened_and_searchable(run):
    loop = "1..3000 | % { \"row $_\" }" if WINDOWS else "for i in $(seq 3000); do echo row $i; done"
    out = run("run_command", command=loop)
    assert len(out) < 4300 and "row 1\n" in out and "row 3000" in out and "lines omitted" in out
    assert "1500: row 1500" in run("job", id="j1", grep="row 1500$")
    assert run("job", id="j1", start=2999) == "row 2999\nrow 3000"


def test_stop_ends_the_whole_process_tree(tools, home):
    marker = home / "late.txt"
    script = home / "child.py"
    script.write_text(f"import time\ntime.sleep(4)\nopen({str(marker)!r}, 'w').close()")
    parent = f"import subprocess, sys; subprocess.run([sys.executable, {str(script)!r}])"
    job = tools.jobs.start([sys.executable, "-c", parent], home, dict(os.environ), 60)
    time.sleep(1)
    assert "still running" in job.report(1000)
    assert tools.run("stop", {"id": job.id})[0].text == f"Stopped {job.id}."
    time.sleep(4)
    assert not marker.exists()


def test_time_limit(tools, home):
    job = tools.jobs.start([sys.executable, "-c", "import time; time.sleep(30)"], home, dict(os.environ), 1)
    job.wait(15)
    assert "time limit" in job.report(1000)


# Files ----------------------------------------------------------------------


def test_read_asks_once_per_session(run, person, home):
    (home / "a.txt").write_text("one\ntwo\nthree\n")
    assert run("read", path="a.txt") == "one\ntwo\nthree"
    assert run("read", path="~/a.txt", start=2, count=1) == "[lines 2-2 of 3; next start=3]\ntwo"
    assert "a.txt 14B" in run("read", path="~").replace("17B", "14B")
    assert len(person.asked) == 1


@pytest.mark.parametrize("name", [".ssh/config", ".env", ".ENV", "x/id_rsa", ".aws/credentials", ".freefall-mcp/config.json"])
def test_secret_files_are_blocked(run, home, name):
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("top secret")
    fails(run, "blocked", "read", path=name)
    fails(run, "blocked", "write", path=name, content="x", mode="overwrite")


def test_paths_cannot_leave_the_allowed_folders(run, home, tmp_path):
    (tmp_path / "outside.txt").write_text("no")
    fails(run, "outside the allowed", "read", path="../outside.txt")
    fails(run, "Network", "read", path="\\\\server\\share\\x")
    fails(run, "Network", "read", path="//server/share/x")
    if not WINDOWS:
        (home / "link").symlink_to(tmp_path / "outside.txt")
        fails(run, "outside the allowed", "read", path="link")


def test_missing_file_suggests_the_right_one(run, home):
    (home / "report.txt").write_text("x")
    assert "Did you mean" in fails(run, "does not exist", "read", path="Reprot.txt")


def test_private_key_content_is_blocked(run, home):
    (home / "notes.txt").write_text("-----BEGIN PRIVATE KEY-----\nabc")
    fails(run, "private key", "read", path="notes.txt")


def test_write_modes(run, person, home):
    assert run("write", path="new/n.txt", content="a\nb\n").endswith("(+2 -0 lines).")
    fails(run, "already exists", "write", path="new/n.txt", content="z", mode="create")
    run("write", path="new/n.txt", content="B", old="b")
    run("write", path="new/n.txt", content="c\n", mode="append")
    assert (home / "new/n.txt").read_text() == "a\nB\nc\n"
    assert "-b" in person.asked[1] and "+B" in person.asked[1]
    fails(run, "appears 0 times", "write", path="new/n.txt", content="x", old="zzz")


def test_edit_keeps_windows_line_ends_and_encoding(run, home):
    (home / "w.txt").write_bytes("á\r\nb\r\n".encode("utf-16"))
    run("write", path="w.txt", content="x\ny", old="á\nb")
    assert (home / "w.txt").read_bytes().decode("utf-16") == "x\r\ny\r\n"


def test_file_changed_during_approval_is_kept(run, person, home):
    path = home / "c.txt"
    path.write_text("old")

    def answer():
        path.write_text("newer")
        return True

    person.answer = answer
    fails(run, "changed while waiting", "write", path="c.txt", content="mine", mode="overwrite")
    assert path.read_text() == "newer"


# Search ---------------------------------------------------------------------


def test_find_by_content_name_and_accent(run, home):
    (home / "docs").mkdir()
    (home / "docs" / "plano.md").write_text("intro\nA reunião de orçamento é terça\n", encoding="utf-8")
    (home / "docs" / "BudgetReport2026.txt").write_text("numbers")
    (home / ".env").write_text("reuniao=1")
    assert "plano.md:2: A reunião" in run("find", query="reuniao orcamento")
    assert "BudgetReport2026.txt" in run("find", query="budget report", kind="name")
    assert ".env" not in run("find", query="reuniao")


def test_find_follows_changes(run, home):
    path = home / "n.txt"
    path.write_text("alpha")
    assert "n.txt:1" in run("find", query="alpha")
    run("write", path="n.txt", content="bravo", mode="overwrite")
    assert "No match" in run("find", query="alpha")
    assert "n.txt:1: bravo" in run("find", query="bravo")
    path.unlink()
    run("run_command", command="echo changed")
    assert "No match" in run("find", query="bravo")


def test_find_accepts_search_syntax_as_words(run, home):
    (home / "s.txt").write_text("snake_case_name OR other")
    assert "s.txt" in run("find", query='snake_case_name" OR (')
    assert "s.txt" in run("find", query="NEAR(other)")


# Arguments, web addresses, text ------------------------------------------------


def test_near_miss_arguments_are_accepted(run, home):
    (home / "a.txt").write_text("1\n2\n3")
    assert "2" in run("read", file="a.txt", start="2")
    assert run("shell", cmd="echo ok") == "ok"
    fails(run, "needs command", "run_command")
    fails(run, "no argument", "status", zzz=1)
    fails(run, "one of: dry-run", "run_task", text="x", mode="fast")
    fails(run, "no tool", "launch_missiles")


def test_conversation_id_from_llama_chat_is_ignored(run, home):
    (home / "a.txt").write_text("hello")
    assert "system:" in run("status", conversation_id="c1")
    assert "hello" in run("read", path="a.txt", conversation_id="c1")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://localhost/x", "http://127.0.0.1/", "http://10.0.0.1/",
                                 "https://user:pw@example.com/", "https://example.com:8080/", "https://a b.com",
                                 "http://[::1]/", "http://router.lan/", "http://example.com:99999/"])
def test_unsafe_urls_are_refused(url):
    with pytest.raises(ToolError):
        validate_url(url)


def test_public_url_is_accepted():
    assert validate_url("https://example.com/a?b=1")


def test_clean_text():
    assert text.clean("\x1b[31mred\x1b[0m\r\n10%\r100%\n\n\n\nsame\nsame\nsame\n") == ["red", "100%", "", "same  (x3)"]


def test_tool_list_stays_small():
    size = len(json.dumps([t.model_dump(exclude_none=True) for t in tool_list()], separators=(",", ":")))
    assert len(TOOLS) <= 12 and size < 5000


# Settings and setup --------------------------------------------------------------


def test_broken_settings_ask_about_everything(home):
    folder = config.private_dir()
    for bad in ("{", '{"ask": ["everything"]}', '{"aks": []}', '{"roots": "/"}', "[]"):
        (folder / "config.json").write_text(bad)
        loaded = config.load()
        assert loaded.problem and set(loaded.ask) == set(config.CATEGORIES) and loaded.roots == ["~"]


def test_setup_keeps_other_servers(tmp_path):
    path = tmp_path / "mcp.json"
    path.write_text('{"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}')
    cli.add_to_file(path, ["/bin/freefall-mcp", "serve"])
    data = json.loads(path.read_text())
    assert set(data["mcpServers"]) == {"other", "freefall-mcp"} and data["theme"] == "dark"
    path.write_text("{ broken")
    with pytest.raises(SystemExit, match="Nothing was changed"):
        cli.add_to_file(path, ["x"])
    assert path.read_text() == "{ broken"


def test_checksum_lookup():
    line = "AB" * 32 + "  Freefall-windows-x64.msi\n"
    assert cli.checksum_for(line, "Freefall-windows-x64.msi") == "ab" * 32
    with pytest.raises(SystemExit):
        cli.checksum_for(line, "windows-x64.msi")


def test_after_kill_runs_only_when_a_job_is_ended_by_force(tmp_path):
    from freefall_mcp.jobs import Jobs

    jobs, killed = Jobs(), []
    command = [sys.executable, "-c", "import time; time.sleep(30)"]
    jobs.start(command, tmp_path, dict(os.environ), 30, after_kill=lambda: killed.append("forced")).stop()
    assert killed == ["forced"]
    ends_itself = lambda process: (process.terminate(), process.wait())
    jobs.start(command, tmp_path, dict(os.environ), 30, before_stop=ends_itself,
               after_kill=lambda: killed.append("again")).stop()
    assert killed == ["forced"]
