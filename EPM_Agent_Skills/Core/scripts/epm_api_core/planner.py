"""Build immutable, registered Oracle EPM request plans."""

from __future__ import annotations

import copy
import re
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from .business import effective_business
from .canonical import canonical_json, sha256_json
from .errors import StalePlanError, ValidationError
from .fileio import bind_local_files, bind_output, validate_file_descriptor_shape
from .redaction import is_env_reference, redact, validate_secret_references
from .registry import MUTATING_EFFECTS, Registry
from .router import select_variant
from .user_activity import validate_user_activity_parameters
from .secret_binding import (
    BINDING_ALGORITHM,
    BINDING_SCHEMA_VERSION,
    create_request_secret_bindings,
    request_secret_references,
    validate_request_secret_bindings,
)


PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9_]*)\}")
ALLOWED_PARAM_SECTIONS = {"path", "query", "body", "headers", "files", "output"}
BLOCKED_HEADERS = {"authorization", "cookie", "host", "content-length", "content-type"}
HEADER_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SAFE_ROUTE_FIELDS = {
    "operation_id",
    "team",
    "category",
    "subcategory",
    "effect",
    "matched_alias",
    "registry_hash",
    "route_fingerprint",
    "query_sha256",
    "selection",
}
DEFAULT_STRUCTURED_RESPONSE_MAX_BYTES = 16 * 1024 * 1024
APPROVAL_EXEMPT_SUBCATEGORIES = frozenset({"download-workflow"})
DNS_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
EPM_ORIGIN_PORTS: dict[str, frozenset[int] | None] = {
    "oraclecloud.com": frozenset({443}),
    "ocs.oc-test.com": None,
    "oraclevcn.com": None,
}


def _select_auth_method(variant: dict[str, Any], context: dict[str, Any]) -> str:
    # The generated session selects the authentication method for all operations.
    del variant
    requested = context.get("auth_method")
    if requested is None:
        requested = "basic"
        context["auth_method"] = requested
    if requested not in ("basic", "oauth2"):
        raise ValidationError(
            "Live EPM calls require a configured Basic or OAuth 2 authentication path"
        )
    return requested


def epm_origin_family(host: str) -> str:
    """Return the exact allowlisted Oracle DNS family for a validated hostname."""

    normalized = host.lower()
    if "xn--" in normalized or len(normalized) > 253 or any(
        not DNS_LABEL.fullmatch(label) for label in normalized.split(".")
    ):
        raise ValidationError("Oracle EPM base URL host is not a valid DNS name")
    for suffix in EPM_ORIGIN_PORTS:
        if normalized.endswith(f".{suffix}"):
            if suffix != "oraclevcn.com" and not (
                normalized.startswith("epm-") or ".epm." in normalized
            ):
                raise ValidationError(
                    "Dynamic EPM targets must use a recognized Oracle EPM hostname"
                )
            return suffix
    raise ValidationError(
        "Oracle EPM base URL host must be a subdomain of an approved Oracle EPM DNS family"
    )


def validate_base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("Oracle EPM base URL is required")
    if any(
        (ord(character) < 0x20 or ord(character) > 0x7E)
        and character != " "
        for character in value
    ):
        raise ValidationError("Oracle EPM base URL contains unsafe characters")
    supplied = value.strip()
    if (
        any(ord(character) < 0x20 or ord(character) > 0x7E for character in supplied)
        or "\\" in supplied
        or "%" in supplied
    ):
        raise ValidationError("Oracle EPM base URL contains unsafe characters")
    try:
        parsed = urlsplit(supplied)
        port = parsed.port
    except ValueError as exc:
        raise ValidationError("Oracle EPM base URL is not valid") from exc
    if parsed.scheme.lower() != "https":
        raise ValidationError("Oracle EPM base URL must use HTTPS")
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise ValidationError("Base URL must contain a host and no user information")
    before_fragment, fragment_separator, _ = supplied.partition("#")
    if fragment_separator or "?" in before_fragment:
        raise ValidationError("Base URL must not contain a query string or fragment")
    if parsed.path not in ("", "/"):
        raise ValidationError("Use the environment base URL before any context path")
    host = parsed.hostname.lower()
    family = epm_origin_family(host)
    effective_port = 443 if port is None else port
    allowed_ports = EPM_ORIGIN_PORTS[family]
    if (
        parsed.netloc.endswith(":")
        or not 1 <= effective_port <= 65535
        or (allowed_ports is not None and effective_port not in allowed_ports)
    ):
        raise ValidationError(
            f"Oracle EPM base URL port is not approved for {family}"
        )
    netloc = host if effective_port == 443 else f"{host}:{effective_port}"
    return urlunsplit(("https", netloc, "", "", ""))


