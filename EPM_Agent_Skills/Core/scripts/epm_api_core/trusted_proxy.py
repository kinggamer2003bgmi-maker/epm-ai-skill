"""Explicit, origin-scoped HTTP CONNECT routing with separate effect scopes."""

from __future__ import annotations

import json
import ipaddress
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import ProxyHandler

from .errors import ValidationError
from .planner import validate_base_url
from .platform_security import assert_private_directory, is_private_same_owner


@dataclass(frozen=True)
class TrustedReadProxy:
    epm_origin: str
    proxy_url: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.epm_origin, str) or validate_base_url(self.epm_origin) != self.epm_origin:
            raise ValidationError("Trusted proxy scope must be an exact normalized EPM origin")
        if not isinstance(self.proxy_url, str) or not re.fullmatch(
            r"http://[A-Za-z0-9.-]+:[0-9]{1,5}", self.proxy_url
        ):
            raise ValidationError("Trusted proxy must be an HTTP host:port URL without credentials or extra components")
        try:
            parsed = urlsplit(self.proxy_url)
            port = parsed.port
        except ValueError as exc:
            raise ValidationError("Trusted proxy port is invalid") from exc
        if port is None or not 1 <= port <= 65535:
            raise ValidationError("Trusted proxy port is invalid")
        host = parsed.hostname or ""
        if len(host) > 253 or any(
            not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in host.split(".")
        ):
            raise ValidationError("Trusted proxy host is invalid")
        if re.fullmatch(r"[0-9.]+", host):
            try:
                ipaddress.IPv4Address(host)
            except ValueError:
                raise ValidationError("Trusted proxy host is invalid") from None

    def validate_plan_scope(self, plan: dict[str, Any]) -> None:
        if (
            plan.get("effect") != "read"
            or plan.get("state_changing") is not False
            or plan.get("approval_required") is not False
        ):
            raise ValidationError("Trusted proxy support is restricted to registered read-only requests")
        if plan.get("base_url") != self.epm_origin:
            raise ValidationError("Trusted proxy scope does not match the bound EPM origin")

    def handler(self) -> ProxyHandler:
        return _OriginScopedProxyHandler(self)


@dataclass(frozen=True)
class TrustedMutationProxy(TrustedReadProxy):
    """A transport scope only; execution still requires a valid one-time approval."""

    def validate_plan_scope(self, plan: dict[str, Any]) -> None:
        if (
            not isinstance(plan.get("effect"), str)
            or not plan["effect"]
            or plan["effect"] == "read"
            or plan.get("state_changing") is not True
            or plan.get("approval_required") is not True
        ):
            raise ValidationError("Mutation proxy support requires an approval-gated state-changing request")
        if plan.get("base_url") != self.epm_origin:
            raise ValidationError("Trusted proxy scope does not match the bound EPM origin")


class _OriginScopedProxyHandler(ProxyHandler):
    """Honor the explicit route without environment discovery or NO_PROXY fallback."""

    def __init__(self, profile: TrustedReadProxy) -> None:
        self.profile = profile
        super().__init__({"https": profile.proxy_url})

    def proxy_open(self, req, proxy, type):  # type: ignore[override]
        parsed = urlsplit(req.full_url)
        if (
            type != "https"
            or parsed.scheme != "https"
            or f"https://{parsed.netloc}" != self.profile.epm_origin
            or proxy != self.profile.proxy_url
        ):
            raise ValidationError("Trusted proxy rejected a request outside its EPM origin")
        req.set_proxy(urlsplit(self.profile.proxy_url).netloc, "http")
        return None


def _snapshot(metadata: os.stat_result) -> tuple[int, ...]:
    return (
        metadata.st_dev, metadata.st_ino, metadata.st_mode, metadata.st_uid,
        metadata.st_gid, metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns,
    )


def runtime_read_proxy(epm_origin: str) -> TrustedReadProxy:
    """Load the explicitly selected runtime HTTPS proxy without persisting it.

    Match urllib/curl's lowercase precedence, including an empty lowercase
    override. Do not discover system proxies, use an unrelated protocol's
    setting, or silently fall back to a direct connection.
    """
    value = os.environ.get("https_proxy") if "https_proxy" in os.environ else os.environ.get("HTTPS_PROXY")
    if not value:
        raise ValidationError("Runtime proxy mode requires a configured HTTPS proxy; no request was sent")
    if len(value) > 4096 or any(ord(char) <= 0x20 or ord(char) > 0x7E for char in value):
        raise ValidationError("Runtime HTTPS proxy configuration is invalid")
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "http"
            or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", parsed.netloc)
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or "?" in value
            or "#" in value
        ):
            raise ValueError("unsupported proxy URL")
        port = parsed.port if parsed.port is not None else 80
        normalized = f"http://{parsed.hostname}:{port}"
    except ValueError:
        raise ValidationError(
            "Runtime HTTPS proxy must be an HTTP CONNECT host with an optional port and no credentials or extra components"
        ) from None
    return TrustedReadProxy(epm_origin, normalized)


def runtime_mutation_proxy(epm_origin: str) -> TrustedMutationProxy:
    """Select the current runtime route for a separately approved mutation."""
    profile = runtime_read_proxy(epm_origin)
    return TrustedMutationProxy(profile.epm_origin, profile.proxy_url)


def load_trusted_read_proxy(path_value: str) -> TrustedReadProxy:
    """Read one bounded, private profile; never echo rejected file contents."""
    path = Path(path_value)
    if not path.is_absolute():
        raise ValidationError("Trusted proxy profile must use an absolute private path")
    assert_private_directory(path.parent, message="Trusted proxy profile needs a private parent directory")
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or not is_private_same_owner(before):
            raise ValidationError("Trusted proxy profile must be a private same-owner regular file")
        if not 0 < before.st_size <= 4096:
            raise ValidationError("Trusted proxy profile size is invalid")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        descriptor = os.open(path, flags)
        try:
            metadata = os.fstat(descriptor)
            if _snapshot(before) != _snapshot(metadata):
                raise ValidationError("Trusted proxy profile changed while being opened")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                raw = handle.read(4097)
            if (
                len(raw) != metadata.st_size
                or _snapshot(metadata) != _snapshot(os.fstat(descriptor))
                or _snapshot(metadata) != _snapshot(path.lstat())
            ):
                raise ValidationError("Trusted proxy profile changed while being read")
        finally:
            os.close(descriptor)
        assert_private_directory(path.parent, message="Trusted proxy profile needs a private parent directory")

        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate key")
                result[key] = value
            return result

        data = json.loads(raw, object_pairs_hook=unique_object)
    except (OSError, ValueError, UnicodeError, RecursionError):
        raise ValidationError("Cannot load a valid private trusted proxy profile") from None
    if not isinstance(data, dict) or set(data) != {"epm_origin", "proxy_url"}:
        raise ValidationError("Trusted proxy profile must contain only epm_origin and proxy_url")
    return TrustedReadProxy(**data)
