"""Safe local-file binding, streaming request bodies, and atomic downloads."""

from __future__ import annotations

import hashlib
import logging
import os
import stat
import tempfile
from pathlib import Path
from typing import Any, BinaryIO

from .canonical import canonical_json
from .diagnostics import log_cleanup_failure
from .errors import RemoteError, StalePlanError, ValidationError
from .platform_security import assert_private_directory, set_private_descriptor, set_private_mode


COPY_CHUNK_SIZE = 64 * 1024
SHA256 = 64
logger = logging.getLogger(__name__)


class _SnapshotHandle:
    """Delete a Windows upload snapshot after its request stream is closed."""

    def __init__(self, handle: BinaryIO, path: Path, directory: Path) -> None:
        self._handle = handle
        self._path = path
        self._directory = directory

    def read(self, size: int = -1) -> bytes:
        return self._handle.read(size)

    def fileno(self) -> int:
        return self._handle.fileno()

    def close(self) -> None:
        try:
            self._handle.close()
        except OSError as cleanup_error:
            log_cleanup_failure(
                logger, "Failed to close private upload snapshot", cleanup_error, path=self._path
            )
        finally:
            try:
                self._path.unlink()
            except FileNotFoundError:
                # An already-absent snapshot satisfies cleanup.
                logger.warning("Private upload snapshot already absent during cleanup: %s", self._path)
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger, "Failed to remove private upload snapshot", cleanup_error, path=self._path
                )
            finally:
                try:
                    self._directory.rmdir()
                except FileNotFoundError:
                    # Cleanup may already have removed the directory.
                    logger.warning(
                        "Private upload snapshot directory already absent during cleanup: %s",
                        self._directory,
                    )
                except OSError as cleanup_error:
                    log_cleanup_failure(
                        logger,
                        "Failed to remove private upload snapshot directory",
                        cleanup_error,
                        path=self._directory,
                    )


def _safe_basename(value: str) -> str:
    if not value or value in {".", ".."} or "\x00" in value or "\r" in value or "\n" in value:
        raise ValidationError("Local file name is empty or contains unsafe control characters")
    return value


def _open_regular_file(path: Path) -> BinaryIO:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise ValidationError(f"Cannot safely open local file {path}: {exc}") from exc
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValidationError(f"Local file must be a regular file: {path}")
        return os.fdopen(descriptor, "rb", closefd=True)
    except Exception:
        os.close(descriptor)
        raise


def inspect_local_file(raw_path: str, rule: dict[str, Any]) -> dict[str, Any]:
    """Return immutable metadata for a safe regular file without loading it into memory."""

    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValidationError(f"files.{rule['name']} must be a non-empty local path string")
    supplied = Path(raw_path).expanduser()
    try:
        if supplied.is_symlink():
            raise ValidationError(f"Final local file path must not be a symbolic link: {supplied}")
        path = supplied.resolve(strict=True)
    except OSError as exc:
        raise ValidationError(f"Local file does not exist or cannot be resolved: {supplied}") from exc
    basename = _safe_basename(path.name)
    digest = hashlib.sha256()
    total = 0
    with _open_regular_file(path) as handle:
        before = os.fstat(handle.fileno())
        while True:
            chunk = handle.read(COPY_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            digest.update(chunk)
        after = os.fstat(handle.fileno())
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
        after.st_dev,
        after.st_ino,
        after.st_size,
        after.st_mtime_ns,
    ):
        raise ValidationError(f"Local file changed while it was being inspected: {path}")
    if total != after.st_size:
        raise ValidationError(f"Local file size changed while it was being inspected: {path}")
    if not rule.get("allow_empty", False) and total == 0:
        raise ValidationError(f"Local file must not be empty: {path}")
    maximum = rule.get("max_bytes")
    if maximum is not None and total > maximum:
        raise ValidationError(f"Local file exceeds the registered {maximum}-byte limit: {path}")
    return {
        "binding": rule["name"],
        "path": str(path),
        "filename": basename,
        "size": total,
        "sha256": digest.hexdigest(),
        "content_type": rule.get("content_type", "application/octet-stream"),
        "part_name": rule.get("part_name"),
    }


