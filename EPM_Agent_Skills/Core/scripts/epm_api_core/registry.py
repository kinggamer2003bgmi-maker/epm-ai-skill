"""Load and validate team-owned operation manifests."""

from __future__ import annotations

import hashlib
import json
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .canonical import sha256_json
from .errors import ValidationError
from .intent import ALLOWED_EFFECTS
from .text import normalize_text
from .user_activity import USER_ACTIVITY_PATHS


MUTATING_EFFECTS = ALLOWED_EFFECTS - {"read"}
ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
ALLOWED_RESPONSE_PROFILES = {
    "http-only",
    "migration",
    "sync-zero",
    "planning-job",
    "report-job",
    "edm-job",
}
ALLOWED_BODY_ENCODINGS = {"json", "form", "raw", "multipart", "fixed-raw"}
ALLOWED_RESPONSE_MODES = {"auto", "binary-file"}
ALLOWED_BUSINESSES = {
    "Planning",
    "FreeForm",
    "FCCS",
    "TRCS",
    "PCMCS",
    "EPCMCS",
    "ARCS",
    "NR",
    "EDMCS",
}
PARAMETER_PREFIXES = ("body.", "query.", "headers.", "path.")
PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9_]*)\}")
ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")
OPERATION_KEYS = {
    "id",
    "category",
    "subcategory",
    "summary",
    "description",
    "effect",
    "dry_run",
    "aliases",
    "negative_phrases",
    "keywords",
    "sources",
    "documentation_sources",
    "warnings",
    "applicable_businesses",
    "variants",
}
VARIANT_KEYS = {
    "id",
    "version",
    "method",
    "path",
    "priority",
    "default",
    "when",
    "forbid_when",
    "required",
    "require_any",
    "mutually_exclusive",
    "types",
    "enums",
    "forbidden",
    "fixed_body",
    "fixed_body_scopes",
    "fixed_query",
    "item_rules",
    "open_objects",
    "allowed_headers",
    "accept_media_types",
    "body_encoding",
    "send_empty_json_body",
    "fixed_raw_body",
    "approval_required",
    "content_type",
    "file_bindings",
    "response_mode",
    "response_media_types",
    "max_response_bytes",
    "response_profile",
    "warnings",
    "status",
    "conditional_required",
}
ITEM_RULE_KEYS = {
    "path",
    "fields",
    "required",
    "types",
    "formats",
    "unique_by",
    "conditional_required",
    "conditional_secrets",
    "open_objects",
}
MAX_FIXED_RAW_BODY_BYTES = 16 * 1024
CONDITIONAL_EQUAL_RULE_KEYS = frozenset({"field", "equals", "required"})
CONDITIONAL_PRESENT_RULE_KEYS = frozenset({"field", "present", "required"})
CONDITIONAL_SECRET_RULE_KEYS = {"field", "values", "secret_field"}
FILE_BINDING_KEYS = {
    "name",
    "part_name",
    "content_type",
    "max_bytes",
    "required",
    "allow_empty",
}
MEDIA_TYPE = re.compile(r"^[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_IMPLEMENTATION_SNAPSHOT_SEAL = object()


@dataclass(frozen=True)
class ImplementationSnapshot:
    """Opaque, same-process snapshot of implementation bytes and file identities."""

    root: Path
    files: tuple[tuple[str, str, tuple[int, int, int, int, int]], ...]
    _seal: object = field(repr=False, compare=False)


@dataclass(frozen=True)
class Registry:
    operations: tuple[dict[str, Any], ...]
    teams: tuple[dict[str, Any], ...]
    surfaces: tuple[dict[str, Any], ...]
    registry_hash: str
    root: Path
    _operations_by_id: dict[str, dict[str, Any]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "_operations_by_id",
            {operation["id"]: operation for operation in self.operations},
        )

    @classmethod
    def load(
        cls,
        root: Path,
        implementation_root: Path | None = None,
        *,
        implementation_snapshot: ImplementationSnapshot | None = None,
    ) -> "Registry":
        root = root.resolve()
        operations: list[dict[str, Any]] = []
        teams: list[dict[str, Any]] = []
        surfaces: list[dict[str, Any]] = []

        manifests = sorted(root.glob("*/operations.json"), key=lambda p: p.as_posix())
        if not manifests:
            raise ValidationError(f"No team manifests found under {root}")

        for path in manifests:
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValidationError(f"Cannot load {path}: {exc}") from exc
            if document.get("schema_version") != "1.0":
                raise ValidationError(f"Unsupported schema_version in {path}")
            if set(document) != {"schema_version", "team", "operations"}:
                raise ValidationError(f"Unknown or missing top-level manifest field in {path}")
            team = document.get("team")
            if not isinstance(team, dict) or not team.get("id"):
                raise ValidationError(f"Missing team metadata in {path}")
            if set(team) != {"id", "display_name", "description"}:
                raise ValidationError(f"Unknown or missing team metadata field in {path}")
            if not isinstance(document.get("operations"), list):
                raise ValidationError(f"operations must be an array in {path}")
            team = {**team, "manifest": path.relative_to(root).as_posix()}
            teams.append(team)
            for raw in document.get("operations", []):
                operation = dict(raw)
                operation["team"] = team["id"]
                operation["manifest"] = path.relative_to(root).as_posix()
                operations.append(operation)

            surface_path = path.with_name("surfaces.json")
            if surface_path.exists():
                try:
                    surface_doc = json.loads(surface_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ValidationError(f"Cannot load {surface_path}: {exc}") from exc
                for surface in surface_doc.get("surfaces", []):
                    surfaces.append({**surface, "team": team["id"]})

        operations.sort(key=lambda item: item.get("id", ""))
        teams.sort(key=lambda item: item["id"])
        surfaces.sort(key=lambda item: item.get("api_id", ""))
        implementation_root = (implementation_root or root.parent).resolve()
        cls._validate(
            operations, teams, surfaces,
            documentation_root=implementation_root.parent,
        )
        if implementation_snapshot is None:
            resolved_implementation_sha256 = {
                relative: hashlib.sha256(path.read_bytes()).hexdigest()
                for relative, path in cls._implementation_paths(
                    implementation_root
                ).items()
            }
        else:
            resolved_implementation_sha256 = cls._snapshot_sha256(
                implementation_root,
                implementation_snapshot,
            )
        hash_input = {
            "operations": operations,
            "teams": teams,
            "surfaces": surfaces,
            "implementation_sha256": resolved_implementation_sha256,
        }
        return cls(
            tuple(operations),
            tuple(teams),
            tuple(surfaces),
            sha256_json(hash_input),
            root,
        )

    @staticmethod
    def _implementation_paths(implementation_root: Path) -> dict[str, Path]:
        """Fingerprint Core and its sibling Auth implementation together.

        Standalone registry fixtures may supply their own implementation directory;
        the deployed Core/scripts layout always requires the shared Auth skill.
        """
        implementation_root = implementation_root.resolve()
        package_layout = (
            implementation_root.name == "scripts"
            and implementation_root.parent.name == "Core"
        )
        relative_root = implementation_root
        extra_paths: list[Path] = []
        if package_layout:
            relative_root = implementation_root.parent.parent
            auth_root = relative_root / "Auth"
            auth_scripts = auth_root / "scripts"
            auth_module = auth_scripts / "epm_auth_core"
            for directory in (auth_root, auth_scripts, auth_module):
                if directory.is_symlink() or not directory.is_dir():
                    raise ValidationError(
                        "Core requires the sibling Auth skill at Auth/scripts/epm_auth_core"
                    )
            for required in ("__init__.py", "provider.py", "credentials.py"):
                if not (auth_module / required).is_file():
                    raise ValidationError("The sibling Auth skill implementation is incomplete")
            extra_paths = [
                implementation_root / "epm_api.py",
                *auth_scripts.glob("*.py"),
                *auth_module.glob("*.py"),
            ]
        candidates = sorted(
            [
                *(implementation_root / "epm_api_core").glob("*.py"),
                implementation_root / "ontology.json",
                *extra_paths,
            ],
            key=lambda path: path.as_posix(),
        )
        paths: dict[str, Path] = {}
        for path in candidates:
            if path.is_symlink():
                raise ValidationError(f"Implementation file must be a regular non-symlink: {path}")
            if path.is_file():
                paths[path.relative_to(relative_root).as_posix()] = path
        return paths

    @staticmethod
    def _file_identity(path: Path) -> tuple[int, int, int, int, int]:
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise ValidationError(
                f"Implementation file must be a regular non-symlink: {path}"
            )
        return (
            metadata.st_dev,
            metadata.st_ino,
            metadata.st_size,
            metadata.st_mtime_ns,
            metadata.st_ctime_ns,
        )

    @classmethod
    def snapshot_implementation(
        cls,
        implementation_root: Path,
    ) -> ImplementationSnapshot:
        """Hash implementation bytes once for reuse within one stable process run."""

        implementation_root = implementation_root.resolve()
        files = []
        for relative, path in cls._implementation_paths(implementation_root).items():
            before = cls._file_identity(path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            after = cls._file_identity(path)
            if before != after:
                raise ValidationError(
                    f"Implementation file changed while being hashed: {path}"
                )
            files.append((relative, digest, after))
        return ImplementationSnapshot(
            implementation_root,
            tuple(files),
            _IMPLEMENTATION_SNAPSHOT_SEAL,
        )

    @classmethod
    def _snapshot_sha256(
        cls,
        implementation_root: Path,
        snapshot: ImplementationSnapshot,
    ) -> dict[str, str]:
        implementation_root = implementation_root.resolve()
        if (
            not isinstance(snapshot, ImplementationSnapshot)
            or snapshot._seal is not _IMPLEMENTATION_SNAPSHOT_SEAL
            or snapshot.root != implementation_root
        ):
            raise ValidationError(
                "Implementation snapshot does not match implementation root"
            )
        paths = cls._implementation_paths(implementation_root)
        snapshot_files = {
            relative: (digest, identity)
            for relative, digest, identity in snapshot.files
        }
        if (
            len(snapshot_files) != len(snapshot.files)
            or set(snapshot_files) != set(paths)
        ):
            raise ValidationError("Implementation snapshot file set is stale")
        digests: dict[str, str] = {}
        for relative, path in paths.items():
            digest, identity = snapshot_files[relative]
            if not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest):
                raise ValidationError(
                    f"Implementation snapshot has an invalid digest for {path}"
                )
            if cls._file_identity(path) != identity:
                raise ValidationError(f"Implementation snapshot is stale for {path}")
            digests[relative] = digest
        return digests

    @staticmethod
    def _validate_documentation_sources(
        operation: dict[str, Any], documentation_root: Path | None,
        document_hashes: dict[Path, str],
    ) -> None:
        op_id = operation["id"]
        sources = operation["documentation_sources"]
        expected_path = USER_ACTIVITY_PATHS.get(op_id)
        if (
            operation.get("team") != "user-activity-reports"
            or expected_path is None
            or operation.get("effect") != "read"
            or not isinstance(sources, list)
            or len(sources) != 1
            or documentation_root is None
        ):
            raise ValidationError(f"Invalid reviewed local documentation scope for {op_id}")
        variants = operation.get("variants")
        if not isinstance(variants, list) or not variants or any(
            not isinstance(variant, dict)
            or variant.get("method") != "POST"
            or variant.get("path") != expected_path
            for variant in variants
        ):
            raise ValidationError(f"Local documentation does not support the registered endpoint for {op_id}")
        source = sources[0]
        if not isinstance(source, dict) or set(source) != {"document", "sha256", "sections"}:
            raise ValidationError(f"Invalid documentation_sources for {op_id}")
        document = source["document"]
        sections = source["sections"]
        if (
            document != "user-activity-reports/references/api-reference.json"
            or not isinstance(source["sha256"], str)
            or SHA256_PATTERN.fullmatch(source["sha256"]) is None
            or not isinstance(sections, list)
            or op_id not in sections
            or any(not isinstance(section, str) or section not in {"common", *USER_ACTIVITY_PATHS} for section in sections)
            or len(sections) != len(set(sections))
        ):
            raise ValidationError(f"Invalid local documentation path, hash, or sections for {op_id}")
        root = documentation_root.resolve()
        path = root
        try:
            for part in Path(document).parts:
                path = path / part
                if path.is_symlink():
                    raise ValidationError(f"Local documentation must not use symlinks for {op_id}")
            path.resolve().relative_to(root)
            if not path.is_file():
                raise ValidationError(f"Local documentation is missing for {op_id}")
            # One verification per registry load; operation metadata refers to
            # selected sections without parsing the reference into runtime state.
            if path not in document_hashes:
                document_hashes[path] = hashlib.sha256(path.read_bytes()).hexdigest()
            if document_hashes[path] != source["sha256"]:
                raise ValidationError(f"Local documentation is missing or its hash changed for {op_id}")
        except (OSError, ValueError) as exc:
            raise ValidationError(f"Cannot verify local documentation for {op_id}") from exc

    @staticmethod
    def _validate(
        operations: list[dict[str, Any]],
        teams: list[dict[str, Any]],
        surfaces: list[dict[str, Any]],
        *,
        documentation_root: Path | None = None,
    ) -> None:
        team_ids = [team["id"] for team in teams]
        if len(team_ids) != len(set(team_ids)):
            raise ValidationError("Duplicate team ID")

        op_ids: set[str] = set()
        alias_owners: dict[str, list[str]] = {}
        document_hashes: dict[Path, str] = {}
        for operation in operations:
            op_id = operation.get("id")
            if not isinstance(op_id, str) or not ID_PATTERN.fullmatch(op_id):
                raise ValidationError(f"Invalid operation ID: {op_id!r}")
            if op_id in op_ids:
                raise ValidationError(f"Duplicate operation ID: {op_id}")
            op_ids.add(op_id)
            unknown_operation_keys = set(operation) - OPERATION_KEYS - {"team", "manifest"}
            if unknown_operation_keys:
                raise ValidationError(
                    f"Unknown operation field for {op_id}: {', '.join(sorted(unknown_operation_keys))}"
                )
            if operation.get("effect") not in ALLOWED_EFFECTS:
                raise ValidationError(f"Invalid or missing effect for {op_id}")
            for field in ("category", "subcategory", "summary"):
                if not operation.get(field):
                    raise ValidationError(f"Missing {field} for {op_id}")
            description = operation.get("description")
            if description is not None and (
                not isinstance(description, str)
                or not description.strip()
                or description != description.strip()
                or len(description) > 1000
            ):
                raise ValidationError(
                    "description must be a trimmed nonblank string of at most "
                    f"1000 characters for {op_id}"
                )
            aliases = operation.get("aliases")
            if not isinstance(aliases, list) or not aliases:
                raise ValidationError(f"Missing aliases for {op_id}")
            for alias in aliases:
                if not isinstance(alias, str):
                    raise ValidationError(f"Non-string alias for {op_id}")
                normalized = normalize_text(alias)
                if not normalized:
                    raise ValidationError(f"Empty alias for {op_id}")
                alias_owners.setdefault(normalized, []).append(op_id)
            for list_name in ("negative_phrases", "keywords", "warnings"):
                values = operation.get(list_name, [])
                if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                    raise ValidationError(f"{list_name} must be a string array for {op_id}")
            applicable_businesses = operation.get("applicable_businesses")
            if applicable_businesses is not None and (
                not isinstance(applicable_businesses, list)
                or not applicable_businesses
                or len(applicable_businesses) != len(set(applicable_businesses))
                or any(
                    not isinstance(business, str)
                    or business not in ALLOWED_BUSINESSES
                    for business in applicable_businesses
                )
            ):
                raise ValidationError(f"Invalid applicable_businesses for {op_id}")
            sources = operation.get("sources")
            if not isinstance(sources, list) or any(
                not isinstance(url, str) or not url.startswith("https://docs.oracle.com/")
                for url in sources
            ):
                raise ValidationError(f"{op_id} must cite official Oracle documentation")
            documentation_sources = operation.get("documentation_sources")
            if "documentation_sources" in operation:
                Registry._validate_documentation_sources(operation, documentation_root, document_hashes)
            if not sources and not documentation_sources:
                raise ValidationError(f"{op_id} must cite official Oracle documentation or reviewed local documentation")
            if operation["effect"] in MUTATING_EFFECTS and operation.get("dry_run") not in {
                "local-preview",
                "read-compare",
            }:
                raise ValidationError(f"Mutating operation {op_id} lacks an enforceable dry-run strategy")
            variants = operation.get("variants")
            if not isinstance(variants, list) or not variants:
                raise ValidationError(f"No variants for {op_id}")
            variant_ids: set[str] = set()
            default_count = 0
            for variant in variants:
                variant_id = variant.get("id")
                if not isinstance(variant_id, str) or not ID_PATTERN.fullmatch(variant_id):
                    raise ValidationError(f"Invalid variant ID for {op_id}: {variant_id!r}")
                if variant_id in variant_ids:
                    raise ValidationError(f"Duplicate variant ID for {op_id}: {variant_id}")
                variant_ids.add(variant_id)
                unknown_variant_keys = set(variant) - VARIANT_KEYS
                if unknown_variant_keys:
                    raise ValidationError(
                        f"Unknown variant field for {op_id}/{variant_id}: "
                        + ", ".join(sorted(unknown_variant_keys))
                    )
                version = variant.get("version")
                if not isinstance(version, str) or not version or version.strip() != version:
                    raise ValidationError(f"Invalid version for {op_id}/{variant_id}")
                method = variant.get("method")
                if method not in ALLOWED_METHODS:
                    raise ValidationError(f"Invalid HTTP method for {op_id}/{variant_id}")
                path = variant.get("path")
                if not isinstance(path, str) or not path.startswith("/") or "/internal/" in path.lower():
                    raise ValidationError(f"Unsafe path for {op_id}/{variant_id}")
                if not isinstance(variant.get("default", False), bool):
                    raise ValidationError(f"Variant default must be boolean for {op_id}/{variant_id}")
                if variant.get("default"):
                    default_count += 1
                if not isinstance(variant.get("priority", 0), int) or isinstance(variant.get("priority", 0), bool):
                    raise ValidationError(f"Variant priority must be an integer for {op_id}/{variant_id}")
                if variant.get("response_profile", "http-only") not in ALLOWED_RESPONSE_PROFILES:
                    raise ValidationError(f"Unknown response profile for {op_id}/{variant_id}")
                if variant.get("body_encoding", "json") not in ALLOWED_BODY_ENCODINGS:
                    raise ValidationError(f"Unknown body encoding for {op_id}/{variant_id}")
                body_encoding = variant.get("body_encoding", "json")
                if "send_empty_json_body" in variant and (
                    not isinstance(variant["send_empty_json_body"], bool)
                    or body_encoding != "json"
                    or method not in {"POST", "PUT", "PATCH"}
                ):
                    raise ValidationError(f"Invalid send_empty_json_body for {op_id}/{variant_id}")
                response_mode = variant.get("response_mode", "auto")
                if response_mode not in ALLOWED_RESPONSE_MODES:
                    raise ValidationError(f"Unknown response mode for {op_id}/{variant_id}")
                response_media_types = variant.get("response_media_types", [])
                if not isinstance(response_media_types, list) or any(
                    not isinstance(value, str) or not MEDIA_TYPE.fullmatch(value)
                    for value in response_media_types
                ):
                    raise ValidationError(f"Invalid response_media_types for {op_id}/{variant_id}")
                accept_media_types = variant.get("accept_media_types")
                if accept_media_types is not None and (
                    not isinstance(accept_media_types, list)
                    or not accept_media_types
                    or any(
                        not isinstance(value, str) or not MEDIA_TYPE.fullmatch(value)
                        for value in accept_media_types
                    )
                ):
                    raise ValidationError(f"Invalid accept_media_types for {op_id}/{variant_id}")
                if accept_media_types is not None:
                    allowed_response_types = {
                        value.casefold() for value in response_media_types
                    }
                    if any(
                        value.casefold() not in allowed_response_types
                        for value in accept_media_types
                    ):
                        raise ValidationError(
                            f"accept_media_types must be a subset of response_media_types for "
                            f"{op_id}/{variant_id}"
                        )
                maximum_response = variant.get("max_response_bytes")
                if maximum_response is not None and (
                    not isinstance(maximum_response, int)
                    or isinstance(maximum_response, bool)
                    or maximum_response <= 0
                ):
                    raise ValidationError(f"Invalid max_response_bytes for {op_id}/{variant_id}")
                if response_mode == "binary-file" and (
                    not response_media_types or maximum_response is None
                ):
                    raise ValidationError(
                        f"Binary response mode requires response_media_types and max_response_bytes for "
                        f"{op_id}/{variant_id}"
                    )
                if response_mode != "binary-file" and (
                    response_media_types
                    or accept_media_types is not None
                    or maximum_response is not None
                ):
                    raise ValidationError(
                        f"Response media/size fields require binary-file mode for {op_id}/{variant_id}"
                    )
                file_bindings = variant.get("file_bindings", [])
                if not isinstance(file_bindings, list):
                    raise ValidationError(f"file_bindings must be an array for {op_id}/{variant_id}")
                binding_names: set[str] = set()
                part_names: set[str] = set()
                for binding in file_bindings:
                    if not isinstance(binding, dict) or set(binding) - FILE_BINDING_KEYS:
                        raise ValidationError(f"Invalid local file binding for {op_id}/{variant_id}")
                    name = binding.get("name")
                    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
                        raise ValidationError(f"Invalid local file binding name for {op_id}/{variant_id}")
                    if name in binding_names:
                        raise ValidationError(f"Duplicate local file binding for {op_id}/{variant_id}: {name}")
                    binding_names.add(name)
                    for flag in ("required", "allow_empty"):
                        if flag in binding and not isinstance(binding[flag], bool):
                            raise ValidationError(f"Invalid {flag} in local file binding for {op_id}/{variant_id}")
                    maximum = binding.get("max_bytes")
                    if maximum is not None and (
                        not isinstance(maximum, int) or isinstance(maximum, bool) or maximum <= 0
                    ):
                        raise ValidationError(f"Invalid max_bytes in local file binding for {op_id}/{variant_id}")
                    media_type = binding.get("content_type", "application/octet-stream")
                    if not isinstance(media_type, str) or not MEDIA_TYPE.fullmatch(media_type):
                        raise ValidationError(f"Invalid file content_type for {op_id}/{variant_id}")
                    part_name = binding.get("part_name")
                    if body_encoding == "multipart":
                        if not isinstance(part_name, str) or not re.fullmatch(
                            r"[A-Za-z][A-Za-z0-9_-]*", part_name
                        ):
                            raise ValidationError(f"Multipart binding requires part_name for {op_id}/{variant_id}")
                        if part_name in part_names:
                            raise ValidationError(f"Duplicate multipart part_name for {op_id}/{variant_id}")
                        part_names.add(part_name)
                    elif part_name is not None:
                        raise ValidationError(f"part_name is only valid for multipart encoding in {op_id}/{variant_id}")
                if body_encoding in {"raw", "multipart"} and not file_bindings:
                    raise ValidationError(f"{body_encoding} encoding requires file_bindings for {op_id}/{variant_id}")
                if body_encoding == "raw" and len(file_bindings) != 1:
                    raise ValidationError(f"Raw encoding requires exactly one file binding for {op_id}/{variant_id}")
                if body_encoding == "raw" and file_bindings and not file_bindings[0].get("required", True):
                    raise ValidationError(f"Raw encoding requires a mandatory file binding for {op_id}/{variant_id}")
                if body_encoding in {"json", "form"} and file_bindings:
                    raise ValidationError(f"file_bindings require raw or multipart encoding for {op_id}/{variant_id}")
                fixed_raw_body = variant.get("fixed_raw_body")
                forced_approval = variant.get("approval_required")
                if forced_approval is not None:
                    if forced_approval is not True:
                        raise ValidationError(
                            f"approval_required may only force approval for {op_id}/{variant_id}"
                        )
                    negative_probe = variant.get("when", {}).get("negative_probe")
                    if not isinstance(negative_probe, str) or not negative_probe:
                        raise ValidationError(
                            f"approval_required is restricted to a registered negative probe for {op_id}/{variant_id}"
                        )
                if body_encoding == "fixed-raw":
                    if (
                        not isinstance(fixed_raw_body, str)
                        or not fixed_raw_body
                        or len(fixed_raw_body.encode("utf-8")) > MAX_FIXED_RAW_BODY_BYTES
                        or any(
                            ord(character) < 0x20 and character not in "\t\r\n"
                            for character in fixed_raw_body
                        )
                    ):
                        raise ValidationError(
                            f"fixed-raw encoding requires a bounded registered UTF-8 body for {op_id}/{variant_id}"
                        )
                    if file_bindings or variant.get("fixed_body") or variant.get("item_rules"):
                        raise ValidationError(
                            f"fixed-raw encoding cannot combine files or structured body rules for {op_id}/{variant_id}"
                        )
                elif fixed_raw_body is not None:
                    raise ValidationError(
                        f"fixed_raw_body requires fixed-raw encoding for {op_id}/{variant_id}"
                    )
                if "content_type" in variant and (
                    not isinstance(variant["content_type"], str)
                    or not MEDIA_TYPE.fullmatch(variant["content_type"])
                ):
                    raise ValidationError(f"Invalid content_type for {op_id}/{variant_id}")
                allowed_headers = variant.get("allowed_headers", [])
                if not isinstance(allowed_headers, list) or any(
                    not isinstance(value, str) or not value or value.lower() in {
                        "authorization",
                        "cookie",
                        "host",
                        "content-length",
                        "content-type",
                        "x-http-method-override",
                        "x-method-override",
                        "x-original-url",
                        "x-rewrite-url",
                    }
                    for value in allowed_headers
                ):
                    raise ValidationError(f"Invalid allowed header for {op_id}/{variant_id}")
                if len({value.lower() for value in allowed_headers}) != len(allowed_headers):
                    raise ValidationError(f"Duplicate allowed header for {op_id}/{variant_id}")
                for fixed_name in ("fixed_body", "fixed_query"):
                    if fixed_name in variant and not isinstance(variant[fixed_name], dict):
                        raise ValidationError(f"{fixed_name} must be an object for {op_id}/{variant_id}")
                fixed_body_scopes = variant.get("fixed_body_scopes", {})
                if not isinstance(fixed_body_scopes, dict):
                    raise ValidationError(
                        f"fixed_body_scopes must be an object for {op_id}/{variant_id}"
                    )
                for field, scopes in fixed_body_scopes.items():
                    if (
                        not isinstance(field, str)
                        or not field.startswith("body.")
                        or (
                            field not in variant.get("required", [])
                            and (
                                not isinstance(variant.get("types", {}), dict)
                                or variant.get("types", {}).get(field)
                                not in {"string", "integer", "boolean"}
                            )
                        )
                        or not isinstance(scopes, dict)
                        or not scopes
                    ):
                        raise ValidationError(
                            f"Invalid fixed_body_scopes field for {op_id}/{variant_id}"
                        )
                    for value, businesses in scopes.items():
                        if (
                            not isinstance(value, str)
                            or not value
                            or not isinstance(businesses, list)
                            or not businesses
                            or len(businesses) != len(set(businesses))
                            or any(
                                not isinstance(business, str)
                                or business not in ALLOWED_BUSINESSES
                                for business in businesses
                            )
                        ):
                            raise ValidationError(
                                f"Invalid fixed_body_scopes value for {op_id}/{variant_id}"
                            )
                for rule_name in ("required", "forbidden"):
                    rules = variant.get(rule_name, [])
                    if not isinstance(rules, list) or any(
                        not isinstance(value, str) or not value.startswith(PARAMETER_PREFIXES)
                        for value in rules
                    ):
                        raise ValidationError(f"Invalid {rule_name} rule for {op_id}/{variant_id}")
                    if len(rules) != len(set(rules)):
                        raise ValidationError(f"Duplicate {rule_name} rule for {op_id}/{variant_id}")
                for condition_name in ("when", "forbid_when"):
                    condition = variant.get(condition_name, {})
                    if not isinstance(condition, dict):
                        raise ValidationError(f"Invalid {condition_name} condition for {op_id}/{variant_id}")
                    for key, values in condition.items():
                        values = values if isinstance(values, list) else [values]
                        if not isinstance(key, str) or not key or not values or any(
                            not isinstance(value, (str, bool, int)) for value in values
                        ):
                            raise ValidationError(f"Invalid {condition_name} value for {op_id}/{variant_id}")
                for schema_name in ("require_any", "mutually_exclusive", "item_rules"):
                    if not isinstance(variant.get(schema_name, []), list):
                        raise ValidationError(f"{schema_name} must be an array for {op_id}/{variant_id}")
                open_objects = variant.get("open_objects", [])
                if (
                    not isinstance(open_objects, list)
                    or len(open_objects) != len(set(open_objects))
                    or any(
                        not isinstance(value, str)
                        or not value.startswith(("body.", "query."))
                        for value in open_objects
                    )
                ):
                    raise ValidationError(f"Invalid open_objects for {op_id}/{variant_id}")
                variant_types = variant.get("types", {})
                if not isinstance(variant_types, dict) or any(
                    variant_types.get(path) != "object" for path in open_objects
                ):
                    raise ValidationError(
                        f"Every open_objects path must have type object for {op_id}/{variant_id}"
                    )
                for mapping_name in ("types", "enums"):
                    if not isinstance(variant.get(mapping_name, {}), dict):
                        raise ValidationError(f"{mapping_name} must be an object for {op_id}/{variant_id}")
                for alternatives in variant.get("require_any", []):
                    if not isinstance(alternatives, list) or not alternatives or any(
                        not isinstance(value, str) or not value.startswith(("body.", "query."))
                        for value in alternatives
                    ):
                        raise ValidationError(f"Invalid require_any rule for {op_id}/{variant_id}")
                for alternatives in variant.get("mutually_exclusive", []):
                    if not isinstance(alternatives, list) or len(alternatives) < 2 or any(
                        not isinstance(value, str) or not value.startswith(("body.", "query."))
                        for value in alternatives
                    ):
                        raise ValidationError(f"Invalid mutually_exclusive rule for {op_id}/{variant_id}")
                conditional_required = variant.get("conditional_required", [])
                if not isinstance(conditional_required, list):
                    raise ValidationError(
                        f"Invalid conditional_required rules for {op_id}/{variant_id}"
                    )
                for condition in conditional_required:
                    condition_keys = (
                        set(condition) if isinstance(condition, dict) else set()
                    )
                    if (
                        not isinstance(condition, dict)
                        or condition_keys
                        not in (
                            CONDITIONAL_EQUAL_RULE_KEYS,
                            CONDITIONAL_PRESENT_RULE_KEYS,
                        )
                        or not isinstance(condition.get("field"), str)
                        or not condition["field"].startswith(("body.", "query."))
                        or (
                            "present" in condition
                            and not isinstance(condition["present"], bool)
                        )
                        or not isinstance(condition.get("required"), list)
                        or not condition["required"]
                        or any(
                            not isinstance(value, str)
                            or not value.startswith(("body.", "query."))
                            for value in condition["required"]
                        )
                    ):
                        raise ValidationError(
                            f"Invalid conditional_required rule for {op_id}/{variant_id}"
                        )
                allowed_types = {"string", "boolean", "object", "array", "integer"}
                if any(
                    not isinstance(key, str)
                    or not key.startswith(("body.", "query.", "path."))
                    or value not in allowed_types
                    for key, value in variant.get("types", {}).items()
                ):
                    raise ValidationError(f"Invalid type rule for {op_id}/{variant_id}")
                for enum_path, values in variant.get("enums", {}).items():
                    if not isinstance(enum_path, str) or not enum_path.startswith(("body.", "query.", "path.")):
                        raise ValidationError(f"Invalid enum path for {op_id}/{variant_id}")
                    if not isinstance(values, list) or not values:
                        raise ValidationError(f"Empty enum values for {op_id}/{variant_id}")
                for rule in variant.get("item_rules", []):
                    if not isinstance(rule, dict) or not isinstance(rule.get("path"), str):
                        raise ValidationError(f"Invalid item rule for {op_id}/{variant_id}")
                    if set(rule) - ITEM_RULE_KEYS:
                        raise ValidationError(f"Unknown item rule field for {op_id}/{variant_id}")
                    if not rule["path"].startswith(("body.", "query.")):
                        raise ValidationError(f"Unsafe item rule path for {op_id}/{variant_id}")
                    if not isinstance(rule.get("required", []), list) or any(
                        not isinstance(value, str) or not value for value in rule.get("required", [])
                    ):
                        raise ValidationError(f"Invalid item required rule for {op_id}/{variant_id}")
                    declared_fields = rule.get("fields", [])
                    if (
                        not isinstance(declared_fields, list)
                        or len(declared_fields) != len(set(declared_fields))
                        or any(
                            not isinstance(value, str) or not value
                            for value in declared_fields
                        )
                    ):
                        raise ValidationError(
                            f"Invalid item declared fields for {op_id}/{variant_id}"
                        )
                    if not isinstance(rule.get("types", {}), dict) or not isinstance(rule.get("formats", {}), dict):
                        raise ValidationError(f"Invalid item schema mapping for {op_id}/{variant_id}")
                    if any(value not in allowed_types for value in rule.get("types", {}).values()):
                        raise ValidationError(f"Invalid item rule type for {op_id}/{variant_id}")
                    if any(value not in {"email"} for value in rule.get("formats", {}).values()):
                        raise ValidationError(f"Invalid item rule format for {op_id}/{variant_id}")
                    if "unique_by" in rule and (not isinstance(rule["unique_by"], str) or not rule["unique_by"]):
                        raise ValidationError(f"Invalid item uniqueness rule for {op_id}/{variant_id}")
                    conditions = rule.get("conditional_required", [])
                    if not isinstance(conditions, list):
                        raise ValidationError(f"Invalid conditional item rules for {op_id}/{variant_id}")
                    for condition in conditions:
                        condition_keys = (
                            set(condition) if isinstance(condition, dict) else set()
                        )
                        if (
                            not isinstance(condition, dict)
                            or condition_keys
                            not in (
                                CONDITIONAL_EQUAL_RULE_KEYS,
                                CONDITIONAL_PRESENT_RULE_KEYS,
                            )
                            or (
                                "present" in condition
                                and not isinstance(condition["present"], bool)
                            )
                        ):
                            raise ValidationError(f"Invalid conditional item rule for {op_id}/{variant_id}")
                        if not isinstance(condition["field"], str) or not isinstance(condition["required"], list):
                            raise ValidationError(f"Invalid conditional item fields for {op_id}/{variant_id}")
                    item_open_objects = rule.get("open_objects", [])
                    if (
                        not isinstance(item_open_objects, list)
                        or len(item_open_objects) != len(set(item_open_objects))
                        or any(not isinstance(value, str) or not value for value in item_open_objects)
                    ):
                        raise ValidationError(f"Invalid item open_objects for {op_id}/{variant_id}")
                    if any(
                        rule.get("types", {}).get(path) != "object"
                        for path in item_open_objects
                    ):
                        raise ValidationError(
                            f"Every item open_objects path must have type object for {op_id}/{variant_id}"
                        )
                    conditional_secrets = rule.get("conditional_secrets", [])
                    if not isinstance(conditional_secrets, list):
                        raise ValidationError(f"Invalid conditional secret rules for {op_id}/{variant_id}")
                    for condition in conditional_secrets:
                        if (
                            not isinstance(condition, dict)
                            or set(condition) != CONDITIONAL_SECRET_RULE_KEYS
                            or not isinstance(condition["field"], str)
                            or not condition["field"]
                            or not isinstance(condition["secret_field"], str)
                            or not condition["secret_field"]
                            or not isinstance(condition["values"], list)
                            or not condition["values"]
                            or any(not isinstance(value, str) or not value for value in condition["values"])
                            or len(condition["values"])
                            != len({value.casefold() for value in condition["values"]})
                        ):
                            raise ValidationError(f"Invalid conditional secret rule for {op_id}/{variant_id}")
                if operation["effect"] in MUTATING_EFFECTS:
                    has_target_or_contract = bool(
                        PLACEHOLDER.search(path)
                        or variant.get("required")
                        or variant.get("require_any")
                        or variant.get("fixed_body")
                        or variant.get("fixed_query")
                        or variant.get("fixed_raw_body")
                        or variant.get("file_bindings")
                    )
                    if not has_target_or_contract:
                        raise ValidationError(
                            f"Mutating variant {op_id}/{variant_id} has no explicit target or request contract"
                        )
            if default_count != 1:
                raise ValidationError(f"{op_id} must have exactly one default variant")

        collisions = {
            alias: sorted(set(owners))
            for alias, owners in alias_owners.items()
            if len(set(owners)) > 1
        }
        if collisions:
            detail = "; ".join(f"{alias}: {', '.join(owners)}" for alias, owners in sorted(collisions.items()))
            raise ValidationError(f"Duplicate exact routing aliases: {detail}")

        api_ids = [surface.get("api_id") for surface in surfaces]
        duplicates = sorted({value for value in api_ids if value and api_ids.count(value) > 1})
        if duplicates:
            raise ValidationError(f"API catalog surfaces have multiple owners: {', '.join(duplicates)}")

    def get(self, operation_id: str) -> dict[str, Any]:
        try:
            return self._operations_by_id[operation_id]
        except (KeyError, TypeError):
            raise ValidationError(f"Unknown registered operation: {operation_id}") from None
