"""Old entry point, kept for existing shortcuts. Use `freefall-mcp chat`."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from freefall_mcp.chat import start

if __name__ == "__main__":
    start([sys.executable, "-I", "-B", str(ROOT / "freefall_browser_mcp.py")], browser="--no-browser" not in sys.argv)
