"""Create private, one-pod Oracle EPM HTTP Basic sessions."""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .credentials import load_password, validate_environment_name, validate_username
from .support import canonical_business
from .support import pretty_json
from .support import log_cleanup_failure
from .support import EPMError, ValidationError
from .support import epm_origin_family, validate_base_url
from .support import IS_WINDOWS, assert_private_directory, set_private_descriptor, set_private_mode


logger = logging.getLogger(__name__)


def normalize_epm_base_url(value: str) -> str:
    """Normalize a customer EPM URL to its HTTPS origin."""

    if not isinstance(value, str) or not value.strip():
        raise ValidationError("EPM base URL is required")
    if any(
        (ord(character) < 0x20 or ord(character) > 0x7E)
        and character != " "
        for character in value
    ):
        raise ValidationError("EPM base URL contains unsafe characters")
    supplied = value.strip()
    if (
        any(ord(character) < 0x20 or ord(character) > 0x7E for character in supplied)
        or "\\" in supplied
        or "%" in supplied
    ):
        raise ValidationError("EPM base URL contains unsafe characters")
    before_fragment, fragment_separator, _ = supplied.partition("#")
    try:
        parsed = urlsplit(supplied)
        port = parsed.port
    except ValueError as exc:
        raise ValidationError("EPM base URL is not valid") from exc
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
        or parsed.netloc.endswith(":")
        or fragment_separator
        or "?" in before_fragment
        or parsed.path not in {"", "/", "/epmcloud", "/epmcloud/"}
    ):
        raise ValidationError(
            "EPM base URL must be an HTTPS Oracle EPM origin, optionally ending "
            "in /epmcloud, with no credentials, query, or fragment"
        )
    host = parsed.hostname.lower()
    epm_origin_family(host)
    netloc = host if port in {None, 443} else f"{host}:{port}"
    return validate_base_url(urlunsplit(("https", netloc, "", "", "")))


