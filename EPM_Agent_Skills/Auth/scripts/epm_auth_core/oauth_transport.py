"""Scoped transport for bounded Oracle OAuth discovery and rotation.

This adapter never discovers a proxy, follows a redirect, or retries. The
refresh helper validates discovery redirects and journals single-use tokens.
Only its credential-free EPM GET and exact IDCS token POST are supported.
"""

from __future__ import annotations

import io
import logging
import math
import os
import ssl
import stat
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

from .basic_session import normalize_epm_base_url
from .support import log_cleanup_failure
from .support import LocalTransportIOError, ValidationError
from .support import is_private_same_owner


OAUTH_BODY_LIMIT = 256 * 1024
DISCOVERY_URL_LIMIT = 16 * 1024
logger = logging.getLogger(__name__)


class _ExactOriginProxy(ProxyHandler):
    def __init__(self, origin: str, proxy_url: str):
        self._origin, self._proxy_url = origin, proxy_url
        super().__init__({"https": proxy_url})

    def proxy_open(self, req, proxy, type):  # type: ignore[override]
        from .oauth_refresh import _https_origin
        from urllib.parse import urlsplit

        if (type != "https" or proxy != self._proxy_url
                or _https_origin(req.full_url) != self._origin):
            raise ValidationError("OAuth proxy rejected a request outside its exact origin")
        # An explicit route must not inherit ambient NO_PROXY or OS settings.
        req.set_proxy(urlsplit(self._proxy_url).netloc, "http")
        return None


class _OAuthResponse(io.BytesIO):
    def __init__(self, status: int, headers: Any, body: bytes):
        super().__init__(body)
        self.status, self.headers = status, headers


class OAuthTransport:
    """Apply OAuth request policy to a caller-selected transport backend.

    The backend supplies fixed TLS and optional proxy/curl primitives. Auth owns
    origin, method, headers, token form, response limits, and replay restrictions.
    Without a backend, only verified direct Python transport is available.
    """

    def __init__(
        self, *, epm_origin: str,
        trusted_proxy: Any = None,
        use_curl_transport: bool = False,
        staging_parent: str | Path | None = None,
        backend: dict[str, Any] | None = None,
    ):
        from .support import _fixed_system_tls_context

        self._epm_origin = normalize_epm_base_url(epm_origin)
        if backend is not None and not isinstance(backend, dict):
            raise ValidationError("OAuth transport backend must be a callback mapping")
        self._backend = dict(backend) if backend is not None else {"fixed_tls_context": _fixed_system_tls_context}
        if "request_once" in self._backend and not callable(self._backend["request_once"]):
            raise ValidationError("OAuth selected transport callback must be callable")
        if "request_once" in self._backend and (trusted_proxy is not None or use_curl_transport):
            raise ValidationError("OAuth selected transport cannot also select a Python proxy or curl backend")
        if not callable(self._backend.get("fixed_tls_context")):
            raise ValidationError("OAuth transport requires a fixed TLS context factory")
        if trusted_proxy is not None:
            validate_proxy = self._backend.get("validate_proxy")
            if not callable(validate_proxy):
                raise ValidationError("OAuth proxy transport requires a domain-provided route validator")
            validate_proxy(trusted_proxy, self._epm_origin)
        if use_curl_transport and trusted_proxy is None:
            raise ValidationError("OAuth curl transport requires an explicitly selected proxy")
        if type(use_curl_transport) is not bool:
            raise ValidationError("OAuth curl selection must be explicit")
        if use_curl_transport and os.name != "posix":
            raise ValidationError("OAuth curl transport requires a POSIX runtime")
        if use_curl_transport and (
            not isinstance(staging_parent, (str, Path))
            or not str(staging_parent)
            or not Path(staging_parent).is_absolute()
        ):
            raise ValidationError("OAuth curl transport requires its validated refresh credential directory")
        if use_curl_transport:
            for name in ("config_value", "fixed_ca_bundle", "private_write", "run_once", "split_response"):
                if not callable(self._backend.get(name)):
                    raise ValidationError("OAuth curl transport backend is incomplete")
            for name in ("config_limit", "header_limit"):
                if type(self._backend.get(name)) is not int or self._backend[name] <= 0:
                    raise ValidationError("OAuth curl transport limits are invalid")
        self._proxy = trusted_proxy
        self._use_curl = use_curl_transport
        self._staging_parent = str(staging_parent) if use_curl_transport else None
        self._context = self._backend["fixed_tls_context"]()
        if (self._context.verify_mode != ssl.CERT_REQUIRED
                or self._context.check_hostname is not True
                or self._context.minimum_version < ssl.TLSVersion.TLSv1_2
                or self._context.keylog_filename is not None):
            raise ValidationError("OAuth proxy transport requires fixed verified TLS")
        # Trust export failure happens before discovery or any rotation marker.
        self._ca_bundle = self._backend["fixed_ca_bundle"](self._context) if self._use_curl else None

    def opener(self, *, origin: str, purpose: str) -> _OAuthOpener:
        from .oauth_refresh import _https_origin, _is_idcs

        if _https_origin(origin) != origin:
            raise ValidationError("OAuth transport needs an exact normalized HTTPS origin")
        if purpose == "discovery":
            if origin != self._epm_origin:
                raise ValidationError("OAuth discovery must stay on the bound EPM origin")
        elif purpose in {"token", "device_authorization", "device_token"}:
            if not _is_idcs(origin):
                raise ValidationError("OAuth token exchange needs a validated Oracle IDCS origin")
        else:
            raise ValidationError("Unsupported OAuth transport purpose")
        return _OAuthOpener(self, origin, purpose)


