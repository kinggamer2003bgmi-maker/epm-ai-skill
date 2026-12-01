#!/usr/bin/env python3
"""Rebuild compact routing and integrity indexes from reviewed group manifests."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any

from epm_api_core.diagnostics import log_cleanup_failure
from epm_api_core.errors import ValidationError
from epm_api_core.group_router import validate_group_relpath


SKILL_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = SKILL_ROOT.parent
logger = logging.getLogger(__name__)
GROUP_INDEX_PATH = SKILL_ROOT / "references" / "group-index.json"
OPERATION_INDEX_PATH = SKILL_ROOT / "references" / "operation-route-index.json"
INTEGRITY_PATH = SKILL_ROOT / "references" / "integrity-manifest.json"
FINAL_MAPPING_PATH = SKILL_ROOT / "references" / "final-api-mapping.json"
STOPWORDS = {
    "a",
    "all",
    "an",
    "and",
    "api",
    "apis",
    "application",
    "cloud",
    "epm",
    "for",
    "from",
    "get",
    "in",
    "of",
    "on",
    "oracle",
    "rest",
    "the",
    "to",
    "v1",
    "v2",
    "v3",
    "with",
}


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_json(value: object) -> str:
    return sha256_bytes(canonical_json(value).encode("utf-8"))


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).lower()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Cannot load {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise SystemExit(f"Expected a JSON object: {path}")
    return value


def atomic_write_json(path: Path, value: object, *, compact: bool = False) -> None:
    payload = (
        canonical_json(value) + "\n"
        if compact
        else json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
        text=True,
    )
    write_failed = False
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except BaseException:
        # Preserve the write failure, including cancellation, if cleanup fails too.
        write_failed = True
        raise
    finally:
        try:
            Path(temporary_name).unlink()
        except FileNotFoundError:
            # A successful replace already removed the temporary pathname.
            logger.debug("Temporary index file already absent during cleanup: %s", temporary_name)
        except OSError as cleanup_error:
            if not write_failed:
                raise
            log_cleanup_failure(
                logger,
                "Failed to remove temporary index file",
                cleanup_error,
                path=Path(temporary_name),
            )


def safe_group_path(relative: str) -> Path:
    try:
        validate_group_relpath(relative, relative)
    except ValidationError as exc:
        raise SystemExit(f"Invalid group path: {relative}") from exc
    core_root = SKILL_ROOT.resolve()
    candidate = core_root / relative
    if candidate.is_symlink() or not candidate.is_dir():
        raise SystemExit(f"Group path is not a regular directory: {relative}")
    if candidate.resolve().parent != core_root:
        raise SystemExit(f"Group path escapes Core root: {relative}")
    return candidate


def route_phrases(operation: dict[str, Any]) -> list[str]:
    phrases = {
        normalize_text(str(operation.get("summary", ""))),
        *(
            normalize_text(str(alias))
            for alias in operation.get("aliases", [])
            if isinstance(alias, str)
        ),
    }
    return sorted(phrase for phrase in phrases if phrase)


def essential_files() -> list[Path]:
    files: list[Path] = []
    for path in PACKAGE_ROOT.rglob("*"):
        if not path.is_file() or path == INTEGRITY_PATH:
            continue
        relative_parts = path.relative_to(PACKAGE_ROOT).parts
        if {"__pycache__", "node_modules", "__MACOSX"}.intersection(relative_parts) or path.suffix == ".pyc":
            continue
        if "cred" in relative_parts:
            continue
        if any(part.startswith(".") for part in relative_parts):
            continue
        if path.is_symlink() or path.resolve() != path:
            raise SystemExit(f"Package file must not traverse a symlink: {path}")
        files.append(path)
    return sorted(files, key=lambda item: item.relative_to(PACKAGE_ROOT).as_posix())


def main() -> None:
    group_index = read_object(GROUP_INDEX_PATH)
    final_mapping = read_object(FINAL_MAPPING_PATH)
    if (
        group_index.get("schema_version") != "1.0"
        or group_index.get("index_type") != "epm-rest-group-index"
        or not isinstance(group_index.get("groups"), list)
    ):
        raise SystemExit("Invalid group index")
    if (
        final_mapping.get("schema_version") != "1.0"
        or final_mapping.get("mapping_type") != "epm-rest-final-api-mapping"
        or not isinstance(final_mapping.get("groups"), list)
        or not isinstance(final_mapping.get("non_executable_documentation"), dict)
        or final_mapping.get("source") != group_index.get("source")
        or final_mapping.get("businesses") != group_index.get("businesses")
        or final_mapping.get("group_count") != len(group_index["groups"])
    ):
        raise SystemExit("Final API mapping does not match the group index")
    mapping_groups = {
        item.get("group_id"): item for item in final_mapping["groups"]
    }
    if (
        len(mapping_groups) != len(final_mapping["groups"])
        or list(mapping_groups) != [item.get("id") for item in group_index["groups"]]
    ):
        raise SystemExit("Final API mapping group order or identity is invalid")

    records: list[dict[str, Any]] = []
    exact: dict[str, list[int]] = defaultdict(list)
    tokens: dict[str, list[int]] = defaultdict(list)
    seen_groups: set[str] = set()
    seen_skill_paths: set[str] = set()
    for group in group_index["groups"]:
        group_id = group.get("id")
        skill_relpath = group.get("skill_relpath")
        if (
            not isinstance(group_id, str)
            or not isinstance(skill_relpath, str)
            or skill_relpath != group_id
            or group_id in seen_groups
            or skill_relpath in seen_skill_paths
        ):
            raise SystemExit(f"Invalid or duplicate group index record: {group_id!r}")
        seen_groups.add(group_id)
        seen_skill_paths.add(skill_relpath)
        group_path = safe_group_path(skill_relpath)
        documentation = read_object(group_path / "references" / "documentation.json")
        mapping_group = mapping_groups[group_id]
        manifest = read_object(
            group_path
            / "references"
            / "registry"
            / group_id
            / "operations.json"
        )
        if (
            documentation.get("group_id") != group_id
            or documentation.get("group_name") != group.get("name")
            or documentation.get("applicable_businesses")
            != group.get("applicable_businesses")
            or mapping_group.get("group_name") != group.get("name")
            or mapping_group.get("applicable_businesses")
            != group.get("applicable_businesses")
            or documentation.get("oracle_documentation_urls")
            != mapping_group.get("oracle_documentation_urls")
            or documentation.get("documentation_sources", [])
            != mapping_group.get("documentation_sources", [])
            or manifest.get("schema_version") != "1.0"
            or manifest.get("team", {}).get("id") != group_id
            or not isinstance(manifest.get("operations"), list)
        ):
            raise SystemExit(f"Group metadata mismatch: {group_id}")
        operations = sorted(manifest["operations"], key=lambda item: item["id"])
        if documentation.get("executable_operation_count") != len(operations):
            raise SystemExit(f"Executable operation count mismatch: {group_id}")
        expected_source = {
            "address": f"A{mapping_group.get('row')}:K{mapping_group.get('row')}",
            "sheet": final_mapping["source"]["sheet"],
            "workbook": final_mapping["source"]["workbook"],
            "workbook_sha256": final_mapping["source"]["workbook_sha256"],
        }
        if documentation.get("source") != expected_source:
            raise SystemExit(f"Workbook provenance mismatch: {group_id}")
        expected_non_executable = {
            url: reason
            for url, reason in final_mapping["non_executable_documentation"].items()
            if url in mapping_group["oracle_documentation_urls"]
        }
        if documentation.get("non_executable_documentation", {}) != expected_non_executable:
            raise SystemExit(f"Non-executable documentation mismatch: {group_id}")
        group["operation_count"] = len(operations)
        group["documentation_url_count"] = len(
            documentation.get("oracle_documentation_urls", [])
        )
        operation_sources: set[str] = set()
        local_sources = mapping_group.get("documentation_sources", [])
        used_local_documents: set[str] = set()
        for operation in operations:
            for source in operation.get("documentation_sources", []):
                matches = [
                    item for item in local_sources
                    if item.get("document") == source.get("document")
                    and item.get("sha256") == source.get("sha256")
                    and set(source.get("sections", [])).issubset(item.get("sections", []))
                ]
                if not matches:
                    raise SystemExit(
                        f"Local operation source is outside final mapping: {group_id}/{operation['id']}"
                    )
                source_path = SKILL_ROOT / source["document"]
                if (
                    source_path.is_symlink()
                    or not source_path.is_file()
                    or sha256_bytes(source_path.read_bytes()) != source["sha256"]
                ):
                    raise SystemExit(f"Local documentation hash mismatch: {group_id}")
                used_local_documents.add(source["document"])
            if not operation.get("sources") and not operation.get("documentation_sources"):
                raise SystemExit(f"Operation has no documentation provenance: {group_id}/{operation['id']}")
            operation_sources.update(operation.get("sources", []))
            if any(
                source not in mapping_group["oracle_documentation_urls"]
                for source in operation.get("sources", [])
            ):
                raise SystemExit(
                    f"Operation source is outside final mapping: {group_id}/{operation['id']}"
                )
            applicable_businesses = operation.get(
                "applicable_businesses", group.get("applicable_businesses", [])
            )
            if (
                not isinstance(applicable_businesses, list)
                or not applicable_businesses
                or any(
                    business not in group.get("applicable_businesses", [])
                    for business in applicable_businesses
                )
            ):
                raise SystemExit(
                    f"Invalid business scope for {group_id}/{operation['id']}"
                )
            record_id = len(records)
            phrases = route_phrases(operation)
            record = {
                "applicable_businesses": applicable_businesses,
                "effect": operation["effect"],
                "group_id": group_id,
                "operation_id": operation["id"],
                "phrases": phrases,
            }
            records.append(record)
            for phrase in phrases:
                exact[phrase].append(record_id)
                for token in set(phrase.split()) - STOPWORDS:
                    if len(token) >= 3:
                        tokens[token].append(record_id)
        documentation_only = (
            set(mapping_group["oracle_documentation_urls"]) - operation_sources
        )
        if documentation_only != set(expected_non_executable):
            raise SystemExit(
                f"Executable coverage does not match final mapping: {group_id}"
            )
        if used_local_documents != {item["document"] for item in local_sources}:
            raise SystemExit(f"Local documentation coverage mismatch: {group_id}")

    group_index["group_count"] = len(group_index["groups"])
    operation_index = {
        "schema_version": "1.0",
        "index_type": "epm-rest-operation-route-index",
        "record_count": len(records),
        "records": records,
        "exact": {key: sorted(set(value)) for key, value in sorted(exact.items())},
        "tokens": {key: sorted(set(value)) for key, value in sorted(tokens.items())},
    }
    atomic_write_json(GROUP_INDEX_PATH, group_index, compact=True)
    atomic_write_json(OPERATION_INDEX_PATH, operation_index, compact=True)

    integrity = {
        "schema_version": "1.0",
        "manifest_type": "epm-rest-skill-integrity",
        "path_base": "package",
        "source_workbook_sha256": group_index["source"]["workbook_sha256"],
        "group_count": len(group_index["groups"]),
        "operation_records": len(records),
        "unique_operation_ids": len({record["operation_id"] for record in records}),
        "files": {
            path.relative_to(PACKAGE_ROOT).as_posix(): sha256_bytes(path.read_bytes())
            for path in essential_files()
        },
    }
    integrity["content_sha256"] = sha256_json(integrity)
    atomic_write_json(INTEGRITY_PATH, integrity)
    print(
        json.dumps(
            {
                "status": "PASS",
                "groups": integrity["group_count"],
                "operation_records": integrity["operation_records"],
                "unique_operation_ids": integrity["unique_operation_ids"],
                "integrity_files": len(integrity["files"]),
                "content_sha256": integrity["content_sha256"],
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
