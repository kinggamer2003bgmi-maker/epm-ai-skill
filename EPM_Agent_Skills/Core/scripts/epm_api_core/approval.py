"""Create and validate session-bound approvals for Oracle EPM state changes."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from .canonical import canonical_json
from .authz import OAUTH_PRINCIPAL
from .errors import PermissionRequired, StalePlanError, ValidationError
from .planner import create_dry_run_preview, validate_plan
from .registry import Registry


APPROVAL_SCHEMA_VERSION = "2.0"
APPROVAL_REQUEST_TYPE = "oracle-epm-state-change-approval"
APPROVAL_REQUEST_ID_PREFIX = "epm-approve-"
APPROVAL_BINDING_SCHEMA_VERSION = "2.0"
APPROVAL_BINDING_ALGORITHM = "hmac-sha256"
APPROVAL_BINDING_DOMAIN = b"oracle-epm-approval-v2\0"
APPROVAL_LIFETIME = timedelta(minutes=30)
APPROVAL_MAX_FUTURE_SKEW = timedelta(minutes=5)

APPROVAL_REQUEST_ID = re.compile(r"^epm-approve-[0-9a-f]{32}$")
SHA256_DIGEST = re.compile(r"^[0-9a-f]{64}$")
PLAN_ID = re.compile(r"^epm-[0-9a-f]{32}$")

APPROVAL_REQUEST_FIELDS = frozenset(
    {
        "schema_version",
        "request_type",
        "approval_request_id",
        "description",
        "created_at",
        "expires_at",
        "plan_id",
        "plan_sha256",
        "registry_hash",
        "base_url",
        "business",
        "auth_method",
        "oracle_principal",
        "operation_id",
        "variant_id",
        "effect",
        "local_effect",
        "preview",
        "item_counts",
        "warnings",
        "binding",
    }
)
APPROVAL_BINDING_FIELDS = frozenset({"schema_version", "algorithm", "digest"})
APPROVAL_STRING_FIELDS = frozenset(
    {
        "schema_version",
        "request_type",
        "approval_request_id",
        "description",
        "created_at",
        "expires_at",
        "plan_id",
        "plan_sha256",
        "registry_hash",
        "base_url",
        "business",
        "auth_method",
        "oracle_principal",
        "operation_id",
        "variant_id",
        "effect",
        "local_effect",
    }
)


def _current_utc_time() -> datetime:
    return datetime.now(timezone.utc)


def _approval_error(message: str) -> StalePlanError:
    return StalePlanError(f"State-change approval is invalid or stale: {message}")


def _utc_now(now: datetime | None, *, stale: bool) -> datetime:
    value = _current_utc_time() if now is None else now
    if not isinstance(value, datetime) or value.tzinfo is None:
        if stale:
            raise _approval_error("the validation time is not timezone-aware")
        raise ValidationError("Approval time must be a timezone-aware datetime")
    try:
        offset = value.utcoffset()
    except (OverflowError, ValueError) as exc:
        if stale:
            raise _approval_error("the validation time is invalid") from exc
        raise ValidationError("Approval time is invalid") from exc
    if offset is None:
        if stale:
            raise _approval_error("the validation time is not timezone-aware")
        raise ValidationError("Approval time must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


def _format_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _parse_timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise _approval_error(f"{field} is not a valid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise _approval_error(f"{field} must be an absolute UTC timestamp")
    normalized = parsed.astimezone(timezone.utc)
    if normalized.microsecond or _format_timestamp(normalized) != value:
        raise _approval_error(f"{field} is not in the canonical UTC format")
    return normalized


def _trusted_identity(plan: dict[str, Any], *, stale: bool) -> tuple[str, str, str]:
    context = plan.get("context")
    authentication_binding = context.get("authentication_binding") if isinstance(context, dict) else None
    business = context.get("business") if isinstance(context, dict) else None
    method = context.get("auth_method") if isinstance(context, dict) else None
    principal = (
        authentication_binding.get("oracle_username")
        if isinstance(authentication_binding, dict) and method == "basic"
        else None
    )
    if method == "oauth2" and isinstance(authentication_binding, dict):
        if (
            authentication_binding.get("model") in {
                "oracle-epm-oauth2-access-token", "oracle-epm-oauth2-refresh-token",
            }
            and authentication_binding.get("auth_method") == "oauth2"
            and authentication_binding.get("oracle_principal") == OAUTH_PRINCIPAL
        ):
            principal = OAUTH_PRINCIPAL
    if (
        not isinstance(business, str)
        or not business.strip()
        or business != business.strip()
        or method not in ("basic", "oauth2")
        or plan.get("auth_method") != method
        or not isinstance(principal, str)
        or not principal.strip()
        or principal != principal.strip()
    ):
        message = "the plan has no trusted business and authentication binding"
        if stale:
            raise _approval_error(message)
        raise ValidationError(
            "A state-changing plan requires a trusted business and authentication binding"
        )
    return business, method, principal


def _description(plan: dict[str, Any], business: str, method: str, principal: str) -> str:
    values = {
        "effect": plan.get("effect"),
        "summary": plan.get("summary"),
        "operation_id": plan.get("operation_id"),
        "base_url": plan.get("base_url"),
        "plan_id": plan.get("plan_id"),
    }
    if any(not isinstance(value, str) or not value.strip() for value in values.values()):
        raise ValidationError("The plan lacks trusted fields required for approval")
    identity = (
        f"as Oracle user {principal!r}" if method == "basic"
        else "using the bound OAuth 2 access token; Oracle resolves its principal"
    )
    return (
        f"Approve Oracle EPM effect {values['effect']!r}: {values['summary']} "
        f"(operation ID {values['operation_id']}) against {values['base_url']} "
        f"for business {business!r} {identity}; "
        f"plan ID {values['plan_id']}."
    )


def _approval_payload(
    plan: dict[str, Any],
    registry: Registry,
    *,
    approval_request_id: str,
    created_at: str,
    expires_at: str,
    stale: bool,
) -> dict[str, Any]:
    """Recompute every user-visible approval field from the immutable plan."""

    business, method, principal = _trusted_identity(plan, stale=stale)
    try:
        description = _description(plan, business, method, principal)
        dry_run = create_dry_run_preview(plan, registry)
    except ValidationError as exc:
        if stale:
            raise _approval_error("the bound plan can no longer be displayed safely") from exc
        raise
    return {
        "schema_version": APPROVAL_SCHEMA_VERSION,
        "request_type": APPROVAL_REQUEST_TYPE,
        "approval_request_id": approval_request_id,
        "description": description,
        "created_at": created_at,
        "expires_at": expires_at,
        "plan_id": plan["plan_id"],
        "plan_sha256": plan["plan_sha256"],
        "registry_hash": dry_run["registry_hash"],
        "base_url": plan["base_url"],
        "business": business,
        "auth_method": method,
        "oracle_principal": principal,
        "operation_id": plan["operation_id"],
        "variant_id": plan["variant_id"],
        "effect": plan["effect"],
        "local_effect": plan["local_effect"],
        "preview": dry_run["preview"],
        "item_counts": dry_run["item_counts"],
        "warnings": dry_run["warnings"],
    }


def _binding_digest(payload: dict[str, Any], binding_secret: str, *, stale: bool) -> str:
    if (
        not isinstance(binding_secret, str)
        or not binding_secret
        or "\r" in binding_secret
        or "\n" in binding_secret
        or "\x00" in binding_secret
    ):
        if stale:
            raise _approval_error("the private session binding is unavailable")
        raise ValidationError("A valid private session binding is required for approval")
    try:
        message = APPROVAL_BINDING_DOMAIN + canonical_json(payload).encode("utf-8")
    except (TypeError, ValueError) as exc:
        if stale:
            raise _approval_error("the approval payload is not canonical JSON") from exc
        raise ValidationError("The approval payload cannot be bound safely") from exc
    return hmac.new(
        binding_secret.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def _validate_approval_shape(approval_request: Any) -> dict[str, Any]:
    if type(approval_request) is not dict or set(approval_request) != APPROVAL_REQUEST_FIELDS:
        raise _approval_error("fields are missing or unexpected")
    for field in APPROVAL_STRING_FIELDS:
        value = approval_request[field]
        if type(value) is not str or not value:
            raise _approval_error(f"{field} must be a non-empty string")
    if (
        approval_request["schema_version"] != APPROVAL_SCHEMA_VERSION
        or approval_request["request_type"] != APPROVAL_REQUEST_TYPE
        or not APPROVAL_REQUEST_ID.fullmatch(approval_request["approval_request_id"])
        or not PLAN_ID.fullmatch(approval_request["plan_id"])
        or not SHA256_DIGEST.fullmatch(approval_request["plan_sha256"])
        or not SHA256_DIGEST.fullmatch(approval_request["registry_hash"])
    ):
        raise _approval_error("the request metadata uses an unsupported format")

    preview = approval_request["preview"]
    item_counts = approval_request["item_counts"]
    warnings = approval_request["warnings"]
    if type(preview) is not dict:
        raise _approval_error("preview must be an object")
    if type(item_counts) is not dict or any(
        type(key) is not str
        or not key
        or type(count) is not int
        or count < 0
        for key, count in item_counts.items()
    ):
        raise _approval_error("item_counts must map names to non-negative integers")
    if type(warnings) is not list or any(type(item) is not str for item in warnings):
        raise _approval_error("warnings must be an array of strings")

    binding = approval_request["binding"]
    if type(binding) is not dict or set(binding) != APPROVAL_BINDING_FIELDS:
        raise _approval_error("binding fields are missing or unexpected")
    if (
        type(binding["schema_version"]) is not str
        or binding["schema_version"] != APPROVAL_BINDING_SCHEMA_VERSION
        or type(binding["algorithm"]) is not str
        or binding["algorithm"] != APPROVAL_BINDING_ALGORITHM
        or type(binding["digest"]) is not str
        or not SHA256_DIGEST.fullmatch(binding["digest"])
    ):
        raise _approval_error("binding uses an unsupported format")
    return approval_request


def create_approval_request(
    plan: dict[str, Any],
    registry: Registry,
    binding_secret: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create a fresh 30-minute approval request for one immutable mutation plan."""

    validate_plan(plan, registry)
    if not plan["approval_required"]:
        raise ValidationError(
            "Read-only and registered download-workflow plans do not require an approval request"
        )

    created = _utc_now(now, stale=False).replace(microsecond=0)
    approval_request_id = APPROVAL_REQUEST_ID_PREFIX + secrets.token_hex(16)
    payload = _approval_payload(
        plan,
        registry,
        approval_request_id=approval_request_id,
        created_at=_format_timestamp(created),
        expires_at=_format_timestamp(created + APPROVAL_LIFETIME),
        stale=False,
    )
    digest = _binding_digest(payload, binding_secret, stale=False)
    return {
        **payload,
        "binding": {
            "schema_version": APPROVAL_BINDING_SCHEMA_VERSION,
            "algorithm": APPROVAL_BINDING_ALGORITHM,
            "digest": digest,
        },
    }


