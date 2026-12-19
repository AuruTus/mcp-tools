#!/usr/bin/env python3
import sys
from pathlib import Path

if __name__ == "__main__":
    # Load the adjacent package without changing the MCP client's working directory.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from mcp_tools.codex_usage.server import main

    main()