def _safe_route(route: dict[str, Any] | None, operation_id: str) -> dict[str, Any]:
    source = route or {"operation_id": operation_id}
    if not isinstance(source, dict):
        raise ValidationError("route must be a JSON object")
    cleaned = {key: copy.deepcopy(value) for key, value in source.items() if key in SAFE_ROUTE_FIELDS}
    cleaned.setdefault("operation_id", operation_id)
    if cleaned["operation_id"] != operation_id:
        raise ValidationError("Route operation does not match the selected operation")
    return cleaned


def _nested_get(value: dict[str, Any], dotted: str) -> tuple[bool, Any]:
    current: Any = value
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def _required_present(value: dict[str, Any], dotted: str) -> bool:
    exists, item = _nested_get(value, dotted)
    if not exists or item is None:
        return False
    if isinstance(item, str):
        return bool(item.strip())
    if isinstance(item, (dict, list, tuple, set)):
        return bool(item)
    return True


def _conditional_rule_matches(
    value: dict[str, Any],
    condition: dict[str, Any],
) -> bool:
    if "present" in condition:
        return _required_present(value, condition["field"]) is condition["present"]
    present, item = _nested_get(value, condition["field"])
    return present and item == condition.get("equals")


def _declared_top_level_fields(
    variant: dict[str, Any],
    section: str,
) -> set[str]:
    prefix = f"{section}."
    dotted_names: set[str] = set()
    for mapping_name in ("types", "enums"):
        mapping = variant.get(mapping_name, {})
        if isinstance(mapping, dict):
            dotted_names.update(str(name) for name in mapping)
    for list_name in ("required", "forbidden"):
        values = variant.get(list_name, [])
        if isinstance(values, list):
            dotted_names.update(str(name) for name in values)
    for group_name in ("require_any", "mutually_exclusive"):
        for values in variant.get(group_name, []):
            if isinstance(values, list):
                dotted_names.update(str(name) for name in values)
    for condition in variant.get("conditional_required", []):
        if isinstance(condition, dict):
            field = condition.get("field")
            if isinstance(field, str):
                dotted_names.add(field)
            dotted_names.update(
                str(name)
                for name in condition.get("required", [])
                if isinstance(name, str)
            )
    for rule in variant.get("item_rules", []):
        if isinstance(rule, dict) and isinstance(rule.get("path"), str):
            dotted_names.add(rule["path"])
    dotted_names.update(str(name) for name in variant.get("open_objects", []))
    fixed = variant.get(f"fixed_{section}", {})
    declared = set(fixed) if isinstance(fixed, dict) else set()
    for dotted in dotted_names:
        if dotted.startswith(prefix):
            remainder = dotted[len(prefix) :]
            if remainder:
                declared.add(remainder.split(".", 1)[0])
    return declared


def _reject_unregistered_request_fields(
    params: dict[str, Any],
    variant: dict[str, Any],
) -> None:
    for section in ("query", "body"):
        allowed = _declared_top_level_fields(variant, section)
        extra = sorted(set(params[section]) - allowed)
        if extra:
            raise ValidationError(
                f"Unregistered {section} fields for the selected API variant: "
                + ", ".join(extra)
            )


def _fixed_schema_paths(value: Any, path: str) -> set[str]:
    paths = {path}
    if isinstance(value, dict):
        for key, item in value.items():
            paths.update(_fixed_schema_paths(item, f"{path}.{key}"))
    return paths


