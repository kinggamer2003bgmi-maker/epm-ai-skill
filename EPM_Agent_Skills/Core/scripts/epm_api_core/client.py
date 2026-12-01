"""No-retry HTTPS transport for registered Oracle EPM request plans."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import socket
import ssl
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
from http.client import HTTPSConnection
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from .authz import AuthorizationResult
from .canonical import canonical_json
from .diagnostics import log_cleanup_failure
from .errors import (
    AuthenticationError,
    AuthorizationError,
    EPMError,
    LocalTransportIOError,
    NetworkAccessError,
    PartialFailure,
    RemoteError,
    RuntimeDependencyError,
    StalePlanError,
    UnknownOutcome,
    ValidationError,
)
from .fileio import MultipartStream, close_files, open_verified_files, stream_binary_response
from .planner import validate_plan
from .redaction import materialize_env, redact
from .registry import Registry
from .secret_binding import verify_request_secret_bindings
from .trusted_proxy import TrustedMutationProxy, TrustedReadProxy
from .platform_security import assert_private_directory, is_private_same_owner, set_private_descriptor


logger = logging.getLogger(__name__)

APPROVAL_REQUEST_ID = re.compile(r"^epm-approve-[0-9a-f]{32}$")
HTTP_ERROR_JSON_LIMIT = 16 * 1024
ORACLE_INSUFFICIENT_PRIVILEGES_DETAILS = {
    "insufficient privileges to perform the operation",
    "insufficient privileges to perform the operation.",
}
HTTP_ERROR_DETAIL_LIMIT = 4096
HTTP_ERROR_LINK_LIMIT = 16
HTTP_METHOD = re.compile(r"^[A-Za-z]{1,16}$")
HTTP_STATUS_VALUE = re.compile(r"^-?[0-9]{1,9}$")
PROXY_TUNNEL_FAILURE = re.compile(r"\ATunnel connection failed: ([1-5][0-9]{2})(?: [^\r\n]*)?\Z")
HTTP_ERROR_MEDIA_TYPES = frozenset({
    "application/json", "application/problem+json", "application/xml",
    "text/html", "text/plain", "text/xml",
})
SAFE_MEDIA_TYPE = re.compile(
    r"^[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+$"
)
DIAGNOSTIC_AUTHORIZATION = re.compile(
    r"(?i)\b(basic|bearer)\s+[A-Za-z0-9._~+/=-]+"
)
DIAGNOSTIC_SECRET_ASSIGNMENT = re.compile(
    r"(?i)([\"']?\b(?:password|passwd|pwd|fpwd|passphrase|secret|token|"
    r"authorization|credential|api[-_ ]?key|access[-_ ]?key)\b[\"']?"
    r"\s*[:=]\s*)"
    r"(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;]+)"
)


class _DuplicateJSONKey(ValueError):
    """Raised when a response object repeats a key ambiguously."""


def _load_unique_json(raw: bytes) -> Any:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise _DuplicateJSONKey("duplicate JSON key")
            value[key] = item
        return value

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


class RedirectBlocked(RemoteError):
    """Raised when Oracle or an intermediary attempts to redirect a bound request."""


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        del fp, msg, headers
        request_url = ""
        if req is not None:
            try:
                request_url = req.get_full_url()
            except (AttributeError, TypeError, ValueError):
                request_url = ""
        redirect = _safe_redirect_metadata(request_url, newurl)
        raise RedirectBlocked(
            "HTTP redirect blocked because it can change the approved URL or method; "
            "use a registered response link as a separate request",
            response={
                "http_status": code if type(code) is int else None,
                "content_type": "redirect/blocked",
                "classification": {
                    "profile": "http-redirect",
                    "state": "blocked",
                },
                "body": {"redirect": redirect},
            },
            request_sent=True,
        )


@dataclass
class _ApprovalSendGate:
    """Reserve once at the transport's submission boundary before any EPM send."""

    reserve_callback: Callable[[], None]
    consumed: bool = False

    def reserve(self) -> None:
        if self.consumed:
            raise UnknownOutcome(
                "The state-changing transport attempted to reconnect after its "
                "one-time approval was reserved; outcome is unknown. Do not retry."
            )
        self.reserve_callback()
        self.consumed = True


class _ApprovalGatedHTTPSConnection(HTTPSConnection):
    """HTTPS connection that gates the first HTTP send on approval reservation."""

    def __init__(
        self,
        *args: Any,
        approval_gate: _ApprovalSendGate,
        **kwargs: Any,
    ) -> None:
        self._approval_gate = approval_gate
        super().__init__(*args, **kwargs)

    def connect(self) -> None:
        super().connect()
        try:
            self._approval_gate.reserve()
        except BaseException:
            self.close()
            raise


class _ApprovalGatedHTTPSHandler(HTTPSHandler):
    """Use the approval-gated connection for one exact HTTPS request."""

    def __init__(
        self,
        *,
        context: ssl.SSLContext,
        approval_gate: _ApprovalSendGate,
    ) -> None:
        super().__init__(context=context)
        self.approval_gate = approval_gate

    def https_open(self, request):  # type: ignore[override]
        connection = partial(
            _ApprovalGatedHTTPSConnection,
            approval_gate=self.approval_gate,
        )
        return self.do_open(
            connection,
            request,
            context=self._context,
        )


def _windows_server_auth_certificates() -> tuple[bytes, ...] | None:
    """Load Windows ROOT/CA stores without consulting OpenSSL environment paths."""

    enum_certificates = getattr(ssl, "enum_certificates", None)
    if os.name != "nt" or not callable(enum_certificates):
        return None
    server_auth_value = ssl.Purpose.SERVER_AUTH.value
    server_auth_oid = getattr(server_auth_value, "oid", server_auth_value)
    certificates: list[bytes] = []
    seen: set[bytes] = set()
    store_errors: list[OSError | ssl.SSLError | ValueError] = []
    for store_name in ("ROOT", "CA"):
        try:
            for certificate, encoding, trust in enum_certificates(store_name):
                trusted_for_server = trust is True or (
                    isinstance(trust, (set, frozenset))
                    and server_auth_oid in trust
                )
                if (
                    encoding != "x509_asn"
                    or not trusted_for_server
                    or certificate in seen
                ):
                    continue
                seen.add(certificate)
                certificates.append(certificate)
        except (OSError, ssl.SSLError, ValueError) as exc:
            # ROOT and CA are independent Windows stores. Preserve eligible
            # certificates already read from one if the other is unavailable.
            store_errors.append(exc)
    if certificates:
        return tuple(certificates)
    if store_errors:
        raise AuthenticationError(
            "Cannot load the Windows ROOT/CA certificate stores"
        ) from store_errors[0]
    return None


