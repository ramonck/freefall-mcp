import pytest

from freefall_mcp import config
from freefall_mcp.approve import Approver
from freefall_mcp.server import Tools


class Person:
    """Stands in for the user at the approval dialog."""

    def __init__(self):
        self.answer = True
        self.asked = []

    def show(self, kind, title, message, timeout):
        self.asked.append(message)
        return self.answer() if callable(self.answer) else self.answer


@pytest.fixture
def person():
    return Person()


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "home"
    folder.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(folder))
    monkeypatch.setenv("FREEFALL_MCP_HOME", str(folder / ".freefall-mcp"))
    monkeypatch.delenv("FREEFALL_PROVIDER", raising=False)
    return folder


@pytest.fixture
def tools(home, person):
    cfg = config.load()
    cfg.ask = list(config.CATEGORIES)
    made = Tools(cfg, Approver(cfg, person.show, lambda: "test"))
    yield made
    made.close()


@pytest.fixture
def run(tools):
    def call(name, **args):
        return tools.run(name, args)[0].text
    return call
