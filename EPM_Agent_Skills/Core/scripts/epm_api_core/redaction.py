"""Secret-reference validation, materialization, and safe rendering."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from .errors import AuthenticationError, ValidationError


SECRET_KEY = re.compile(
    r"(^|[_-])(password|passwd|pwd|fpwd|passphrase|secret|token|authorization|credential|private[_-]?key|"
    r"access[_-]?key|api[_-]?key|auth[_-]?key)($|[_-])",
    re.IGNORECASE,
)
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
REQUEST_SECRET_ENV_PREFIX = "EPM_API_SECRET_"


def _secret_like(key: str) -> bool:
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key).lower().replace("-", "_")
    if normalized.endswith(
        (
            "token_url",
            "token_expires_at",
            "token_expiry",
            "token_type",
            "token_hash",
            "credential_binding",
            "secret_name",
            "password_policy",
        )
    ):
        return False
    if normalized == "key":
        return True
    return bool(SECRET_KEY.search(normalized))


def is_env_reference(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {"$env"} and isinstance(value["$env"], str)


def _validate_request_secret_name(name: str, path: str) -> None:
    if not ENV_NAME.fullmatch(name):
        raise ValidationError(f"Invalid environment-variable reference at {path}")
    if not name.startswith(REQUEST_SECRET_ENV_PREFIX):
        raise ValidationError(
            f"Request secret references must use the {REQUEST_SECRET_ENV_PREFIX} "
            f"namespace; reserved runtime credentials are blocked at {path}"
        )


def validate_secret_references(
    value: Any,
    path: str = "request",
    key_hint: str = "",
    schema_secret_paths: frozenset[str] | set[str] | None = None,
) -> None:
    schema_secret_paths = schema_secret_paths or frozenset()
    if isinstance(value, dict):
        if is_env_reference(value):
            _validate_request_secret_name(value["$env"], path)
            if (not key_hint or not _secret_like(key_hint)) and path not in schema_secret_paths:
                raise ValidationError(
                    f"Environment-variable references are allowed only for secret fields; {path} is plan-bound data"
                )
            return
        for key, item in value.items():
            child = f"{path}.{key}"
            # These protected registry fields identify the refresh lineage
            # and authoritative file, never a secret value. Keep the
            # exception scoped to session context, not request/body fields.
            if child == "context.environment_binding.credential_id":
                if not isinstance(item, str) or not re.fullmatch(r"[0-9a-f]{32}", item):
                    raise ValidationError("Invalid refresh credential identity in plan context")
                continue
            if child == "context.environment_binding.refresh_token_file":
                if (not isinstance(item, str) or not Path(item).is_absolute()
                        or any(ord(char) < 0x20 for char in item)):
                    raise ValidationError("Invalid refresh credential path in plan context")
                continue
            if (_secret_like(str(key)) or child in schema_secret_paths) and not is_env_reference(item):
                raise ValidationError(
                    f"Secret-like field {child} must use {{\"$env\": \"VARIABLE_NAME\"}}; "
                    "literal secrets are not allowed in plans"
                )
            validate_secret_references(
                item,
                child,
                str(key),
                schema_secret_paths,
            )
    elif isinstance(value, list):
        for index, item in enumerate(value):
            validate_secret_references(
                item,
                f"{path}[{index}]",
                key_hint,
                schema_secret_paths,
            )


def materialize_env(value: Any) -> Any:
    if is_env_reference(value):
        name = value["$env"]
        _validate_request_secret_name(name, "request")
        if name not in os.environ:
            raise AuthenticationError(f"Required environment variable is not set: {name}")
        return os.environ[name]
    if isinstance(value, dict):
        return {key: materialize_env(item) for key, item in value.items()}
    if isinstance(value, list):
        return [materialize_env(item) for item in value]
    return value


def redact(value: Any, key_hint: str = "") -> Any:
    if is_env_reference(value):
        return {"$env": value["$env"], "$value": "<resolved only at execution>"}
    if key_hint and _secret_like(key_hint):
        return "<redacted>"
    if isinstance(value, dict):
        return {key: redact(item, str(key)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