def bind_local_files(values: dict[str, Any], rules: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not isinstance(values, dict):
        raise ValidationError("params.files must be a JSON object")
    expected = {rule["name"] for rule in rules}
    extra = sorted(set(values) - expected)
    if extra:
        raise ValidationError("Unexpected local file bindings: " + ", ".join(extra))
    bound: dict[str, dict[str, Any]] = {}
    for rule in rules:
        name = rule["name"]
        if name not in values:
            if rule.get("required", True):
                raise ValidationError(f"Missing local file binding: files.{name}")
            continue
        bound[name] = inspect_local_file(values[name], rule)
    return bound


def _open_verified_snapshot(planned: dict[str, Any]) -> BinaryIO:
    """Copy one planned upload into a private, anonymous, read-only snapshot."""

    validate_file_descriptor_shape(planned)
    path = Path(planned["path"])
    if path.is_symlink():
        raise StalePlanError(f"Local file became a symbolic link after planning: {path}")

    snapshot_directory: Path | None = None
    snapshot_path: Path | None = None
    snapshot_descriptor: int | None = None
    read_descriptor: int | None = None
    try:
        snapshot_directory = Path(tempfile.mkdtemp(prefix=".oracle-epm-upload-"))
        set_private_mode(snapshot_directory, 0o700)
        assert_private_directory(
            snapshot_directory,
            message="Cannot create a trusted private upload-snapshot directory",
        )

        snapshot_descriptor, raw_snapshot_path = tempfile.mkstemp(
            prefix="payload-",
            suffix=".snapshot",
            dir=snapshot_directory,
        )
        snapshot_path = Path(raw_snapshot_path)
        set_private_descriptor(snapshot_descriptor, 0o600)

        digest = hashlib.sha256()
        total = 0
        planned_size = planned["size"]
        with _open_regular_file(path) as source, os.fdopen(
            snapshot_descriptor,
            "wb",
            closefd=True,
        ) as snapshot:
            snapshot_descriptor = None
            before = os.fstat(source.fileno())
            if before.st_size != planned_size:
                raise StalePlanError(
                    f"Local file content changed after the reviewed dry run: {path}"
                )
            while True:
                # Read at most one byte beyond the planned length. This detects
                # growth without allowing a stale plan to fill local storage.
                remaining = planned_size - total + 1
                chunk = source.read(min(COPY_CHUNK_SIZE, remaining))
                if not chunk:
                    break
                total += len(chunk)
                if total > planned_size:
                    raise StalePlanError(
                        f"Local file content changed after the reviewed dry run: {path}"
                    )
                snapshot.write(chunk)
                digest.update(chunk)
            after = os.fstat(source.fileno())
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_dev,
                after.st_ino,
                after.st_size,
                after.st_mtime_ns,
            ):
                raise StalePlanError(f"Local file changed during execution preflight: {path}")
            if total != planned_size or digest.hexdigest() != planned["sha256"]:
                raise StalePlanError(
                    f"Local file content changed after the reviewed dry run: {path}"
                )

        set_private_mode(snapshot_path, 0o400)
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        read_descriptor = os.open(snapshot_path, flags)
        snapshot_info = os.fstat(read_descriptor)
        if not stat.S_ISREG(snapshot_info.st_mode) or snapshot_info.st_size != planned_size:
            raise ValidationError("Private upload snapshot failed its final verification")

        handle = os.fdopen(read_descriptor, "rb", closefd=True)
        read_descriptor = None
        # Windows cannot unlink an open file. Retain this private temporary
        # pathname until the request closes its descriptor there; POSIX keeps
        # the stronger unlink-before-send behavior.
        if os.name != "nt":
            snapshot_path.unlink()
            snapshot_path = None
            snapshot_directory.rmdir()
            snapshot_directory = None
        else:
            wrapped = _SnapshotHandle(handle, snapshot_path, snapshot_directory)
            snapshot_path = None
            snapshot_directory = None
            return wrapped  # type: ignore[return-value]
        return handle
    except (StalePlanError, ValidationError):
        raise
    except OSError as exc:
        raise ValidationError("Cannot securely create the private upload snapshot") from exc
    finally:
        if snapshot_descriptor is not None:
            try:
                os.close(snapshot_descriptor)
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger,
                    f"Failed to close private upload snapshot write descriptor {snapshot_descriptor}",
                    cleanup_error,
                )
        if read_descriptor is not None:
            try:
                os.close(read_descriptor)
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger,
                    f"Failed to close private upload snapshot read descriptor {read_descriptor}",
                    cleanup_error,
                )
        if snapshot_path is not None:
            try:
                snapshot_path.unlink()
            except FileNotFoundError:
                # An already-absent snapshot satisfies cleanup.
                logger.warning("Private upload snapshot already absent during cleanup: %s", snapshot_path)
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger, "Failed to remove private upload snapshot", cleanup_error, path=snapshot_path
                )
        if snapshot_directory is not None:
            try:
                snapshot_directory.rmdir()
            except FileNotFoundError:
                # Cleanup may already have removed the directory.
                logger.warning(
                    "Private upload snapshot directory already absent during cleanup: %s",
                    snapshot_directory,
                )
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger,
                    "Failed to remove private upload snapshot directory",
                    cleanup_error,
                    path=snapshot_directory,
                )