def validate_execution_permission(
    plan: dict[str, Any],
    registry: Registry,
    approval_request: dict[str, Any] | None,
    approved_request_id: str | None,
    binding_secret: str,
    *,
    now: datetime | None = None,
) -> None:
    """Require a fresh, exact, session-bound approval for a state-changing plan."""

    validate_plan(plan, registry)
    if not plan["approval_required"]:
        if approval_request is not None or approved_request_id is not None:
            raise ValidationError(
                "Approval-exempt execution must not include approval inputs"
            )
        return

    if approval_request is None:
        raise PermissionRequired(
            "State-changing execution requires its generated approval request"
        )
    if approved_request_id is None or approved_request_id == "":
        raise PermissionRequired(
            "State-changing execution requires explicit approval of the exact request ID"
        )
    request = _validate_approval_shape(approval_request)
    if (
        type(approved_request_id) is not str
        or not APPROVAL_REQUEST_ID.fullmatch(approved_request_id)
        or not hmac.compare_digest(
            approved_request_id,
            request["approval_request_id"],
        )
    ):
        raise PermissionRequired(
            "The approved request ID does not match this state-change approval"
        )

    unsigned = {key: value for key, value in request.items() if key != "binding"}
    expected_digest = _binding_digest(unsigned, binding_secret, stale=True)
    if not hmac.compare_digest(expected_digest, request["binding"]["digest"]):
        raise _approval_error("the session binding or request content changed")

    created = _parse_timestamp(request["created_at"], "created_at")
    expires = _parse_timestamp(request["expires_at"], "expires_at")
    if expires - created != APPROVAL_LIFETIME:
        raise _approval_error("the approval lifetime is not exactly 30 minutes")

    current = _utc_now(now, stale=True)
    if created - current > APPROVAL_MAX_FUTURE_SKEW:
        raise _approval_error("created_at is too far in the future")
    if current >= expires:
        raise _approval_error("the approval has expired")

    expected = _approval_payload(
        plan,
        registry,
        approval_request_id=request["approval_request_id"],
        created_at=request["created_at"],
        expires_at=request["expires_at"],
        stale=True,
    )
    if unsigned != expected:
        raise _approval_error("the approval no longer matches the immutable plan")
