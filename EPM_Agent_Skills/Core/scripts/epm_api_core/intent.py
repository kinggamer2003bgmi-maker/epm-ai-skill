"""Shared action and effect vocabulary for deterministic EPM intent routing."""

from __future__ import annotations

from .text import normalize_text


ALLOWED_EFFECTS = frozenset(
    {
        "read",
        "create",
        "update",
        "delete",
        "execute",
        "import",
        "export",
        "transfer",
        "restore",
        "administrative",
    }
)
READ_INTENT_TOKENS = frozenset(
    {
        "check",
        "download",
        "fetch",
        "find",
        "get",
        "inspect",
        "list",
        "retrieve",
        "show",
        "view",
    }
)
MUTATING_INTENT_TOKENS = frozenset(
    {
        "add",
        "assign",
        "calculate",
        "change",
        "clear",
        "copy",
        "create",
        "delete",
        "execute",
        "export",
        "generate",
        "import",
        "remove",
        "rename",
        "restore",
        "run",
        "set",
        "simulate",
        "start",
        "stop",
        "unassign",
        "update",
        "upload",
        "validate",
    }
)
ACTION_INTENT_TOKENS = READ_INTENT_TOKENS | MUTATING_INTENT_TOKENS


def query_effect_preference(query: str) -> str | None:
    """Return an unambiguous read/non-read preference from explicit action words."""

    tokens = set(normalize_text(query).split())
    has_read = bool(tokens & READ_INTENT_TOKENS)
    has_mutation = bool(tokens & MUTATING_INTENT_TOKENS)
    if has_read and not has_mutation:
        return "read"
    if has_mutation and not has_read:
        return "non-read"
    return None
