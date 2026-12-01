"""Bind execution-only request secrets without storing their values in plans."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from typing import Any

from .canonical import canonical_json
from .errors import StalePlanError, ValidationError
from .redaction import is_env_reference


BINDING_SCHEMA_VERSION = "1.0"
BINDING_ALGORITHM = "HMAC-SHA256"
KEY_DOMAIN = b"oracle-epm-request-secret-binding-v1"
SECRET_NAME = re.compile(r"^EPM_API_SECRET_[A-Z0-9_]+$")
HEX_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _binding_key(binding_secret: str) -> bytes:
    if (
        not isinstance(binding_secret, str)
        or not binding_secret
        or "\r" in binding_secret
        or "\n" in binding_secret
    ):
        raise ValidationError("A valid private session key is required to bind request secrets")
    return hmac.new(
        binding_secret.encode("utf-8"),
        KEY_DOMAIN,
        hashlib.sha256,
    ).digest()


def _references(value: Any, path: str) -> list[tuple[str, str]]:
    if is_env_reference(value):
        name = value["$env"]
        if not SECRET_NAME.fullmatch(name):
            raise ValidationError(
                "Request secrets must use EPM_API_SECRET_* environment variables"
            )
        return [(path, name)]
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key in sorted(value):
            found.extend(_references(value[key], f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_references(item, f"{path}[{index}]"))
    return found


def request_secret_references(request: dict[str, Any]) -> list[tuple[str, str]]:
    """Return deterministic plan paths and names for every request secret."""

    if not isinstance(request, dict):
        raise ValidationError("Planned request must be an object")
    references = _references(request, "request")
    if len(references) != len(set(references)):
        raise ValidationError("A request secret reference path is duplicated")
    return references


def create_request_secret_bindings(
    request: dict[str, Any],
    binding_secret: str,
) -> dict[str, Any]:
    """Create session-keyed bindings while keeping secret values out of the plan."""

    key = _binding_key(binding_secret)
    entries: list[dict[str, str]] = []
    for path, name in request_secret_references(request):
        try:
            secret_value = os.environ[name]
        except KeyError as exc:
            raise ValidationError(
                f"Required request secret environment variable is missing: {name}"
            ) from exc
        digest = hmac.new(
            key,
            canonical_json(
                {
                    "path": path,
                    "variable": name,
                    "value": secret_value,
                }
            ).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        entries.append({"path": path, "variable": name, "digest": digest})
    return {
        "schema_version": BINDING_SCHEMA_VERSION,
        "algorithm": BINDING_ALGORITHM,
        "entries": entries,
    }


def validate_request_secret_bindings(
    request: dict[str, Any],
    bindings: Any,
) -> None:
    """Validate manifest shape and bind it to the request's exact references."""

    if not isinstance(bindings, dict) or set(bindings) != {
        "schema_version",
        "algorithm",
        "entries",
    }:
        raise ValidationError("Request-secret bindings have missing or unexpected fields")
    if (
        bindings.get("schema_version") != BINDING_SCHEMA_VERSION
        or bindings.get("algorithm") != BINDING_ALGORITHM
        or not isinstance(bindings.get("entries"), list)
    ):
        raise ValidationError("Request-secret bindings use an unsupported format")
    expected_references = request_secret_references(request)
    entries = bindings["entries"]
    if len(entries) != len(expected_references):
        raise ValidationError("Request-secret bindings do not match the planned request")
    for entry, (path, variable) in zip(entries, expected_references, strict=True):
        if (
            not isinstance(entry, dict)
            or set(entry) != {"path", "variable", "digest"}
            or entry.get("path") != path
            or entry.get("variable") != variable
            or not isinstance(entry.get("digest"), str)
            or not HEX_SHA256.fullmatch(entry["digest"])
        ):
            raise ValidationError("Request-secret bindings do not match the planned request")


def verify_request_secret_bindings(
    request: dict[str, Any],
    bindings: Any,
    binding_secret: str,
) -> None:
    """Fail closed when a request secret changed after planning or review."""

    validate_request_secret_bindings(request, bindings)
    try:
        current = create_request_secret_bindings(request, binding_secret)
    except ValidationError as exc:
        raise StalePlanError(
            "A plan-bound request secret is unavailable or changed; create a new plan"
        ) from exc
    for expected, actual in zip(bindings["entries"], current["entries"], strict=True):
        if not hmac.compare_digest(expected["digest"], actual["digest"]):
            raise StalePlanError(
                "A plan-bound request secret changed; create a new plan and dry run"
            )
