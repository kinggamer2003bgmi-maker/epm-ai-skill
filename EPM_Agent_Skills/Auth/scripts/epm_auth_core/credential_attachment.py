"""Privately stage a selected runtime attachment for ordinary credential checks."""

from __future__ import annotations

import logging
import os
import stat
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .basic_session import _private_session_directory, _write_private
from .support import AuthenticationError


logger = logging.getLogger(__name__)


def discard_attachment_session(directory: Path, *, credential_name: str) -> None:
    """Roll back an unpublished session if attachment cleanup prevented success."""

    names = ["environments.json", "binding.key", credential_name]
    if credential_name == "refresh-token.secret":
        names.extend(credential_name + suffix for suffix in (".oauth-cache.json", ".oauth-inflight.json", ".oauth-lock"))
    for name in names:
        target = directory / name
        try:
            target.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("Cannot remove abandoned attachment session artifact: %s", target)
    try:
        directory.rmdir()
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning("Cannot remove abandoned attachment session directory: %s", directory)


def _snapshot(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev, metadata.st_ino, metadata.st_mode, metadata.st_uid,
        metadata.st_gid, metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns,
    )


def _read_attachment(path: str | Path, max_bytes: int) -> bytes:
    # Unlike an ordinary credential file, this source is a selected runtime file
    # whose ownership and permissions are assigned by the hosting platform.
    # The caller must obtain its exact path from attachment metadata; no source
    # discovery or automatic fallback from the strict file loader is permitted.
    source = Path(path)
    if not source.is_absolute():
        raise AuthenticationError("Credential attachment path must be absolute")
    try:
        before = source.lstat()
        if not stat.S_ISREG(before.st_mode):
            raise AuthenticationError("Credential attachment must be a regular file, not a symlink")
        if not 0 < before.st_size <= max_bytes:
            raise AuthenticationError("Credential attachment has an invalid size")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        descriptor = os.open(source, flags)
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or _snapshot(before) != _snapshot(opened):
                raise AuthenticationError("Credential attachment changed while being opened")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                payload = handle.read(max_bytes + 1)
            if (
                len(payload) != opened.st_size
                or not 0 < len(payload) <= max_bytes
                or _snapshot(opened) != _snapshot(os.fstat(descriptor))
            ):
                raise AuthenticationError("Credential attachment changed while being read")
            return payload
        finally:
            os.close(descriptor)
    except OSError:
        # Do not echo arbitrary OS error text or a potentially sensitive filename.
        raise AuthenticationError("Cannot securely read the supplied credential attachment") from None


@contextmanager
def private_attachment(
    path: str | Path,
    *,
    max_bytes: int,
    session_root: str | Path | None = None,
) -> Iterator[Path]:
    """Yield a private same-owner copy, removing the intermediate on every exit."""

    payload = _read_attachment(path, max_bytes)
    directory = _private_session_directory(session_root)
    staged = directory / "credential.secret"
    try:
        _write_private(staged, payload, "temporary credential attachment")
        payload = b""
        yield staged
    finally:
        payload = b""
        active_error = sys.exc_info()[0] is not None
        cleanup_failed = False
        for target, remove in ((staged, staged.unlink), (directory, directory.rmdir)):
            try:
                remove()
            except FileNotFoundError:
                pass
            except OSError:
                cleanup_failed = True
                logger.warning("Cannot remove temporary credential attachment artifact: %s", target)
        if cleanup_failed and not active_error:
            raise AuthenticationError("Cannot remove temporary credential attachment copy")
