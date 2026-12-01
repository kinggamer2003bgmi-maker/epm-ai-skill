"""Small platform-specific guards for private EPM session artifacts."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from .errors import AuthenticationError, ValidationError


IS_WINDOWS = os.name == "nt"


def set_private_mode(path: Path, mode: int) -> None:
    """Apply POSIX privacy bits where they are meaningful."""

    if not IS_WINDOWS:
        os.chmod(path, mode)


def set_private_descriptor(descriptor: int, mode: int) -> None:
    """Apply POSIX descriptor permissions without assuming fchmod exists."""

    if not IS_WINDOWS and hasattr(os, "fchmod"):
        os.fchmod(descriptor, mode)


def is_private_same_owner(metadata: os.stat_result) -> bool:
    """Check portable private-artifact properties.

    Windows does not expose POSIX UID or mode semantics through ``stat``. Files
    created in the user's Windows profile inherit its NTFS DACL, while POSIX
    hosts retain the stricter owner-and-mode validation below.
    """

    if IS_WINDOWS:
        return True
    return metadata.st_uid == os.geteuid() and not metadata.st_mode & 0o077


def is_safe_nonsecret_file(metadata: os.stat_result) -> bool:
    """Check the writable-bit requirement for a non-secret POSIX registry."""

    return IS_WINDOWS or not metadata.st_mode & 0o022


def assert_private_directory(path: Path, *, message: str, error: type[Exception] = ValidationError) -> None:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise error(message) from exc
    if (
        stat.S_ISLNK(metadata.st_mode)
        or not stat.S_ISDIR(metadata.st_mode)
        or not is_private_same_owner(metadata)
    ):
        raise error(message)


def assert_private_regular_file(metadata: os.stat_result, *, label: str) -> None:
    if not stat.S_ISREG(metadata.st_mode):
        raise AuthenticationError(f"{label} must be a regular file")
    if not is_private_same_owner(metadata):
        raise AuthenticationError(f"{label} must be private and owned by the current user")