def open_verified_files(bound: dict[str, dict[str, Any]]) -> dict[str, BinaryIO]:
    """Return read-only snapshots containing exactly the reverified planned bytes."""

    handles: dict[str, BinaryIO] = {}
    try:
        for name in sorted(bound):
            planned = bound[name]
            if planned.get("binding") != name:
                raise StalePlanError("Planned local-file binding does not match its request key")
            handles[name] = _open_verified_snapshot(planned)
        return handles
    except Exception:
        close_files(handles)
        raise


def close_files(handles: dict[str, BinaryIO]) -> None:
    """Report cleanup failures without replacing the request's result or error."""

    for binding, handle in handles.items():
        try:
            handle.close()
        except OSError as cleanup_error:
            log_cleanup_failure(
                logger, f"Failed to close upload file for binding {binding!r}", cleanup_error
            )


def bind_output(raw: dict[str, Any], maximum: int) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) - {"path", "overwrite"}:
        raise ValidationError("params.output must contain only path and overwrite")
    value = raw.get("path")
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("params.output.path must be a non-empty string")
    overwrite = raw.get("overwrite", False)
    if not isinstance(overwrite, bool):
        raise ValidationError("params.output.overwrite must be boolean")
    supplied = Path(value).expanduser()
    parent = supplied.parent if supplied.parent != Path("") else Path(".")
    try:
        parent = parent.resolve(strict=True)
    except OSError as exc:
        raise ValidationError(f"Download output parent does not exist: {parent}") from exc
    if not parent.is_dir():
        raise ValidationError(f"Download output parent is not a directory: {parent}")
    target = parent / _safe_basename(supplied.name)
    if target.is_symlink():
        raise ValidationError(f"Download output must not be a symbolic link: {target}")
    if target.exists():
        if target.is_dir() or not target.is_file():
            raise ValidationError(f"Download output must be a regular file path: {target}")
        if not overwrite:
            raise ValidationError(f"Download output exists and overwrite is false: {target}")
    return {"path": str(target), "overwrite": overwrite, "max_bytes": maximum}


class MultipartStream:
    """A seek-free multipart/form-data producer backed by open file descriptors."""

    def __init__(
        self,
        boundary: str,
        fields: dict[str, Any],
        files: dict[str, dict[str, Any]],
        handles: dict[str, BinaryIO],
    ) -> None:
        self.boundary = boundary
        self._segments: list[bytes | BinaryIO] = []
        marker = f"--{boundary}\r\n".encode("ascii")
        for name in sorted(fields):
            if "\r" in name or "\n" in name or '"' in name:
                raise ValidationError(f"Unsafe multipart field name: {name!r}")
            value = fields[name]
            is_json = isinstance(value, (dict, list))
            rendered = canonical_json(value) if is_json else str(value)
            content_type = "Content-Type: application/json\r\n" if is_json else ""
            self._segments.extend(
                [
                    marker,
                    (
                        f'Content-Disposition: form-data; name="{name}"\r\n'
                        f"{content_type}\r\n"
                    ).encode("utf-8"),
                    rendered.encode("utf-8"),
                    b"\r\n",
                ]
            )
        for binding in sorted(files):
            descriptor = files[binding]
            part_name = descriptor.get("part_name") or binding
            filename = descriptor["filename"]
            if any(char in part_name for char in ('\r', '\n', '"')):
                raise ValidationError(f"Unsafe multipart part name: {part_name!r}")
            escaped = filename.replace("\\", "\\\\").replace('"', '\\"')
            header = (
                f'Content-Disposition: form-data; name="{part_name}"; filename="{escaped}"\r\n'
                f"Content-Type: {descriptor['content_type']}\r\n\r\n"
            ).encode("utf-8")
            self._segments.extend([marker, header, handles[binding], b"\r\n"])
        self._segments.append(f"--{boundary}--\r\n".encode("ascii"))
        self.content_length = sum(
            len(segment)
            if isinstance(segment, bytes)
            else os.fstat(segment.fileno()).st_size
            for segment in self._segments
        )
        self._index = 0
        self._offset = 0

    def read(self, size: int = -1) -> bytes:
        if size == 0:
            return b""
        # http.client repeatedly calls read(blocksize). Capping an unspecified
        # size keeps accidental callers from materializing a large upload.
        remaining = COPY_CHUNK_SIZE if size is None or size < 0 else size
        chunks: list[bytes] = []
        while self._index < len(self._segments) and remaining > 0:
            segment = self._segments[self._index]
            wanted = remaining
            if isinstance(segment, bytes):
                end = len(segment) if wanted < 0 else min(len(segment), self._offset + wanted)
                chunk = segment[self._offset:end]
                self._offset = end
                finished = self._offset >= len(segment)
            else:
                chunk = segment.read(wanted)
                finished = not chunk
            if chunk:
                chunks.append(chunk)
                remaining -= len(chunk)
            if finished:
                self._index += 1
                self._offset = 0
        return b"".join(chunks)


