"""Deterministic compact presentations for selected high-volume read responses."""

from __future__ import annotations

import re
from typing import Any


NUMERIC_SUFFIX = re.compile(r"^(.*?)(\d+)$")
MAINTENANCE_TIME = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


def _compress_consecutive_numeric_suffixes(values: list[str]) -> list[str]:
    """Compress adjacent runs such as user01, user02, user03 without sorting or data loss."""

    rendered: list[str] = []
    index = 0
    while index < len(values):
        start = values[index]
        match = NUMERIC_SUFFIX.fullmatch(start)
        if match is None:
            rendered.append(start)
            index += 1
            continue

        prefix, digits = match.groups()
        end = index
        number = int(digits)
        while end + 1 < len(values):
            candidate = NUMERIC_SUFFIX.fullmatch(values[end + 1])
            if candidate is None:
                break
            next_prefix, next_digits = candidate.groups()
            if (
                next_prefix != prefix
                or len(next_digits) != len(digits)
                or int(next_digits) != number + 1
            ):
                break
            end += 1
            number += 1

        if end - index >= 2:
            rendered.append(f"{start}–{values[end]}")
        else:
            rendered.extend(values[index : end + 1])
        index = end + 1
    return rendered


def present_response(operation_id: str, response: dict[str, Any]) -> dict[str, Any] | None:
    """Return a compact, safe presentation when a reviewed operation has one."""

    if operation_id == "infra.maintenance.get":
        return _present_maintenance_window(response)
    if operation_id != "infra.identity.users.list":
        return None
    classification = response.get("classification")
    if (
        not isinstance(classification, dict)
        or classification.get("profile") != "sync-zero"
        or classification.get("state") != "succeeded"
    ):
        return None
    body = response.get("body")
    details = body.get("details") if isinstance(body, dict) else None
    if not isinstance(details, list):
        return None

    user_logins: list[str] = []
    for item in details:
        login = item.get("userlogin") if isinstance(item, dict) else None
        if (
            not isinstance(login, str)
            or not login
            or len(login) > 512
            or "`" in login
            or any(ord(character) < 32 or ord(character) == 127 for character in login)
        ):
            return None
        user_logins.append(login)

    lines = _compress_consecutive_numeric_suffixes(user_logins)
    if lines:
        text = f"Found {len(user_logins)} current EPM users:\n\n```text\n" + "\n".join(lines) + "\n```"
    else:
        text = "Found 0 current EPM users."
    return {
        "schema_version": "1.0",
        "presentation_type": "oracle-epm-user-list",
        "count": len(user_logins),
        "text": text,
    }


def _present_maintenance_window(response: dict[str, Any]) -> dict[str, Any] | None:
    classification = response.get("classification")
    if (
        not isinstance(classification, dict)
        or classification.get("profile") != "migration"
        or classification.get("state") != "succeeded"
    ):
        return None
    body = response.get("body")
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        return None
    start_time = items[0].get("amwTime")
    time_zone = items[0].get("timeZone")
    build_version = items[0].get("buildVersion")
    if not isinstance(start_time, str) or not MAINTENANCE_TIME.fullmatch(start_time):
        return None
    for value in (time_zone, build_version):
        if value is None:
            continue
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 128
            or any(ord(character) < 32 or ord(character) == 127 for character in value)
        ):
            return None
    text = f"Daily maintenance starts at {start_time}"
    if time_zone:
        text += f" {time_zone}"
    text += "."
    if build_version:
        text += f" Current build: {build_version}."
    return {
        "schema_version": "1.0",
        "presentation_type": "oracle-epm-maintenance-window",
        "start_time": start_time,
        "time_zone": time_zone,
        "build_version": build_version,
        "text": text,
    }
