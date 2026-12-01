"""Two-level, business-authorized Oracle EPM REST command-line interface."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from .business import assert_query_business, canonical_business
from .canonical import pretty_json, sha256_json
from .errors import (
    AuthorizationError,
    EPMError,
    UnknownOutcome,
    ValidationError,
)
from .group_router import GroupRouter, validate_group_relpath
from .registry import ImplementationSnapshot, PLACEHOLDER, Registry
from .router import Router, select_variant
from .platform_security import set_private_descriptor


SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = SCRIPTS_ROOT.parent
GROUP_INDEX_PATH = SKILL_ROOT / "references" / "group-index.json"
OPERATION_INDEX_PATH = SKILL_ROOT / "references" / "operation-route-index.json"
INTEGRITY_PATH = SKILL_ROOT / "references" / "integrity-manifest.json"
ONTOLOGY_PATH = SCRIPTS_ROOT / "ontology.json"
RESERVED_CONTEXT_KEYS = {
    "auth_method",
    "business",
    "catalog_sha256",
    "environment_id",
    "environment_binding",
    "approval_state_dir",
    "group_applicable_businesses",
    "authentication_binding",
}
def _read_optional_json(path: str | None) -> dict[str, Any]:
    return _load_json(Path(path)) if path else {}


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Cannot load JSON file {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValidationError(f"JSON file must contain an object: {path}")
    return value


def _query_value(args: argparse.Namespace) -> str:
    query_file = getattr(args, "query_file", None)
    if query_file:
        return Path(query_file).read_text(encoding="utf-8").strip()
    return str(getattr(args, "query", "") or "").strip()


def _write_private_text(path: Path, rendered: str, force: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if force else os.O_EXCL)
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            set_private_descriptor(handle.fileno(), 0o600)
            handle.write(rendered)
    except FileExistsError as exc:
        raise ValidationError(f"Output exists; use --force to replace it: {path}") from exc
    except OSError as exc:
        raise ValidationError(f"Cannot securely write output {path}: {exc}") from exc


def _write_or_print(value: Any, output: str | None, force: bool = False) -> None:
    rendered = pretty_json(value)
    if not output:
        sys.stdout.write(rendered)
        return
    path = Path(output)
    _write_private_text(path, rendered, force)
    sys.stdout.write(pretty_json({"written": str(path.resolve())}))


def _write_dispatch_result(
    result: dict[str, Any],
    output: str | None,
    force: bool = False,
) -> None:
    """Persist the full response while returning any reviewed compact rendering."""

    if not output:
        _write_or_print(result, None, force)
        return
    path = Path(output)
    _write_private_text(path, pretty_json(result), force)
    compact: dict[str, Any] = {
        "written": str(path.resolve()),
        "state": result.get("state"),
        "operation_id": result.get("operation_id"),
        "effect": result.get("effect"),
        "local_effect": result.get("local_effect"),
    }
    response = result.get("result")
    if isinstance(response, dict):
        compact["http_status"] = response.get("http_status")
        compact["classification"] = response.get("classification")
    if isinstance(result.get("presentation"), dict):
        compact["presentation"] = result["presentation"]
    approval_request = result.get("approval_request")
    if isinstance(approval_request, dict):
        compact["plan_id"] = result.get("plan_id")
        compact["approval_request"] = approval_request
        compact["approval_bundle_path"] = str(path.resolve())
    sys.stdout.write(pretty_json(compact))


def _preflight_output(output: str | None, force: bool) -> None:
    if not output:
        return
    path = Path(output)
    if path.is_symlink():
        raise ValidationError(f"Output path must not be a symbolic link: {path}")
    if path.exists() and not path.is_file():
        raise ValidationError(f"Output path is not a regular file: {path}")
    if path.exists() and not force:
        raise ValidationError(f"Output exists; use --force to replace it: {path}")
    if path.parent.exists() and not path.parent.is_dir():
        raise ValidationError(f"Output parent is not a directory: {path.parent}")


def _integrity_manifest() -> dict[str, Any]:
    try:
        document = json.loads(INTEGRITY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Cannot load skill integrity manifest: {exc}") from exc
    if (
        not isinstance(document, dict)
        or document.get("schema_version") != "1.0"
        or document.get("manifest_type") != "epm-rest-skill-integrity"
        or document.get("path_base") != "package"
        or not isinstance(document.get("files"), dict)
    ):
        raise ValidationError("Invalid EPM REST skill integrity manifest")
    expected = sha256_json(
        {key: value for key, value in document.items() if key != "content_sha256"}
    )
    if document.get("content_sha256") != expected:
        raise ValidationError("Skill integrity manifest content hash is invalid")
    return document


def _expected_hash(integrity: dict[str, Any], path: Path) -> str:
    package_root = SKILL_ROOT.parent.resolve()
    absolute = Path(os.path.abspath(path))
    try:
        relative_path = absolute.relative_to(package_root)
        cursor = package_root
        for part in relative_path.parts:
            cursor /= part
            if cursor.is_symlink():
                raise ValidationError("Skill file must not use symlink ancestors")
        absolute.resolve().relative_to(package_root)
    except ValueError as exc:
        raise ValidationError("Skill file escaped the EPM package root") from exc
    relative = relative_path.as_posix()
    expected = integrity["files"].get(relative)
    if not isinstance(expected, str):
        raise ValidationError(f"Skill file is not registered for integrity: {relative}")
    return expected


def _verify_file(integrity: dict[str, Any], path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValidationError(f"Skill file must be a regular non-symlink: {path}")
    expected = _expected_hash(integrity, path)
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValidationError(f"Skill file integrity check failed: {path}")
    return actual


def _group_router(integrity: dict[str, Any]) -> GroupRouter:
    return GroupRouter(
        GROUP_INDEX_PATH,
        OPERATION_INDEX_PATH,
        group_index_sha256=_expected_hash(integrity, GROUP_INDEX_PATH),
        operation_index_sha256=_expected_hash(integrity, OPERATION_INDEX_PATH),
    )


def _group_registry(
    group: dict[str, Any],
    integrity: dict[str, Any],
    implementation_snapshot: ImplementationSnapshot | None = None,
) -> Registry:
    skill_relpath = group.get("skill_relpath")
    group_id = group.get("id")
    if not isinstance(skill_relpath, str) or not isinstance(group_id, str):
        raise ValidationError("Invalid selected group metadata")
    validate_group_relpath(group_id, skill_relpath)
    core_root = SKILL_ROOT.resolve()
    skill_path = core_root / skill_relpath
    if skill_path.is_symlink() or not skill_path.is_dir():
        raise ValidationError("Selected group path must be a regular non-symlink directory")
    if skill_path.resolve().parent != core_root:
        raise ValidationError("Selected group path escaped the Core root")
    registry_root = skill_path / "references" / "registry"
    manifest_path = registry_root / group_id / "operations.json"
    _verify_file(integrity, manifest_path)
    if implementation_snapshot is None:
        implementation_snapshot = Registry.snapshot_implementation(SCRIPTS_ROOT)
    implementation_hashes = Registry._snapshot_sha256(SCRIPTS_ROOT, implementation_snapshot)
    for relative, implementation_path in Registry._implementation_paths(SCRIPTS_ROOT).items():
        if implementation_hashes[relative] != _expected_hash(integrity, implementation_path):
            raise ValidationError(f"Skill file integrity check failed: {implementation_path}")
    registry = Registry.load(
        registry_root,
        implementation_root=SCRIPTS_ROOT,
        implementation_snapshot=implementation_snapshot,
    )
    if len(registry.operations) != group.get("operation_count"):
        raise ValidationError(
            f"Group operation count mismatch for {group_id}; rebuild the indexes"
        )
    if len(registry.teams) != 1 or registry.teams[0]["id"] != group_id:
        raise ValidationError(f"Group registry identity mismatch for {group_id}")
    return registry


def _environment_registry_path(args: argparse.Namespace) -> Path:
    configured = getattr(args, "environment_registry", None)
    if not configured:
        raise ValidationError("Provide --environment-registry")
    path = Path(configured).expanduser()
    if not path.is_absolute():
        raise ValidationError("--environment-registry must be an absolute path")
    return path


def _session_credential_files(args: argparse.Namespace, environment_id: str,
                              environment: dict[str, Any]) -> tuple[Path, Path]:
    """Delegate private session layout resolution to the shared Auth skill."""
    from .auth_bridge import session_credential_files
    return session_credential_files(_environment_registry_path(args), environment_id, environment)


def _environment_with_id(
    args: argparse.Namespace,
    environment_id: str | None,
) -> tuple[str, dict[str, Any]]:
    from .authz import load_environment_registry

    environments = load_environment_registry(_environment_registry_path(args))
    if environment_id is None:
        if len(environments) != 1:
            raise ValidationError(
                "Provide --environment only when the registry contains multiple "
                "environments"
            )
        environment_id = next(iter(environments))
    try:
        environment = dict(environments[environment_id])
    except KeyError as exc:
        raise AuthorizationError(
            f"Environment is not registered: {environment_id}"
        ) from exc
    return environment_id, environment


def _route_group(
    router: GroupRouter,
    *,
    query: str,
    business: str,
    explicit_group: str | None,
    explicit_operation: str | None,
) -> dict[str, Any]:
    assert_query_business(query, business)
    if explicit_operation and not explicit_group:
        raise ValidationError("--operation requires an explicit --group")
    return router.resolve(
        query,
        business=business,
        explicit_group=explicit_group,
    )


def _verify_live_authorization(
    args: argparse.Namespace, *, environment_id: str, environment: dict[str, Any],
    business: str, group: dict[str, Any], catalog_sha256: str,
) -> Any:
    from .authz import resolve_session
    return resolve_session(registry_path=_environment_registry_path(args),
        environment_id=environment_id, environment=environment, business=business,
        group_id=group["id"], applicable_businesses=group["applicable_businesses"],
        catalog_sha256=catalog_sha256, timeout=getattr(args, "timeout", 60.0))


def _operation_resolution(
    args: argparse.Namespace,
    *,
    registry: Registry,
    group: dict[str, Any],
    query: str,
    context: dict[str, Any],
    operation_hint: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    operation_id = getattr(args, "operation", None)
    if operation_id:
        operation = registry.get(operation_id)
        route = {
            "operation_id": operation_id,
            "team": group["id"],
            "selection": "explicit-operation",
            "registry_hash": registry.registry_hash,
        }
    elif operation_hint:
        hinted_operation = registry.get(operation_hint)
        operation = hinted_operation
        route = {
            "operation_id": operation_hint,
            "team": group["id"],
            "selection": "reviewed-operation-route-index",
            "registry_hash": registry.registry_hash,
        }
    else:
        route = Router(registry, ONTOLOGY_PATH).resolve(
            query,
            context=context,
            team=group["id"],
        )
        operation = registry.get(route["operation_id"])
    business = context.get("business")
    applicable_businesses = operation.get(
        "applicable_businesses", group["applicable_businesses"]
    )
    if isinstance(business, str) and business not in applicable_businesses:
        raise ValidationError(
            f"Operation {operation['id']} is not applicable to business process {business}"
        )
    variant = select_variant(
        operation,
        context,
        getattr(args, "version", None),
    )
    return route, operation, variant


def _input_contract(
    operation: dict[str, Any],
    variant: dict[str, Any],
) -> dict[str, Any]:
    """Return the selected operation's compact, non-secret caller contract.

    ``resolve`` is intended to be sufficient for an agent to prepare parameters.
    Keeping this projection in CLI output avoids a second model-driven read of the
    leaf skill or its executable registry.
    """

    required = list(variant.get("required", []))
    require_any = [list(values) for values in variant.get("require_any", [])]
    conditional_required = []
    for condition in variant.get("conditional_required", []):
        projected_condition = {
            "field": condition["field"],
            "required": list(condition["required"]),
        }
        for selector in ("equals", "present"):
            if selector in condition:
                projected_condition[selector] = condition[selector]
        conditional_required.append(projected_condition)
    path_required = sorted(set(PLACEHOLDER.findall(variant["path"])))
    response_mode = variant.get("response_mode", "auto")
    output_required = response_mode == "binary-file"
    file_bindings = []
    for binding in variant.get("file_bindings", []):
        projected = {
            key: binding[key]
            for key in (
                "name",
                "part_name",
                "content_type",
                "max_bytes",
                "required",
                "allow_empty",
            )
            if key in binding
        }
        projected.setdefault("required", False)
        projected.setdefault("content_type", "application/octet-stream")
        file_bindings.append(projected)
    return {
        "params_required": bool(
            required
            or require_any
            or path_required
            or output_required
            or any(binding["required"] for binding in file_bindings)
        ),
        "required": required,
        "path_required": path_required,
        "require_any": require_any,
        "conditional_required": conditional_required,
        "fixed_body_scopes": {
            field: {
                value: list(businesses)
                for value, businesses in sorted(scopes.items())
            }
            for field, scopes in sorted(
                variant.get("fixed_body_scopes", {}).items()
            )
        },
        "mutually_exclusive": [
            list(values) for values in variant.get("mutually_exclusive", [])
        ],
        "forbidden": list(variant.get("forbidden", [])),
        "types": dict(sorted(variant.get("types", {}).items())),
        "enums": dict(sorted(variant.get("enums", {}).items())),
        "item_rules": list(variant.get("item_rules", [])),
        "allowed_headers": list(variant.get("allowed_headers", [])),
        "file_bindings": file_bindings,
        "body_encoding": variant.get("body_encoding", "json"),
        "response_mode": response_mode,
        "output": {
            "allowed": output_required,
            "required": output_required,
            "required_fields": ["path"] if output_required else [],
            "types": (
                {"path": "string", "overwrite": "boolean"}
                if output_required
                else {}
            ),
            "response_media_types": list(variant.get("response_media_types", [])),
            "max_response_bytes": (
                variant.get("max_response_bytes")
                if output_required
                else None
            ),
        },
        "variant_conditions": {
            "when": dict(variant.get("when", {})),
            "forbid_when": dict(variant.get("forbid_when", {})),
        },
        "warnings": [
            *operation.get("warnings", []),
            *variant.get("warnings", []),
        ],
    }


def _build_authorized_plan(
    args: argparse.Namespace,
) -> tuple[dict[str, Any], Registry, Any]:
    from .authz import environment_business
    from .planner import make_plan
    environment_id, environment = _environment_with_id(
        args,
        getattr(args, "environment", None),
    )
    requested_business = getattr(args, "business", None)
    business = environment_business(environment, requested_business)
    if requested_business and canonical_business(requested_business) != business:
        raise AuthorizationError(
            "Requested business does not match the registered environment"
        )

    integrity = _integrity_manifest()
    group_router = _group_router(integrity)
    query = _query_value(args)
    group_route = _route_group(
        group_router,
        query=query,
        business=business,
        explicit_group=getattr(args, "group", None),
        explicit_operation=getattr(args, "operation", None),
    )
    group = group_route["group"]
    user_context = _read_optional_json(getattr(args, "context", None))
    conflicts = sorted(set(user_context) & RESERVED_CONTEXT_KEYS)
    if conflicts:
        raise ValidationError(
            "Context contains security-reserved fields: " + ", ".join(conflicts)
        )
    route_context = {
        **user_context,
        "auth_method": environment["auth_method"],
        "business": business,
        "catalog_sha256": integrity["content_sha256"],
        "environment_id": environment_id,
        "environment_binding": environment,
        "approval_state_dir": str(
            _environment_registry_path(args).resolve().parent
        ),
        "group_applicable_businesses": group["applicable_businesses"],
    }
    registry = _group_registry(group, integrity)
    route, operation, _ = _operation_resolution(
        args,
        registry=registry,
        group=group,
        query=query,
        context=route_context,
        operation_hint=group_route.get("operation_hint"),
    )
    route["selection"] = (
        f"{group_route['selection']}+{route.get('selection', 'operation-router')}"
    )
    params = _read_optional_json(getattr(args, "params", None))
    authorization = _verify_live_authorization(
        args,
        environment_id=environment_id,
        environment=environment,
        business=business,
        group=group,
        catalog_sha256=integrity["content_sha256"],
    )
    context = {
        **route_context,
        "authentication_binding": authorization.context,
    }
    plan = make_plan(
        registry,
        operation["id"],
        environment["base_url"],
        params,
        context,
        explicit_version=getattr(args, "version", None),
        route=route,
        secret_binding_key=authorization.binding_secret,
    )
    return plan, registry, authorization


def _load_execution_bundle(
    args: argparse.Namespace,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if getattr(args, "bundle", None):
        bundle = _load_json(Path(args.bundle))
        if not isinstance(bundle.get("plan"), dict):
            raise ValidationError("Execution bundle has no immutable plan")
        approval_request = bundle.get("approval_request")
        if approval_request is None:
            return bundle["plan"], None
        if (
            bundle.get("dispatch_type") != "oracle-epm-dispatch"
            or bundle.get("state") != "APPROVAL_REQUIRED"
            or not isinstance(approval_request, dict)
        ):
            raise ValidationError("Execution bundle is not approval-ready")
        return bundle["plan"], approval_request
    plan = _load_json(Path(args.plan))
    return plan, None


def _execution_context(
    args: argparse.Namespace,
    plan: dict[str, Any],
) -> tuple[dict[str, Any], Registry, Any]:
    context = plan.get("context")
    if not isinstance(context, dict):
        raise AuthorizationError("Plan has no bound authorization context")
    group_id = plan.get("team")
    environment_id = context.get("environment_id")
    business_value = context.get("business")
    credential_binding = context.get("authentication_binding")
    approval_state_dir = context.get("approval_state_dir")
    if (
        not isinstance(group_id, str)
        or not isinstance(environment_id, str)
        or not isinstance(business_value, str)
        or not isinstance(credential_binding, dict)
        or not isinstance(approval_state_dir, str)
    ):
        raise AuthorizationError("Plan security binding is incomplete")

    integrity = _integrity_manifest()
    group_router = _group_router(integrity)
    group = group_router.get(group_id)
    selected_environment_id, environment = _environment_with_id(
        args,
        environment_id,
    )
    if selected_environment_id != environment_id:
        raise AuthorizationError(
            "Plan environment no longer matches the session registry"
        )
    business = canonical_business(business_value)
    if plan.get("base_url") != environment["base_url"]:
        raise AuthorizationError(
            "Plan target no longer matches the registered environment"
        )
    if context.get("environment_binding") != environment:
        raise AuthorizationError(
            "Plan environment binding no longer matches the protected registry"
        )
    current_approval_state_dir = str(
        _environment_registry_path(args).resolve().parent
    )
    if approval_state_dir != current_approval_state_dir:
        raise AuthorizationError(
            "Plan approval ledger binding no longer matches the private session"
        )
    if (
        plan.get("auth_method") not in ("basic", "oauth2")
        or plan["auth_method"] != environment["auth_method"]
    ):
        raise AuthorizationError("Plan authentication method does not match the EPM session")
    if context.get("catalog_sha256") != integrity["content_sha256"]:
        raise AuthorizationError(
            "Plan catalog binding no longer matches the deployed EPM catalog"
        )
    registry = _group_registry(group, integrity)
    from .planner import validate_plan

    validate_plan(plan, registry)
    authorization = _verify_live_authorization(
        args,
        environment_id=environment_id,
        environment=environment,
        business=business,
        group=group,
        catalog_sha256=integrity["content_sha256"],
    )
    if credential_binding != authorization.context:
        raise AuthorizationError(
            "Plan is not bound to the current Oracle EPM credential"
        )
    return environment, registry, authorization


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epm_api.py",
        description="Lazy-routed, business-authorized Oracle EPM REST client",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    lint = sub.add_parser("lint", help="Validate indexes and one or all group registries")
    lint.add_argument("--group")

    catalog = sub.add_parser("catalog", help="List groups or one group's operations")
    catalog.add_argument("--business", default="Planning")
    catalog.add_argument("--group")
    catalog.add_argument("--category")

    route = sub.add_parser("route", help="Resolve only the group routing tier")
    route_query = route.add_mutually_exclusive_group(required=True)
    route_query.add_argument("--query")
    route_query.add_argument("--query-file")
    route.add_argument("--business", default="Planning")
    route.add_argument("--group")

    resolve = sub.add_parser("resolve", help="Resolve one operation without network access")
    resolve_query = resolve.add_mutually_exclusive_group(required=True)
    resolve_query.add_argument("--query")
    resolve_query.add_argument("--query-file")
    resolve.add_argument("--business", default="Planning")
    resolve.add_argument("--group")
    resolve.add_argument("--context")
    resolve.add_argument("--version")

    for command_name, help_text in (
        ("plan", "Create an immutable authorized plan without sending a request"),
        (
            "dispatch",
            "Execute an authorized read/download or create a state-change approval bundle",
        ),
    ):
        command = sub.add_parser(command_name, help=help_text, allow_abbrev=False)
        intent = command.add_mutually_exclusive_group(required=True)
        intent.add_argument("--query")
        intent.add_argument("--query-file")
        intent.add_argument("--operation")
        command.add_argument("--group")
        command.add_argument("--business")
        command.add_argument(
            "--environment",
            help="Required only when the registry contains multiple environments",
        )
        command.add_argument("--environment-registry")
        command.add_argument("--context")
        command.add_argument("--params")
        command.add_argument("--version")
        command.add_argument("--output")
        command.add_argument("--force", action="store_true")
        if command_name == "dispatch":
            command.add_argument("--timeout", type=float, default=60.0)
            proxy_mode = command.add_mutually_exclusive_group()
            proxy_mode.add_argument(
                "--use-runtime-proxy",
                action="store_true",
                help="Use the current approved runtime HTTPS proxy for this exact EPM origin and registered reads only",
            )
            proxy_mode.add_argument(
                "--trusted-read-proxy-config",
                help="Explicitly approved private proxy profile, scoped to one EPM origin and registered reads only",
            )
            command.add_argument(
                "--use-curl-read-transport",
                action="store_true",
                help="Explicitly use curl for registered JSON reads through the selected approved proxy; no fallback",
            )

    dry = sub.add_parser("dry-run", help="Preview one immutable plan without executing it")
    dry.add_argument("--plan", required=True)
    dry.add_argument("--output")
    dry.add_argument("--force", action="store_true")

    execute = sub.add_parser(
        "execute",
        help="Execute one read plan or one explicitly approved state-change bundle",
        allow_abbrev=False,
    )
    source = execute.add_mutually_exclusive_group(required=True)
    source.add_argument("--plan")
    source.add_argument("--bundle")
    execute.add_argument("--environment-registry")
    execute.add_argument(
        "--approve-request-id",
        help="Exact unique approval request ID shown by mutation dispatch",
    )
    execute.add_argument("--timeout", type=float, default=60.0)
    execute.add_argument(
        "--use-runtime-proxy",
        action="store_true",
        help="Use the current approved runtime HTTPS proxy for the exact origin of an approval-gated mutation",
    )
    execute.add_argument(
        "--use-curl-approved-transport",
        action="store_true",
        help="Use curl for an approved JSON mutation through the runtime proxy; reserve approval before launch, never retry",
    )
    execute.add_argument("--output")
    execute.add_argument("--force", action="store_true")
    return parser


def run(args: argparse.Namespace) -> Any:
    if args.command == "lint":
        integrity = _integrity_manifest()
        router = _group_router(integrity)
        selected = [router.get(args.group)] if args.group else list(router.groups.values())
        implementation_snapshot = Registry.snapshot_implementation(SCRIPTS_ROOT)
        operation_count = 0
        for group in selected:
            registry = _group_registry(group, integrity, implementation_snapshot)
            operation_count += len(registry.operations)
            _verify_file(
                integrity,
                SKILL_ROOT
                / group["skill_relpath"]
                / "references"
                / "documentation.json",
            )
        selected_prefixes = {
            f"Core/{group['skill_relpath']}/" for group in selected
        }
        unselected_prefixes = tuple(
            f"Core/{group['skill_relpath']}/"
            for group in router.groups.values()
            if f"Core/{group['skill_relpath']}/" not in selected_prefixes
        )
        verified_files = 0
        for relative in sorted(integrity["files"]):
            if relative.startswith(unselected_prefixes):
                continue
            _verify_file(integrity, SKILL_ROOT.parent / relative)
            verified_files += 1
        return {
            "status": "PASS",
            "groups_validated": len(selected),
            "operation_records_validated": operation_count,
            "integrity_files_validated": verified_files,
            "source_workbook_sha256": integrity["source_workbook_sha256"],
            "lazy_scope": args.group or "explicit-full-maintenance-lint",
        }

    if args.command == "catalog":
        business = canonical_business(args.business)
        integrity = _integrity_manifest()
        router = _group_router(integrity)
        if not args.group:
            groups = [
                {
                    "id": group["id"],
                    "name": group["name"],
                    "applicable_businesses": group["applicable_businesses"],
                    "operation_count": group["operation_count"],
                }
                for group in router.groups.values()
                if business in group["applicable_businesses"]
            ]
            return {"business": business, "groups": groups, "knowledge_bases_loaded": 0}
        group = router.resolve("", business=business, explicit_group=args.group)["group"]
        registry = _group_registry(group, integrity)
        operations = []
        for operation in registry.operations:
            if args.category and operation["category"] != args.category:
                continue
            applicable_businesses = operation.get(
                "applicable_businesses", group["applicable_businesses"]
            )
            if business not in applicable_businesses:
                continue
            operation_record = {
                "id": operation["id"],
                "summary": operation["summary"],
                "effect": operation["effect"],
                "category": operation["category"],
                "subcategory": operation["subcategory"],
                "applicable_businesses": applicable_businesses,
                "versions": [variant["version"] for variant in operation["variants"]],
            }
            if "description" in operation:
                operation_record["description"] = operation["description"]
            if "documentation_sources" in operation:
                operation_record["sources"] = operation["sources"]
                operation_record["documentation_sources"] = operation["documentation_sources"]
            operations.append(operation_record)
        return {
            "business": business,
            "group": group["id"],
            "operations": operations,
            "knowledge_bases_loaded": 1,
        }

    if args.command in {"route", "resolve"}:
        business = canonical_business(args.business)
        integrity = _integrity_manifest()
        group_router = _group_router(integrity)
        query = _query_value(args)
        group_route = _route_group(
            group_router,
            query=query,
            business=business,
            explicit_group=args.group,
            explicit_operation=None,
        )
        group = group_route["group"]
        if args.command == "route":
            return {
                "business": business,
                "group": {
                    "id": group["id"],
                    "name": group["name"],
                    "skill_relpath": group["skill_relpath"],
                },
                "selection": group_route["selection"],
                "operation_route_index_loaded": group_router.operation_index_loaded,
                "knowledge_bases_loaded": 0,
            }
        context = {**_read_optional_json(args.context), "business": business}
        registry = _group_registry(group, integrity)
        route, operation, variant = _operation_resolution(
            args,
            registry=registry,
            group=group,
            query=query,
            context=context,
            operation_hint=group_route.get("operation_hint"),
        )
        return {
            "business": business,
            "group": {
                "id": group["id"],
                "name": group["name"],
                "skill_relpath": group["skill_relpath"],
            },
            "operation": {
                "id": operation["id"],
                "summary": operation["summary"],
                **(
                    {"description": operation["description"]}
                    if "description" in operation
                    else {}
                ),
                "effect": operation["effect"],
            },
            "variant": {
                "id": variant["id"],
                "version": variant["version"],
                "method": variant["method"],
                "path": variant["path"],
            },
            "input_contract": _input_contract(operation, variant),
            "sources": operation["sources"],
            **(
                {"documentation_sources": operation["documentation_sources"]}
                if "documentation_sources" in operation else {}
            ),
            "route": route,
            "knowledge_bases_loaded": 1,
        }

    if args.command == "plan":
        plan, _, _ = _build_authorized_plan(args)
        _write_or_print(plan, args.output, args.force)
        return None

    if args.command == "dispatch":
        from .client import EPMClient
        from .approval import create_approval_request
        from .presentation import present_response

        use_curl_read_transport = getattr(args, "use_curl_read_transport", False)
        proxy_config = getattr(args, "trusted_read_proxy_config", None)
        if use_curl_read_transport and not (
            proxy_config or getattr(args, "use_runtime_proxy", False)
        ):
            raise ValidationError(
                "Curl read transport requires --use-runtime-proxy or --trusted-read-proxy-config"
            )
        _preflight_output(args.output, args.force)
        plan, registry, authorization = _build_authorized_plan(args)
        trusted_read_proxy = None
        if proxy_config:
            from .trusted_proxy import load_trusted_read_proxy

            trusted_read_proxy = load_trusted_read_proxy(proxy_config)
        elif getattr(args, "use_runtime_proxy", False):
            from .trusted_proxy import runtime_read_proxy

            trusted_read_proxy = runtime_read_proxy(plan["base_url"])
        if trusted_read_proxy is not None:
            trusted_read_proxy.validate_plan_scope(plan)
        if use_curl_read_transport:
            request = plan["request"]
            if (
                request.get("body_encoding", "json") != "json"
                or request.get("response_mode", "auto") != "auto"
                or request.get("files")
            ):
                raise ValidationError(
                    "Curl read transport supports registered JSON reads only; file transfers are unsupported"
                )
        if plan["approval_required"]:
            approval_request = create_approval_request(
                plan,
                registry,
                authorization.binding_secret,
            )
            result = {
                "schema_version": "1.0",
                "dispatch_type": "oracle-epm-dispatch",
                "state": "APPROVAL_REQUIRED",
                "operation_id": plan["operation_id"],
                "variant_id": plan["variant_id"],
                "plan_id": plan["plan_id"],
                "effect": plan["effect"],
                "local_effect": plan["local_effect"],
                "plan": plan,
                "approval_request": approval_request,
                "approval_control": "one-time-exact-request-id",
                "approval_prompt": (
                    f"{approval_request['description']} To approve, provide the exact "
                    f"request ID: {approval_request['approval_request_id']}"
                ),
            }
        else:
            try:
                response = EPMClient(
                    timeout=args.timeout, trusted_read_proxy=trusted_read_proxy,
                    use_curl_read_transport=use_curl_read_transport,
                ).execute(
                    plan,
                    registry,
                    authorization=authorization,
                )
            except EPMError as exc:
                if not isinstance(exc.response, dict):
                    raise
                result = {
                    "schema_version": "1.0",
                    "dispatch_type": "oracle-epm-dispatch",
                    "state": "FAILED",
                    "operation_id": plan["operation_id"],
                    "variant_id": plan["variant_id"],
                    "plan_id": plan["plan_id"],
                    "effect": plan["effect"],
                    "local_effect": plan["local_effect"],
                    "request_sent": exc.request_sent,
                    "error": {
                        "type": type(exc).__name__,
                        "message": str(exc),
                        "exit_code": exc.exit_code,
                    },
                    "result": exc.response,
                }
                try:
                    _write_dispatch_result(result, args.output, args.force)
                except (OSError, ValidationError) as output_error:
                    exc.persistence_error = (
                        "The safe Oracle response could not be written "
                        f"locally ({type(output_error).__name__})"
                    )
                raise
            result = {
                "schema_version": "1.0",
                "dispatch_type": "oracle-epm-dispatch",
                "state": "COMPLETED",
                "operation_id": plan["operation_id"],
                "variant_id": plan["variant_id"],
                "plan_id": plan["plan_id"],
                "effect": plan["effect"],
                "local_effect": plan["local_effect"],
                "result": response,
            }
            presentation = present_response(plan["operation_id"], response)
            if presentation is not None:
                result["presentation"] = presentation
        _write_dispatch_result(result, args.output, args.force)
        return None

    if args.command == "dry-run":
        from .planner import create_dry_run_preview

        plan = _load_json(Path(args.plan))
        integrity = _integrity_manifest()
        group = _group_router(integrity).get(str(plan.get("team", "")))
        registry = _group_registry(group, integrity)
        preview = create_dry_run_preview(plan, registry)
        _write_or_print(preview, args.output, args.force)
        return None

    if args.command == "execute":
        from .client import EPMClient

        use_curl_approved_transport = getattr(args, "use_curl_approved_transport", False)
        use_runtime_proxy = getattr(args, "use_runtime_proxy", False)
        if use_curl_approved_transport and not use_runtime_proxy:
            raise ValidationError("Approved curl transport requires --use-runtime-proxy")
        _preflight_output(args.output, args.force)
        plan, approval_request = _load_execution_bundle(args)
        _, registry, authorization = _execution_context(args, plan)
        trusted_mutation_proxy = None
        if use_runtime_proxy:
            from .trusted_proxy import runtime_mutation_proxy

            trusted_mutation_proxy = runtime_mutation_proxy(plan["base_url"])
            trusted_mutation_proxy.validate_plan_scope(plan)
        try:
            result = EPMClient(
                timeout=args.timeout,
                trusted_mutation_proxy=trusted_mutation_proxy,
                use_curl_approved_transport=use_curl_approved_transport,
            ).execute(
                plan,
                registry,
                authorization=authorization,
                approval_request=approval_request,
                approved_request_id=args.approve_request_id,
            )
        except EPMError as exc:
            if not isinstance(exc.response, dict):
                raise
            execution_result = {
                "schema_version": "1.0",
                "execution_type": "oracle-epm-execution",
                "state": "FAILED",
                "operation_id": plan["operation_id"],
                "variant_id": plan["variant_id"],
                "plan_id": plan["plan_id"],
                "effect": plan["effect"],
                "local_effect": plan["local_effect"],
                "request_sent": exc.request_sent,
                "error": {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "exit_code": exc.exit_code,
                },
                "result": exc.response,
            }
            if args.output:
                try:
                    _write_or_print(execution_result, args.output, args.force)
                except (OSError, ValidationError) as output_error:
                    exc.persistence_error = (
                        "The safe Oracle response could not be written "
                        f"locally ({type(output_error).__name__})"
                    )
            raise
        try:
            _write_or_print(result, args.output, args.force)
        except (OSError, ValidationError) as exc:
            if plan.get("state_changing"):
                raise UnknownOutcome(
                    "Oracle processed the state-changing request response, but the local "
                    "result could not be recorded. Do not retry; verify state with a "
                    "registered read operation."
                ) from exc
            raise
        return None

    raise ValidationError(f"Unsupported command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = run(args)
        if result is not None:
            sys.stdout.write(pretty_json(result))
        return 0
    except EPMError as exc:
        error_result = {
            "error": type(exc).__name__,
            "message": str(exc),
            "exit_code": exc.exit_code,
        }
        if exc.request_sent:
            error_result["request_sent"] = True
        if isinstance(exc.response, dict):
            error_result["response"] = exc.response
        persistence_error = getattr(exc, "persistence_error", None)
        if isinstance(persistence_error, str):
            error_result["persistence_error"] = persistence_error
        sys.stderr.write(pretty_json(error_result))
        return exc.exit_code
    except (OSError, json.JSONDecodeError) as exc:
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
