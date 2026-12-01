"""Durable, single-use Oracle IDCS refresh-token rotation and access-token caching.

The supplied private refresh-token file is authoritative. Sibling private files
serialize processes, journal a possibly consumed token, and cache the access
token until its server-provided TTL approaches expiry. No token POST is retried.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import secrets
import socket
import ssl
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

from .credentials import ACCESS_TOKEN_MAX_BYTES, BEARER_TOKEN, _absolute_file, _one_line_secret, _read_regular_file
from .basic_session import normalize_epm_base_url
from .support import AuthenticationError, LocalTransportIOError, UnknownOutcome, ValidationError
from .support import IS_WINDOWS, assert_private_directory, assert_private_regular_file, set_private_descriptor


REFRESH_TOKEN_MAX_BYTES = 64 * 1024
STATE_MAX_BYTES = 512 * 1024
TOKEN_RESPONSE_MAX_BYTES = 512 * 1024
IDCS_SUFFIXES = (".identity.oraclecloud.com", ".identity.oraclecloud.us")
MAX_DISCOVERY_REDIRECTS = 8
_IDENTITY = re.compile(r"[0-9a-f]{32}")
logger = logging.getLogger(__name__)


def validate_client_id(value: str) -> str:
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > 4096
            or any(ord(char) < 0x21 or ord(char) > 0x7E for char in value)):
        raise ValidationError("OAuth client ID must be a non-empty, trimmed ASCII value")
    return value


def _valid_refresh(value: Any) -> bool:
    return (isinstance(value, str) and bool(value)
            and len(value) <= REFRESH_TOKEN_MAX_BYTES
            and all(0x21 <= ord(char) <= 0x7E for char in value)
            and not value.startswith(("{", "[", '"')))


def load_refresh_token(refresh_token_file: str | Path) -> str:
    path = _absolute_file(refresh_token_file, "EPM refresh-token file")
    if path.is_symlink():
        raise AuthenticationError("EPM refresh-token file must not be a symbolic link")
    value = _one_line_secret(_read_regular_file(
        path, max_bytes=REFRESH_TOKEN_MAX_BYTES, private=True, label="EPM refresh-token file",
    ), "EPM refresh-token file")
    if not _valid_refresh(value):
        raise AuthenticationError("EPM refresh-token file must contain one raw token without a prefix or JSON")
    return value


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _source_path(raw: str | Path) -> Path:
    supplied = _absolute_file(raw, "EPM refresh-token file")
    try:
        if supplied.is_symlink():
            raise AuthenticationError("EPM refresh-token file must not be a symbolic link")
        path = supplied.parent.resolve(strict=True) / supplied.name
        info = path.lstat()
        assert_private_regular_file(info, label="EPM refresh-token file")
        if info.st_nlink != 1:
            raise AuthenticationError("EPM refresh-token file must not have hard links")
        parent = path.parent.stat()
        if not IS_WINDOWS and (parent.st_uid != os.geteuid() or parent.st_mode & 0o022
                               or parent.st_mode & 0o300 != 0o300
                               or not info.st_mode & 0o200):
            raise AuthenticationError("Refresh-token rotation needs a writable private file in a same-owner directory not writable by others")
        return path
    except OSError:
        raise AuthenticationError("Cannot safely access the refresh-token file and its directory") from None


def _sidecar(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + ".oauth-" + suffix)


def _sync_directory(path: Path) -> None:
    if IS_WINDOWS:
        return
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _check_target(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    assert_private_regular_file(info, label="Private OAuth state file")
    if info.st_nlink != 1:
        raise AuthenticationError("Private OAuth state file must not have hard links")


def _atomic_write(path: Path, payload: bytes) -> None:
    """Write, fsync, replace, and fsync the directory before reporting success."""
    temporary: Path | None = None
    try:
        _check_target(path)
        descriptor, name = tempfile.mkstemp(prefix=".oauth-", dir=path.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as handle:
            set_private_descriptor(handle.fileno(), 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _check_target(path)
        os.replace(temporary, path)
        temporary = None
        _sync_directory(path.parent)
    except OSError:
        raise AuthenticationError("Cannot durably save private OAuth state; retain the refresh-token file and its sidecars for recovery") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


def _save_json(path: Path, value: dict[str, Any]) -> None:
    _atomic_write(path, json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists() and not path.is_symlink():
        return None
    try:
        _check_target(path)
        result = json.loads(_read_regular_file(
            path, max_bytes=STATE_MAX_BYTES, private=True, label="Private OAuth state file",
        ).decode("utf-8"), object_pairs_hook=_unique_object)
        if not isinstance(result, dict):
            raise ValueError("not an object")
        return result
    except (ValueError, UnicodeError):
        raise AuthenticationError("Private OAuth state is invalid; preserve its files for recovery") from None


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    """Use an OS-held lock, never a stale PID lock or an automatically stolen lock."""
    lock_path = _sidecar(path, "lock")
    descriptor: int | None = None
    locked = False
    try:
        _check_target(lock_path)
        descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        info = os.fstat(descriptor)
        assert_private_regular_file(info, label="Private OAuth lock file")
        if info.st_nlink != 1:
            raise AuthenticationError("Private OAuth lock file must not have hard links")
        if IS_WINDOWS:
            import msvcrt
            # msvcrt locks a byte range, including a byte beyond EOF.
            os.lseek(descriptor, 0, os.SEEK_SET)
            msvcrt.locking(descriptor, msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        locked = True
        current = lock_path.lstat()
        if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
            raise AuthenticationError("Private OAuth lock changed during acquisition")
        yield
    except OSError:
        raise AuthenticationError("Cannot acquire or use the private OAuth rotation lock; no token exchange is retried") from None
    finally:
        if descriptor is not None:
            try:
                if locked:
                    if IS_WINDOWS:
                        import msvcrt
                        os.lseek(descriptor, 0, os.SEEK_SET)
                        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)


def _remove_marker(path: Path) -> None:
    _sidecar(path, "inflight.json").unlink()
    _sync_directory(path.parent)


def _clear_access(state: dict[str, Any]) -> None:
    for key in ("access_token", "issued_at", "expires_at", "renew_at"):
        state.pop(key, None)


def _recover(path: Path, state: dict[str, Any] | None, token: str) -> tuple[dict[str, Any] | None, str]:
    """Finish only local journaled rotation; never resend a possibly spent token."""
    marker = _read_json(_sidecar(path, "inflight.json"))
    if marker is None:
        return state, token
    old_digest = marker.get("refresh_sha256")
    successor = marker.get("rotated_refresh_token")
    if not isinstance(old_digest, str) or len(old_digest) != 64:
        raise AuthenticationError("OAuth rotation journal is invalid; preserve it for recovery")
    if successor is None:
        if _digest(token) != old_digest:
            # A new user credential is considered only by explicit bootstrap.
            return state, token
        raise UnknownOutcome("The previous refresh-token exchange may have consumed this single-use token. Do not retry it. Provide a fresh refresh token and bootstrap again.")
    if (not _valid_refresh(successor) or _digest(successor) == old_digest
            or not state or marker.get("credential_id") != state.get("credential_id")):
        raise AuthenticationError("OAuth rotation journal cannot be recovered safely; preserve its files")
    if _digest(token) not in {old_digest, _digest(successor)}:
        return state, token
    if _digest(token) != _digest(successor):
        _atomic_write(path, successor.encode("utf-8"))
    state["refresh_sha256"] = _digest(successor)
    _clear_access(state)
    state.pop("refresh_expires_at", None)
    _save_json(_sidecar(path, "cache.json"), state)
    _remove_marker(path)
    return state, successor


def _valid_state(state: dict[str, Any] | None, *, origin: str, client_id: str, token: str) -> bool:
    return bool(state and state.get("schema_version") == 1
                and isinstance(state.get("credential_id"), str)
                and _IDENTITY.fullmatch(state["credential_id"])
                and state.get("epm_origin") == origin and state.get("client_id") == client_id
                and state.get("refresh_sha256") == _digest(token))


def initialize_refresh_state(*, epm_base_url: str, client_id: str, refresh_token_file: str | Path,
                             transport_factory: Callable[..., Any] | None = None) -> str:
    """Bind a credential lineage locally; unchanged bootstraps share its cache."""
    origin = normalize_epm_base_url(epm_base_url)
    validate_client_id(client_id)
    path = _source_path(refresh_token_file)
    with _locked(path):
        token = load_refresh_token(path)
        state = _read_json(_sidecar(path, "cache.json"))
        state, token = _recover(path, state, token)
        if _valid_state(state, origin=origin, client_id=client_id, token=token):
            return state["credential_id"]  # type: ignore[index]
        credential_id = secrets.token_hex(16)
        state = {
            "schema_version": 1, "credential_id": credential_id, "epm_origin": origin,
            "client_id": client_id, "refresh_sha256": _digest(token),
        }
        _save_json(_sidecar(path, "cache.json"), state)
        if _sidecar(path, "inflight.json").exists():
            _remove_marker(path)
        return credential_id


def _checked_state(path: Path, *, origin: str, client_id: str, credential_id: str | None) -> tuple[dict[str, Any], str]:
    token = load_refresh_token(path)
    state = _read_json(_sidecar(path, "cache.json"))
    state, token = _recover(path, state, token)
    if (not _valid_state(state, origin=origin, client_id=client_id, token=token)
            or credential_id is not None and state.get("credential_id") != credential_id):  # type: ignore[union-attr]
        raise AuthenticationError("OAuth refresh credential or binding changed; bootstrap a new session and review a new plan")
    return state, token  # type: ignore[return-value]


def initialize_login_tokens(*, epm_base_url: str, client_id: str,
                            refresh_token_file: str | Path, idcs_origin: str,
                            token_response: dict[str, Any], received_at: float,
                            allow_refresh_only: bool = False) -> str:
    """Publish journaled initial tokens locally, then seed the access cache.

    The login engine durably journals the private token response before this
    call. A separate publication marker preserves the credential identity over
    interrupted writes. No network call or overwrite of another token occurs.
    """
    origin = normalize_epm_base_url(epm_base_url)
    validate_client_id(client_id)
    if (_https_origin(idcs_origin) != idcs_origin or not _is_idcs(idcs_origin)
            or not _finite_number(received_at) or received_at <= 0
            or type(allow_refresh_only) is not bool):
        raise ValidationError("Initial OAuth publication settings are invalid")
    refresh = token_response.get("refresh_token") if isinstance(token_response, dict) else None
    if not _valid_refresh(refresh):
        raise AuthenticationError("SSO did not return a usable refresh token; a new sign-in is required")
    supplied = _absolute_file(refresh_token_file, "SSO refresh-token file")
    if supplied.is_symlink():
        raise AuthenticationError("SSO refresh-token file must not be a symbolic link")
    assert_private_directory(supplied.parent, message="SSO token storage must be a private same-owner directory")
    path = supplied.parent.resolve(strict=True) / supplied.name
    with _locked(path):
        marker_path = _sidecar(path, "initial.json")
        marker = _read_json(marker_path)
        state = _read_json(_sidecar(path, "cache.json"))
        binding = dict(epm_origin=origin, client_id=client_id, idcs_origin=idcs_origin,
                       refresh_sha256=_digest(refresh), issued_at=received_at)
        if marker is not None:
            if (any(marker.get(key) != value for key, value in binding.items())
                    or not isinstance(marker.get("credential_id"), str)
                    or not _IDENTITY.fullmatch(marker["credential_id"])):
                raise AuthenticationError("Initial OAuth publication belongs to another login; preserve its state")
            identity = marker["credential_id"]
        elif path.exists():
            _source_path(path)
            if (load_refresh_token(path) != refresh
                    or not _valid_state(state, origin=origin, client_id=client_id, token=refresh)
                    or state.get("idcs_origin") != idcs_origin):
                raise AuthenticationError("SSO publication cannot replace an existing credential")
            return state["credential_id"]
        else:
            if state is not None or _sidecar(path, "inflight.json").exists():
                raise AuthenticationError("SSO storage already contains credential state")
            identity = secrets.token_hex(16)
            _save_json(marker_path, {**binding, "credential_id": identity})
        if path.exists():
            _source_path(path)
            if load_refresh_token(path) != refresh:
                raise AuthenticationError("SSO publication cannot replace an existing credential")
        else:
            _atomic_write(path, refresh.encode("ascii"))
        if state is not None and (not _valid_state(state, origin=origin, client_id=client_id, token=refresh)
                                  or state.get("credential_id") != identity):
            raise AuthenticationError("SSO cache does not match its publication binding")
        state = {"schema_version": 1, "credential_id": identity, "epm_origin": origin,
                 "client_id": client_id, "idcs_origin": idcs_origin, "refresh_sha256": _digest(refresh)}
        # A refresh lineage must survive even invalid initial access metadata.
        _save_json(_sidecar(path, "cache.json"), state)
        try:
            _record_refresh_expiry(state, token_response, received_at)
        except AuthenticationError:
            if not allow_refresh_only:
                raise
        _save_json(_sidecar(path, "cache.json"), state)
        token, ttl = token_response.get("access_token"), token_response.get("expires_in")
        kind = token_response.get("token_type", "Bearer")
        valid = (isinstance(token, str) and len(token) <= ACCESS_TOKEN_MAX_BYTES and BEARER_TOKEN.fullmatch(token)
                 and isinstance(kind, str) and kind.lower() == "bearer" and _finite_number(ttl) and ttl > 0)
        if not valid and not allow_refresh_only:
            raise AuthenticationError("SSO returned invalid access-token metadata; its refresh token was saved safely")
        if valid:
            expires = received_at + ttl
            renew = expires - min(60.0, ttl * 0.1)
            if math.isfinite(expires) and time.time() < renew:
                state.update(access_token=token, issued_at=received_at, expires_at=expires, renew_at=renew)
                _save_json(_sidecar(path, "cache.json"), state)
            elif not allow_refresh_only:
                raise AuthenticationError("SSO access-token TTL elapsed; its refresh token was saved safely")
        marker_path.unlink()
        _sync_directory(path.parent)
        return identity


def _record_refresh_expiry(state: dict[str, Any], result: dict[str, Any], issued_at: float) -> None:
    """Use explicit provider expiry only; never infer expiry from an opaque token."""
    state.pop("refresh_expires_at", None)
    ttl = result.get("refresh_token_expires_in")
    if ttl is None:
        return
    if not _finite_number(ttl) or ttl <= 0 or not math.isfinite(issued_at + ttl):
        raise AuthenticationError("OAuth refresh expiry metadata is invalid; its new refresh token was saved safely")
    state["refresh_expires_at"] = issued_at + ttl


def validate_refresh_state(*, epm_base_url: str, client_id: str, refresh_token_file: str | Path,
                           credential_id: str) -> None:
    """Validate the unchanged credential lineage locally without sending a request."""
    origin = normalize_epm_base_url(epm_base_url)
    validate_client_id(client_id)
    path = _source_path(refresh_token_file)
    with _locked(path):
        _checked_state(path, origin=origin, client_id=client_id, credential_id=credential_id)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def _opener() -> Any:
    # Keep bootstrap-only use free of TLS initialization until a live request.
    from .support import _fixed_system_tls_context
    return build_opener(ProxyHandler({}), HTTPSHandler(context=_fixed_system_tls_context()), _NoRedirect())


def _https_origin(url: str) -> str:
    try:
        if (not isinstance(url, str) or not url or "\\" in url
                or any(ord(char) < 0x21 or ord(char) > 0x7E for char in url)):
            raise ValueError("unsafe URL")
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme.lower() != "https" or not host or parsed.username is not None
                or parsed.password is not None or parsed.port is not None and not 1 <= parsed.port <= 65535
                or parsed.netloc.endswith(":") or "@" in parsed.netloc
                or any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                       for label in host.split("."))):
            raise ValueError("unsafe HTTPS origin")
        return "https://" + host.lower() + ("" if parsed.port in {None, 443} else ":" + str(parsed.port))
    except (ValueError, TypeError):
        raise AuthenticationError("IDCS discovery requires a valid HTTPS URL without credentials") from None


def _is_idcs(origin: str) -> bool:
    parsed = urlsplit(origin)
    host = parsed.hostname or ""
    return parsed.port in {None, 443} and any(host.endswith(suffix) for suffix in IDCS_SUFFIXES)


def _close_response(response: Any) -> None:
    try:
        response.close()
    except Exception:
        # Closing a parsed response must never discard its rotated token.
        logger.warning("Could not close the OAuth HTTP response; private response details withheld")


def _discovery_failure(message: str, *, http_status: int | None = None,
                       error: Exception | None = None) -> AuthenticationError:
    """Describe safe failure categories and status, never private text or URLs."""
    transport: dict[str, Any] = {"stage": "oauth2_discovery", "epm_request_sent": False}
    if isinstance(error, LocalTransportIOError):
        transport.update(
            failure_source="local_runtime", failure_stage=error.stage,
            request_submission="possible" if error.request_may_have_been_sent else "not_sent",
        )
        for key, value in (("operation", error.operation), ("error_type", error.error_type),
                           ("errno", error.error_number)):
            if value is not None:
                transport[key] = value
    elif error is not None:
        reason = error.reason if isinstance(error, URLError) else error
        transport["failure_source"] = "transport"
        # Keep categories only; exception messages can contain proxy values,
        # redirect query strings, certificate details, or credentials.
        for error_class in (ssl.SSLCertVerificationError, ssl.SSLError, socket.gaierror,
                            TimeoutError, FileNotFoundError, PermissionError, OSError):
            if isinstance(reason, error_class):
                transport["error_type"] = error_class.__name__
                break
        else:
            transport["error_type"] = "URLError" if isinstance(error, URLError) else "TransportError"
        number = getattr(reason, "errno", None)
        if type(number) is int:
            transport["errno"] = number
    return AuthenticationError(message, response={
        "http_status": http_status,
        "transport": transport,
    })


def discover_idcs_origin(epm_base_url: str, *, timeout: float = 60.0,
                         trusted_proxy: Any = None, use_curl_transport: bool = False,
                         staging_parent: str | Path | None = None,
                         _transport: Any = None,
                         transport_factory: Callable[..., Any] | None = None) -> str:
    """Follow bounded, unauthenticated same-EPM redirects to an Oracle IDCS host."""
    base = normalize_epm_base_url(epm_base_url)
    transport = _transport
    if transport is None and (transport_factory is not None or trusted_proxy is not None or use_curl_transport):
        from .oauth_transport import OAuthTransport
        transport = (transport_factory or OAuthTransport)(
            epm_origin=base, trusted_proxy=trusted_proxy, use_curl_transport=use_curl_transport,
            staging_parent=staging_parent,
        )
    opener = transport.opener(origin=base, purpose="discovery") if transport is not None else _opener()
    # Refresh authentication discovers IDCS from the EPM landing endpoint.
    target = base + "/epmcloud"
    seen: set[str] = set()
    for _ in range(MAX_DISCOVERY_REDIRECTS + 1):
        origin = _https_origin(target)
        if _is_idcs(origin):
            return origin
        if origin != base or target in seen:
            raise _discovery_failure("IDCS discovery encountered an untrusted redirect or a redirect loop")
        seen.add(target)
        response = None
        try:
            try:
                response = opener.open(Request(target, headers={"Accept": "text/html"}, method="GET"), timeout=timeout)
            except HTTPError as exc:
                response = exc
            status = response.status if hasattr(response, "status") else response.code
            location = response.headers.get("Location")
            if status not in {301, 302, 303, 307, 308} or not isinstance(location, str) or not location:
                safe_status = status if type(status) is int and 100 <= status <= 599 else None
                status_label = "HTTP " + str(safe_status) if safe_status is not None else "an unknown HTTP status"
                raise _discovery_failure(
                    "IDCS discovery received " + status_label + " without a usable Oracle IDCS redirect. "
                    "No refresh-token exchange or EPM API request was sent; "
                    "this response alone does not establish an Oracle identity or credential failure.",
                    http_status=safe_status,
                )
            target = urljoin(target, location)
            parsed = urlsplit(target)
            target = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))
        except AuthenticationError:
            raise
        except LocalTransportIOError as exc:
            detail = "." if exc.operation is None else f" at {exc.operation}."
            if exc.error_type is not None:
                detail += f" Error: {exc.error_type}."
            if exc.error_number is not None:
                detail += f" Errno: {exc.error_number}."
            raise _discovery_failure(
                "IDCS discovery failed during local transport preparation" + detail
                + " No refresh-token exchange or EPM API request was sent.", error=exc,
            ) from None
        except Exception as exc:
            raise _discovery_failure(
                "IDCS discovery could not complete through the selected HTTPS route. "
                "No refresh-token exchange or EPM API request was sent.", error=exc,
            ) from None
        finally:
            if response is not None:
                _close_response(response)
    raise _discovery_failure("IDCS discovery exceeded its redirect limit")


def _exchange(opener: Any, *, origin: str, client_id: str, refresh_token: str, timeout: float) -> tuple[int, dict[str, Any]]:
    """Exactly one form POST. Errors never include URLs, response bodies, or secrets."""
    response = None
    try:
        request = Request(origin + "/oauth2/v1/token", data=urlencode({
            "grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh_token,
        }).encode("ascii"), headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, method="POST")
        try:
            response = opener.open(request, timeout=timeout)
        except HTTPError as exc:
            response = exc
        status = response.status if hasattr(response, "status") else response.code
        raw = response.read(TOKEN_RESPONSE_MAX_BYTES + 1)
        if len(raw) > TOKEN_RESPONSE_MAX_BYTES:
            raise ValueError("response too large")
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if not isinstance(document, dict):
            raise ValueError("invalid token response")
        return status, document
    except Exception:
        raise UnknownOutcome("The refresh-token exchange did not return a safely usable response. It may have consumed the single-use token; preserve the private state and do not retry that token.", request_sent=True) from None
    finally:
        if response is not None:
            _close_response(response)


def _finite_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _cached_token(state: dict[str, Any], now: float) -> str | None:
    token = state.get("access_token")
    issued, renew, expires = (state.get(key) for key in ("issued_at", "renew_at", "expires_at"))
    if (not isinstance(token, str) or len(token) > ACCESS_TOKEN_MAX_BYTES
            or not BEARER_TOKEN.fullmatch(token)
            or not all(_finite_number(value) for value in (issued, renew, expires))):
        return None
    # A backward wall-clock jump invalidates the cache rather than extending it.
    return token if issued <= now < renew < expires else None


def get_access_token(*, epm_base_url: str, client_id: str, refresh_token_file: str | Path,
                     credential_id: str | None = None, timeout: float = 60.0,
                     trusted_proxy: Any = None, use_curl_transport: bool = False,
                     transport_factory: Callable[..., Any] | None = None) -> str:
    """Return a cached bearer token or rotate once, renewing before its TTL expires.

    Pass the credential_id returned by initialize_refresh_state to bind reviewed
    plans across legitimate rotation while rejecting manually replaced tokens.
    """
    origin = normalize_epm_base_url(epm_base_url)
    validate_client_id(client_id)
    if not _finite_number(timeout) or timeout <= 0:
        raise ValidationError("OAuth HTTP timeout must be a positive finite number")
    path = _source_path(refresh_token_file)
    if credential_id is None:
        credential_id = initialize_refresh_state(epm_base_url=origin, client_id=client_id,
                                                 refresh_token_file=path)
    with _locked(path):
        state, refresh = _checked_state(path, origin=origin, client_id=client_id,
                                         credential_id=credential_id)
        cached = _cached_token(state, time.time())
        if cached is not None:
            return cached
        refresh_expiry = state.get("refresh_expires_at")
        if refresh_expiry is not None and (not _finite_number(refresh_expiry) or time.time() >= refresh_expiry):
            raise AuthenticationError("The saved refresh token reached its reported expiry; sign in again")
        transport = None
        if transport_factory is not None or trusted_proxy is not None or use_curl_transport:
            from .oauth_transport import OAuthTransport
            transport = (transport_factory or OAuthTransport)(
                epm_origin=origin, trusted_proxy=trusted_proxy, use_curl_transport=use_curl_transport,
                staging_parent=path.parent,
            )
        idcs = state.get("idcs_origin")
        if idcs is None:
            if transport is None:
                idcs = discover_idcs_origin(origin, timeout=timeout)
            else:
                idcs = discover_idcs_origin(origin, timeout=timeout, _transport=transport)
            state["idcs_origin"] = idcs
            _save_json(_sidecar(path, "cache.json"), state)
        if not isinstance(idcs, str) or _https_origin(idcs) != idcs or not _is_idcs(idcs):
            raise AuthenticationError("Cached IDCS origin is not trusted")
        # Build TLS/network machinery before recording consumption, but persist
        # the journal before the request can leave this process.
        opener = transport.opener(origin=idcs, purpose="token") if transport is not None else _opener()
        marker = {"credential_id": credential_id, "refresh_sha256": _digest(refresh)}
        _save_json(_sidecar(path, "inflight.json"), marker)
        issued_at = time.time()
        status, result = _exchange(opener, origin=idcs, client_id=client_id, refresh_token=refresh, timeout=timeout)
        successor = result.get("refresh_token")
        if not _valid_refresh(successor) or successor == refresh:
            raise UnknownOutcome("IDCS did not return a new usable refresh token. The previous single-use token must not be retried; provide a fresh token and bootstrap again.", request_sent=True)
        # Save the successor before inspecting access-token fields, status, or
        # TTL. This durable journal also survives failure replacing the source.
        marker["rotated_refresh_token"] = successor
        _save_json(_sidecar(path, "inflight.json"), marker)
        state, _ = _recover(path, state, refresh)
        assert state is not None
        _record_refresh_expiry(state, result, issued_at)
        _save_json(_sidecar(path, "cache.json"), state)
        token, ttl = result.get("access_token"), result.get("expires_in")
        token_type = result.get("token_type", "Bearer")
        if (status != 200 or not isinstance(token, str)
                or len(token) > ACCESS_TOKEN_MAX_BYTES or not BEARER_TOKEN.fullmatch(token)
                or not isinstance(token_type, str) or token_type.lower() != "bearer"
                or not _finite_number(ttl) or ttl <= 0):
            raise AuthenticationError("IDCS returned invalid access-token metadata; its new refresh token was saved safely", request_sent=True)
        expires_at = issued_at + ttl
        renew_at = expires_at - min(60.0, ttl * 0.1)
        if not math.isfinite(expires_at) or time.time() >= renew_at:
            raise AuthenticationError("IDCS access-token TTL elapsed during acquisition; its new refresh token was saved safely", request_sent=True)
        state.update(access_token=token, issued_at=issued_at, expires_at=expires_at, renew_at=renew_at)
        _save_json(_sidecar(path, "cache.json"), state)
        return token