def _fixed_system_tls_context() -> ssl.SSLContext:
    """Load fixed system trust without caller-controlled environment paths."""

    defaults = ssl.get_default_verify_paths()
    cafile = defaults.openssl_cafile
    capath = defaults.openssl_capath
    fixed_cafile = (
        cafile
        if isinstance(cafile, str)
        and Path(cafile).is_absolute()
        and Path(cafile).is_file()
        else None
    )
    fixed_capath = (
        capath
        if isinstance(capath, str)
        and Path(capath).is_absolute()
        and Path(capath).is_dir()
        else None
    )
    # Windows system trust is an independent operating-system trust authority.
    # Merge it with any fixed OpenSSL locations instead of treating it as a
    # fallback: embedded Python distributions can ship a CA bundle that does
    # not contain enterprise roots installed in the native stores.
    windows_store_error: AuthenticationError | None = None
    try:
        windows_certificates = _windows_server_auth_certificates()
    except AuthenticationError as exc:
        # Native trust is additive when a fixed OpenSSL source is usable. Keep
        # that existing trusted path available if Windows store enumeration is
        # unavailable, but fail below when native trust is the only source.
        if fixed_cafile is None and fixed_capath is None:
            raise
        windows_store_error = exc
        windows_certificates = None
    if (
        fixed_cafile is None
        and fixed_capath is None
        and windows_certificates is None
    ):
        raise AuthenticationError(
            "Cannot locate the fixed system TLS trust store for this Python runtime"
        )
    try:
        # Construct directly because create_default_context honors SSLKEYLOGFILE.
        # Credential-bearing traffic must never export TLS session secrets through
        # caller-controlled process state.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        # urllib only supplies ALPN for its default context. Advertise the
        # protocol this transport actually speaks when using our fixed context.
        context.set_alpn_protocols(["http/1.1"])
        fixed_source_loaded = False
        fixed_source_error: OSError | ssl.SSLError | None = None
        if fixed_cafile is not None or fixed_capath is not None:
            try:
                context.load_verify_locations(cafile=fixed_cafile, capath=fixed_capath)
            except (OSError, ssl.SSLError) as exc:
                fixed_source_error = exc
            else:
                fixed_source_loaded = True
        loaded_windows_certificates = 0
        if windows_certificates is not None:
            for certificate in windows_certificates:
                try:
                    # Passing DER directly to cadata is incompatible with some
                    # Python/OpenSSL builds. PEM preserves the same certificate
                    # while using the stable text-loading path.
                    pem_certificate = ssl.DER_cert_to_PEM_cert(certificate)
                    context.load_verify_locations(cadata=pem_certificate)
                except (TypeError, ValueError, ssl.SSLError):
                    continue
                loaded_windows_certificates += 1
        if not fixed_source_loaded and loaded_windows_certificates == 0:
            if fixed_cafile is not None or fixed_capath is not None:
                raise AuthenticationError(
                    "Cannot load any fixed or Windows system TLS trust source"
                ) from (fixed_source_error or windows_store_error)
            raise AuthenticationError(
                "Cannot load any server-authentication certificate from "
                "the Windows ROOT/CA stores"
            )
        if hasattr(ssl, "VERIFY_X509_PARTIAL_CHAIN"):
            context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
        if hasattr(ssl, "VERIFY_X509_STRICT"):
            context.verify_flags |= ssl.VERIFY_X509_STRICT
        context.keylog_filename = None
        # capath certificates are loaded lazily by OpenSSL and are absent from
        # get_ca_certs() until used. Preserve the successfully configured fixed
        # source for the curl adapter; it must not rediscover environment paths.
        context._epm_fixed_openssl_capath = fixed_capath if fixed_source_loaded else None
        return context
    except (OSError, ssl.SSLError) as exc:
        raise AuthenticationError("Cannot load the fixed system TLS trust store") from exc


def _encode_query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return canonical_json(value)
    if value is None:
        return ""
    return str(value)


def _auth_header(method: str, authorization_header: str | None = None) -> str:
    from .auth_bridge import validate_header
    return validate_header(method, authorization_header)


def _network_access_message(error: BaseException) -> str:
    reason = getattr(error, "reason", error)
    category = type(reason).__name__ if isinstance(reason, BaseException) else "TransportError"
    error_number = getattr(reason, "errno", None)
    detail = f" (errno {error_number})" if type(error_number) is int else ""
    return (
        "Oracle EPM connection failed before any HTTP request bytes were sent "
        f"({category}{detail}). The one-time approval remains "
        "unused. Do not retry automatically. After network access is enabled, "
        "the user may explicitly execute the same unexpired approval bundle "
        "again."
    )


def _pre_submission_network_error(
    error: BaseException, *, proxy: bool, response_profile: str,
) -> NetworkAccessError:
    message = _network_access_message(error)
    if not proxy:
        return NetworkAccessError(message)
    reason = getattr(error, "reason", error)
    tunnel_status = _proxy_tunnel_failure_status(reason)
    response = _status_only_http_error_response(
        http_status=None, response_profile=response_profile,
    )
    response["transport"] = _transport_failure_evidence(
        proxy=True, stage="proxy_connect" if tunnel_status is not None else "unknown",
    )
    if tunnel_status is not None:
        response["transport"]["proxy_http_status"] = tunnel_status
    return NetworkAccessError(
        message.replace("before any HTTP", "before any EPM HTTP"), response=response,
    )