def _content_type(headers: Any) -> str:
    return str(headers.get("Content-Type", "")).split(";", 1)[0].strip().lower()


def stream_binary_response(response: Any, output: dict[str, Any], media_types: list[str]) -> dict[str, Any]:
    target = Path(output["path"])
    bound_again = bind_output(
        {"path": str(target), "overwrite": output["overwrite"]},
        int(output["max_bytes"]),
    )
    target = Path(bound_again["path"])
    content_type = _content_type(response.headers)
    allowed = {value.lower() for value in media_types}
    if content_type not in allowed:
        raise RemoteError(
            f"Expected a registered binary media type but Oracle returned {content_type or '<missing>'}"
        )
    declared = response.headers.get("Content-Length")
    if declared is not None:
        try:
            declared_size = int(declared)
        except (TypeError, ValueError) as exc:
            raise RemoteError("Oracle returned an invalid Content-Length header") from exc
        if declared_size < 0 or declared_size > output["max_bytes"]:
            raise RemoteError("Oracle binary response exceeds the registered maximum size")
    else:
        declared_size = None

    temp_path: Path | None = None
    digest = hashlib.sha256()
    total = 0
    transfer_failed = False
    try:
        descriptor, raw_temp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".part", dir=target.parent)
        temp_path = Path(raw_temp)
        set_private_mode(temp_path, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            while True:
                chunk = response.read(COPY_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > output["max_bytes"]:
                    raise RemoteError("Oracle binary response exceeds the registered maximum size")
                handle.write(chunk)
                digest.update(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        if declared_size is not None and total != declared_size:
            raise RemoteError("Oracle binary response length did not match Content-Length")
        if output["overwrite"]:
            if target.is_symlink():
                raise ValidationError(f"Download output became a symbolic link: {target}")
            os.replace(temp_path, target)
        else:
            try:
                os.link(temp_path, target)
            except FileExistsError as exc:
                raise ValidationError(f"Download output appeared during transfer: {target}") from exc
            temp_path.unlink()
        temp_path = None
        return {
            "path": str(target),
            "filename": target.name,
            "size": total,
            "sha256": digest.hexdigest(),
            "content_type": content_type,
        }
    except BaseException:
        # Preserve the transfer failure, including cancellation, if cleanup fails too.
        transfer_failed = True
        raise
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                # An already-absent temporary file satisfies cleanup.
                logger.warning("Temporary download file already absent during cleanup: %s", temp_path)
            except OSError as cleanup_error:
                if not transfer_failed:
                    raise
                log_cleanup_failure(
                    logger, "Failed to remove temporary download file", cleanup_error, path=temp_path
                )


def validate_file_descriptor_shape(value: dict[str, Any]) -> None:
    expected = {"binding", "path", "filename", "size", "sha256", "content_type", "part_name"}
    if not isinstance(value, dict) or set(value) != expected:
        raise StalePlanError("Planned local-file descriptor has an invalid shape")
    if not isinstance(value["size"], int) or isinstance(value["size"], bool) or value["size"] < 0:
        raise StalePlanError("Planned local-file size is invalid")
    if not isinstance(value["sha256"], str) or len(value["sha256"]) != SHA256:
        raise StalePlanError("Planned local-file SHA-256 is invalid")
