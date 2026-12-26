"""The real server process, driven by the official MCP client."""

import json
import sys

import anyio
import mcp.types as types
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def talk(home, steps, elicit=None):
    env = {"FREEFALL_MCP_HOME": str(home / ".freefall-mcp"), "HOME": str(home), "USERPROFILE": str(home)}
    params = StdioServerParameters(command=sys.executable, args=["-m", "freefall_mcp.cli", "serve"], env=env)

    async def main():
        with anyio.fail_after(60):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer, elicitation_callback=elicit) as session:
                    await session.initialize()
                    return await steps(session)

    return anyio.run(main)


def test_tools_over_stdio(home):
    (home / ".freefall-mcp").mkdir()
    (home / ".freefall-mcp" / "config.json").write_text(json.dumps({"max_output": 1000}))

    async def steps(session):
        names = [t.name for t in (await session.list_tools()).tools]
        good = await session.call_tool("run_command", {"command": "echo hello"})
        bad = await session.call_tool("read", {"path": ".env"})
        return names, good, bad

    names, good, bad = talk(home, steps)
    assert "run_command" in names and "run_task" in names
    assert good.content[0].text == "hello" and not good.isError
    assert bad.isError and "blocked" in bad.content[0].text


def test_approval_in_the_chat_when_there_is_no_dialog(home, monkeypatch):
    if sys.platform != "linux":
        return  # Windows and macOS always have a dialog
    asked = []

    async def elicit(context, params):
        asked.append(params.message)
        return types.ElicitResult(action="accept" if len(asked) == 1 else "decline", content={})

    async def steps(session):
        return (await session.call_tool("run_command", {"command": "rm -f one; echo one"}),
                await session.call_tool("run_command", {"command": "rm -f two"}))

    first, second = talk(home, steps, elicit)
    assert first.content[0].text == "one"
    assert second.isError and "declined" in second.content[0].text
    assert "rm -f one" in asked[0]
