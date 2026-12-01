"""Public private-session interface consumed by EPM domain skills.

Domain skills validate their own operation scope before resolving credentials.
Only the returned in-memory result contains credential material; never render it.
"""
from __future__ import annotations

import re
import stat
from pathlib import Path
from typing import Any, Callable

from .credentials import (
    AuthorizationResult, bind_basic, bind_oauth, bind_refresh,
    load_access_token, load_binding_secret, load_password,
)
from .support import ValidationError, assert_private_directory, is_private_same_owner

SESSION_ENVIRONMENT_ID = re.compile(r"^session-[0-9a-f]{32}$")

def session_credential_files(
    registry_path: str | Path,
    environment_id: str,
    environment: dict[str, Any],
) -> tuple[Path, Path]:
    """Resolve the two fixed private credential files for a generated session."""

    if not SESSION_ENVIRONMENT_ID.fullmatch(environment_id):
        raise ValidationError(
            "Live EPM calls require a private session created by "
            "Auth/scripts/epm_auth.py bootstrap"
        )

    registry_input = Path(registry_path).expanduser()
    if not registry_input.is_absolute():
        raise ValidationError("Session registry path must be absolute")
    try:
        registry_metadata = registry_input.lstat()
        registry_path = registry_input.resolve()
        parent_metadata = registry_path.parent.lstat()
    except OSError as exc:
        raise ValidationError(
            "Generated EPM session registry layout is unavailable"
        ) from exc
    if (
        stat.S_ISLNK(registry_metadata.st_mode)
        or not stat.S_ISREG(registry_metadata.st_mode)
        or not is_private_same_owner(registry_metadata)
        or registry_path.name != "environments.json"
        or not registry_path.parent.name.startswith("oracle-epm-session-")
    ):
        raise ValidationError("Generated EPM session registry layout is not private")
    assert_private_directory(
        registry_path.parent,
        message="Generated EPM session registry layout is not private",
    )

    credential_name = {
        "basic": "password.secret",
        "oauth2": "access-token.secret",
    }.get(environment.get("auth_method"))
    if credential_name is None:
        raise ValidationError("Generated EPM session authentication binding is invalid")

    credential_path = registry_path.parent / credential_name
    if environment.get("grant_type") == "refresh_token":
        credential_path = Path(environment["refresh_token_file"])

    return (
        credential_path,
        registry_path.parent / "binding.key",
    )

def resolve_session(*, registry_path: str | Path, environment_id: str,
                    environment: dict[str, Any], catalog_sha256: str,
                    timeout: float = 60.0,
                    transport_factory: Callable[..., Any] | None = None) -> AuthorizationResult:
    """Load a generated private session and return bound authentication material.

    Refresh exchange is deferred until the returned header provider is called.
    `transport_factory` is injected by a domain bridge and never persisted.
    """
    credential_file, binding_file = session_credential_files(registry_path, environment_id, environment)
    common = dict(environment_id=environment_id, environment=environment,
                  binding_secret=load_binding_secret(binding_file), catalog_sha256=catalog_sha256)
    if environment.get("grant_type") == "refresh_token":
        return bind_refresh(**common, timeout=timeout, transport_factory=transport_factory)
    if environment["auth_method"] == "oauth2":
        return bind_oauth(**common, access_token=load_access_token(credential_file))
    return bind_basic(**common, password=load_password(credential_file))
