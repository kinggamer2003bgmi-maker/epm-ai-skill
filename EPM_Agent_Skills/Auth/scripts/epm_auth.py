#!/usr/bin/env python3
"""Entrypoint for private Oracle EPM Basic or OAuth 2 sessions."""

from epm_auth_core.auth_session import main


if __name__ == "__main__":
    raise SystemExit(main())
