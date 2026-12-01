"""Read one or more four-field Basic configurations without exposing passwords."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .basic_session import _create_ephemeral_session, normalize_epm_base_url
from .credential_attachment import discard_attachment_session, private_attachment
from .credentials import (
    PASSWORD_MAX_BYTES, _absolute_file, _one_line_secret, _read_regular_file,
    validate_environment_name, validate_username,
)
from .support import AuthenticationError, ValidationError, canonical_business


BASIC_CONFIG_MAX_BYTES = 8 * 1024 * 1024
CONFIG_LABELS = frozenset({
    "EPM Environment URL", "EPM Environment Name", "Username", "Password",
})


@dataclass(frozen=True)
class BasicConfig:
    base_url: str
    environment_name: str
    username: str
    password: str = field(repr=False)


def load_basic_config(config_file: str | Path) -> BasicConfig:
    """Read a single record for existing callers; reject ambiguous multi-record input."""

    return _parse_basic_config(_read_config_payload(config_file))


def load_basic_configs(config_file: str | Path) -> list[BasicConfig]:
    """Validate every record in an explicit private UTF-8 file before returning."""

    return _parse_basic_configs(_read_config_payload(config_file))


def _read_config_payload(config_file: str | Path) -> bytes:
    path = _absolute_file(config_file, "Basic Auth configuration file")
    return _read_regular_file(
        path, max_bytes=BASIC_CONFIG_MAX_BYTES, private=True,
        label="Basic Auth configuration file",
    )


def _parse_basic_config(payload: bytes) -> BasicConfig:
    configs = _parse_basic_configs(payload)
    if len(configs) != 1:
        raise ValidationError("Basic Auth configuration contains multiple environments; select one by name")
    return configs[0]


def _parse_basic_configs(payload: bytes) -> list[BasicConfig]:
    try:
        content = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AuthenticationError("Basic Auth configuration file must contain UTF-8 text") from None
    values: dict[str, str] = {}
    configs: list[BasicConfig] = []
    names: set[str] = set()

    def append_record() -> None:
        number = len(configs) + 1
        try:
            config = _validate_config(values)
        except (AuthenticationError, ValidationError) as exc:
            # Validators report only field descriptions, never source lines or values.
            raise type(exc)(f"Basic Auth environment block {number}: {exc}") from None
        if config.environment_name in names:
            raise ValidationError(
                f"Basic Auth environment block {number}: EPM Environment Name must be unique within the file"
            )
        configs.append(config)
        names.add(config.environment_name)

    # Split only on LF/CRLF: other control characters must not become hidden lines.
    for line in content.split("\n"):
        line = line.removesuffix("\r")
        if not line.strip():
            continue
        if set(values) == CONFIG_LABELS:
            append_record()
            values = {}
        label, separator, value = line.partition(":")
        if not separator or label not in CONFIG_LABELS or label in values:
            raise ValidationError(
                f"Basic Auth environment block {len(configs) + 1} must contain each label exactly once: "
                "EPM Environment URL, EPM Environment Name, Username, Password"
            )
        # A single formatting space follows the label; preserve password punctuation.
        values[label] = value[1:] if value.startswith(" ") else value
    append_record()
    return configs


def _validate_config(values: dict[str, str]) -> BasicConfig:
    if set(values) != CONFIG_LABELS:
        raise ValidationError(
            "Basic Auth configuration requires EPM Environment URL, "
            "EPM Environment Name, Username, and Password"
        )
    name = validate_environment_name(values["EPM Environment Name"].strip())
    password_bytes = values["Password"].encode("utf-8")
    if len(password_bytes) > PASSWORD_MAX_BYTES:
        raise AuthenticationError("Basic Auth configuration password has an invalid size")
    password = _one_line_secret(
        password_bytes, "Basic Auth configuration password", strip_trailing_whitespace=True,
    )
    return BasicConfig(
        base_url=normalize_epm_base_url(values["EPM Environment URL"]),
        environment_name=name,
        username=validate_username(values["Username"]),
        password=password,
    )


def create_basic_config_session(
    *,
    config_file: str | Path,
    business: str | None = None,
    environment_name: str | None = None,
    attachment: bool = False,
    session_root: str | Path | None = None,
) -> dict[str, Any]:
    """Create isolated sessions for all records, or for one explicitly named record."""

    normalized_business = canonical_business(business) if business is not None else None
    source = (
        private_attachment(config_file, max_bytes=BASIC_CONFIG_MAX_BYTES, session_root=session_root)
        if attachment else nullcontext(config_file)
    )
    sessions: dict[str, dict[str, Any]] = {}
    try:
        with source as private_source:
            configs = load_basic_configs(private_source)
            if environment_name is not None:
                configs = [config for config in configs if config.environment_name == environment_name]
                if not configs:
                    raise ValidationError("Selected environment name is not present in the Basic Auth configuration")
            elif len(configs) > 1 and business is not None:
                raise ValidationError(
                    "Optional --business metadata for a multi-environment file requires --environment-name"
                )
            for config in configs:
                sessions[config.environment_name] = _create_ephemeral_session(
                    base_url=config.base_url,
                    normalized_business=normalized_business,
                    normalized_username=config.username,
                    password=config.password,
                    session_root=session_root,
                    environment_name=config.environment_name,
                )
    except BaseException:
        # None of these sessions have been published. Roll back the complete batch,
        # including when attachment staging cleanup fails after creation.
        for session in sessions.values():
            discard_attachment_session(Path(session["session_directory"]), credential_name="password.secret")
        raise
    if len(sessions) == 1:
        return next(iter(sessions.values()))
    return {
        "schema_version": "1.0",
        "state": "SESSIONS_CREATED",
        "oracle_authentication": "not_checked",
        "request_sent": False,
        "authentication_model": "http-basic",
        "environment_count": len(sessions),
        "environment_selection_required": True,
        "environments": sessions,
        "password_value_printed": False,
    }


def inspect_basic_config(
    *,
    config_file: str | Path,
    attachment: bool = False,
    session_root: str | Path | None = None,
) -> dict[str, Any]:
    """Identify a Basic upload and return non-secret metadata without bootstrapping."""

    source = (
        private_attachment(config_file, max_bytes=BASIC_CONFIG_MAX_BYTES, session_root=session_root)
        if attachment else nullcontext(config_file)
    )
    with source as private_source:
        payload = _read_config_payload(private_source)
        labels = {label.encode("ascii") for label in CONFIG_LABELS}
        detected = any(
            line.partition(b":")[0] in labels
            for line in payload.removeprefix(b"\xef\xbb\xbf").split(b"\n")
        )
        result = {
            "schema_version": "1.0",
            "state": "BASIC_CONFIG_VALIDATED" if detected else "NOT_BASIC_CONFIG",
            "basic_config_detected": detected,
            "oracle_authentication": "not_checked",
            "request_sent": False,
            "password_value_printed": False,
        }
        if detected:
            # Once a Basic label is recognized, malformed content is an error;
            # it must never fall back to a different authentication method.
            configs = _parse_basic_configs(payload)
            environments = {
                config.environment_name: {
                    "epm_base_url": config.base_url,
                    "environment_name": config.environment_name,
                    "username": config.username,
                }
                for config in configs
            }
            result.update(
                authentication_model="http-basic",
                environment_count=len(configs),
                environment_selection_required=len(configs) > 1,
                environments=environments,
            )
            if len(configs) == 1:
                result.update(next(iter(environments.values())))
    return result
