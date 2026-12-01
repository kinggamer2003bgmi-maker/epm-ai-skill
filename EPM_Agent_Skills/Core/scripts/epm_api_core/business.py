"""Canonical Oracle EPM business-process names and query-scope checks."""

from __future__ import annotations

from .errors import ValidationError
from .text import normalize_text


BUSINESS_ALIASES = {
    "planning": "Planning",
    "pbcs": "Planning",
    "epbcs": "Planning",
    "planning modules": "Planning",
    "freeform": "FreeForm",
    "free form": "FreeForm",
    "fccs": "FCCS",
    "financial consolidation": "FCCS",
    "financial consolidation and close": "FCCS",
    "trcs": "TRCS",
    "tax reporting": "TRCS",
    "pcm": "PCMCS",
    "pcmcs": "PCMCS",
    "profitability and cost management": "PCMCS",
    "epcm": "EPCMCS",
    "epcmcs": "EPCMCS",
    "enterprise profitability": "EPCMCS",
    "enterprise profitability and cost management": "EPCMCS",
    "arcs": "ARCS",
    "account reconciliation": "ARCS",
    "nr": "NR",
    "eprcs": "NR",
    "narrative reporting": "NR",
    "edm": "EDMCS",
    "edmcs": "EDMCS",
    "enterprise data management": "EDMCS",
}


def canonical_business(value: str) -> str:
    business = BUSINESS_ALIASES.get(normalize_text(value))
    if not business:
        raise ValidationError(f"Unknown EPM business process: {value}")
    return business


def effective_business(value: str | None = None) -> str:
    """Use Planning when operation routing has no supplied business metadata."""
    return canonical_business("Planning" if value is None else value)


def assert_query_business(query: str, business: str) -> None:
    normalized_query = normalize_text(query)
    if not normalized_query:
        return
    explicit = {
        canonical
        for alias, canonical in BUSINESS_ALIASES.items()
        if f" {normalize_text(alias)} " in f" {normalized_query} "
    }
    if explicit and explicit != {business}:
        raise ValidationError(
            "Request names a business process outside the selected environment: "
            + ", ".join(sorted(explicit))
        )
