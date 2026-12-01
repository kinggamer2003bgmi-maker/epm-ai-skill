"""Cold-start optimized, zero-network EPM group router."""

from __future__ import annotations

import hmac
import json
import sys
from pathlib import Path
from typing import Any

from .business import assert_query_business, effective_business
from .canonical import pretty_json, sha256_json
from .errors import EPMError, ValidationError
from .group_router import GroupRouter


SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = SCRIPTS_ROOT.parent
GROUP_INDEX_PATH = SKILL_ROOT / "references" / "group-index.json"
OPERATION_INDEX_PATH = SKILL_ROOT / "references" / "operation-route-index.json"
INTEGRITY_PATH = SKILL_ROOT / "references" / "integrity-manifest.json"
USAGE = """usage: epm_api.py route (--query TEXT | --query-file PATH) [--business BUSINESS] [--group GROUP]

Resolve only the EPM API group routing tier without loading a group knowledge base.
Business routing defaults to Planning when omitted.
"""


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
    if not hmac.compare_digest(
        str(document.get("content_sha256", "")),
        expected,
    ):
        raise ValidationError("Skill integrity manifest content hash is invalid")
    return document


def _index_hash(integrity: dict[str, Any], relative: str) -> str:
    expected = integrity["files"].get("Core/" + relative)
    if not isinstance(expected, str):
        raise ValidationError(f"Routing index is not registered for integrity: {relative}")
    return expected


def _parse_args(argv: list[str]) -> dict[str, str | None]:
    if any(value in {"-h", "--help"} for value in argv):
        return {"help": "true"}
    allowed = {"--query", "--query-file", "--business", "--group"}
    parsed: dict[str, str | None] = {
        "query": None,
        "query_file": None,
        "business": None,
        "group": None,
    }
    index = 0
    while index < len(argv):
        flag = argv[index]
        if flag not in allowed:
            raise ValidationError(f"Unknown route argument: {flag}")
        key = flag[2:].replace("-", "_")
        if parsed[key] is not None:
            raise ValidationError(f"Route argument may be supplied only once: {flag}")
        if index + 1 >= len(argv):
            raise ValidationError(f"Route argument requires a value: {flag}")
        parsed[key] = argv[index + 1]
        index += 2
    if bool(parsed["query"]) == bool(parsed["query_file"]):
        raise ValidationError("Route requires exactly one of --query or --query-file")
    return parsed


def _query_value(args: dict[str, str | None]) -> str:
    if args["query_file"]:
        return Path(str(args["query_file"])).read_text(encoding="utf-8").strip()
    return str(args["query"] or "").strip()


def run(args: dict[str, str | None]) -> dict[str, Any]:
    business = effective_business(args.get("business"))
    query = _query_value(args)
    assert_query_business(query, business)
    integrity = _integrity_manifest()
    router = GroupRouter(
        GROUP_INDEX_PATH,
        OPERATION_INDEX_PATH,
        group_index_sha256=_index_hash(
            integrity,
            "references/group-index.json",
        ),
        operation_index_sha256=_index_hash(
            integrity,
            "references/operation-route-index.json",
        ),
    )
    group_route = router.resolve(
        query,
        business=business,
        explicit_group=args["group"],
        include_operation_hint=False,
    )
    group = group_route["group"]
    return {
        "business": business,
        "group": {
            "id": group["id"],
            "name": group["name"],
            "skill_relpath": group["skill_relpath"],
        },
        "selection": group_route["selection"],
        "operation_route_index_loaded": router.operation_index_loaded,
        "knowledge_bases_loaded": 0,
    }


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parse_args(list(sys.argv[1:] if argv is None else argv))
        if args.get("help"):
            sys.stdout.write(USAGE)
            return 0
        sys.stdout.write(pretty_json(run(args)))
        return 0
    except EPMError as exc:
        sys.stderr.write(
            pretty_json(
                {
                    "error": type(exc).__name__,
                    "message": str(exc),
                    "exit_code": exc.exit_code,
                }
            )
        )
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