def _variant_schema_paths(variant: dict[str, Any]) -> set[str]:
    paths: set[str] = set()
    for mapping_name in ("types", "enums"):
        mapping = variant.get(mapping_name, {})
        if isinstance(mapping, dict):
            paths.update(str(name) for name in mapping)
    for list_name in ("required", "forbidden", "open_objects"):
        values = variant.get(list_name, [])
        if isinstance(values, list):
            paths.update(str(name) for name in values)
    for group_name in ("require_any", "mutually_exclusive"):
        for values in variant.get(group_name, []):
            if isinstance(values, list):
                paths.update(str(name) for name in values)
    for condition in variant.get("conditional_required", []):
        if isinstance(condition, dict):
            field = condition.get("field")
            if isinstance(field, str):
                paths.add(field)
            paths.update(
                str(name)
                for name in condition.get("required", [])
                if isinstance(name, str)
            )
    for rule in variant.get("item_rules", []):
        if isinstance(rule, dict) and isinstance(rule.get("path"), str):
            paths.add(rule["path"])
    for section in ("body", "query"):
        fixed = variant.get(f"fixed_{section}", {})
        if isinstance(fixed, dict):
            for key, item in fixed.items():
                paths.update(_fixed_schema_paths(item, f"{section}.{key}"))
    return paths


def _item_schema_paths(rule: dict[str, Any]) -> set[str]:
    paths: set[str] = set()
    paths.update(str(name) for name in rule.get("fields", []))
    for mapping_name in ("types", "formats"):
        mapping = rule.get(mapping_name, {})
        if isinstance(mapping, dict):
            paths.update(str(name) for name in mapping)
    for list_name in ("required", "open_objects"):
        values = rule.get(list_name, [])
        if isinstance(values, list):
            paths.update(str(name) for name in values)
    unique_by = rule.get("unique_by")
    if isinstance(unique_by, str):
        paths.add(unique_by)
    for condition in rule.get("conditional_required", []):
        if isinstance(condition, dict):
            if isinstance(condition.get("field"), str):
                paths.add(condition["field"])
            paths.update(
                str(name)
                for name in condition.get("required", [])
                if isinstance(name, str)
            )
    for condition in rule.get("conditional_secrets", []):
        if isinstance(condition, dict):
            for name in (condition.get("field"), condition.get("secret_field")):
                if isinstance(name, str):
                    paths.add(name)
    return paths


def _allowed_children(paths: set[str], path: str) -> set[str]:
    prefix = f"{path}." if path else ""
    children: set[str] = set()
    for candidate in paths:
        if candidate.startswith(prefix):
            remainder = candidate[len(prefix) :]
            if remainder:
                children.add(remainder.split(".", 1)[0])
    return children


def _reject_nested_array_objects(value: list[Any], path: str) -> None:
    for index, item in enumerate(value):
        if isinstance(item, dict):
            raise ValidationError(
                f"Object items at {path}[{index}] require a registered item schema"
            )
        if isinstance(item, list):
            _reject_nested_array_objects(item, f"{path}[{index}]")


def _validate_item_object(
    item: dict[str, Any],
    label: str,
    rule: dict[str, Any],
) -> None:
    schema_paths = _item_schema_paths(rule)
    open_objects = set(rule.get("open_objects", []))

    def validate(value: Any, relative_path: str, rendered_path: str) -> None:
        if is_env_reference(value):
            return
        if isinstance(value, dict):
            if relative_path in open_objects:
                return
            allowed = _allowed_children(schema_paths, relative_path)
            extra = sorted(set(value) - allowed)
            if extra:
                raise ValidationError(
                    f"Unregistered nested fields for {rendered_path}: "
                    + ", ".join(extra)
                )
            for key, child in value.items():
                child_relative = f"{relative_path}.{key}" if relative_path else key
                validate(child, child_relative, f"{rendered_path}.{key}")
        elif isinstance(value, list):
            _reject_nested_array_objects(value, rendered_path)

    validate(item, "", label)


