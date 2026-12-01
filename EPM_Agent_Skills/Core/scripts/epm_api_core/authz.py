"""Core operation authorization and environment selection through shared Auth."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .business import canonical_business, effective_business
from .errors import AuthenticationError, AuthorizationError, ValidationError
from .planner import validate_base_url
from . import auth_bridge
from .auth_bridge import (
    AuthorizationResult, OAUTH_PRINCIPAL, environment_sha256, load_password, load_access_token,
    load_binding_secret, validate_username,
)

REGISTRY_MAX_BYTES = 1024 * 1024

def load_environment_registry(path: Path) -> dict[str, dict[str, Any]]:
    """Load the non-secret target and authentication-method registry."""

    try:
        payload = auth_bridge.read_regular_file(
            path,
            max_bytes=REGISTRY_MAX_BYTES,
            private=False,
            label="EPM environment registry",
        )
        document = json.loads(payload.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ValidationError("EPM environment registry must contain UTF-8 JSON") from exc
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Cannot load environment registry {path}: {exc}") from exc
    except AuthenticationError as exc:
        raise ValidationError(str(exc)) from exc
    if not isinstance(document, dict) or set(document) != {
        "schema_version",
        "environments",
    }:
        raise ValidationError("Environment registry has missing or unexpected fields")
    if document.get("schema_version") != "1.0":
        raise ValidationError("Unsupported environment registry schema")
    raw_environments = document.get("environments")
    if not isinstance(raw_environments, dict) or not raw_environments:
        raise ValidationError("Environment registry must contain an environments object")

    environments: dict[str, dict[str, Any]] = {}
    for environment_id, raw in raw_environments.items():
        if (
            not isinstance(environment_id, str)
            or not environment_id
            or not isinstance(raw, dict)
        ):
            raise ValidationError(
                f"Invalid environment registry entry: {environment_id!r}"
            )
        base_url = raw.get("base_url")
        business = raw.get("business")
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValidationError(
                f"Environment {environment_id!r} has an invalid base_url"
            )
        if "business" in raw and (not isinstance(business, str) or not business.strip()):
            raise ValidationError(
                f"Environment {environment_id!r} has an invalid business"
            )
        authentication = auth_bridge.validate_authentication_fields(raw, environment_id=environment_id)
        environments[environment_id] = {
            "base_url": validate_base_url(base_url),
            **({"business": canonical_business(business)} if "business" in raw else {}),
            **({"environment_name": raw["environment_name"]} if "environment_name" in raw else {}),
            **authentication,
        }
    return environments

def environment_business(environment: dict[str, Any], fallback: str | None = None) -> str:
    """Resolve operation scope without changing the authentication registry."""
    return effective_business(environment.get("business", fallback))

def _validate_scope(
    *,
    environment: dict[str, Any],
    business: str,
    group_id: str,
    applicable_businesses: list[str],
    catalog_sha256: str,
) -> None:
    if business != environment_business(environment, business):
        raise AuthorizationError(
            "Requested business process does not match the registered environment"
        )
    if business not in applicable_businesses:
        raise AuthorizationError(
            "The selected API group is not applicable to this business process"
        )
    if not isinstance(group_id, str) or not group_id:
        raise AuthorizationError("The selected API group is invalid")
    if (
        not isinstance(catalog_sha256, str)
        or len(catalog_sha256) != 64
        or any(character not in "0123456789abcdef" for character in catalog_sha256)
    ):
        raise AuthorizationError("The deployed EPM catalog digest is invalid")


def verify_authorization(
    *,
    environment_id: str,
    environment: dict[str, Any],
    business: str,
    group_id: str,
    applicable_businesses: list[str],
    password: str,
    binding_secret: str,
    catalog_sha256: str,
) -> AuthorizationResult:
    """Validate Core operation scope, then delegate credential binding to Auth."""
    _validate_scope(environment=environment, business=business, group_id=group_id,
                    applicable_businesses=applicable_businesses, catalog_sha256=catalog_sha256)
    return auth_bridge.bind_basic(environment_id=environment_id, environment=environment,
        binding_secret=binding_secret, catalog_sha256=catalog_sha256, password=password)


def verify_oauth_authorization(
    *,
    environment_id: str,
    environment: dict[str, Any],
    business: str,
    group_id: str,
    applicable_businesses: list[str],
    access_token: str,
    binding_secret: str,
    catalog_sha256: str,
) -> AuthorizationResult:
    """Validate Core operation scope, then delegate credential binding to Auth."""
    _validate_scope(environment=environment, business=business, group_id=group_id,
                    applicable_businesses=applicable_businesses, catalog_sha256=catalog_sha256)
    return auth_bridge.bind_oauth(environment_id=environment_id, environment=environment,
        binding_secret=binding_secret, catalog_sha256=catalog_sha256, access_token=access_token)


def verify_refresh_authorization(
    *,
    environment_id: str,
    environment: dict[str, Any],
    business: str,
    group_id: str,
    applicable_businesses: list[str],
    binding_secret: str,
    catalog_sha256: str,
    timeout: float = 60.0,
) -> AuthorizationResult:
    """Validate Core operation scope, then delegate credential binding to Auth."""
    _validate_scope(environment=environment, business=business, group_id=group_id,
                    applicable_businesses=applicable_businesses, catalog_sha256=catalog_sha256)
    return auth_bridge.bind_refresh(environment_id=environment_id, environment=environment,
        binding_secret=binding_secret, catalog_sha256=catalog_sha256, timeout=timeout)


def resolve_session(*, registry_path: Path, environment_id: str,
                    environment: dict[str, Any], business: str, group_id: str,
                    applicable_businesses: list[str], catalog_sha256: str,
                    timeout: float = 60.0) -> AuthorizationResult:
    """Authorize the selected Core operation before opening its Auth session."""
    _validate_scope(environment=environment, business=business, group_id=group_id,
                    applicable_businesses=applicable_businesses, catalog_sha256=catalog_sha256)
    return auth_bridge.resolve_session(registry_path=registry_path, environment_id=environment_id,
        environment=environment, catalog_sha256=catalog_sha256, timeout=timeout)
