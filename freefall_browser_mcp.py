"""Old entry point, kept so existing chat configurations still work. Use `freefall-mcp serve`."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from freefall_mcp.chat import LOCAL_MODEL_ENV
from freefall_mcp.server import main

if __name__ == "__main__":
    for name, value in LOCAL_MODEL_ENV.items():
        os.environ.setdefault(name, value)
    main()
