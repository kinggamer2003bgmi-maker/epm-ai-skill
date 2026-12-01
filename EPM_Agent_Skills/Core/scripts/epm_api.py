#!/usr/bin/env python3
"""Entrypoint for the standalone Oracle EPM API skill."""

import sys


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "route":
        from epm_api_core.fast_route import main

        raise SystemExit(main(sys.argv[2:]))

    from epm_api_core.cli import main

    raise SystemExit(main())