def _validate_closed_nested_schemas(
    combined: dict[str, Any],
    variant: dict[str, Any],
) -> None:
    schema_paths = _variant_schema_paths(variant)
    open_objects = set(variant.get("open_objects", []))
    item_rules = {
        rule["path"]: rule
        for rule in variant.get("item_rules", [])
        if isinstance(rule, dict) and isinstance(rule.get("path"), str)
    }

    def validate(value: Any, path: str) -> None:
        if is_env_reference(value):
            return
        if isinstance(value, dict):
            if path in open_objects:
                return
            allowed = _allowed_children(schema_paths, path)
            extra = sorted(set(value) - allowed)
            if extra:
                raise ValidationError(
                    f"Unregistered nested fields for {path}: " + ", ".join(extra)
                )
            for key, child in value.items():
                validate(child, f"{path}.{key}")
        elif isinstance(value, list):
            rule = item_rules.get(path)
            for index, item in enumerate(value):
                if isinstance(item, dict):
                    if rule is None:
                        raise ValidationError(
                            f"Object items at {path}[{index}] require a registered item schema"
                        )
                    _validate_item_object(item, f"{path}[{index}]", rule)
                elif isinstance(item, list):
                    _reject_nested_array_objects(item, f"{path}[{index}]")

    validate(combined["body"], "body")
    validate(combined["query"], "query")


def _merge_fixed(user: dict[str, Any], fixed: dict[str, Any], label: str) -> dict[str, Any]:
    merged = copy.deepcopy(user)
    for key, value in fixed.items():
        if key in merged and merged[key] != value:
            raise ValidationError(f"{label}.{key} is fixed by the registered operation and cannot be overridden")
        merged[key] = copy.deepcopy(value)
    return merged


def _validate_registered_fixed_body_scope(
    registry: Registry,
    variant: dict[str, Any],
    body: dict[str, Any],
    business: str,
) -> None:
    """Prevent a generic operation from bypassing a reviewed fixed-body scope."""

    combined = {"body": body}
    for field, scopes in variant.get("fixed_body_scopes", {}).items():
        present, value = _nested_get(combined, field)
        if not present or not isinstance(value, str) or value not in scopes:
            continue
        applicable_businesses = scopes[value]
        if business not in applicable_businesses:
            raise ValidationError(
                f"Request field {field}={value!r} selects a registered operation "
                f"that is not applicable to business process {business}"
            )

    matched_operations: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for candidate in registry.operations:
        applicable_businesses = candidate.get("applicable_businesses")
        if not applicable_businesses:
            continue
        for candidate_variant in candidate["variants"]:
            fixed_body = candidate_variant.get("fixed_body", {})
            if fixed_body and all(body.get(key) == value for key, value in fixed_body.items()):
                if candidate["id"] not in seen_ids:
                    matched_operations.append(candidate)
                    seen_ids.add(candidate["id"])
                break
    if matched_operations and not any(
        business in candidate["applicable_businesses"]
        for candidate in matched_operations
    ):
        operation_ids = ", ".join(
            sorted(candidate["id"] for candidate in matched_operations)
        )
        raise ValidationError(
            "Request selects a registered operation that is not applicable to "
            f"business process {business}: {operation_ids}"
        )


def _validate_item_rules(
    combined: dict[str, Any],
    variant: dict[str, Any],
) -> set[str]:
    type_map = {"string": str, "boolean": bool, "object": dict, "array": list, "integer": int}
    schema_secret_paths: set[str] = set()
    for rule in variant.get("item_rules", []):
        dotted = rule["path"]
        exists, values = _nested_get(combined, dotted)
        if not exists:
            continue
        if not isinstance(values, list) or not values:
            raise ValidationError(f"{dotted} must be a non-empty array")
        unique_field = rule.get("unique_by")
        seen: set[Any] = set()
        for index, item in enumerate(values):
            label = f"{dotted}[{index}]"
            if not isinstance(item, dict):
                raise ValidationError(f"{label} must be an object")
            missing = [field for field in rule.get("required", []) if not _required_present(item, field)]
            if missing:
                raise ValidationError(f"Missing required item fields for {label}: {', '.join(missing)}")
            for field, expected_name in rule.get("types", {}).items():
                present, value = _nested_get(item, field)
                if not present:
                    continue
                expected = type_map[expected_name]
                if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
                    raise ValidationError(f"{label}.{field} must be {expected_name}")
            for field, format_name in rule.get("formats", {}).items():
                present, value = _nested_get(item, field)
                if present and format_name == "email" and (not isinstance(value, str) or not EMAIL.fullmatch(value)):
                    raise ValidationError(f"{label}.{field} must be a valid email address")
            for condition in rule.get("conditional_required", []):
                if _conditional_rule_matches(item, condition):
                    conditional_missing = [
                        field for field in condition.get("required", []) if not _required_present(item, field)
                    ]
                    if conditional_missing:
                        raise ValidationError(
                            f"Missing conditional item fields for {label}: {', '.join(conditional_missing)}"
                        )
            for condition in rule.get("conditional_secrets", []):
                present, value = _nested_get(item, condition["field"])
                secret_values = {
                    candidate.casefold() for candidate in condition["values"]
                }
                if (
                    not present
                    or not isinstance(value, str)
                    or value.casefold() not in secret_values
                ):
                    continue
                secret_present, _ = _nested_get(item, condition["secret_field"])
                if not secret_present:
                    raise ValidationError(
                        f"Missing conditional secret field for {label}: {condition['secret_field']}"
                    )
                schema_secret_paths.add(
                    f"request.{label}.{condition['secret_field']}"
                )
            if unique_field:
                present, value = _nested_get(item, unique_field)
                if present:
                    marker = canonical_json(value)
                    if marker in seen:
                        raise ValidationError(f"Duplicate {unique_field} in {dotted}")
                    seen.add(marker)
    return schema_secret_paths


