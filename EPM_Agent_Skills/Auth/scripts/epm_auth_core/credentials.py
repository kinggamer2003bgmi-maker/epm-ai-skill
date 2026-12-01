"""Credential validation, private loading, headers, and request-plan bindings."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .support import (
    AuthenticationError, ValidationError, canonical_business, canonical_json, sha256_json,
    assert_private_regular_file, is_safe_nonsecret_file,
)

PASSWORD_MAX_BYTES = 64 * 1024

ACCESS_TOKEN_MAX_BYTES = 64 * 1024

BINDING_KEY_MAX_BYTES = 1024

REGISTRY_MAX_BYTES = 1024 * 1024

ENVIRONMENT_FIELDS = {"base_url", "auth_method", "username"}

OPTIONAL_ENVIRONMENT_FIELDS = {"business", "environment_name"}

BINDING_KEY = re.compile(r"^[A-Za-z0-9_-]{32,256}$")

BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*", re.ASCII)

OAUTH_PRINCIPAL = "represented by the bound OAuth 2 access token"

@dataclass(frozen=True)
class AuthorizationResult:
    """In-memory Authorization header plus non-secret plan bindings."""

    subject: str
    authorization_header: str = field(repr=False)
    binding_secret: str = field(repr=False)
    context: dict[str, Any]
    header_provider: Callable[[], str] | None = field(default=None, repr=False, compare=False)
    transport_header_provider: Callable[..., str] | None = field(default=None, repr=False, compare=False)

def _read_regular_file(
    path: Path,
    *,
    max_bytes: int,
    private: bool,
    label: str,
) -> bytes:
    """Read a bounded, same-owner regular file without following symlinks."""

    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise AuthenticationError(f"Cannot open {label}: {exc}") from exc
    try:
        metadata = os.fstat(descriptor)
        if private:
            assert_private_regular_file(metadata, label=label)
        elif not stat.S_ISREG(metadata.st_mode):
            raise AuthenticationError(f"{label} must be a regular file")
        if not private and not is_safe_nonsecret_file(metadata):
            raise AuthenticationError(f"{label} must not be group- or world-writable")
        if metadata.st_size <= 0 or metadata.st_size > max_bytes:
            raise AuthenticationError(f"{label} has an invalid size")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            payload = handle.read(max_bytes + 1)
        if not payload or len(payload) > max_bytes:
            raise AuthenticationError(f"{label} has an invalid size")
        return payload
    finally:
        os.close(descriptor)

def _absolute_file(path: str | Path, label: str) -> Path:
    if not str(path).strip():
        raise AuthenticationError(f"{label} path must not be empty")
    resolved = Path(path).expanduser()
    if not resolved.is_absolute():
        raise AuthenticationError(f"{label} path must be absolute")
    return resolved

def validate_username(value: str) -> str:
    """Validate the exact Oracle username used in the Basic credential pair."""

    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value.encode("utf-8")) > 4096
        or ":" in value
        or any(ord(character) < 0x20 or ord(character) == 0x7F for character in value)
    ):
        raise ValidationError(
            "Oracle EPM username must be non-empty, trimmed, single-line, and contain no colon"
        )
    return value

def validate_environment_name(value: str) -> str:
    """Accept a display label without deriving any business routing metadata."""
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value.encode("utf-8")) > 4096
        or any(ord(character) < 0x20 or ord(character) == 0x7F for character in value)
    ):
        raise ValidationError("EPM environment name must be non-empty, trimmed, and single-line")
    return value

def _one_line_secret(
    payload: bytes, label: str, *, strip_trailing_whitespace: bool = False
) -> str:
    try:
        value = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AuthenticationError(f"{label} must contain UTF-8 text") from exc
    if strip_trailing_whitespace:
        value = value.rstrip()
    elif value.endswith("\r\n"):
        value = value[:-2]
    elif value.endswith("\n"):
        value = value[:-1]
    if not value or "\r" in value or "\n" in value or "\x00" in value:
        raise AuthenticationError(f"{label} must contain exactly one non-empty line")
    return value

def load_password(password_file: str | Path) -> str:
    """Load a password, ignoring trailing whitespace in its private source file."""

    path = _absolute_file(password_file, "EPM password file")
    return _one_line_secret(
        _read_regular_file(
            path,
            max_bytes=PASSWORD_MAX_BYTES,
            private=True,
            label="EPM password file",
        ),
        "EPM password file",
        strip_trailing_whitespace=True,
    )

def load_access_token(access_token_file: str | Path) -> str:
    """Read a raw bearer token, allowing one final LF or CRLF from a text editor."""

    path = _absolute_file(access_token_file, "EPM access-token file")
    token = _one_line_secret(
        _read_regular_file(
            path,
            max_bytes=ACCESS_TOKEN_MAX_BYTES,
            private=True,
            label="EPM access-token file",
        ),
        "EPM access-token file",
    )
    if not BEARER_TOKEN.fullmatch(token):
        raise AuthenticationError(
            "EPM access-token file must contain one raw bearer token, without a Bearer prefix or JSON"
        )
    return token

def load_binding_secret(binding_key_file: str | Path) -> str:
    """Load the random session key used only for local plan binding."""

    path = _absolute_file(binding_key_file, "EPM binding-key file")
    value = _one_line_secret(
        _read_regular_file(
            path,
            max_bytes=BINDING_KEY_MAX_BYTES,
            private=True,
            label="EPM binding-key file",
        ),
        "EPM binding-key file",
    )
    if not BINDING_KEY.fullmatch(value):
        raise AuthenticationError("EPM binding-key file has an invalid value")
    return value

def environment_sha256(
    environment_id: str,
    environment: dict[str, Any],
) -> str:
    return sha256_json(
        {
            "environment_id": environment_id,
            "environment": environment,
        }
    )

def _basic_header(username: str, password: str) -> str:
    encoded = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode(
        "ascii"
    )
    return f"Basic {encoded}"

def _credential_binding(
    *,
    environment_id: str,
    environment: dict[str, Any],
    username: str,
    password: str,
    binding_secret: str,
) -> str:
    payload = canonical_json(
        {
            "environment_id": environment_id,
            "environment_sha256": environment_sha256(environment_id, environment),
            "username": username,
            "password": password,
        }
    ).encode("utf-8")
    return hmac.new(binding_secret.encode("ascii"), payload, hashlib.sha256).hexdigest()

def bind_basic(
    *,
    environment_id: str,
    environment: dict[str, Any],
    password: str,
    binding_secret: str,
    catalog_sha256: str,
) -> AuthorizationResult:
    """Validate Basic inputs and bind them to one reviewed request plan."""

    validate_binding_secret(binding_secret)
    if environment.get("auth_method") != "basic":
        raise AuthenticationError("The EPM session is not bound to Basic authentication")
    username = validate_username(environment["username"])
    if (
        not isinstance(password, str)
        or not password
        or "\r" in password
        or "\n" in password
        or "\x00" in password
    ):
        raise AuthenticationError("Oracle EPM password is invalid")
    context = {
        "schema_version": "1.0",
        "model": "oracle-epm-basic",
        "environment_id": environment_id,
        "base_url": environment["base_url"],
        "environment_sha256": environment_sha256(environment_id, environment),
        "catalog_sha256": catalog_sha256,
        "oracle_username": username,
        "credential_binding": _credential_binding(
            environment_id=environment_id,
            environment=environment,
            username=username,
            password=password,
            binding_secret=binding_secret,
        ),
    }
    return AuthorizationResult(
        subject=username,
        authorization_header=_basic_header(username, password),
        binding_secret=binding_secret,
        context=context,
    )

def bind_oauth(
    *,
    environment_id: str,
    environment: dict[str, Any],
    access_token: str,
    binding_secret: str,
    catalog_sha256: str,
) -> AuthorizationResult:
    """Bind the supplied access token; Oracle verifies its identity and permissions."""

    validate_binding_secret(binding_secret)
    if environment.get("auth_method") != "oauth2" or "username" in environment:
        raise AuthenticationError("The EPM session is not bound to OAuth 2 authentication")
    if not isinstance(access_token, str) or not BEARER_TOKEN.fullmatch(access_token):
        raise AuthenticationError("Oracle EPM OAuth 2 access token is invalid")
    payload = canonical_json(
        {
            "auth_method": "oauth2",
            "environment_id": environment_id,
            "environment_sha256": environment_sha256(environment_id, environment),
            "access_token": access_token,
        }
    ).encode("utf-8")
    context = {
        "schema_version": "1.0",
        "model": "oracle-epm-oauth2-access-token",
        "auth_method": "oauth2",
        "environment_id": environment_id,
        "base_url": environment["base_url"],
        "environment_sha256": environment_sha256(environment_id, environment),
        "catalog_sha256": catalog_sha256,
        "oracle_principal": OAUTH_PRINCIPAL,
        "credential_binding": hmac.new(
            binding_secret.encode("ascii"), payload, hashlib.sha256
        ).hexdigest(),
    }
    return AuthorizationResult(
        subject="oauth2-access-token",
        authorization_header=f"Bearer {access_token}",
        binding_secret=binding_secret,
        context=context,
    )

def bind_refresh(
    *,
    environment_id: str,
    environment: dict[str, Any],
    binding_secret: str,
    catalog_sha256: str,
    timeout: float = 60.0,
    transport_factory: Callable[..., Any] | None = None,
) -> AuthorizationResult:
    """Bind plans to a validated refresh lineage and defer token exchange until send."""
    from .oauth_refresh import get_access_token, validate_refresh_state

    validate_binding_secret(binding_secret)
    if environment.get("auth_method") != "oauth2" or environment.get("grant_type") != "refresh_token":
        raise AuthenticationError("The EPM session is not bound to refresh-token authentication")
    refresh_args = {
        "epm_base_url": environment["base_url"],
        "client_id": environment["client_id"],
        "refresh_token_file": environment["refresh_token_file"],
        "credential_id": environment["credential_id"],
    }
    validate_refresh_state(**refresh_args)
    digest = environment_sha256(environment_id, environment)
    payload = canonical_json({"environment_id": environment_id, "environment_sha256": digest}).encode("utf-8")
    context = {
        "schema_version": "1.0",
        "model": "oracle-epm-oauth2-refresh-token",
        "auth_method": "oauth2",
        "environment_id": environment_id,
        "base_url": environment["base_url"],
        "environment_sha256": digest,
        "catalog_sha256": catalog_sha256,
        "oracle_principal": OAUTH_PRINCIPAL,
        "credential_binding": hmac.new(binding_secret.encode("ascii"), payload, hashlib.sha256).hexdigest(),
    }
    def resolve_header(*, trusted_proxy: Any = None, use_curl_transport: bool = False) -> str:
        transport_args = {}
        if trusted_proxy is not None or use_curl_transport:
            transport_args = {
                "trusted_proxy": trusted_proxy,
                "use_curl_transport": use_curl_transport,
            }
        return "Bearer " + get_access_token(**refresh_args, timeout=timeout, transport_factory=transport_factory, **transport_args)

    return AuthorizationResult(
        subject="oauth2-refresh-token", authorization_header="", binding_secret=binding_secret,
        context=context, header_provider=resolve_header,
        transport_header_provider=resolve_header,
    )

def validate_binding_secret(binding_secret: str) -> None:
    if not isinstance(binding_secret, str) or not BINDING_KEY.fullmatch(binding_secret):
        raise AuthenticationError("EPM session binding key is invalid")


def validate_header(method: str, authorization_header: str | None = None) -> str:
    """Accept only a credential header produced by a validated Auth provider."""
    prefix = {"basic": "Basic ", "oauth2": "Bearer "}.get(method)
    if (prefix is not None and isinstance(authorization_header, str)
            and authorization_header.startswith(prefix)
            and BEARER_TOKEN.fullmatch(authorization_header[len(prefix):])):
        return authorization_header
    raise AuthenticationError("A validated Oracle EPM Basic or OAuth 2 credential is required")


def validate_authentication_fields(raw: dict[str, Any], *, environment_id: str) -> dict[str, Any]:
    """Validate the auth portion of one registry record without owning its target."""
    auth_method = raw.get("auth_method")
    username = raw.get("username")
    if auth_method not in ("basic", "oauth2"):
        raise ValidationError(f"Environment {environment_id!r} must use auth_method 'basic' or 'oauth2'")
    expected_fields = ENVIRONMENT_FIELDS if auth_method == "basic" else ENVIRONMENT_FIELDS - {"username"}
    refresh_mode = auth_method == "oauth2" and raw.get("grant_type") == "refresh_token"
    if refresh_mode:
        expected_fields = expected_fields | {"grant_type", "client_id", "credential_id", "refresh_token_file"}
    if not expected_fields <= set(raw) or set(raw) - expected_fields - OPTIONAL_ENVIRONMENT_FIELDS:
        raise ValidationError(f"Environment {environment_id!r} has invalid fields for {auth_method} authentication")
    if "business" in raw and (
        not isinstance(raw["business"], str)
        or canonical_business(raw["business"]) != raw["business"]
    ):
        raise ValidationError(f"Environment {environment_id!r} has invalid business metadata")
    if "environment_name" in raw:
        validate_environment_name(raw["environment_name"])
    result = {"auth_method": auth_method}
    if auth_method == "basic":
        if not isinstance(username, str):
            raise ValidationError(f"Environment {environment_id!r} has an invalid username")
        result["username"] = validate_username(username)
    elif refresh_mode:
        from .oauth_refresh import validate_client_id
        client_id = validate_client_id(raw["client_id"])
        credential_id = raw["credential_id"]
        if not isinstance(credential_id, str) or not re.fullmatch(r"[0-9a-f]{32}", credential_id):
            raise ValidationError("Invalid refresh credential identity")
        refresh_file = raw["refresh_token_file"]
        if not isinstance(refresh_file, str) or not refresh_file.strip() or not Path(refresh_file).is_absolute():
            raise ValidationError("Refresh-token file path must be absolute")
        result.update(grant_type="refresh_token", client_id=client_id,
                      credential_id=credential_id, refresh_token_file=refresh_file)
    return result
