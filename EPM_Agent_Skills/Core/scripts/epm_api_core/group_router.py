"""Two-level group routing using compact precomputed metadata indexes."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .business import effective_business
from .errors import ClarificationRequired, ValidationError
from .intent import ALLOWED_EFFECTS, ACTION_INTENT_TOKENS, query_effect_preference
from .text import normalize_text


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

RESERVED_CORE_DIRECTORIES = {"agents", "references", "scripts", "skills", "tests"}
GROUP_DIRECTORY_PATTERN = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")


def validate_group_relpath(group_id: str, relative: str) -> None:
    """Keep indexed groups in their own direct child directory beneath Core."""

    if (
        not isinstance(group_id, str)
        or not isinstance(relative, str)
        or GROUP_DIRECTORY_PATTERN.fullmatch(group_id) is None
        or group_id in RESERVED_CORE_DIRECTORIES
        or relative != group_id
    ):
        raise ValidationError(
            "Group path must be a direct Core child named by its group ID"
        )


def _load_json(path: Path, expected_sha256: str | None = None) -> dict[str, Any]:
    try:
        payload = path.read_bytes()
        if (
            expected_sha256 is not None
            and hashlib.sha256(payload).hexdigest() != expected_sha256
        ):
            raise ValidationError(f"Routing index integrity check failed: {path}")
        value = json.loads(payload)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Cannot load routing index {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValidationError(f"Routing index must be a JSON object: {path}")
    return value


def _route_phrase_key(value: str) -> str:
    """Remove cosmetic routing words while preserving phrase order."""

    return " ".join(token for token in value.split() if token not in STOPWORDS)


class GroupRouter:
    def __init__(
        self,
        group_index_path: Path,
        operation_index_path: Path,
        *,
        group_index_sha256: str | None = None,
        operation_index_sha256: str | None = None,
    ):
        self.group_index_path = group_index_path
        self.operation_index_path = operation_index_path
        self.operation_index_sha256 = operation_index_sha256
        self.group_index = _load_json(group_index_path, group_index_sha256)
        if (
            self.group_index.get("schema_version") != "1.0"
            or self.group_index.get("index_type") != "epm-rest-group-index"
        ):
            raise ValidationError("Invalid EPM REST group index")
        groups = self.group_index.get("groups")
        if not isinstance(groups, list) or not groups:
            raise ValidationError("EPM REST group index has no groups")
        self.groups: dict[str, dict[str, Any]] = {}
        self.group_rank: dict[str, int] = {}
        self.aliases: dict[str, set[str]] = defaultdict(set)
        for rank, group in enumerate(groups):
            if not isinstance(group, dict) or not isinstance(group.get("id"), str):
                raise ValidationError("Invalid group-index record")
            group_id = group["id"]
            validate_group_relpath(group_id, group.get("skill_relpath"))
            if group_id in self.groups:
                raise ValidationError(f"Duplicate group ID in index: {group_id}")
            self.groups[group_id] = group
            self.group_rank[group_id] = rank
            for alias in [
                group_id,
                group.get("skill_name", ""),
                group.get("name", ""),
                *group.get("aliases", []),
            ]:
                normalized = normalize_text(str(alias))
                if normalized:
                    self.aliases[normalized].add(group_id)
        self._operation_index: dict[str, Any] | None = None

    @property
    def operation_index_loaded(self) -> bool:
        return self._operation_index is not None

    def get(self, group_id: str) -> dict[str, Any]:
        try:
            return self.groups[group_id]
        except KeyError as exc:
            raise ValidationError(f"Unknown EPM REST API group: {group_id}") from exc

    def _business_filter(
        self,
        group_ids: set[str],
        business: str | None,
    ) -> set[str]:
        if not business:
            return group_ids
        return {
            group_id
            for group_id in group_ids
            if business in self.groups[group_id].get("applicable_businesses", [])
        }

    def _explicit_group(self, value: str, business: str | None) -> dict[str, Any]:
        normalized = normalize_text(value)
        candidates = set(self.aliases.get(normalized, set()))
        if value in self.groups:
            candidates.add(value)
        candidates = self._business_filter(candidates, business)
        if not candidates:
            if value in self.groups and business:
                raise ValidationError(
                    f"Group {value} is not applicable to business process {business}"
                )
            raise ValidationError(f"Unknown EPM REST API group: {value}")
        if len(candidates) != 1:
            raise ClarificationRequired(
                "Group name is ambiguous: " + ", ".join(sorted(candidates))
            )
        return {
            "group": self.groups[next(iter(candidates))],
            "selection": "explicit-group",
            "operation_hint": None,
        }

    def operation_hint(
        self,
        query: str,
        *,
        business: str | None,
        group_id: str,
    ) -> str | None:
        """Return a unique high-signal operation hint without loading the group KB."""

        normalized_query = normalize_text(query)
        raw_query_tokens = set(normalized_query.split())
        query_key = _route_phrase_key(normalized_query)
        query_tokens = {
            token
            for token in raw_query_tokens
            if token not in STOPWORDS and len(token) >= 3
        }
        if not raw_query_tokens & ACTION_INTENT_TOKENS:
            return None
        effect_preference = query_effect_preference(query)
        index = self._load_operation_index()
        records = index["records"]
        candidate_ids: set[int] = set(index["exact"].get(normalized_query, []))
        for token in query_tokens:
            candidate_ids.update(index["tokens"].get(token, []))
        scores: list[tuple[int, str]] = []
        for record_id in sorted(candidate_ids):
            record = records[record_id]
            if record.get("group_id") != group_id:
                continue
            if business and business not in record["applicable_businesses"]:
                continue
            effect = record["effect"]
            best = 0
            for phrase in record.get("phrases", []):
                phrase_tokens = set(phrase.split()) - STOPWORDS
                overlap = len(query_tokens & phrase_tokens)
                if phrase == normalized_query:
                    score = 100_000 + len(phrase)
                elif _route_phrase_key(phrase) == query_key:
                    score = 75_000 + len(phrase)
                elif f" {phrase} " in f" {normalized_query} ":
                    score = 50_000 + len(phrase)
                else:
                    if overlap < 2:
                        continue
                    score = overlap * 1_000 - abs(
                        len(query_tokens) - len(phrase_tokens)
                    )
                best = max(best, score)
            if best < 50_000 and (
                (effect_preference == "read" and effect != "read")
                or (effect_preference == "non-read" and effect == "read")
            ):
                continue
            if best > 0:
                scores.append((best, record["operation_id"]))
        if not scores:
            return None
        maximum = max(score for score, _ in scores)
        winners = sorted(
            {operation_id for score, operation_id in scores if score == maximum}
        )
        # Only exact and embedded reviewed phrases are strong enough to bypass
        # the full group registry router. Token-overlap matches may select the
        # group, but must not silently select an operation.
        return winners[0] if len(winners) == 1 and maximum >= 50_000 else None

    def _group_alias_match(
        self,
        normalized_query: str,
        business: str | None,
        *,
        exact_only: bool = False,
    ) -> dict[str, Any] | None:
        scored: dict[str, int] = {}
        query_key = _route_phrase_key(normalized_query)
        for alias, group_ids in self.aliases.items():
            exact = alias == normalized_query or _route_phrase_key(alias) == query_key
            if exact or (
                not exact_only
                and f" {alias} " in f" {normalized_query} "
            ):
                for group_id in self._business_filter(set(group_ids), business):
                    score = (
                        (10_000 if exact else 0)
                        + len(alias.split()) * 100
                        + len(alias)
                    )
                    scored[group_id] = max(scored.get(group_id, 0), score)
        if not scored:
            return None
        maximum = max(scored.values())
        winners = sorted(
            group_id for group_id, score in scored.items() if score == maximum
        )
        if len(winners) != 1:
            raise ClarificationRequired(
                "Request matches multiple API groups: " + ", ".join(winners)
            )
        return {
            "group": self.groups[winners[0]],
            "selection": "group-alias-index",
            "operation_hint": None,
        }

    def _load_operation_index(self) -> dict[str, Any]:
        if self._operation_index is None:
            value = _load_json(
                self.operation_index_path,
                self.operation_index_sha256,
            )
            if (
                value.get("schema_version") != "1.0"
                or value.get("index_type") != "epm-rest-operation-route-index"
                or not isinstance(value.get("records"), list)
                or not isinstance(value.get("exact"), dict)
                or not isinstance(value.get("tokens"), dict)
                or value.get("record_count") != len(value.get("records", []))
            ):
                raise ValidationError("Invalid EPM REST operation route index")
            for record in value["records"]:
                if (
                    not isinstance(record, dict)
                    or set(record) != {
                        "applicable_businesses",
                        "effect",
                        "group_id",
                        "operation_id",
                        "phrases",
                    }
                    or record.get("group_id") not in self.groups
                    or record.get("effect") not in ALLOWED_EFFECTS
                    or not isinstance(record.get("operation_id"), str)
                    or not isinstance(record.get("applicable_businesses"), list)
                    or not record["applicable_businesses"]
                    or any(
                        not isinstance(item, str)
                        or item not in self.groups[record["group_id"]].get(
                            "applicable_businesses", []
                        )
                        for item in record["applicable_businesses"]
                    )
                    or not isinstance(record.get("phrases"), list)
                    or any(
                        not isinstance(phrase, str) or not phrase
                        for phrase in record.get("phrases", [])
                    )
                ):
                    raise ValidationError("Invalid EPM REST operation route record")
            record_count = len(value["records"])
            for index_name in ("exact", "tokens"):
                for key, postings in value[index_name].items():
                    if (
                        not isinstance(key, str)
                        or not key
                        or not isinstance(postings, list)
                        or any(
                            not isinstance(record_id, int)
                            or isinstance(record_id, bool)
                            or not 0 <= record_id < record_count
                            for record_id in postings
                        )
                        or postings != sorted(set(postings))
                    ):
                        raise ValidationError(
                            f"Invalid EPM REST operation {index_name} posting"
                        )
            self._operation_index = value
        return self._operation_index

    def _operation_match(
        self,
        normalized_query: str,
        business: str | None,
    ) -> dict[str, Any] | None:
        index = self._load_operation_index()
        records = index["records"]
        raw_query_tokens = set(normalized_query.split())
        query_key = _route_phrase_key(normalized_query)
        query_tokens = {
            token
            for token in raw_query_tokens
            if token not in STOPWORDS and len(token) >= 3
        }
        effect_preference = query_effect_preference(normalized_query)
        candidate_ids: set[int] = set(index["exact"].get(normalized_query, []))
        for token in query_tokens:
            candidate_ids.update(index["tokens"].get(token, []))
        if not candidate_ids:
            return None

        scores: list[tuple[int, str, str]] = []
        for record_id in sorted(candidate_ids):
            if not isinstance(record_id, int) or not 0 <= record_id < len(records):
                raise ValidationError(
                    "Operation route index contains an invalid record ID"
                )
            record = records[record_id]
            group_id = record["group_id"]
            if business and business not in record["applicable_businesses"]:
                continue
            effect = record["effect"]
            best = 0
            for phrase in record["phrases"]:
                phrase_tokens = set(phrase.split()) - STOPWORDS
                overlap = len(query_tokens & phrase_tokens)
                if phrase == normalized_query:
                    score = 100_000 + len(phrase)
                elif _route_phrase_key(phrase) == query_key:
                    score = 75_000 + len(phrase)
                elif f" {phrase} " in f" {normalized_query} ":
                    score = 50_000 + len(phrase)
                else:
                    if overlap < 2:
                        continue
                    score = overlap * 1_000 - abs(
                        len(query_tokens) - len(phrase_tokens)
                    )
                best = max(best, score)
            if best < 50_000 and (
                (effect_preference == "read" and effect != "read")
                or (effect_preference == "non-read" and effect == "read")
            ):
                continue
            if best > 0:
                scores.append((best, group_id, record["operation_id"]))
        if not scores:
            return None

        maximum = max(score for score, _, _ in scores)
        top = [candidate for candidate in scores if candidate[0] == maximum]
        operation_ids = sorted({operation_id for _, _, operation_id in top})
        if len(operation_ids) != 1:
            candidates = ", ".join(operation_ids[:6])
            raise ClarificationRequired(
                "Request is ambiguous across registered operations: " + candidates
            )
        operation_id = operation_ids[0]
        matching_groups = {
            group_id
            for _, group_id, candidate_operation_id in top
            if candidate_operation_id == operation_id
        }
        group_id = min(matching_groups, key=self.group_rank.__getitem__)
        return {
            "group": self.groups[group_id],
            "selection": "operation-inverted-index",
            # Weak token-overlap evidence is adequate only for selecting a
            # knowledge-base group. The full registry router must resolve the
            # operation in that case.
            "operation_hint": operation_id if maximum >= 50_000 else None,
        }

    def resolve(
        self,
        query: str,
        *,
        business: str | None = None,
        explicit_group: str | None = None,
        include_operation_hint: bool = True,
    ) -> dict[str, Any]:
        business = effective_business(business)
        if explicit_group:
            result = self._explicit_group(explicit_group, business)
            if include_operation_hint:
                result["operation_hint"] = self.operation_hint(
                    query,
                    business=business,
                    group_id=result["group"]["id"],
                )
            return result
        normalized = normalize_text(query)
        if not normalized:
            raise ClarificationRequired("Provide an API intent or an explicit group")
        exact_group_match = self._group_alias_match(
            normalized,
            business,
            exact_only=True,
        )
        raw_tokens = set(normalized.split())
        if exact_group_match is not None and not raw_tokens & ACTION_INTENT_TOKENS:
            result = exact_group_match
        else:
            result = self._operation_match(normalized, business)
            if result is None:
                result = exact_group_match or self._group_alias_match(
                    normalized,
                    business,
                )
        if result is None:
            raise ClarificationRequired(
                "No API group matched the request. Specify the group or use catalog."
            )
        if include_operation_hint and result.get("operation_hint") is None:
            result["operation_hint"] = self.operation_hint(
                query,
                business=business,
                group_id=result["group"]["id"],
            )
        return result