def _consume_approval_request(
    approval_request: dict[str, Any],
    state_dir: Path,
) -> Path:
    """Atomically reserve one mutation before its transport can submit it."""

    approval_request_id = approval_request.get("approval_request_id")
    if (
        not isinstance(approval_request_id, str)
        or not APPROVAL_REQUEST_ID.fullmatch(approval_request_id)
    ):
        raise ValidationError("Approval request has no valid unique identifier")
    configured = state_dir.expanduser()
    if not configured.is_absolute():
        raise ValidationError("Approval ledger parent must be an absolute directory")
    try:
        metadata = configured.lstat()
    except OSError as exc:
        raise ValidationError(
            "The private EPM session directory for approval replay protection is unavailable"
        ) from exc
    assert_private_directory(
        configured,
        message="The approval ledger parent is not a private same-owner session directory",
    )

    ledger = configured / "approval-ledger"
    try:
        ledger.mkdir(mode=0o700, exist_ok=True)
        ledger_metadata = ledger.lstat()
        assert_private_directory(
            ledger,
            message="The mutation approval ledger is not a private same-owner directory",
        )

        if os.name == "nt":
            marker = ledger / f"{approval_request_id}.used"
            descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                payload = (
                    json.dumps(
                        {
                            "approval_request_id": approval_request_id,
                            "approval_binding_digest": approval_request["binding"]["digest"],
                            "plan_id": approval_request.get("plan_id"),
                            "operation_id": approval_request.get("operation_id"),
                            "consumed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                            "state": "execution-attempted-do-not-replay",
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    + "\n"
                ).encode("utf-8")
                set_private_descriptor(descriptor, 0o600)
                remaining = memoryview(payload)
                while remaining:
                    written = os.write(descriptor, remaining)
                    if written <= 0:
                        raise OSError("approval ledger marker write made no progress")
                    remaining = remaining[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            return marker

        directory_flags = os.O_RDONLY
        if hasattr(os, "O_DIRECTORY"):
            directory_flags |= os.O_DIRECTORY
        if hasattr(os, "O_NOFOLLOW"):
            directory_flags |= os.O_NOFOLLOW
        directory_fd = os.open(ledger, directory_flags)
        try:
            opened_metadata = os.fstat(directory_fd)
            if (
                not stat.S_ISDIR(opened_metadata.st_mode)
                or not is_private_same_owner(opened_metadata)
                or opened_metadata.st_dev != ledger_metadata.st_dev
                or opened_metadata.st_ino != ledger_metadata.st_ino
            ):
                raise ValidationError(
                    "The mutation approval ledger changed during validation"
                )
            marker_name = f"{approval_request_id}.used"
            marker_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                marker_flags |= os.O_NOFOLLOW
            descriptor = os.open(marker_name, marker_flags, 0o600, dir_fd=directory_fd)
            try:
                payload = (
                    json.dumps(
                        {
                            "approval_request_id": approval_request_id,
                            "approval_binding_digest": approval_request["binding"]["digest"],
                            "plan_id": approval_request.get("plan_id"),
                            "operation_id": approval_request.get("operation_id"),
                            "consumed_at": datetime.now(timezone.utc)
                            .replace(microsecond=0)
                            .isoformat(),
                            "state": "execution-attempted-do-not-replay",
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    + "\n"
                ).encode("utf-8")
                set_private_descriptor(descriptor, 0o600)
                remaining = memoryview(payload)
                while remaining:
                    written = os.write(descriptor, remaining)
                    if written <= 0:
                        raise OSError("approval ledger marker write made no progress")
                    remaining = remaining[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return ledger / marker_name
    except FileExistsError as exc:
        raise StalePlanError(
            "This approval request has already been used for an execution attempt; "
            "create a new approval request and verify Oracle state before retrying"
        ) from exc
    except ValidationError:
        raise
    except OSError as exc:
        raise ValidationError(
            f"Cannot reserve the one-time mutation approval: {exc}"
        ) from exc


def _approval_state_directory(plan: dict[str, Any]) -> Path:
    context = plan.get("context")
    configured = context.get("approval_state_dir") if isinstance(context, dict) else None
    if not isinstance(configured, str) or not configured:
        raise ValidationError(
            "The immutable plan has no private-session approval ledger binding"
        )
    path = Path(configured)
    if not path.is_absolute():
        raise ValidationError(
            "The immutable plan approval ledger binding must be absolute"
        )
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise ValidationError(
            "The immutable plan approval ledger binding is unavailable"
        ) from exc
    if str(resolved) != configured:
        raise ValidationError(
            "The immutable plan approval ledger binding must be canonical"
        )
    return resolved


def _check_approval_unused(approval_request: dict[str, Any], state_dir: Path) -> None:
    """Reject known replays before spending a refresh token; reservation remains atomic."""
    assert_private_directory(state_dir, message="The approval ledger parent is not private")
    ledger = state_dir / "approval-ledger"
    try:
        ledger.lstat()
    except FileNotFoundError:
        return
    assert_private_directory(ledger, message="The mutation approval ledger is not private")
    marker = ledger / f"{approval_request['approval_request_id']}.used"
    try:
        marker.lstat()
    except FileNotFoundError:
        return
    raise StalePlanError("State-change approval has already been consumed; do not replay")


def _classify(profile: str, body: Any) -> dict[str, Any]:
    result = {"profile": profile, "state": "http-success"}
    if not isinstance(body, dict):
        return result
    failed = body.get("details", {}).get("failed") if isinstance(body.get("details"), dict) else None
    if isinstance(failed, int) and failed > 0:
        raise PartialFailure(f"Oracle reported a partial failure: {failed} item(s) failed")
    rejected = body.get("numRejectedCells")
    if isinstance(rejected, str) and rejected.isdigit():
        rejected = int(rejected)
    if isinstance(rejected, int) and not isinstance(rejected, bool) and rejected > 0:
        raise PartialFailure(f"Oracle reported a partial failure: {rejected} data cell(s) were rejected")
    status = body.get("status")
    if profile in {"migration", "sync-zero", "planning-job", "report-job"} and status is not None:
        result["oracle_status"] = status
        if status in (-1, "-1"):
            result["state"] = "in-progress"
        elif status in (0, "0"):
            result["state"] = "succeeded"
        elif profile == "planning-job" and status in (2, "2"):
            result["state"] = "cancel-pending"
        elif profile == "planning-job" and status in (3, "3"):
            result["state"] = "cancelled"
        else:
            result["state"] = "failed"
    elif profile == "edm-job":
        state = str(body.get("status") or body.get("state") or "").upper()
        if state:
            result["oracle_status"] = state
            result["state"] = {
                "PENDING": "in-progress",
                "RUNNING": "in-progress",
                "COMPLETED": "succeeded",
                "ERROR": "failed",
            }.get(state, "unknown")
    return result


def _https_request_identity(value: str) -> tuple[str, int, str, str] | None:
    """Return the comparison-safe identity of one credential-bound HTTPS URL."""

    try:
        parsed = urlsplit(value)
        port = parsed.port or 443
    except (TypeError, ValueError):
        return None
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        return None
    return (
        parsed.hostname.casefold(),
        port,
        parsed.path or "/",
        parsed.query,
    )


def _https_origin(value: str) -> tuple[str, int] | None:
    """Return a comparison-safe HTTPS origin without retaining credentials."""

    try:
        parsed = urlsplit(value)
        port = parsed.port or 443
    except (TypeError, ValueError):
        return None
    if parsed.scheme.casefold() != "https" or not parsed.hostname:
        return None
    return parsed.hostname.casefold(), port


def _sanitize_https_url(value: Any) -> str | None:
    """Render an HTTPS URL without userinfo, query data, or fragments."""

    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port or 443
    except (TypeError, ValueError):
        return None
    if parsed.scheme.casefold() != "https" or not parsed.hostname:
        return None
    hostname = parsed.hostname.casefold()
    if ":" in hostname:
        hostname = f"[{hostname}]"
    netloc = hostname if port == 443 else f"{hostname}:{port}"
    path = parsed.path or "/"
    return urlunsplit(("https", netloc, path, "", ""))


def _safe_redirect_metadata(request_url: str, target_url: Any) -> dict[str, Any]:
    """Return bounded redirect evidence with all credential-bearing parts removed."""

    target = _sanitize_https_url(target_url)
    request_origin = _https_origin(request_url)
    target_origin = _https_origin(target_url) if isinstance(target_url, str) else None
    return {
        "target": target,
        "same_origin": bool(
            request_origin is not None
            and target_origin is not None
            and request_origin == target_origin
        ),
    }


def _sanitize_diagnostic_text(value: Any, *, limit: int) -> str | None:
    """Bound a diagnostic string and redact common inline credential forms."""

    if not isinstance(value, str) or len(value.encode("utf-8")) > limit:
        return None
    safe = "".join(
        character
        if character in "\t\n\r" or ord(character) >= 32
        else "\ufffd"
        for character in value
    )
    safe = DIAGNOSTIC_AUTHORIZATION.sub(
        lambda match: f"{match.group(1)} <redacted>",
        safe,
    )
    safe = DIAGNOSTIC_SECRET_ASSIGNMENT.sub(
        lambda match: f"{match.group(1)}<redacted>",
        safe,
    )
    return safe


def _safe_migration_error_envelope(
    body: Any,
    *,
    request_url: str,
) -> dict[str, Any] | None:
    """Project an Oracle migration error onto a small, secret-safe allowlist."""

    if not isinstance(body, dict):
        return None
    status = body.get("status")
    if type(status) is int:
        safe_status: int | str = status
    elif isinstance(status, str) and HTTP_STATUS_VALUE.fullmatch(status):
        safe_status = status
    else:
        return None

    safe: dict[str, Any] = {"status": safe_status}
    if "details" in body:
        details = _sanitize_diagnostic_text(
            body.get("details"),
            limit=HTTP_ERROR_DETAIL_LIMIT,
        )
        if details is None:
            return None
        safe["details"] = details
    if "items" in body and body.get("items") is None:
        safe["items"] = None
    if "links" in body:
        links = body.get("links")
        if not isinstance(links, list) or len(links) > HTTP_ERROR_LINK_LIMIT:
            return None
        safe_links: list[dict[str, str]] = []
        request_origin = _https_origin(request_url)
        for link in links:
            if not isinstance(link, dict):
                continue
            href = _sanitize_https_url(link.get("href"))
            if href is None or _https_origin(href) != request_origin:
                continue
            action = link.get("action")
            rel = _sanitize_diagnostic_text(link.get("rel"), limit=128)
            if not isinstance(action, str) or not HTTP_METHOD.fullmatch(action):
                continue
            if rel is None:
                continue
            safe_links.append(
                {
                    "href": href,
                    "action": action.upper(),
                    "rel": rel,
                }
            )
        safe["links"] = safe_links
    return safe


def _migration_http_error_response(
    *,
    http_status: int,
    body: dict[str, Any],
) -> dict[str, Any]:
    classification = _classify("migration", body)
    classification["state"] = "failed"
    return {
        "http_status": http_status,
        "content_type": "application/json",
        "classification": classification,
        "body": body,
    }


def _status_only_http_error_response(
    *,
    http_status: int | None,
    response_profile: str,
    content_type: str = "unavailable",
) -> dict[str, Any]:
    """Preserve HTTP status when an error body is absent or unsafe to retain."""

    return {
        "http_status": http_status,
        "content_type": content_type,
        "classification": {
            "profile": response_profile,
            "state": "failed",
        },
        "body": None,
    }


def _safe_http_error_media_type(headers: Any) -> str:
    """Keep only known media types, never arbitrary header values or parameters."""

    value = headers.get("Content-Type", "") if headers is not None else ""
    if not isinstance(value, str) or not value or len(value) > 4096:
        return "unavailable"
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return "unavailable"
    media_type = value.split(";", 1)[0].strip().lower()
    return media_type if media_type in HTTP_ERROR_MEDIA_TYPES else "other"


def _transport_failure_evidence(*, proxy: bool, stage: str) -> dict[str, Any]:
    """Describe the observed boundary without claiming the origin processed it."""

    tunnel_failure = stage == "proxy_connect"
    return {
        "route": "configured_proxy" if proxy else "direct",
        "stage": stage,
        "response_source": "configured_proxy" if tunnel_failure else "unverified",
        "oracle_receipt": "not_sent" if tunnel_failure else "unknown",
        "oracle_authentication": "not_checked" if tunnel_failure else "unknown",
    }


def _proxy_tunnel_failure_status(reason: Any) -> int | None:
    """Recognize only urllib's standard CONNECT rejection, discarding its text."""

    if type(reason) is not OSError or len(reason.args) != 1:
        return None
    message = reason.args[0]
    if not isinstance(message, str) or len(message) > 4096:
        return None
    match = PROXY_TUNNEL_FAILURE.fullmatch(message)
    return int(match.group(1)) if match is not None else None


def _safe_oracle_authorization_denial(
    body: Any,
    *,
    request_url: str,
    request_method: str,
) -> dict[str, Any] | None:
    """Allowlist Oracle's exact migration insufficient-privileges envelope.

    Numeric status 5 alone is not enough. The fixed diagnostic, null items, and
    one same-request self link are required so an arbitrary 401 body cannot be
    mistaken for proof that credentials were accepted or copied into evidence.
    """

    if not isinstance(body, dict) or not {
        "status",
        "details",
        "items",
        "links",
    }.issubset(body):
        return None
    status = body.get("status")
    if type(status) not in {int, str} or status not in (5, "5"):
        return None
    details = body.get("details")
    if not isinstance(details, str) or len(details) > 256:
        return None
    normalized_details = " ".join(details.split()).casefold()
    if normalized_details not in ORACLE_INSUFFICIENT_PRIVILEGES_DETAILS:
        return None
    if body.get("items") is not None:
        return None
    links = body.get("links")
    if not isinstance(links, list) or len(links) != 1:
        return None
    link = links[0]
    if not isinstance(link, dict):
        return None
    href = link.get("href")
    action = link.get("action")
    rel = link.get("rel")
    if (
        not isinstance(href, str)
        or len(href) > 2048
        or _https_request_identity(href.strip())
        != _https_request_identity(request_url)
        or not isinstance(action, str)
        or action.upper() != request_method.upper()
        or not isinstance(rel, str)
        or rel.casefold() != "self"
    ):
        return None
    return {
        "status": status,
        "details": details,
        "items": None,
        "links": [
            {
                "href": href.strip(),
                "action": action.upper(),
                "rel": "self",
            }
        ],
    }


def _authorization_denial_response(
    *,
    http_status: int,
    body: dict[str, Any],
    response_profile: str,
) -> dict[str, Any]:
    classification = _classify(response_profile, body)
    classification["state"] = "failed"
    classification.setdefault("oracle_status", body["status"])
    classification["authorization_state"] = "denied"
    return {
        "http_status": http_status,
        "content_type": "application/json",
        "classification": classification,
        "body": body,
    }


def _read_structured_http_error(exc: HTTPError) -> tuple[str, dict[str, Any]] | None:
    """Read one small JSON HTTP-error body without ever returning raw text."""

    def close_error() -> None:
        try:
            exc.close()
        except (AttributeError, OSError, TypeError, ValueError) as cleanup_error:
            log_cleanup_failure(logger, "Failed to close HTTP error response", cleanup_error)

    headers = getattr(exc, "headers", None)
    content_type = headers.get("Content-Type", "") if headers is not None else ""
    declared_length = headers.get("Content-Length") if headers is not None else None
    if declared_length is not None:
        try:
            declared_size = int(declared_length)
        except (TypeError, ValueError):
            close_error()
            return None
        if declared_size < 0 or declared_size > HTTP_ERROR_JSON_LIMIT:
            close_error()
            return None
    try:
        raw = exc.read(HTTP_ERROR_JSON_LIMIT + 1)
    except (OSError, TypeError, ValueError):
        return None
    finally:
        close_error()
    if len(raw) > HTTP_ERROR_JSON_LIMIT:
        return None
    if "json" not in content_type.casefold() and raw.lstrip()[:1] != b"{":
        return None

    try:
        decoded = _load_unique_json(raw) if raw else None
    except (
        _DuplicateJSONKey,
        json.JSONDecodeError,
        RecursionError,
        UnicodeDecodeError,
    ):
        return None
    if not isinstance(decoded, dict):
        return None
    return content_type, decoded


@dataclass
class EPMClient:
    timeout: float = 60.0
    trusted_read_proxy: TrustedReadProxy | None = None
    use_curl_read_transport: bool = False
    trusted_mutation_proxy: TrustedMutationProxy | None = None
    use_curl_approved_transport: bool = False

    def execute(
        self,
        plan: dict[str, Any],
        registry: Registry,
        *,
        authorization: AuthorizationResult | None = None,
        approval_request: dict[str, Any] | None = None,
        approved_request_id: str | None = None,
    ) -> dict[str, Any]:
        from .approval import validate_execution_permission

        validate_plan(plan, registry)
        if self.trusted_read_proxy is not None and self.trusted_mutation_proxy is not None:
            raise ValidationError("Read and mutation proxy modes are mutually exclusive")
        if self.use_curl_read_transport and self.use_curl_approved_transport:
            raise ValidationError("Read and approved curl transports are mutually exclusive")
        if self.trusted_read_proxy is not None:
            # A mutation-scoped subclass must never expand the read transport.
            TrustedReadProxy.validate_plan_scope(self.trusted_read_proxy, plan)
            self.trusted_read_proxy.validate_plan_scope(plan)
        if self.trusted_mutation_proxy is not None:
            if not isinstance(self.trusted_mutation_proxy, TrustedMutationProxy):
                raise ValidationError("Mutation proxy mode requires a mutation-scoped route")
            self.trusted_mutation_proxy.validate_plan_scope(plan)
        proxy_route = self.trusted_mutation_proxy or self.trusted_read_proxy
        if self.use_curl_read_transport:
            if self.trusted_read_proxy is None:
                raise ValidationError("Curl read transport requires an approved proxy route")
            planned_request = plan.get("request", {})
            if (
                planned_request.get("body_encoding", "json") != "json"
                or planned_request.get("response_mode", "auto") != "auto"
                or planned_request.get("files")
            ):
                raise ValidationError("Curl read transport supports registered JSON reads without files only")
        if self.use_curl_approved_transport:
            if self.trusted_mutation_proxy is None:
                raise ValidationError("Approved curl transport requires an approved mutation proxy route")
            planned_request = plan.get("request", {})
            if (
                planned_request.get("body_encoding", "json") != "json"
                or planned_request.get("response_mode", "auto") != "auto"
                or planned_request.get("files")
            ):
                raise ValidationError("Approved curl transport supports registered JSON mutations without files only")
        if authorization is None:
            raise AuthenticationError(
                "A freshly loaded Oracle EPM credential is required"
            )
        context = plan.get("context")
        if (
            not isinstance(context, dict)
            or context.get("authentication_binding") != authorization.context
        ):
            raise AuthenticationError(
                "Plan is not bound to the current Oracle EPM credential"
            )
        verify_request_secret_bindings(
            plan["request"],
            plan.get("request_secret_bindings"),
            authorization.binding_secret,
        )
        validate_execution_permission(
            plan,
            registry,
            approval_request,
            approved_request_id,
            authorization.binding_secret,
        )
        approval_state_dir = (
            _approval_state_directory(plan)
            if plan.get("approval_required")
            else None
        )
        if ((authorization.header_provider is not None or authorization.transport_header_provider is not None)
                and approval_state_dir is not None and approval_request is not None):
            _check_approval_unused(approval_request, approval_state_dir)
        request_plan = materialize_env(plan["request"])

        def unknown_transport_outcome(
            message: str, *, response: dict[str, Any] | None = None,
            request_sent: bool = False,
        ) -> UnknownOutcome:
            if not self.use_curl_approved_transport:
                return UnknownOutcome(message, response=response, request_sent=request_sent)
            response = dict(response) if response is not None else _status_only_http_error_response(
                http_status=None, response_profile=request_plan.get("response_profile", "http-only"),
            )
            transport = response.get("transport")
            if not isinstance(transport, dict):
                transport = _transport_failure_evidence(
                    proxy=True, stage="http_response" if response.get("http_status") else "unknown",
                )
            response["transport"] = {
                **transport,
                "approval_state": "consumed",
                "approval_reservation": "before_curl_launch",
                "request_submission": "possible",
            }
            # Curl cannot expose an atomic after-TLS/before-send callback. Once
            # launched, conservatively report possible submission, never unused
            # approval or proof that Oracle received the request.
            return UnknownOutcome(message, response=response, request_sent=True)

        query = request_plan.get("query", {})
        query_pairs = [(key, _encode_query_value(value)) for key, value in sorted(query.items())]
        url = plan["base_url"] + request_plan["path"]
        if query_pairs:
            url += "?" + urlencode(query_pairs)

        body = request_plan.get("body", {})
        encoding = request_plan.get("body_encoding", "json")
        file_handles = open_verified_files(request_plan.get("files", {}))
        data: Any = None
        content_length: int | None = None
        content_type = request_plan.get("content_type", "application/json")
        approval_gate: _ApprovalSendGate | None = None
        try:
            if encoding == "json":
                if body or request_plan.get("send_empty_json_body"):
                    data = canonical_json(body).encode("utf-8")
            elif encoding == "form":
                if body:
                    data = urlencode(
                        [(key, _encode_query_value(value)) for key, value in sorted(body.items())]
                    ).encode("utf-8")
            elif encoding == "raw":
                if len(file_handles) != 1:
                    raise ValidationError("Raw-file request requires exactly one verified local file")
                binding = next(iter(sorted(file_handles)))
                data = file_handles[binding]
                descriptor = request_plan["files"][binding]
                content_length = descriptor["size"]
                content_type = descriptor["content_type"]
            elif encoding == "fixed-raw":
                fixed_raw_body = request_plan.get("fixed_raw_body")
                if not isinstance(fixed_raw_body, str) or not fixed_raw_body:
                    raise ValidationError(
                        "Registered fixed-raw request is missing its integrity-bound body"
                    )
                data = fixed_raw_body.encode("utf-8")
            elif encoding == "multipart":
                boundary = "oracle-epm-" + plan["plan_sha256"][:32]
                stream = MultipartStream(
                    boundary,
                    body,
                    request_plan.get("files", {}),
                    file_handles,
                )
                data = stream
                content_length = stream.content_length
                content_type = f"multipart/form-data; boundary={boundary}"
            else:
                raise ValidationError(f"Unsupported body encoding: {encoding}")

            accept_media_types = request_plan.get(
                "accept_media_types",
                request_plan.get("response_media_types", []),
            )
            resolved_header = authorization.authorization_header
            if authorization.header_provider is not None or authorization.transport_header_provider is not None:
                try:
                    if authorization.transport_header_provider is not None:
                        resolved_header = authorization.transport_header_provider(
                            trusted_proxy=proxy_route,
                            use_curl_transport=(self.use_curl_read_transport or self.use_curl_approved_transport),
                        )
                    else:
                        resolved_header = authorization.header_provider()
                except EPMError as exc:
                    # The provider may have contacted IDCS, but the EPM
                    # operation and its approval reservation have not begun.
                    token_submission_possible = exc.request_sent
                    provider_response = exc.response if isinstance(exc.response, dict) else {}
                    provider_transport = provider_response.get("transport", {})
                    provider_stage = (
                        "oauth2_discovery"
                        if isinstance(provider_transport, dict)
                        and provider_transport.get("stage") == "oauth2_discovery"
                        else "oauth2_refresh"
                    )
                    provider_status = provider_response.get("http_status")
                    safe_status = (
                        provider_status if type(provider_status) is int and 100 <= provider_status <= 599 else None
                    )
                    # Preserve useful categories from the provider without
                    # exposing arbitrary exception messages, paths, or URLs.
                    safe_diagnostics = {}
                    if isinstance(provider_transport, dict):
                        allowed = {
                            "failure_source": {"local_runtime", "transport"},
                            "failure_stage": {"local_preparation", "local_cleanup"},
                            "request_submission": {"not_sent", "possible"},
                            "operation": {
                                "validate_session_directory", "create_request_directory",
                                "verify_request_directory", "write_trust_bundle",
                                "create_empty_ca_directory", "cleanup_request_directory",
                            },
                            "error_type": {
                                "OSError", "FileNotFoundError", "FileExistsError", "PermissionError",
                                "NotADirectoryError", "IsADirectoryError", "SSLCertVerificationError",
                                "SSLError", "gaierror", "TimeoutError", "URLError", "TransportError",
                            },
                        }
                        for key, values in allowed.items():
                            value = provider_transport.get(key)
                            if isinstance(value, str) and value in values:
                                safe_diagnostics[key] = value
                        if type(provider_transport.get("errno")) is int:
                            safe_diagnostics["errno"] = provider_transport["errno"]
                    exc.request_sent = False
                    exc.response = {
                        "http_status": safe_status,
                        "content_type": "oauth2/refresh-failure",
                        "classification": {"profile": "oauth2-refresh", "state": "failed"},
                        "body": {"token_request_may_have_been_sent": token_submission_possible},
                        "transport": {
                            **safe_diagnostics,
                            "stage": provider_stage, "epm_request_sent": False,
                            "route": "approved_proxy" if proxy_route is not None else "direct",
                            "response_source": "unverified",
                            "approval_state": "unused" if plan.get("approval_required") else "not_required",
                        },
                    }
                    raise
            headers = {
                "Accept": (
                    ", ".join(accept_media_types)
                    if request_plan.get("response_mode") == "binary-file"
                    else "application/json"
                ),
                "Authorization": _auth_header(
                    plan["auth_method"],
                    resolved_header,
                ),
                "User-Agent": "oracle-epm-ai-skills/1.0",
                **request_plan.get("headers", {}),
            }
            if data is not None:
                headers["Content-Type"] = content_type
                headers["Content-Length"] = str(content_length if content_length is not None else len(data))
            request = Request(url=url, data=data, headers=headers, method=request_plan["method"])

            tls_context = _fixed_system_tls_context()
            if plan.get("approval_required"):
                if approval_request is None or approval_state_dir is None:
                    raise ValidationError(
                        "State-changing execution requires a validated approval request"
                    )

                def reserve_approval() -> None:
                    # Recheck at the transport's final submission boundary:
                    # Python reserves after TLS on the connected socket; approved
                    # curl reserves after local preflight, immediately before launch.
                    validate_execution_permission(
                        plan,
                        registry,
                        approval_request,
                        approved_request_id,
                        authorization.binding_secret,
                    )
                    _consume_approval_request(
                        approval_request,
                        approval_state_dir,
                    )

                approval_gate = _ApprovalSendGate(reserve_approval)
                https_handler: HTTPSHandler = _ApprovalGatedHTTPSHandler(
                    context=tls_context,
                    approval_gate=approval_gate,
                )
            else:
                https_handler = HTTPSHandler(context=tls_context)
            if self.use_curl_approved_transport:
                from .curl_read import CurlApprovedOpener

                opener = CurlApprovedOpener(
                    plan, registry, context=tls_context,
                    trusted_mutation_proxy=self.trusted_mutation_proxy,
                    approval_gate=approval_gate,
                )
            elif self.use_curl_read_transport:
                from .curl_read import CurlReadOpener

                opener = CurlReadOpener(
                    plan, registry, context=tls_context,
                    trusted_read_proxy=self.trusted_read_proxy,
                )
            else:
                opener = build_opener(
                    proxy_route.handler() if proxy_route else ProxyHandler({}),
                    NoRedirectHandler(),
                    https_handler,
                )
            try:
                with opener.open(request, timeout=self.timeout) as response:
                    response_content_type = response.headers.get("Content-Type", "")
                    if request_plan.get("response_mode") == "binary-file":
                        base_type = response_content_type.split(";", 1)[0].strip().lower()
                        safe_base_type = (
                            base_type
                            if len(base_type) <= 256 and SAFE_MEDIA_TYPE.fullmatch(base_type)
                            else "unavailable"
                        )
                        allowed = {value.lower() for value in request_plan["response_media_types"]}
                        if base_type in allowed:
                            file_result = stream_binary_response(
                                response,
                                request_plan["output"],
                                request_plan["response_media_types"],
                            )
                            return {
                                "http_status": response.status,
                                "content_type": response_content_type,
                                "classification": {
                                    "profile": request_plan.get("response_profile", "http-only"),
                                    "state": "succeeded",
                                },
                                "body": {"file": file_result},
                            }
                        safe_media_response = {
                            "http_status": response.status,
                            "content_type": safe_base_type,
                            "classification": {
                                "profile": request_plan.get("response_profile", "http-only"),
                                "state": "failed",
                            },
                            "body": None,
                        }
                        raw = response.read(min(int(request_plan["max_response_bytes"]), 4 * 1024 * 1024) + 1)
                        if len(raw) > min(int(request_plan["max_response_bytes"]), 4 * 1024 * 1024):
                            raise RemoteError(
                                "Unexpected non-binary Oracle response exceeded the safe error limit",
                                response=safe_media_response,
                                request_sent=True,
                            )
                        if "json" in base_type:
                            try:
                                decoded_error = _load_unique_json(raw) if raw else None
                            except (
                                _DuplicateJSONKey,
                                json.JSONDecodeError,
                                RecursionError,
                                UnicodeDecodeError,
                            ) as exc:
                                raise RemoteError(
                                    "Oracle returned malformed JSON instead of the registered binary file",
                                    response=safe_media_response,
                                    request_sent=True,
                                ) from exc
                            raise RemoteError(
                                "Oracle returned JSON instead of the registered binary file: "
                                + json.dumps(redact(decoded_error), ensure_ascii=False, sort_keys=True),
                                response=safe_media_response,
                                request_sent=True,
                            )
                        raise RemoteError(
                            f"Expected a registered binary media type but Oracle returned "
                            f"{safe_base_type}",
                            response=safe_media_response,
                            request_sent=True,
                        )

                    maximum = int(request_plan["max_response_bytes"])
                    declared_length = response.headers.get("Content-Length")
                    if declared_length is not None:
                        try:
                            declared_size = int(declared_length)
                        except (TypeError, ValueError) as exc:
                            if plan.get("state_changing"):
                                raise unknown_transport_outcome(
                                    "Oracle accepted the state-changing request but returned "
                                    "an invalid Content-Length; verify state before any retry",
                                    request_sent=True,
                                ) from exc
                            raise RemoteError(
                                "Oracle returned an invalid Content-Length"
                            ) from exc
                        if declared_size < 0 or declared_size > maximum:
                            if plan.get("state_changing"):
                                raise unknown_transport_outcome(
                                    "Oracle accepted the state-changing request but its response "
                                    "exceeded the safe size limit; verify state before any retry",
                                    request_sent=True,
                                )
                            raise RemoteError(
                                "Oracle EPM response exceeds the safe size limit"
                            )
                    raw = response.read(maximum + 1)
                    if len(raw) > maximum:
                        if plan.get("state_changing"):
                            raise unknown_transport_outcome(
                                "Oracle accepted the state-changing request but its response "
                                "exceeded the safe size limit; verify state before any retry",
                                request_sent=True,
                            )
                        raise RemoteError(
                            "Oracle EPM response exceeds the safe size limit"
                        )
                    decoded: Any
                    if "json" in response_content_type.lower() or raw[:1] in (b"{", b"["):
                        decoded = _load_unique_json(raw) if raw else None
                    elif response_content_type.lower().startswith("text/"):
                        decoded = raw.decode("utf-8", errors="replace")
                    else:
                        decoded = {"base64": base64.b64encode(raw).decode("ascii")}
                    response_profile = request_plan.get("response_profile", "http-only")
                    safe_denial = (
                        _safe_oracle_authorization_denial(
                            decoded,
                            request_url=url,
                            request_method=request_plan["method"],
                        )
                        if response_profile == "migration"
                        else None
                    )
                    if safe_denial is not None:
                        denial_response = _authorization_denial_response(
                            http_status=response.status,
                            body=safe_denial,
                            response_profile=response_profile,
                        )
                        raise AuthorizationError(
                            "Oracle EPM returned its structured insufficient-privileges "
                            f"response (HTTP {response.status}); EPM authorization denied "
                            "the requested operation",
                            response=denial_response,
                            request_sent=True,
                        )
                    try:
                        classification = _classify(response_profile, decoded)
                    except PartialFailure as exc:
                        exc.request_sent = True
                        exc.response = _status_only_http_error_response(
                            http_status=response.status, response_profile=response_profile,
                        )
                        exc.response["classification"]["state"] = "partial-failure"
                        exc.response["transport"] = _transport_failure_evidence(
                            proxy=proxy_route is not None, stage="http_response",
                        )
                        if self.use_curl_approved_transport:
                            exc.response["transport"].update({
                                "approval_state": "consumed",
                                "approval_reservation": "before_curl_launch",
                                "request_submission": "possible",
                            })
                        raise
                    if response.status == 202 and classification["state"] == "http-success":
                        classification["state"] = "accepted"
                    elif response.status == 204 and classification["state"] == "http-success":
                        classification["state"] = "succeeded"
                    if plan.get("state_changing") and classification["state"] in {"failed", "cancelled"}:
                        safe_failure_body = (
                            _safe_migration_error_envelope(
                                decoded,
                                request_url=url,
                            )
                            if response_profile == "migration"
                            else None
                        )
                        safe_failure_response = (
                            _migration_http_error_response(
                                http_status=response.status,
                                body=safe_failure_body,
                            )
                            if safe_failure_body is not None
                            else _status_only_http_error_response(
                                http_status=response.status,
                                response_profile=response_profile,
                            )
                        )
                        raise RemoteError(
                            f"Oracle accepted the request with HTTP {response.status} but reported "
                            f"an application-level {classification['state']} operation; "
                            "do not retry automatically",
                            response=safe_failure_response,
                            request_sent=True,
                        )
                    return {
                        "http_status": response.status,
                        "content_type": response_content_type,
                        "classification": classification,
                        "body": redact(decoded),
                    }
            except RedirectBlocked as exc:
                if plan.get("state_changing"):
                    raise unknown_transport_outcome(
                        "The state-changing request received a redirect after submission; Oracle or an "
                        "intermediary may already have applied it. Check a registered status/read operation "
                        "and do not retry automatically.",
                        response=exc.response,
                        request_sent=True,
                    ) from exc
                raise
            except HTTPError as exc:
                error_media_type = _safe_http_error_media_type(getattr(exc, "headers", None))
                structured_error = _read_structured_http_error(exc)
                response_profile = request_plan.get("response_profile", "http-only")
                safe_http_error_response = _status_only_http_error_response(
                    http_status=exc.code,
                    response_profile=response_profile,
                    content_type=error_media_type,
                )
                if exc.code in {401, 403}:
                    if structured_error is not None:
                        _, decoded_error = structured_error
                        safe_denial = (
                            _safe_oracle_authorization_denial(
                                decoded_error,
                                request_url=url,
                                request_method=request_plan["method"],
                            )
                            if request_plan.get("response_profile") == "migration"
                            else None
                        )
                        if safe_denial is not None:
                            denial_response = _authorization_denial_response(
                                http_status=exc.code,
                                body=safe_denial,
                                response_profile="migration",
                            )
                            raise AuthorizationError(
                                "Oracle EPM returned its structured insufficient-privileges "
                                f"response (HTTP {exc.code}); EPM authorization denied "
                                "the requested operation",
                                response=denial_response,
                                request_sent=True,
                            ) from exc
                elif (
                    400 <= exc.code <= 599
                    and structured_error is not None
                    and response_profile == "migration"
                ):
                    _, decoded_error = structured_error
                    safe_error = _safe_migration_error_envelope(
                        decoded_error,
                        request_url=url,
                    )
                    if safe_error is not None:
                        safe_http_error_response = _migration_http_error_response(
                            http_status=exc.code,
                            body=safe_error,
                        )
                safe_http_error_response["transport"] = _transport_failure_evidence(
                    proxy=proxy_route is not None,
                    stage="http_response",
                )
                if exc.code == 401:
                    raise AuthenticationError(
                        "The EPM request received HTTP 401 (Unauthorized); "
                        "the responding service and Oracle credential evaluation are unverified",
                        response=safe_http_error_response,
                        request_sent=True,
                    ) from exc
                if exc.code == 403:
                    raise AuthorizationError(
                        "The EPM request received HTTP 403 (Forbidden); "
                        "the responding service, Oracle authentication, and role evaluation are unverified",
                        response=safe_http_error_response,
                        request_sent=True,
                    ) from exc
                if plan.get("state_changing") and (exc.code in {408, 425, 429} or 500 <= exc.code <= 599):
                    raise unknown_transport_outcome(
                        f"The state-changing request received HTTP {exc.code}; Oracle or an intermediary may have "
                        "applied it. Check registered status/read operations and do not retry automatically.",
                        response=safe_http_error_response,
                        request_sent=True,
                    ) from exc
                raise RemoteError(
                    f"The EPM request received HTTP {exc.code}; the responding service "
                    "and Oracle authentication outcome are unverified",
                    response=safe_http_error_response,
                    request_sent=True,
                ) from exc
            except LocalTransportIOError as exc:
                transport_response = _status_only_http_error_response(
                    http_status=None,
                    response_profile=request_plan.get("response_profile", "http-only"),
                )
                transport = _transport_failure_evidence(
                    proxy=proxy_route is not None, stage=exc.stage,
                )
                transport.update({
                    "failure_source": "local_runtime",
                    "request_submission": "possible" if exc.request_may_have_been_sent else "not_sent",
                    "approval_state": (
                        "consumed" if approval_gate is not None and approval_gate.consumed
                        else "unused" if approval_gate is not None else "not_required"
                    ),
                })
                for name, value in (
                    ("operation", exc.operation), ("error_type", exc.error_type),
                    ("errno", exc.error_number),
                ):
                    if value is not None:
                        transport[name] = value
                if not exc.request_may_have_been_sent:
                    transport.update(oracle_receipt="not_sent", oracle_authentication="not_checked")
                transport_response["transport"] = transport
                if plan.get("state_changing") and (
                    exc.request_may_have_been_sent
                    or (approval_gate is not None and approval_gate.consumed)
                ):
                    raise unknown_transport_outcome(
                        "Local transport file cleanup failed after possible submission. "
                        "Check a registered status/read operation before any retry.",
                        response=transport_response,
                        request_sent=exc.request_may_have_been_sent,
                    ) from None
                message = (
                    "Local transport file preparation failed before the request was sent."
                    if not exc.request_may_have_been_sent else
                    "Local transport file cleanup failed after the request attempt; "
                    "Oracle receipt and authentication are unverified."
                )
                if exc.operation is not None:
                    message += f" Step: {exc.operation}."
                if exc.error_type is not None:
                    message += f" Error: {exc.error_type}."
                if exc.error_number is not None:
                    message += f" Errno: {exc.error_number}."
                raise RuntimeDependencyError(
                    message,
                    response=transport_response,
                    request_sent=exc.request_may_have_been_sent,
                ) from None
            except (socket.timeout, TimeoutError) as exc:
                if approval_gate is not None and not approval_gate.consumed:
                    raise _pre_submission_network_error(
                        exc, proxy=proxy_route is not None,
                        response_profile=request_plan.get("response_profile", "http-only"),
                    ) from None
                if plan.get("state_changing"):
                    raise unknown_transport_outcome(
                        "The state-changing request timed out; outcome is unknown. Do not retry automatically."
                    ) from exc
                raise RemoteError("The read-only Oracle EPM request timed out") from exc
            except URLError as exc:
                if approval_gate is not None and not approval_gate.consumed:
                    raise _pre_submission_network_error(
                        exc, proxy=proxy_route is not None,
                        response_profile=request_plan.get("response_profile", "http-only"),
                    ) from None
                if plan.get("state_changing"):
                    raise unknown_transport_outcome(
                        "The state-changing request failed at the transport layer; outcome may be unknown. "
                        "Check status before any retry."
                    ) from exc
                if self.trusted_read_proxy is not None:
                    reason = exc.reason
                    category = type(reason).__name__ if isinstance(reason, BaseException) else "URLError"
                    error_number = getattr(reason, "errno", None)
                    detail = f" (errno {error_number})" if isinstance(error_number, int) else ""
                    tunnel_status = _proxy_tunnel_failure_status(reason)
                    transport_response = _status_only_http_error_response(
                        http_status=None,
                        response_profile=request_plan.get("response_profile", "http-only"),
                    )
                    transport_response["transport"] = _transport_failure_evidence(
                        proxy=True,
                        stage="proxy_connect" if tunnel_status is not None else "unknown",
                    )
                    if tunnel_status is not None:
                        transport_response["transport"]["proxy_http_status"] = tunnel_status
                        raise RemoteError(
                            f"The configured proxy rejected the HTTPS CONNECT tunnel with HTTP {tunnel_status}; "
                            "the EPM request and credential were not sent through the tunnel",
                            response=transport_response,
                        ) from None
                    raise RemoteError(
                        f"Oracle EPM proxy request failed: {category}{detail}",
                        response=transport_response,
                    ) from None
                if isinstance(exc.reason, socket.gaierror):
                    raise NetworkAccessError(
                        "Direct DNS lookup failed before connecting to Oracle. "
                        "For approved runtime proxy egress, use dispatch --use-runtime-proxy; "
                        "this error alone does not establish a VPN requirement."
                    ) from None
                raise RemoteError(f"Oracle EPM request failed: {exc.reason}") from exc
            except (
                _DuplicateJSONKey,
                json.JSONDecodeError,
                UnicodeDecodeError,
                ssl.SSLError,
                OSError,
            ) as exc:
                if approval_gate is not None and not approval_gate.consumed:
                    raise _pre_submission_network_error(
                        exc, proxy=proxy_route is not None,
                        response_profile=request_plan.get("response_profile", "http-only"),
                    ) from None
                if plan.get("state_changing"):
                    raise unknown_transport_outcome(
                        "The state-changing request may have reached Oracle, but its response could not be processed. "
                        "Check a registered status/read operation before any retry."
                    ) from exc
                raise RemoteError(f"Oracle EPM response could not be processed: {type(exc).__name__}") from exc
        finally:
            close_files(file_handles)
