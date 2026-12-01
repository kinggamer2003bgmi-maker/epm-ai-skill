"""Validation for the reviewed, privately documented user activity APIs."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from .errors import ValidationError


USER_ACTIVITY_PATHS = {
    "infra.access-logs.list": "/interop/rest/v2/accesslogs/list",
    "infra.access-logs.download": "/interop/rest/v2/accesslogs/{accessLogId}",
    "infra.access-logs.records": "/interop/rest/v2/accesslogs/records",
    "infra.activity-reports.list": "/interop/rest/v2/activityreports/list",
    "infra.activity-reports.latest": "/interop/rest/v2/activityreports/latest",
    "infra.activity-reports.get": "/interop/rest/v2/activityreports/{reportId}",
}
OPAQUE_ID = re.compile(r"[A-Za-z0-9_-]{43}\Z")
RFC3339_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.([0-9]+))?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])\Z"
)


def validate_user_activity_parameters(
    operation: dict[str, Any], combined: dict[str, Any]
) -> None:
    if (
        operation.get("team") != "user-activity-reports"
        or operation.get("id") not in USER_ACTIVITY_PATHS
    ):
        return
    body = combined["body"]
    for section in ("path", "body"):
        for name in ("accessLogId", "reportId"):
            if name in combined[section]:
                value = combined[section][name]
                if not isinstance(value, str) or OPAQUE_ID.fullmatch(value) is None:
                    raise ValidationError(
                        f"{section}.{name} must be a 43-character URL-safe identifier "
                        "returned by the corresponding list API"
                    )
    parsed_dates: dict[str, tuple[datetime, str]] = {}
    for name in ("fromDate", "toDate"):
        if name not in body:
            continue
        value = body[name]
        match = RFC3339_TIMESTAMP.fullmatch(value) if isinstance(value, str) else None
        if match is None:
            raise ValidationError(f"body.{name} must be an RFC 3339 timestamp with a timezone offset")
        try:
            parsed = datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
        except ValueError:
            raise ValidationError(f"body.{name} must be a valid RFC 3339 timestamp") from None
        # Preserve fractional precision beyond datetime's microseconds when
        # comparing inclusive bounds (trailing zeroes denote the same instant).
        parsed_dates[name] = (parsed.replace(microsecond=0), (match.group(1) or "").rstrip("0"))
    if (
        "fromDate" in parsed_dates and "toDate" in parsed_dates
        and parsed_dates["fromDate"] > parsed_dates["toDate"]
    ):
        raise ValidationError("body.fromDate must be earlier than or equal to body.toDate")
    if "status" in body and (type(body["status"]) is not int or not 100 <= body["status"] <= 599):
        raise ValidationError("body.status must be an integer from 100 through 599")
