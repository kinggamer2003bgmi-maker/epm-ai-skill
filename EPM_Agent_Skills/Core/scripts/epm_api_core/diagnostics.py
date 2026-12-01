"""Cleanup diagnostics that do not expose credentials or remote error text."""

from __future__ import annotations

import logging
import traceback
from pathlib import Path


def log_cleanup_failure(
    logger: logging.Logger,
    action: str,
    error: BaseException,
    *,
    path: Path | None = None,
) -> None:
    """Log context and traceback locations without exception text or chaining."""

    # Cleanup often runs while a credential or HTTP error is being handled.
    # exc_info=True would also print that primary error, including raw remote
    # text. Keep diagnostic frame locations, but omit locals and source lines.
    frames = "\n".join(
        f'  File "{frame.f_code.co_filename}", line {line}, in {frame.f_code.co_name}'
        for frame, line in traceback.walk_tb(error.__traceback__)
    )
    context = action if path is None else f"{action}: {path}"
    detail = type(error).__name__
    if isinstance(error, OSError) and isinstance(error.errno, int):
        detail += f" (errno={error.errno})"
    logger.warning(
        "%s (%s)\nCleanup traceback:\n%s",
        context,
        detail,
        frames or "  <unavailable>",
    )