class _OAuthOpener:
    def __init__(self, transport: OAuthTransport, origin: str, purpose: str):
        from .oauth_refresh import _NoRedirect

        self._transport, self._origin, self._purpose = transport, origin, purpose
        self._token_attempted = False
        self._python = None if transport._use_curl or "request_once" in transport._backend else build_opener(
            (_ExactOriginProxy(origin, transport._proxy.proxy_url)
             if transport._proxy is not None else ProxyHandler({})),
            HTTPSHandler(context=transport._context), _NoRedirect(),
        )

    def _validate_request(self, request: Request) -> None:
        from .oauth_refresh import _https_origin, _valid_refresh, validate_client_id

        if (not isinstance(request, Request) or len(request.full_url) > DISCOVERY_URL_LIMIT
                or _https_origin(request.full_url) != self._origin):
            raise ValidationError("OAuth request does not match its scoped origin")
        headers = {name.lower(): value for name, value in request.header_items()}
        if len(headers) != len(request.header_items()):
            raise ValidationError("OAuth request has duplicate headers")
        if self._purpose == "discovery":
            if (request.get_method() != "GET" or request.data is not None
                    or headers != {"accept": "text/html"}):
                raise ValidationError("OAuth discovery only accepts a credential-free GET")
            return
        endpoint = "/oauth2/v1/device" if self._purpose == "device_authorization" else "/oauth2/v1/token"
        if (request.full_url != self._origin + endpoint
                or request.get_method() != "POST"
                or headers != {"accept": "application/json", "content-type": "application/x-www-form-urlencoded"}
                or not isinstance(request.data, bytes) or len(request.data) > OAUTH_BODY_LIMIT):
            raise ValidationError("OAuth exchange only accepts the exact IDCS token form POST")
        try:
            fields = parse_qsl(request.data.decode("ascii"), strict_parsing=True,
                               max_num_fields=3, keep_blank_values=True)
            values = dict(fields)
            if len(fields) != 3 or len(values) != 3:
                raise ValueError("invalid form")
            validate_client_id(values["client_id"])
            if self._purpose == "device_authorization":
                from .oauth_device import validate_scope
                if set(values) != {"response_type", "client_id", "scope"} or values["response_type"] != "device_code":
                    raise ValueError("invalid device authorization")
                validate_scope(values["scope"])
            else:
                credential = "device_code" if self._purpose == "device_token" else "refresh_token"
                grant = "urn:ietf:params:oauth:grant-type:device_code" if self._purpose == "device_token" else "refresh_token"
                if (set(values) != {"grant_type", "client_id", credential}
                        or values["grant_type"] != grant or not _valid_refresh(values[credential])):
                    raise ValueError("invalid grant")
        except (KeyError, ValueError, UnicodeError, ValidationError):
            raise ValidationError("OAuth exchange form is invalid") from None

    def open(self, request: Request, timeout: float = 60.0) -> Any:
        from .oauth_refresh import TOKEN_RESPONSE_MAX_BYTES

        self._validate_request(request)
        if (isinstance(timeout, bool) or not isinstance(timeout, (float, int))
                or not math.isfinite(timeout) or not 0 < timeout <= 600):
            raise ValidationError("OAuth proxy timeout must be positive and at most 600 seconds")
        if self._purpose != "discovery" and self._token_attempted:
            raise ValidationError("OAuth token transport cannot replay a transfer")
        if "request_once" in self._transport._backend:
            if self._purpose != "discovery":
                self._token_attempted = True
            # Policy above applies equally to an injected Node transport. The
            # callback performs exactly one transfer and never follows redirects.
            status, headers, body = self._transport._backend["request_once"](
                request, timeout=timeout, max_bytes=TOKEN_RESPONSE_MAX_BYTES,
            )
            if (type(status) is not int or not 200 <= status <= 599
                    or not isinstance(body, bytes) or len(body) > TOKEN_RESPONSE_MAX_BYTES
                    or not callable(getattr(headers, "get", None))):
                raise ValidationError("OAuth selected transport returned an invalid response")
            return _OAuthResponse(status, headers, body)
        if self._python is not None:
            if self._purpose != "discovery":
                self._token_attempted = True
            return self._python.open(request, timeout=timeout)
        directory = None
        preparation_complete = False
        transfer_started = False
        response_ready = False
        primary_error = False
        operation = "validate_session_directory"
        try:
            # The refresh helper supplies the authoritative credential's already
            # validated parent. Recheck it here; never fall back to ambient temp
            # storage or create a missing credential/session directory.
            parent = Path(self._transport._staging_parent)
            metadata = parent.lstat()
            if (not stat.S_ISDIR(metadata.st_mode)
                    or metadata.st_uid != os.geteuid()
                    or metadata.st_mode & 0o022
                    or metadata.st_mode & 0o300 != 0o300):
                raise LocalTransportIOError(
                    stage="local_preparation", request_may_have_been_sent=False,
                    operation=operation,
                )
            if str(parent.resolve(strict=True)) != self._transport._staging_parent:
                raise LocalTransportIOError(
                    stage="local_preparation", request_may_have_been_sent=False,
                    operation=operation,
                )
            operation = "create_request_directory"
            directory = tempfile.TemporaryDirectory(prefix="oracle-epm-oauth-", dir=parent)
            root = Path(directory.name)
            operation = "verify_request_directory"
            metadata = root.lstat()
            if not stat.S_ISDIR(metadata.st_mode) or not is_private_same_owner(metadata):
                raise LocalTransportIOError(
                    stage="local_preparation", request_may_have_been_sent=False,
                    operation=operation,
                )
            operation = "write_trust_bundle"
            self._transport._backend["private_write"](root / "trust.pem", self._transport._ca_bundle)
            operation = "create_empty_ca_directory"
            (root / "empty-ca-directory").mkdir(mode=0o700)
            _config_value = self._transport._backend["config_value"]
            lines = [
                "silent", "no-show-error", "http1.1", "globoff",
                "no-location", "max-redirs = 0", "retry = 0", "no-netrc", "no-ca-native",
                "include", "suppress-connect-headers", 'output = "-"',
                'proto = "=https"', 'proto-redir = "=https"',
                "tlsv1.3" if self._transport._context.minimum_version == ssl.TLSVersion.TLSv1_3 else "tlsv1.2",
                'tls-max = "1.2"' if self._transport._context.maximum_version == ssl.TLSVersion.TLSv1_2 else 'tls-max = "1.3"',
                'noproxy = ""', "proxy = " + _config_value(self._transport._proxy.proxy_url),
                "url = " + _config_value(request.full_url),
                "request = " + _config_value(request.get_method()),
                "cacert = " + _config_value(str(root / "trust.pem")),
                "capath = " + _config_value(str(root / "empty-ca-directory")),
                "max-time = " + str(timeout), "connect-timeout = " + str(timeout),
                "max-filesize = " + str(TOKEN_RESPONSE_MAX_BYTES),
                'header = "Connection: close"', 'header = "Accept-Encoding: identity"',
                'header = "User-Agent: oracle-epm-ai-skills/1.0"', 'header = "Expect:"',
                *("header = " + _config_value(name + ": " + value) for name, value in request.header_items()),
            ]
            if request.data is not None:
                # The validated form stays only in the private config pipe.
                # Refresh tokens never acquire a request-body artifact.
                # The form cannot start with
                # curl's @file marker because its field names are allowlisted.
                lines.append("data-binary = " + _config_value(request.data.decode("ascii")))
            config = ("\n".join(lines) + "\n").encode("utf-8")
            if len(config) > self._transport._backend["config_limit"] + OAUTH_BODY_LIMIT:
                raise ValidationError("OAuth curl configuration exceeds the safe limit")
            preparation_complete = True
            if self._purpose != "discovery":
                self._token_attempted = True
            transfer_started = True
            raw = self._transport._backend["run_once"](config,
                limit=self._transport._backend["header_limit"] + TOKEN_RESPONSE_MAX_BYTES, timeout=float(timeout))
            status, headers, _, body = self._transport._backend["split_response"](raw, TOKEN_RESPONSE_MAX_BYTES)
            # Return redirects without following them. Discovery inspects their
            # Location privately; token parsing cannot forward credentials.
            response_ready = True
            return _OAuthResponse(status, headers, body)
        except BaseException as exc:
            primary_error = True
            if isinstance(exc, LocalTransportIOError):
                raise
            if isinstance(exc, OSError) and not preparation_complete:
                raise LocalTransportIOError(
                    stage="local_preparation", request_may_have_been_sent=False,
                    operation=operation, error=exc,
                ) from None
            raise
        finally:
            if directory is not None:
                try:
                    directory.cleanup()
                except OSError as cleanup_error:
                    if primary_error or response_ready:
                        # A token response may contain the sole valid successor.
                        # Preserve it for durable rotation even if removal of
                        # public trust-only artifacts fails.
                        log_cleanup_failure(logger, "Failed to remove OAuth trust request files", cleanup_error)
                    else:
                        raise LocalTransportIOError(
                            stage="local_cleanup", request_may_have_been_sent=transfer_started,
                            operation="cleanup_request_directory", error=cleanup_error,
                        ) from None
