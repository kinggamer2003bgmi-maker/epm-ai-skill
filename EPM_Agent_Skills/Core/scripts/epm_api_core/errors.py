"""Stable error types, process exit codes, and safe remote evidence."""

from __future__ import annotations

from typing import Any


class EPMError(Exception):
    exit_code = 2

    def __init__(
        self,
        message: str = "",
        *,
        response: dict[str, Any] | None = None,
        request_sent: bool = False,
    ) -> None:
        super().__init__(message)
        self.response = response
        self.request_sent = request_sent


class ValidationError(EPMError):
    exit_code = 2


class RuntimeDependencyError(EPMError):
    """A local runtime dependency failed; this is not an Oracle rejection."""

    exit_code = 2


class LocalTransportIOError(OSError):
    """Internal, path-free evidence from a known local transport boundary."""

    def __init__(
        self, *, stage: str, request_may_have_been_sent: bool,
        operation: str | None = None, error: OSError | None = None,
    ) -> None:
        if stage not in {"local_preparation", "local_cleanup"}:
            raise ValueError("Unsupported local transport stage")
        if operation is not None and operation not in {
            "validate_session_directory", "create_request_directory",
            "verify_request_directory", "write_trust_bundle",
            "create_empty_ca_directory", "write_request_body",
            "cleanup_request_directory",
        }:
            raise ValueError("Unsupported local transport operation")
        super().__init__("Local transport filesystem operation failed")
        self.stage = stage
        self.request_may_have_been_sent = request_may_have_been_sent
        self.operation = operation
        self.error_type = None
        self.error_number = None
        if error is not None:
            category = type(error).__name__
            self.error_type = category if category in {
                "OSError", "FileNotFoundError", "FileExistsError", "PermissionError",
                "NotADirectoryError", "IsADirectoryError",
            } else "OSError"
            self.error_number = error.errno if type(error.errno) is int else None


class ClarificationRequired(EPMError):
    exit_code = 2


class PermissionRequired(EPMError):
    exit_code = 3


class StalePlanError(EPMError):
    exit_code = 4


class AuthenticationError(EPMError):
    exit_code = 5


class AuthorizationError(EPMError):
    exit_code = 5


class RemoteError(EPMError):
    exit_code = 6


class NetworkAccessError(RemoteError):
    """The validated Oracle origin was unreachable before any HTTP send."""


class PartialFailure(RemoteError):
    exit_code = 7


class UnknownOutcome(RemoteError):
    exit_code = 8