def build_plan(
    registry: Registry,
    operation: dict[str, Any],
    variant: dict[str, Any],
    base_url: str,
    params: dict[str, Any] | None,
    context: dict[str, Any] | None,
    route: dict[str, Any] | None = None,
    *,
    secret_binding_key: str | None = None,
    request_secret_bindings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    params = copy.deepcopy(params or {})
    context = copy.deepcopy(context or {})
    if not isinstance(context, dict):
        raise ValidationError("context must be a JSON object")
    validate_secret_references(context, "context")
    business = effective_business(context.get("business"))
    context["business"] = business
    applicable_businesses = operation.get("applicable_businesses")
    if applicable_businesses and business not in applicable_businesses:
        raise ValidationError(
            f"Operation {operation['id']} is not applicable to business process {business}"
        )
    unknown_sections = sorted(set(params) - ALLOWED_PARAM_SECTIONS)
    if unknown_sections:
        raise ValidationError(
            "Parameter file must contain only path/query/body/headers/files/output sections; unknown: "
            + ", ".join(unknown_sections)
        )
    for section in ALLOWED_PARAM_SECTIONS:
        params.setdefault(section, {})
        if not isinstance(params[section], dict):
            raise ValidationError(f"params.{section} must be a JSON object")
    _reject_unregistered_request_fields(params, variant)

    raw_path = variant["path"]
    path_values = params["path"]
    required_path = sorted(set(PLACEHOLDER.findall(raw_path)))
    missing_path = [name for name in required_path if name not in path_values]
    if missing_path:
        raise ValidationError("Missing path parameters: " + ", ".join(missing_path))
    extra_path = sorted(set(path_values) - set(required_path))
    if extra_path:
        raise ValidationError("Unexpected path parameters: " + ", ".join(extra_path))

    def substitute(match: re.Match[str]) -> str:
        value = path_values[match.group(1)]
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValidationError(f"Path parameter {match.group(1)} must be a string or integer")
        if isinstance(value, str) and not value:
            raise ValidationError(f"Path parameter {match.group(1)} must not be empty")
        return quote(str(value), safe="")

    path = PLACEHOLDER.sub(substitute, raw_path)
    query = _merge_fixed(params["query"], variant.get("fixed_query", {}), "query")
    body = _merge_fixed(params["body"], variant.get("fixed_body", {}), "body")
    _validate_registered_fixed_body_scope(registry, variant, body, business)
    body_encoding = variant.get("body_encoding", "json")
    fixed_raw_body = variant.get("fixed_raw_body")
    file_bindings = bind_local_files(params["files"], variant.get("file_bindings", []))
    if body_encoding == "raw" and body:
        raise ValidationError("Raw-file request variants do not accept JSON/form body fields")
    if body_encoding == "fixed-raw" and (body or file_bindings):
        raise ValidationError(
            "Registered fixed-raw request variants do not accept caller body or file fields"
        )
    response_mode = variant.get("response_mode", "auto")
    if response_mode == "binary-file":
        output = bind_output(params["output"], variant["max_response_bytes"])
    else:
        if params["output"]:
            raise ValidationError("params.output is valid only for a binary-file response variant")
        output = None
    headers = dict(params["headers"])
    allowed_headers = {str(value).lower() for value in variant.get("allowed_headers", [])}
    for key, value in headers.items():
        if key.lower() in BLOCKED_HEADERS:
            raise ValidationError(f"Header {key!r} is controlled by the client and cannot be supplied")
        if key.lower() not in allowed_headers:
            raise ValidationError(f"Header {key!r} is not allowlisted by the registered API variant")
        if not HEADER_NAME.fullmatch(key):
            raise ValidationError(f"Invalid HTTP header name: {key!r}")
        if not isinstance(value, str) or "\r" in value or "\n" in value:
            raise ValidationError(f"Header {key!r} must be a single-line string")

    combined = {
        "path": path_values,
        "query": query,
        "body": body,
        "headers": headers,
        "files": file_bindings,
    }
    missing = [name for name in variant.get("required", []) if not _required_present(combined, name)]
    if missing:
        raise ValidationError("Missing required parameters for selected variant: " + ", ".join(missing))
    for alternatives in variant.get("require_any", []):
        if not any(_required_present(combined, name) for name in alternatives):
            raise ValidationError("At least one of these parameters is required: " + ", ".join(alternatives))
    for alternatives in variant.get("mutually_exclusive", []):
        supplied = [name for name in alternatives if _nested_get(combined, name)[0]]
        if len(supplied) > 1:
            raise ValidationError("These parameters are mutually exclusive: " + ", ".join(alternatives))
    for condition in variant.get("conditional_required", []):
        if _conditional_rule_matches(combined, condition):
            conditional_missing = [
                name
                for name in condition["required"]
                if not _required_present(combined, name)
            ]
            if conditional_missing:
                raise ValidationError(
                    "Missing conditionally required parameters: "
                    + ", ".join(conditional_missing)
                )
    type_map = {"string": str, "boolean": bool, "object": dict, "array": list, "integer": int}
    for name, expected_name in variant.get("types", {}).items():
        present, value = _nested_get(combined, name)
        if not present:
            continue
        expected = type_map[expected_name]
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            raise ValidationError(f"{name} must be {expected_name}")
    forbidden = [name for name in variant.get("forbidden", []) if _nested_get(combined, name)[0]]
    if forbidden:
        raise ValidationError("Parameters are incompatible with selected variant: " + ", ".join(forbidden))
    for name, allowed in variant.get("enums", {}).items():
        present, value = _nested_get(combined, name)
        if present and value not in allowed:
            rendered = ", ".join(repr(item) for item in allowed)
            raise ValidationError(f"{name} must be one of: {rendered}")
    _validate_closed_nested_schemas(combined, variant)
    schema_secret_paths = _validate_item_rules(combined, variant)
    validate_user_activity_parameters(operation, combined)
    if variant["method"] == "GET" and body:
        raise ValidationError(f"Registered GET operation {operation['id']} does not accept a request body")
    validate_secret_references(
        combined,
        schema_secret_paths=schema_secret_paths,
    )

    effect = operation["effect"]
    variant_forces_approval = variant.get("approval_required") is True
    state_changing = effect in MUTATING_EFFECTS or variant_forces_approval
    approval_required = (
        state_changing
        and operation["subcategory"] not in APPROVAL_EXEMPT_SUBCATEGORIES
    )
    local_effect = (
        "overwrite"
        if output is not None and output.get("overwrite") is True
        else "create"
        if output is not None
        else "none"
    )
    warnings = list(operation.get("warnings", [])) + list(variant.get("warnings", []))
    if local_effect == "overwrite":
        warnings.append(
            "The request may replace the registered local output file."
        )
    auth_method = _select_auth_method(variant, context)
    plan_core: dict[str, Any] = {
        "schema_version": "1.0",
        "registry_hash": registry.registry_hash,
        "operation_id": operation["id"],
        "variant_id": variant["id"],
        "version": variant["version"],
        "team": operation["team"],
        "category": operation["category"],
        "subcategory": operation["subcategory"],
        "summary": operation["summary"],
        "effect": effect,
        "local_effect": local_effect,
        "auth_method": auth_method,
        "state_changing": state_changing,
        "approval_required": approval_required,
        "base_url": validate_base_url(base_url),
        "context": context,
        "request": {
            "method": variant["method"],
            "path": path,
            "path_parameters": path_values,
            "query": query,
            "headers": headers,
            "body": body,
            "files": file_bindings,
            "output": output,
            "body_encoding": body_encoding,
            "content_type": variant.get("content_type", "application/json"),
            "response_profile": variant.get("response_profile", "http-only"),
            "response_mode": response_mode,
            "response_media_types": variant.get("response_media_types", []),
            "max_response_bytes": (
                variant["max_response_bytes"]
                if response_mode == "binary-file"
                else DEFAULT_STRUCTURED_RESPONSE_MAX_BYTES
            ),
        },
        "sources": operation["sources"],
        "route": _safe_route(route, operation["id"]),
        "warnings": warnings,
    }
    request = plan_core["request"]
    if "documentation_sources" in operation:
        plan_core["documentation_sources"] = copy.deepcopy(operation["documentation_sources"])
    if "send_empty_json_body" in variant:
        request["send_empty_json_body"] = variant["send_empty_json_body"]
    if "accept_media_types" in variant:
        request["accept_media_types"] = list(variant["accept_media_types"])
    if body_encoding == "fixed-raw":
        request["fixed_raw_body"] = fixed_raw_body
    if secret_binding_key is not None and request_secret_bindings is not None:
        raise ValidationError(
            "Provide either a request-secret binding key or existing bindings, not both"
        )
    if secret_binding_key is not None:
        secret_bindings = create_request_secret_bindings(
            request,
            secret_binding_key,
        )
    elif request_secret_bindings is not None:
        validate_request_secret_bindings(request, request_secret_bindings)
        secret_bindings = copy.deepcopy(request_secret_bindings)
    else:
        if request_secret_references(request):
            raise ValidationError(
                "Request secrets require the current private session binding key"
            )
        secret_bindings = {
            "schema_version": BINDING_SCHEMA_VERSION,
            "algorithm": BINDING_ALGORITHM,
            "entries": [],
        }
    plan_core["request_secret_bindings"] = secret_bindings
    plan_hash = sha256_json(plan_core)
    plan_core["plan_sha256"] = plan_hash
    plan_core["plan_id"] = f"epm-{plan_hash[:32]}"
    return plan_core


def make_plan(
    registry: Registry,
    operation_id: str,
    base_url: str,
    params: dict[str, Any] | None,
    context: dict[str, Any] | None,
    explicit_version: str | None = None,
    route: dict[str, Any] | None = None,
    *,
    secret_binding_key: str | None = None,
    request_secret_bindings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    operation = registry.get(operation_id)
    variant = select_variant(operation, context, explicit_version)
    return build_plan(
        registry,
        operation,
        variant,
        base_url,
        params,
        context,
        route,
        secret_binding_key=secret_binding_key,
        request_secret_bindings=request_secret_bindings,
    )


def _plan_core(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in plan.items()
        if key not in {"plan_sha256", "plan_id"}
    }


def _array_counts(value: Any, path: str = "body") -> dict[str, int]:
    counts: dict[str, int] = {}
    if isinstance(value, dict):
        for key in sorted(value):
            counts.update(_array_counts(value[key], f"{path}.{key}"))
    elif isinstance(value, list):
        counts[path] = len(value)
    return counts


def _request_preview(plan: dict[str, Any]) -> dict[str, Any]:
    request = plan["request"]
    encoding = request["body_encoding"]
    if encoding == "multipart":
        content_type = f"multipart/form-data; boundary=oracle-epm-{plan['plan_sha256'][:32]}"
    elif encoding == "raw" and request["files"]:
        content_type = next(iter(request["files"].values()))["content_type"]
    else:
        content_type = request["content_type"]
    preview_body = (
        request.get("fixed_raw_body")
        if encoding == "fixed-raw"
        else request["body"]
    )
    return redact(
        {
            "method": request["method"],
            "url": plan["base_url"] + request["path"],
            "query": request["query"],
            "headers": request["headers"],
            "body_encoding": encoding,
            "content_type": content_type,
            "body": preview_body,
            "files": request["files"],
            "output": request["output"],
        }
    )


def validate_plan(plan: dict[str, Any], registry: Registry) -> None:
    if plan.get("schema_version") != "1.0":
        raise StalePlanError("Unsupported plan schema")
    if plan.get("registry_hash") != registry.registry_hash:
        raise StalePlanError("The operation registry changed; create a new plan and dry run")
    expected_hash = sha256_json(_plan_core(plan))
    if plan.get("plan_sha256") != expected_hash or plan.get("plan_id") != f"epm-{expected_hash[:32]}":
        raise StalePlanError("Plan content or identifier was modified")
    validate_base_url(str(plan.get("base_url", "")))
    operation = registry.get(str(plan.get("operation_id", "")))
    if operation["effect"] != plan.get("effect"):
        raise StalePlanError("Operation safety classification changed")
    matches = [item for item in operation["variants"] if item["id"] == plan.get("variant_id")]
    if not matches:
        raise StalePlanError("The selected API variant is no longer registered")
    variant = matches[0]
    if plan.get("version") != variant.get("version"):
        raise StalePlanError("The selected API version does not match the registered variant")
    request = plan.get("request")
    if not isinstance(request, dict):
        raise StalePlanError("Plan request must be an object")
    planned_files = request.get("files", {})
    if not isinstance(planned_files, dict):
        raise StalePlanError("Plan local files must be an object")
    for descriptor in planned_files.values():
        validate_file_descriptor_shape(descriptor)
    planned_output = request.get("output")
    if planned_output is not None and not isinstance(planned_output, dict):
        raise StalePlanError("Plan binary output binding must be an object or null")
    params = {
        "path": request.get("path_parameters", {}),
        "query": request.get("query", {}),
        "body": request.get("body", {}),
        "headers": request.get("headers", {}),
        "files": {name: value["path"] for name, value in planned_files.items()},
        "output": (
            {
                "path": planned_output.get("path"),
                "overwrite": planned_output.get("overwrite", False),
            }
            if planned_output is not None
            else {}
        ),
    }
    try:
        rebuilt = build_plan(
            registry,
            operation,
            variant,
            str(plan.get("base_url", "")),
            params,
            plan.get("context"),
            plan.get("route"),
            request_secret_bindings=plan.get("request_secret_bindings"),
        )
    except ValidationError as exc:
        raise StalePlanError(f"Plan no longer satisfies the registered operation contract: {exc}") from exc
    if rebuilt != plan:
        raise StalePlanError("Plan does not exactly match the registered operation contract")


def create_dry_run_preview(plan: dict[str, Any], registry: Registry) -> dict[str, Any]:
    validate_plan(plan, registry)
    preview = {
        "schema_version": "1.0",
        "preview_type": "oracle-epm-request-preview",
        "plan_id": plan["plan_id"],
        "plan_sha256": plan["plan_sha256"],
        "registry_hash": registry.registry_hash,
        "base_url": plan["base_url"],
        "operation_id": plan["operation_id"],
        "variant_id": plan["variant_id"],
        "version": plan["version"],
        "team": plan["team"],
        "category": plan["category"],
        "subcategory": plan["subcategory"],
        "effect": plan["effect"],
        "local_effect": plan["local_effect"],
        "auth_method": plan["auth_method"],
        "approval_required": plan["approval_required"],
        "coverage": "local-validation-and-request-preview",
        "preview": _request_preview(plan),
        "item_counts": _array_counts(plan["request"]["body"]),
        "warnings": [
            "No state-changing Oracle request was sent.",
            "Client-side dry run validates routing, version, path, required fields, and secret handling; it cannot guarantee server acceptance.",
            *plan.get("warnings", []),
        ],
    }
    return preview


def validate_execution_permission(
    plan: dict[str, Any],
    registry: Registry,
    receipt: dict[str, Any] | None,
    confirmation: str | None,
) -> None:
    """Compatibility wrapper for the state-change approval validator.

    New callers should import :mod:`epm_api_core.approval` directly because a
    private session binding secret is required to authenticate approval data.
    """

    del receipt, confirmation
    validate_plan(plan, registry)
    if plan.get("approval_required"):
        from .errors import PermissionRequired

        raise PermissionRequired(
            "Use the binding-authenticated approval validator for state-changing execution"
        )
