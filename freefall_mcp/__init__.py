"""Safe, token-efficient MCP access to this computer and to Freefall."""

__version__ = "1.0.0"


class ToolError(Exception):
    """A failure the model can act on: what went wrong, then what to do next."""

    def __init__(self, message: str, fix: str = ""):
        super().__init__(f"{message}\nFix: {fix}" if fix else message)
