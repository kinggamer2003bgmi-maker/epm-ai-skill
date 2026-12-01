"""Infer the authentication method and bootstrap one private Oracle EPM session."""

from __future__ import annotations

import argparse
import json
import logging
import secrets
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Any

from .credentials import ACCESS_TOKEN_MAX_BYTES, PASSWORD_MAX_BYTES, load_access_token, validate_username
from .basic_session import (
    _private_session_directory,
    _write_private,
    create_ephemeral_session as create_basic_session,
    normalize_epm_base_url,
)
from .support import canonical_business
from .support import pretty_json
from .credential_attachment import discard_attachment_session, private_attachment
from .support import log_cleanup_failure
from .support import EPMError, ValidationError


logger = logging.getLogger(__name__)


def create_oauth_session(
    *,
    epm_base_url: str,
    business: str | None = None,
    access_token_file: str | Path,
    session_root: str | Path | None = None,
) -> dict[str, Any]:
    """Copy a supplied access token; no token acquisition or network call is needed."""

    base_url = normalize_epm_base_url(epm_base_url)
    business_metadata = {"business": canonical_business(business)} if business is not None else {}
    access_token = load_access_token(access_token_file)
    directory = _private_session_directory(session_root)
    environment_id = f"session-{secrets.token_hex(16)}"
    registry_path = directory / "environments.json"
    token_path = directory / "access-token.secret"
    key_path = directory / "binding.key"
    registry = {
        "schema_version": "1.0",
        "environments": {
            environment_id: {
                "base_url": base_url,
                **business_metadata,
                "auth_method": "oauth2",
            }
        },
    }
    try:
        _write_private(
            registry_path,
            (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode("utf-8"),
            "session registry",
        )
        _write_private(token_path, access_token.encode("ascii"), "session access-token file")
        _write_private(key_path, secrets.token_urlsafe(32).encode("ascii"), "session binding-key file")
    except Exception:
        for path in (key_path, token_path, registry_path):
            try:
                path.unlink()
            except FileNotFoundError:
                # A failed bootstrap may not have created every session file.
                logger.debug("Private OAuth session file already absent during cleanup: %s", path)
            except OSError as cleanup_error:
                log_cleanup_failure(
                    logger, "Failed to remove private OAuth session file", cleanup_error, path=path
                )
        try:
            directory.rmdir()
        except FileNotFoundError:
            # The session directory may already have been removed.
            logger.debug("Private OAuth session directory already absent during cleanup: %s", directory)
        except OSError as cleanup_error:
            log_cleanup_failure(
                logger, "Failed to remove private OAuth session directory", cleanup_error, path=directory
            )
        raise
    return {
        "schema_version": "1.0",
        "state": "SESSION_CREATED",
        "oracle_authentication": "not_checked",
        "request_sent": False,
        "authentication_model": "oauth2-access-token",
        "session_directory": str(directory),
        "environment_registry": str(registry_path),
        "access_token_file": str(token_path),
        "binding_key_file": str(key_path),
        "internal_environment_id": environment_id,
        "epm_base_url": base_url,
        **business_metadata,
        "user_environment_id_required": False,
        "access_token_value_printed": False,
    }


def create_refresh_session(
    *,
    epm_base_url: str,
    business: str | None = None,
    client_id: str,
    refresh_token_file: str | Path,
    session_root: str | Path | None = None,
    copy_source: bool = False,
) -> dict[str, Any]:
    """Prepare durable refresh credentials locally; exchange only before live requests."""
    from .oauth_refresh import initialize_refresh_state, load_refresh_token, validate_client_id

    base_url = normalize_epm_base_url(epm_base_url)
    business_metadata = {"business": canonical_business(business)} if business is not None else {}
    client_id = validate_client_id(client_id)
    token = load_refresh_token(refresh_token_file)
    source = Path(refresh_token_file).expanduser()
    source = source.parent.resolve() / source.name
    directory = _private_session_directory(session_root)
    environment_id = f"session-{secrets.token_hex(16)}"
    registry_path = directory / "environments.json"
    key_path = directory / "binding.key"
    try:
        if copy_source:
            source = directory / "refresh-token.secret"
            _write_private(source, token.encode("ascii"), "session refresh-token file")
        token = ""
        credential_id = initialize_refresh_state(
            epm_base_url=base_url, client_id=client_id, refresh_token_file=source,
        )
        registry = {
            "schema_version": "1.0",
            "environments": {
                environment_id: {
                    "base_url": base_url,
                    **business_metadata,
                    "auth_method": "oauth2",
                    "grant_type": "refresh_token",
                    "client_id": client_id,
                    "credential_id": credential_id,
                    "refresh_token_file": str(source),
                },
            },
        }
        _write_private(registry_path, (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode(), "session registry")
        _write_private(key_path, secrets.token_urlsafe(32).encode("ascii"), "session binding-key file")
    except BaseException:
        # No exchange occurs here, so an unpublished attachment copy is safe to discard.
        discard_attachment_session(directory, credential_name="refresh-token.secret")
        raise
    return {
        "schema_version": "1.0",
        "state": "SESSION_CREATED",
        "oracle_authentication": "not_checked",
        "request_sent": False,
        "authentication_model": "oauth2-refresh-token",
        "session_directory": str(directory),
        "environment_registry": str(registry_path),
        "refresh_token_file": str(source),
        "binding_key_file": str(key_path),
        "internal_environment_id": environment_id,
        "epm_base_url": base_url,
        **business_metadata,
        "client_id": client_id,
        "user_environment_id_required": False,
        "refresh_token_value_printed": False,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epm_auth.py",
        description="Create a private Oracle EPM Basic or OAuth 2 session",
        allow_abbrev=False,
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    bootstrap = subcommands.add_parser("bootstrap", allow_abbrev=False)
    target = bootstrap.add_mutually_exclusive_group(required=True)
    target.add_argument("--epm-base-url")
    target.add_argument(
        "--basic-config-file",
        help="Absolute private Basic Auth file with environment URL, environment name, username, and password",
    )
    target.add_argument(
        "--basic-config-attachment",
        help="Exact runtime path of the selected four-field Basic Auth upload; privately import before validation",
    )
    bootstrap.add_argument(
        "--business",
        help="Optional known routing metadata; do not request an app type from the user",
    )
    bootstrap.add_argument(
        "--environment-name",
        help="Select one environment by its exact name in a Basic Auth configuration file",
    )
    bootstrap.add_argument(
        "--auth-method", choices=("basic", "oauth2"),
        help="Optional; inferred from the credential-file arguments",
    )
    bootstrap.add_argument("--username")
    bootstrap.add_argument(
        "--credential-file",
        help="Absolute private file: password with --username, refresh token with --client-id, access token otherwise",
    )
    bootstrap.add_argument(
        "--credential-attachment",
        help="Exact runtime path of an explicitly selected credential upload or file annotation; privately import before validation",
    )
    bootstrap.add_argument("--password-file", help="Absolute private password-file path")
    bootstrap.add_argument(
        "--access-token-file", "--token-file", dest="access_token_file",
        help="Absolute private file containing the raw OAuth access token",
    )
    bootstrap.add_argument(
        "--refresh-token-file",
        help="Absolute writable private refresh-token file; rotated tokens are saved here",
    )
    bootstrap.add_argument(
        "--client-id", help="OAuth client ID supplied in chat; selects refresh-token authentication",
    )
    bootstrap.add_argument("--session-root", help="Optional absolute private session directory")
    inspect = subcommands.add_parser(
        "inspect-basic-config", allow_abbrev=False,
        help="Validate a four-field Basic Auth file and return only non-secret metadata",
    )
    inspect_source = inspect.add_mutually_exclusive_group(required=True)
    inspect_source.add_argument("--basic-config-file", help="Absolute private Basic Auth configuration file")
    inspect_source.add_argument("--basic-config-attachment", help="Exact runtime path of the selected Basic Auth upload")
    inspect.add_argument("--session-root", help="Optional absolute private directory for temporary import")
    login = subcommands.add_parser("login", allow_abbrev=False,
                                   help="Start federated SSO using Oracle Device Authorization")
    login.add_argument("--epm-base-url", required=True)
    login.add_argument("--business", help="Optional known business routing metadata")
    login.add_argument("--client-id", required=True)
    login.add_argument("--scope", required=True,
                       help="One EPM resource scope and offline_access separated by a space")
    login.add_argument("--idcs-origin", help="Exact trusted Oracle IDCS HTTPS origin; otherwise discover from EPM")
    login.add_argument("--session-root", required=True,
                       help="Absolute persistent private directory for saved refresh credentials and sessions")
    login.add_argument("--use-runtime-proxy", action="store_true",
                       help="Explicitly use this runtime's configured HTTPS proxy with verified TLS")
    poll = subcommands.add_parser("login-poll", allow_abbrev=False,
                                  help="Poll one pending device authorization within a bounded window")
    poll.add_argument("--transaction-directory", required=True)
    poll.add_argument("--max-wait", type=float, default=50.0,
                      help="Maximum polling window in seconds, from 0 to 55")
    poll.add_argument("--use-runtime-proxy", action="store_true",
                      help="Continue the same explicitly selected runtime proxy route")
    recover = subcommands.add_parser("recover-login", allow_abbrev=False,
                                     help="Publish privately journaled issued tokens without a network request")
    recover.add_argument("--transaction-directory", required=True)
    return parser


def run(args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "inspect-basic-config":
        from .basic_config import inspect_basic_config

        return inspect_basic_config(
            config_file=args.basic_config_attachment if args.basic_config_attachment is not None else args.basic_config_file,
            attachment=args.basic_config_attachment is not None,
            session_root=args.session_root,
        )
    if args.command in {"login", "login-poll", "recover-login"}:
        from .oauth_device import (
            begin_device_login, poll_device_login, recover_device_login, device_login_transport_context,
        )
        if args.command == "recover-login":
            return recover_device_login(args.transaction_directory)
        route = "runtime_proxy" if args.use_runtime_proxy else "direct"
        transport = None
        if args.use_runtime_proxy:
            from .cli_transport import runtime_oauth_transport_factory
            epm_origin = args.epm_base_url if args.command == "login" else device_login_transport_context(
                args.transaction_directory)["epm_base_url"]
            transport = runtime_oauth_transport_factory(epm_origin)
        if args.command == "login":
            return begin_device_login(
                epm_base_url=args.epm_base_url, business=args.business, client_id=args.client_id,
                idcs_origin=args.idcs_origin, scope=args.scope, session_root=args.session_root,
                transport_factory=transport, transport_mode=route,
            )
        return poll_device_login(args.transaction_directory, max_wait=args.max_wait,
                                  transport_factory=transport, transport_mode=route)
    if args.command != "bootstrap":
        raise ValidationError(f"Unsupported command: {args.command}")
    config_file = getattr(args, "basic_config_file", None)
    config_attachment = getattr(args, "basic_config_attachment", None)
    if config_file is not None or config_attachment is not None:
        from .basic_config import create_basic_config_session

        if (
            (config_file is not None and config_attachment is not None)
            or args.auth_method not in (None, "basic")
            or any(getattr(args, name, None) is not None for name in (
                "epm_base_url", "username", "credential_file", "credential_attachment",
                "password_file", "access_token_file", "refresh_token_file", "client_id",
            ))
        ):
            raise ValidationError("Basic Auth configuration cannot be combined with other target or credential arguments")
        return create_basic_config_session(
            config_file=config_attachment if config_attachment is not None else config_file,
            business=args.business,
            environment_name=getattr(args, "environment_name", None),
            attachment=config_attachment is not None,
            session_root=args.session_root,
        )
    if getattr(args, "environment_name", None) is not None:
        raise ValidationError("--environment-name requires a Basic Auth configuration file")
    has_credential = args.credential_file is not None
    attachment = getattr(args, "credential_attachment", None)
    has_attachment = attachment is not None
    has_password = args.password_file is not None
    has_token = args.access_token_file is not None
    refresh_file = getattr(args, "refresh_token_file", None)
    client_id = getattr(args, "client_id", None)
    has_refresh = refresh_file is not None
    refresh_mode = has_refresh or client_id is not None
    if sum((has_credential, has_attachment, has_password, has_token, has_refresh)) != 1:
        raise ValidationError(
            "Provide exactly one of --credential-file, --credential-attachment, "
            "--password-file, --access-token-file, or --refresh-token-file"
        )
    # Filenames and token/password character sets cannot establish credential type.
    # A generic file without a username is an OAuth candidate; the private token
    # loader checks its contents before creating a session. Oracle checks validity.
    method = args.auth_method or (
        "basic" if has_password or args.username is not None else "oauth2"
    )
    generic_file = attachment if has_attachment else args.credential_file
    if refresh_mode:
        from .oauth_refresh import validate_client_id

        if method != "oauth2" or has_password or has_token or args.username is not None:
            raise ValidationError("Refresh-token authentication requires OAuth 2 without username, password, or access-token file")
        if client_id is None:
            raise ValidationError("Refresh-token authentication requires --client-id")
        validate_client_id(client_id)
    if method == "basic":
        source = generic_file if has_credential or has_attachment else args.password_file
        if has_token or not args.username or not source:
            raise ValidationError(
                "Basic authentication requires --username and a credential file or attachment"
            )
        validate_username(args.username)
        max_bytes = PASSWORD_MAX_BYTES
    elif method == "oauth2":
        source = generic_file if has_credential or has_attachment else (
            refresh_file if has_refresh else args.access_token_file
        )
        if has_password or args.username is not None or not source:
            raise ValidationError(
                "OAuth 2 requires a credential file or attachment without username or password"
            )
        max_bytes = ACCESS_TOKEN_MAX_BYTES
    else:
        raise ValidationError("Unsupported authentication method")
    common = {
        "epm_base_url": normalize_epm_base_url(args.epm_base_url),
        "business": canonical_business(args.business) if args.business is not None else None,
        "session_root": args.session_root,
    }
    # Only the explicit attachment option admits platform-owned runtime files.
    # Both paths subsequently use exactly the same private credential validators.
    credential = (
        private_attachment(source, max_bytes=max_bytes, session_root=args.session_root)
        if has_attachment else nullcontext(source)
    )
    session = None
    try:
        with credential as private_source:
            if method == "basic":
                session = create_basic_session(**common, username=args.username, password_file=private_source)
            elif refresh_mode:
                session = create_refresh_session(
                    **common, client_id=client_id, refresh_token_file=private_source,
                    copy_source=has_attachment,
                )
            else:
                session = create_oauth_session(**common, access_token_file=private_source)
    except BaseException:
        if has_attachment and session is not None:
            discard_attachment_session(
                Path(session["session_directory"]),
                credential_name=("password.secret" if method == "basic" else
                                 "refresh-token.secret" if refresh_mode else "access-token.secret"),
            )
        raise
    return session


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        sys.stdout.write(pretty_json(run(args)))
        return 0
    except KeyboardInterrupt:
        sys.stderr.write(pretty_json({"error": "LoginInterrupted", "message": "Device SSO interrupted; retain its private transaction before continuing", "exit_code": 2}))
        return 2
    except (EPMError, OSError) as exc:
        code = exc.exit_code if isinstance(exc, EPMError) else 2
        sys.stderr.write(pretty_json({
            "error": type(exc).__name__, "message": str(exc), "exit_code": code,
        }))
        return code
