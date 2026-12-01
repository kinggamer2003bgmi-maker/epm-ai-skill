#!/usr/bin/env python3
"""Private worker entrypoint; its protocol never uses stdin/stdout/stderr."""
from pathlib import Path
import sys

# Invoked with isolated Python (-I), so import only this installed Auth package.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from epm_auth_core.node_bridge import main

if __name__ == "__main__":
    raise SystemExit(main())
