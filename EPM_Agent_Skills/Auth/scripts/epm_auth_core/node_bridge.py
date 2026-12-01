"""Bounded private-pipe integration for the sibling Auth-owned Node facade.

Only descriptors 3 and 4 carry protocol frames. Secret frames are never emitted
on ordinary process output. Business operations and their bodies stay in Node.
"""
from __future__ import annotations

import base64
from email.message import Message
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.error import URLError

from . import credentials, provider
from .basic_session import normalize_epm_base_url
from .oauth_transport import OAuthTransport
from .support import EPMError, UnknownOutcome, ValidationError, canonical_business, sha256_json, _fixed_system_tls_context

FRAME_LIMIT = 2 * 1024 * 1024


class PrivateChannel:
    def __init__(self, reader, writer):
        self.reader, self.writer, self.sequence = reader, writer, 0

    def read(self) -> dict[str, Any]:
        raw = self.reader.readline(FRAME_LIMIT + 1)
        if not raw:
            raise EOFError
        if len(raw) > FRAME_LIMIT or not raw.endswith(b"\n"):
            raise ValidationError("Invalid private authentication frame")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValidationError("Invalid private authentication frame")
        return value

    def write(self, value: dict[str, Any]) -> None:
        raw = (json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n").encode()
        if len(raw) > FRAME_LIMIT:
            raise ValidationError("Private authentication frame exceeds its limit")
        self.writer.write(raw)
        self.writer.flush()

    def request_once(self, request, *, timeout: float, max_bytes: int):
        self.sequence += 1
        identifier = self.sequence
        self.write({"type": "transport", "id": identifier,
                    "url": request.full_url, "method": request.get_method(),
                    "headers": dict(request.header_items()),
                    "body": None if request.data is None else base64.b64encode(request.data).decode("ascii"),
                    "timeoutMs": timeout * 1000, "maxBytes": max_bytes})
        result = self.read()
        if result.get("type") != "transport-result" or result.get("id") != identifier:
            raise ValidationError("Private authentication transport response is out of sequence")
        if result.get("ok") is not True:
            raise URLError("Selected authentication transport failed")
        headers = result.get("headers")
        if not isinstance(headers, dict) or set(headers) - {"location", "content-type"}:
            raise ValidationError("Invalid private authentication response headers")
        parsed_headers = Message()
        for key, value in headers.items():
            if not isinstance(value, str) or len(value) > 16384 or "\r" in value or "\n" in value:
                raise ValidationError("Invalid private authentication response headers")
            parsed_headers[key] = value
        raw = result.get("body")
        if not isinstance(raw, str) or len(raw) > 4 * ((max_bytes + 2) // 3):
            raise ValidationError("Invalid private authentication response body")
        body = base64.b64decode(raw, validate=True)
        return result.get("status"), parsed_headers, body


class NodeSession:
    def __init__(self, settings: dict[str, Any], channel: PrivateChannel):
        if set(settings) - {"environmentRegistry", "environmentId", "catalogSha256", "timeoutMs"}:
            raise ValidationError("Unexpected authentication session setting")
        self.registry = settings.get("environmentRegistry")
        if not isinstance(self.registry, str) or not Path(self.registry).is_absolute():
            raise ValidationError("An absolute generated session registry is required")
        self.environment_id = settings.get("environmentId")
        if self.environment_id is not None and not isinstance(self.environment_id, str):
            raise ValidationError("Invalid environment selector")
        self.catalog = settings.get("catalogSha256")
        if not isinstance(self.catalog, str) or not re.fullmatch(r"[0-9a-f]{64}", self.catalog):
            raise ValidationError("A domain catalog fingerprint is required")
        self.timeout_ms = settings.get("timeoutMs", 60000)
        if (isinstance(self.timeout_ms, bool) or not isinstance(self.timeout_ms, (int, float))
                or not 0 < self.timeout_ms <= 600000):
            raise ValidationError("Invalid authentication request timeout")
        self.channel = channel
        result, environment = self.resolve()
        self.identity = self.bound_identity(result)
        self.metadata = {"environmentId": self.environment_id, "baseUrl": environment["base_url"],
                         "catalogSha256": self.catalog,
                         "identity": self.identity}
        if "business" in environment:
            self.metadata["business"] = environment["business"]
        else:
            # Legacy domain consumers need a routing value. This fallback is
            # metadata only: retain the original registry for credential binding.
            self.metadata.update(business="Planning", businessDefaulted=True)
        if "environment_name" in environment:
            self.metadata["environmentName"] = environment["environment_name"]

    def _transport_factory(self, **kwargs):
        return OAuthTransport(**kwargs, backend={"fixed_tls_context": _fixed_system_tls_context,
                                                 "request_once": self.channel.request_once})

    def resolve(self):
        raw = credentials._read_regular_file(Path(self.registry), max_bytes=credentials.REGISTRY_MAX_BYTES,
                                             private=True, label="generated authentication session")
        value = json.loads(raw)
        if (not isinstance(value, dict) or set(value) != {"schema_version", "environments"}
                or value["schema_version"] != "1.0" or not isinstance(value["environments"], dict)):
            raise ValidationError("Invalid generated authentication session")
        environments = value["environments"]
        if self.environment_id is None:
            if len(environments) != 1:
                raise ValidationError("Select one generated authentication environment")
            self.environment_id = next(iter(environments))
        environment = environments.get(self.environment_id)
        if not isinstance(environment, dict):
            raise ValidationError("Selected authentication environment is unavailable")
        credentials.validate_authentication_fields(environment, environment_id=self.environment_id)
        if (normalize_epm_base_url(environment.get("base_url")) != environment.get("base_url")
                or ("business" in environment and (
                    not isinstance(environment["business"], str)
                    or canonical_business(environment["business"]) != environment["business"]))):
            raise ValidationError("Authentication target metadata is not normalized")
        result = provider.resolve_session(registry_path=self.registry, environment_id=self.environment_id,
            environment=environment, catalog_sha256=self.catalog, timeout=self.timeout_ms / 1000,
            transport_factory=self._transport_factory)
        return result, environment

    @staticmethod
    def bound_identity(result):
        return "auth-" + sha256_json(result.context)

    def validate(self):
        # Re-read private registry/credential files on every live request. A
        # replaced identity cannot reuse a retained domain plan or proposal.
        result, _ = self.resolve()
        if self.bound_identity(result) != self.identity:
            raise SessionChanged
        return result

    def authorize(self):
        result = self.validate()
        header = result.header_provider() if result.header_provider else result.authorization_header
        credentials.validate_header("oauth2" if result.context.get("auth_method") == "oauth2" else "basic", header)
        return {"authorization": header, "identity": self.identity}


class SessionChanged(Exception):
    pass


def serve(channel: PrivateChannel) -> None:
    session = None
    while True:
        try:
            frame = channel.read()
        except EOFError:
            return
        identifier = frame.get("id")
        if type(identifier) is not int or identifier < 1:
            raise ValidationError("Invalid private authentication request identifier")
        try:
            action = frame.get("action")
            if action == "initialize" and session is None and isinstance(frame.get("settings"), dict):
                session = NodeSession(frame["settings"], channel)
                value = session.metadata
            elif action == "authorize" and session is not None:
                value = session.authorize()
            elif action == "validate" and session is not None:
                session.validate()
                value = session.metadata
            elif action == "close":
                channel.write({"type": "result", "id": identifier, "ok": True, "value": None})
                return
            else:
                raise ValidationError("Invalid private authentication action")
            channel.write({"type": "result", "id": identifier, "ok": True, "value": value})
        except Exception as error:
            # No exception text, path, headers, request/response body, or traceback
            # crosses the public diagnostics boundary.
            channel.write({"type": "result", "id": identifier, "ok": False,
                           "error": {"code": "EPM_IDENTITY_CHANGED" if isinstance(error, SessionChanged)
                                     else "EPM_AUTH_EXCHANGE_UNCERTAIN" if isinstance(error, UnknownOutcome)
                                     else "EPM_CREDENTIAL_UNAVAILABLE",
                                     "authenticationRequestSent": bool(getattr(error, "request_sent", False))}})


def main() -> int:
    try:
        if sys.argv[1:] == ["--private-stdio"]:
            # Windows does not reliably expose extra Node stdio pipes as CRT
            # descriptors. These are child-only captured pipes, never inherited
            # terminal streams. The Node parent never forwards their contents.
            if os.name == "nt":
                import msvcrt
                msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
                msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
            serve(PrivateChannel(sys.stdin.buffer, sys.stdout.buffer))
            return 0
        if sys.argv[1:] or os.name != "posix":
            return 2
        with os.fdopen(3, "rb", buffering=65536) as reader, os.fdopen(4, "wb", buffering=65536) as writer:
            serve(PrivateChannel(reader, writer))
        return 0
    except Exception:
        # Parent observes EOF as a safe worker failure. Never print protocol or
        # exceptions to stdout/stderr, including during interpreter shutdown.
        return 2
