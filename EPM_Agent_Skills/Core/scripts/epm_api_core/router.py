"""Deterministic natural-language intent routing and API-variant selection."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .business import effective_business
from .canonical import sha256_json
from .errors import ClarificationRequired, ValidationError
from .intent import query_effect_preference
from .registry import Registry
from .text import normalize_text


@dataclass(frozen=True)
class _IndexedAlias:
    normalized: str
    tokens: frozenset[str]
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class _IndexedOperation:
    operation: dict[str, Any]
    negative_phrases: tuple[str, ...]
    aliases: tuple[_IndexedAlias, ...]
    keywords: tuple[str, ...]


class Router:
    def __init__(self, registry: Registry, ontology_path: Path):
        self.registry = registry
        try:
            self.ontology = json.loads(ontology_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Cannot load ontology {ontology_path}: {exc}") from exc

        replacements = [
            (normalize_text(source), normalize_text(target))
            for source, target in self.ontology.get("phrase_replacements", {}).items()
        ]
        replacements.sort(key=lambda item: (-len(item[0].split()), item[0]))
        self._replacement_rules = tuple(
            (
                re.compile(rf"(?<![a-z0-9]){re.escape(source)}(?![a-z0-9])"),
                target,
            )
            for source, target in replacements
        )

        indexed_operations = tuple(self._index_operation(operation) for operation in registry.operations)
        operations_by_team: dict[str, list[_IndexedOperation]] = {}
        for indexed in indexed_operations:
            operations_by_team.setdefault(indexed.operation["team"], []).append(indexed)
        self._indexed_operations = indexed_operations
        self._indexed_operations_by_id = {
            indexed.operation["id"]: indexed for indexed in indexed_operations
        }
        self._indexed_operation_ids = frozenset(self._indexed_operations_by_id)
        self._indexed_operations_by_team = {
            team: tuple(operations) for team, operations in operations_by_team.items()
        }

    def _index_operation(self, operation: dict[str, Any]) -> _IndexedOperation:
        aliases: list[_IndexedAlias] = []
        for alias in operation["aliases"]:
            normalized = self.canonicalize(alias)
            aliases.append(
                _IndexedAlias(
                    normalized=normalized,
                    tokens=frozenset(normalized.split()),
                    pattern=re.compile(rf"(?<![a-z0-9]){re.escape(normalized)}(?![a-z0-9])"),
                )
            )
        return _IndexedOperation(
            operation=operation,
            negative_phrases=tuple(
                normalize_text(phrase) for phrase in operation.get("negative_phrases", [])
            ),
            aliases=tuple(aliases),
            keywords=tuple(normalize_text(keyword) for keyword in operation.get("keywords", [])),
        )

    def canonicalize(self, query: str) -> str:
        normalized = normalize_text(query)
        padded = f" {normalized} "
        for pattern, target in self._replacement_rules:
            padded = pattern.sub(target, padded)
        return " ".join(padded.split())

    def resolve(
        self,
        query: str,
        context: dict[str, Any] | None = None,
        team: str | None = None,
        operation_ids: list[str] | tuple[str, ...] | set[str] | None = None,
    ) -> dict[str, Any]:
        context = context or {}
        business = effective_business(context.get("business"))
        canonical = self.canonicalize(query)
        query_tokens = set(canonical.split())
        effect_preference = query_effect_preference(query)
        scores: list[tuple[int, str, dict[str, Any], str]] = []

        context_team = context.get("team")
        requested_team = team or (context_team if isinstance(context_team, str) else None)
        if operation_ids is not None:
            unknown = sorted(set(operation_ids) - self._indexed_operation_ids)
            if unknown:
                raise ValidationError(f"Unknown indexed operation IDs: {', '.join(unknown)}")
            indexed_operations = tuple(
                self._indexed_operations_by_id[operation_id]
                for operation_id in sorted(set(operation_ids))
                if not requested_team
                or self._indexed_operations_by_id[operation_id].operation["team"] == requested_team
            )
        else:
            indexed_operations = (
                self._indexed_operations_by_team.get(requested_team, ())
                if requested_team
                else self._indexed_operations
        )
        for indexed in indexed_operations:
            operation = indexed.operation
            applicable_businesses = operation.get("applicable_businesses")
            if applicable_businesses and business not in applicable_businesses:
                continue
            if any(phrase in canonical for phrase in indexed.negative_phrases):
                continue
            best_score = 0
            best_alias = ""
            for alias in indexed.aliases:
                alias_norm = alias.normalized
                alias_tokens = alias.tokens
                if canonical == alias_norm:
                    score = 100_000 + 100 * len(alias_tokens)
                elif alias.pattern.search(canonical):
                    score = 20_000 + 100 * len(alias_tokens)
                elif alias_tokens and alias_tokens <= query_tokens:
                    score = 10_000 + 100 * len(alias_tokens)
                else:
                    overlap = len(alias_tokens & query_tokens)
                    score = 100 * overlap if overlap >= 2 else 0
                if score > best_score or (score == best_score and alias_norm < best_alias):
                    best_score = score
                    best_alias = alias_norm
            for keyword in indexed.keywords:
                if keyword in query_tokens:
                    best_score += 25
            # The effect heuristic is a guard for weak, inferred matches. An
            # exact or contiguous reviewed alias remains authoritative even
            # when its natural-language verb is imperfect (for example,
            # "download ... into EPM" is a registered transfer operation).
            if best_score < 20_000 and (
                (effect_preference == "read" and operation["effect"] != "read")
                or (effect_preference == "non-read" and operation["effect"] == "read")
            ):
                continue
            if best_score >= 10_000:
                scores.append((best_score, operation["id"], operation, best_alias))

        scores.sort(key=lambda item: (-item[0], item[1]))
        if not scores:
            raise ClarificationRequired(
                "No registered Oracle EPM operation matched deterministically. "
                "Specify the operation and object, or use `catalog`."
            )
        top_score = scores[0][0]
        tied = [item for item in scores if item[0] == top_score]
        if len(tied) > 1:
            candidates = ", ".join(item[1] for item in tied[:6])
            raise ClarificationRequired(
                f"The request is ambiguous between registered operations: {candidates}. "
                "Specify the API group or exact operation ID."
            )
        _, _, operation, matched_alias = scores[0]
        result = {
            "query_sha256": sha256_json({"canonical_query": canonical}),
            "operation_id": operation["id"],
            "team": operation["team"],
            "category": operation["category"],
            "subcategory": operation["subcategory"],
            "effect": operation["effect"],
            "matched_alias": matched_alias,
            "registry_hash": self.registry.registry_hash,
        }
        result["route_fingerprint"] = sha256_json(result)
        return result


def select_variant(
    operation: dict[str, Any],
    context: dict[str, Any] | None = None,
    explicit_version: str | None = None,
) -> dict[str, Any]:
    context = context or {}
    if operation.get("id") == "infra.files.download" and "activity_report_format" in context:
        raise ValidationError(
            "The Activity Report List Files -> Download workflow is retired; "
            "use the direct User Activity Reports APIs."
        )
    variants = list(operation["variants"])
    if explicit_version is not None:
        exact = [item for item in variants if item.get("version") == explicit_version]
        if not exact:
            case_matches = [item.get("version") for item in variants if str(item.get("version", "")).lower() == explicit_version.lower()]
            hint = f" Version casing is significant; available spelling: {case_matches[0]}." if case_matches else ""
            available = ", ".join(str(item.get("version")) for item in variants)
            raise ValidationError(
                f"Version {explicit_version!r} is not registered for {operation['id']}; available: {available}.{hint}"
            )
        variants = exact

    matches: list[tuple[int, int, str, dict[str, Any]]] = []
    for variant in variants:
        when = variant.get("when", {})
        matched = True
        for key, allowed in when.items():
            values = allowed if isinstance(allowed, list) else [allowed]
            if context.get(key) not in values:
                matched = False
                break
        for key, forbidden in variant.get("forbid_when", {}).items():
            values = forbidden if isinstance(forbidden, list) else [forbidden]
            if key in context and context.get(key) in values:
                matched = False
                break
        if matched:
            matches.append((len(when), variant.get("priority", 0), variant["id"], variant))

    if not matches:
        raise ClarificationRequired(
            f"No compatible API variant for {operation['id']} and the supplied context. "
            "Provide a compatible input format, product, or explicit documented version."
        )
    matches.sort(key=lambda item: (-item[0], -item[1], item[2]))
    best_specificity, best_priority = matches[0][0], matches[0][1]
    top = [item for item in matches if item[0] == best_specificity and item[1] == best_priority]
    if len(top) > 1:
        default_top = [item for item in top if item[3].get("default")]
        if len(default_top) == 1:
            return default_top[0][3]
        raise ClarificationRequired(
            f"Variant selection tie for {operation['id']}: {', '.join(item[2] for item in top)}"
        )
    return matches[0][3]