def _write_private(path: Path, payload: bytes, label: str) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            set_private_descriptor(handle.fileno(), 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise ValidationError(f"Private session file already exists: {path}") from exc
    except OSError as exc:
        try:
            path.unlink()
        except FileNotFoundError:
            # The partial file is already absent; cleanup is complete.
            logger.debug("Partial private session file already absent during cleanup: %s", path)
        except OSError as cleanup_error:
            log_cleanup_failure(
                logger, "Failed to remove partial private session file", cleanup_error, path=path
            )
        raise ValidationError(f"Cannot securely write {label}: {exc}") from exc


def _private_session_directory(session_root: str | Path | None) -> Path:
    root: str | None = None
    if session_root is None and IS_WINDOWS:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            raise ValidationError("Windows LOCALAPPDATA is required for private EPM sessions")
        session_root = Path(local_app_data) / "OracleEPM"
    if session_root is not None:
        candidate = Path(session_root).expanduser()
        if not candidate.is_absolute():
            raise ValidationError("Session root must be an absolute directory")
        candidate.mkdir(parents=True, exist_ok=True, mode=0o700)
        metadata = candidate.lstat()
        assert_private_directory(
            candidate,
            message="Session root must be a private same-owner directory",
        )
        root = str(candidate.resolve())
    directory = Path(
        tempfile.mkdtemp(prefix="oracle-epm-session-", dir=root)
    ).resolve()
    set_private_mode(directory, 0o700)
    assert_private_directory(directory, message="Cannot create a private EPM session directory")
    return directory


def create_ephemeral_session(
    *,
    epm_base_url: str,
    business: str | None = None,
    username: str,
    password_file: str | Path,
    session_root: str | Path | None = None,
) -> dict[str, Any]:
    """Copy credentials into a private session and build its one-entry registry."""

    base_url = normalize_epm_base_url(epm_base_url)
    normalized_business = canonical_business(business) if business is not None else None
    normalized_username = validate_username(username)
    password = load_password(password_file)
    return _create_ephemeral_session(
        base_url=base_url,
        normalized_business=normalized_business,
        normalized_username=normalized_username,
        password=password,
        session_root=session_root,
    )


def _create_ephemeral_session(
    *,
    base_url: str,
    normalized_business: str | None = None,
    normalized_username: str,
    password: str,
    session_root: str | Path | None,
    environment_name: str | None = None,
) -> dict[str, Any]:
    """Persist already validated Basic credentials without printing their values."""

    if environment_name is not None:
        environment_name = validate_environment_name(environment_name)
    metadata = {}
    if normalized_business is not None:
        metadata["business"] = canonical_business(normalized_business)
    if environment_name is not None:
        metadata["environment_name"] = environment_name
    session_directory = _private_session_directory(session_root)
    environment_id = f"session-{secrets.token_hex(16)}"
    registry_path = session_directory / "environments.json"
    session_password_path = session_directory / "password.secret"
    binding_key_path = session_directory / "binding.key"
    registry = {
        "schema_version": "1.0",
        "environments": {
            environment_id: {
                "base_url": base_url,
                **metadata,
                "auth_method": "basic",
                "username": normalized_username,
            }
        },
    }
    try:
        _write_private(
            registry_path,
            (
                json.dumps(registry, ensure_ascii=False, indent=2, sort_keys=True)
                + "\n"
            ).encode("utf-8"),
            "session registry",
        )
        _write_private(
            session_password_path,
            password.encode("utf-8"),
            "session password file",
        )
        _write_private(
            binding_key_path,
            secrets.token_urlsafe(32).encode("ascii"),
            "session binding-key file",
        )
    except Exception:
        for path in (binding_key_path, session_password_path, registry_path):
            try:
                path.unlink()
            except FileNotFoundError:
                # A failed bootstrap may not have created every session file.
                logger.debug("Private Basic session file already absent during cleanup: %s", path)
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger, "Failed to remove private Basic session file", cleanup_error, path=path
                )
        try:
            session_directory.rmdir()
        except FileNotFoundError:
            # The session directory may already have been removed.
            logger.debug(
                "Private Basic session directory already absent during cleanup: %s", session_directory
            )
        except OSError as cleanup_error:
            log_cleanup_failure(
                logger,
                "Failed to remove private Basic session directory",
                cleanup_error,
                path=session_directory,
            )
        raise
    finally:
        password = ""

    return {
        "schema_version": "1.0",
        "state": "SESSION_CREATED",
        "oracle_authentication": "not_checked",
        "request_sent": False,
        "authentication_model": "http-basic",
        "session_directory": str(session_directory),
        "environment_registry": str(registry_path),
        "password_file": str(session_password_path),
        "binding_key_file": str(binding_key_path),
        "internal_environment_id": environment_id,
        "epm_base_url": base_url,
        **metadata,
        "username": normalized_username,
        "user_environment_id_required": False,
        "password_value_printed": False,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epm_basic.py",
        description="Create a private Oracle EPM HTTP Basic session",
        allow_abbrev=False,
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    bootstrap = subcommands.add_parser(
        "bootstrap",
        help="Create one private target and credential session",
        allow_abbrev=False,
    )
    bootstrap.add_argument("--epm-base-url", required=True)
    bootstrap.add_argument("--business", help="Optional known business routing metadata")
    bootstrap.add_argument("--username", required=True)
    bootstrap.add_argument(
        "--password-file",
        required=True,
        help="Absolute private password file (0600 on POSIX; current-user NTFS ACL on Windows)",
    )
    bootstrap.add_argument(
        "--session-root",
        help="Optional absolute private directory for generated sessions",
    )
    return parser


def run(args: argparse.Namespace) -> dict[str, Any]:
    if args.command != "bootstrap":
        raise ValidationError(f"Unsupported command: {args.command}")
    return create_ephemeral_session(
        epm_base_url=args.epm_base_url,
        business=args.business,
        username=args.username,
        password_file=args.password_file,
        session_root=args.session_root,
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        sys.stdout.write(pretty_json(run(args)))
        return 0
    except EPMError as exc:
        sys.stderr.write(
            pretty_json(
                {
                    "error": type(exc).__name__,
                    "message": str(exc),
                    "exit_code": exc.exit_code,
                }
            )
        )
        return exc.exit_code
    except OSError as exc:
        sys.stderr.write(
            pretty_json(
                {
                    "error": type(exc).__name__,
                    "message": str(exc),
                    "exit_code": 2,
                }
            )
        )
        return 2
