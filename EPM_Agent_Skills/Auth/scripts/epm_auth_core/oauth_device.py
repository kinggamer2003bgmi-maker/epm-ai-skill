"""Oracle Device Authorization login with private, durable polling transactions.

Only the verification link and short user code leave Auth. Each token poll is
permitted by a previous definitive pending/slow_down response; an uncertain
transfer blocks replay. Saved issuance responses can be published locally.
"""
from __future__ import annotations

import json
import math
import re
import time
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request

from .basic_session import _private_session_directory, normalize_epm_base_url
from .oauth_refresh import (
    TOKEN_RESPONSE_MAX_BYTES, _https_origin, _is_idcs, _locked, _read_json,
    _save_json, _sync_directory, _unique_object, discover_idcs_origin, validate_client_id,
)
from .support import AuthenticationError, LocalTransportIOError, UnknownOutcome, ValidationError
from .support import assert_private_directory, canonical_business

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
RESOURCE_SCOPE = re.compile(r"urn:opc:serviceInstanceID=[A-Za-z0-9._-]{1,256}urn:opc:resource:consumer::all")
USER_CODE = re.compile(r"[A-Za-z0-9-]{4,64}")
DEVICE_CODE_MAX_BYTES = 64 * 1024
TRANSACTION_TTL_MAX = 86400


def validate_scope(scope: str) -> str:
    """Accept exactly the requested EPM audience plus offline refresh access."""
    if not isinstance(scope, str) or len(scope) > 4096:
        raise ValidationError("Device SSO requires one EPM resource scope and offline_access")
    fields = scope.split(" ")
    resources = [value for value in fields if RESOURCE_SCOPE.fullmatch(value)]
    if len(fields) != 2 or fields.count("offline_access") != 1 or len(resources) != 1:
        raise ValidationError("Device SSO requires exactly one EPM resource scope and offline_access")
    return resources[0] + " offline_access"


def _number(value: Any) -> bool:
    try:
        return type(value) in {int, float} and math.isfinite(value)
    except OverflowError:
        return False


def _valid_device_code(value: Any) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= DEVICE_CODE_MAX_BYTES
            and all(0x21 <= ord(char) <= 0x7e for char in value))


def _issuance_fields(result: dict[str, Any]) -> dict[str, Any]:
    """Bound a recovery journal independently of unrelated provider metadata."""
    tokens = {}
    for key in ("refresh_token", "access_token"):
        value = result.get(key)
        tokens[key] = value if (isinstance(value, str) and len(value) <= 64 * 1024
                                and all(0x21 <= ord(char) <= 0x7e for char in value)) else None
    token_type = result.get("token_type", "Bearer")
    tokens["token_type"] = token_type if isinstance(token_type, str) and token_type.isascii() and len(token_type) <= 64 else None
    ttl = result.get("expires_in")
    tokens["expires_in"] = ttl if _number(ttl) else None
    if "refresh_token_expires_in" in result:
        ttl = result["refresh_token_expires_in"]
        tokens["refresh_token_expires_in"] = ttl if _number(ttl) else "invalid"
    return tokens


def _origin(value: str) -> str:
    if not isinstance(value, str) or _https_origin(value) != value or not _is_idcs(value):
        raise ValidationError("Device SSO requires an exact trusted Oracle IDCS HTTPS origin")
    return value


def _transport_mode(value: str, transport_factory: Callable[..., Any] | None) -> str:
    if value not in {"direct", "runtime_proxy"} or (value == "runtime_proxy" and transport_factory is None):
        raise ValidationError("Device SSO transport must use its explicitly selected direct or runtime proxy route")
    return value


def _verification_uri(value: Any, *, origin: str, device_code: str) -> str:
    try:
        if (not isinstance(value, str) or len(value) > 16 * 1024 or "\\" in value
                or any(ord(char) < 0x21 or ord(char) > 0x7e for char in value)
                or "#" in value or "?" in value
                or _https_origin(value) != origin):
            raise ValueError()
        parsed = urlsplit(value)
        if parsed.path != "/ui/v1/device" or "%" in parsed.path or parsed.query:
            raise ValueError()
        if device_code in value:
            raise ValueError()
        return value
    except (ValueError, UnicodeError, TypeError, AuthenticationError):
        raise AuthenticationError("IDCS returned an unsafe verification link; start a fresh sign-in") from None


def _transaction_path(value: str | Path) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        raise ValidationError("Device SSO transaction directory must be absolute")
    assert_private_directory(candidate, message="Device SSO transaction directory must be private and owned by the current user")
    if not candidate.name.startswith("oracle-epm-session-"):
        raise ValidationError("Device SSO transaction directory layout is invalid")
    return candidate.resolve() / "device-login.json"


def _load_transaction(path: Path) -> dict[str, Any]:
    tx = _read_json(path)
    if not tx or tx.get("schema_version") != 1:
        raise AuthenticationError("Device SSO transaction is unavailable or invalid")
    try:
        if (normalize_epm_base_url(tx["epm_base_url"]) != tx["epm_base_url"]
                or ("business" in tx and (
                    not isinstance(tx["business"], str)
                    or canonical_business(tx["business"]) != tx["business"]))
                or validate_client_id(tx["client_id"]) != tx["client_id"]
                or validate_scope(tx["scope"]) != tx["scope"]
                or _origin(tx["idcs_origin"]) != tx["idcs_origin"]
                or tx["status"] not in {"pending", "polling", "issued", "completed", "denied", "expired", "rejected"}
                or tx.get("transport_mode") not in {"direct", "runtime_proxy"}
                or not all(_number(tx.get(key)) for key in ("created_at", "expires_at", "interval", "next_poll_at"))
                or not 0 < tx["expires_at"] - tx["created_at"] <= TRANSACTION_TTL_MAX
                or tx["interval"] < 1 or tx["next_poll_at"] < tx["created_at"]
                or not isinstance(tx.get("user_code"), str) or not USER_CODE.fullmatch(tx["user_code"])):
            raise ValueError()
        if tx["status"] in {"pending", "polling", "issued"}:
            if not _valid_device_code(tx.get("device_code")):
                raise ValueError()
            _verification_uri(tx["verification_uri"], origin=tx["idcs_origin"], device_code=tx["device_code"])
    except (KeyError, ValueError, TypeError, ValidationError):
        raise AuthenticationError("Device SSO transaction is invalid; start a fresh sign-in") from None
    return tx


def _summary(path: Path, tx: dict[str, Any]) -> dict[str, Any]:
    return {"schema_version": "1.0", "state": "AWAITING_SSO", "authentication_model": "oauth2-device-code",
            "verification_uri": tx["verification_uri"], "user_code": tx["user_code"],
            "transaction_directory": str(path.parent), "expires_at": tx["expires_at"],
            "interval": tx["interval"], "next_poll_at": tx["next_poll_at"],
            "oauth_request_sent": True, "epm_request_sent": False, "request_sent": False}


def _opener(tx: dict[str, Any], *, purpose: str, staging_parent: Path,
            transport_factory: Callable[..., Any] | None) -> Any:
    from .oauth_transport import OAuthTransport
    transport = (transport_factory or OAuthTransport)(epm_origin=tx["epm_base_url"], staging_parent=staging_parent)
    return transport.opener(origin=tx["idcs_origin"], purpose=purpose)


def _post(opener: Any, *, origin: str, endpoint: str, fields: dict[str, str], timeout: float = 55.0) -> tuple[int, dict[str, Any]]:
    """One bounded form POST. Neither exceptions nor results render secret values."""
    request = Request(origin + endpoint, data=urlencode(fields).encode("ascii"),
                      headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, method="POST")
    response = None
    try:
        try:
            response = opener.open(request, timeout=timeout)
        except HTTPError as exc:
            response = exc
        status = response.status if hasattr(response, "status") else response.code
        raw = response.read(TOKEN_RESPONSE_MAX_BYTES + 1)
        if len(raw) > TOKEN_RESPONSE_MAX_BYTES:
            raise ValueError()
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if not isinstance(document, dict) or type(status) is not int:
            raise ValueError()
        return status, document
    except LocalTransportIOError as exc:
        transport = {"stage": "oauth2_device", "failure_source": "local_runtime",
                     "failure_stage": exc.stage,
                     "request_submission": "possible" if exc.request_may_have_been_sent else "not_sent"}
        for key, value in (("operation", exc.operation), ("error_type", exc.error_type), ("errno", exc.error_number)):
            if value is not None:
                transport[key] = value
        if not exc.request_may_have_been_sent:
            raise AuthenticationError("Device SSO local transport preparation failed; no OAuth transfer was sent",
                                      response={"transport": transport}) from None
        raise UnknownOutcome("Device SSO transport failed after submission may have begun; do not repeat its last poll",
                             request_sent=True, response={"transport": transport}) from None
    except Exception:
        raise UnknownOutcome("Device SSO transfer has an uncertain outcome; preserve its private transaction and start a fresh sign-in unless issued tokens can be recovered locally.", request_sent=True) from None
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


def begin_device_login(*, epm_base_url: str, business: str | None = None, client_id: str, scope: str,
                       session_root: str | Path, idcs_origin: str | None = None,
                       transport_factory: Callable[..., Any] | None = None,
                       transport_mode: str = "direct") -> dict[str, Any]:
    """Request a user verification link and return immediately, keeping device_code private."""
    base = normalize_epm_base_url(epm_base_url)
    business_metadata = {"business": canonical_business(business)} if business is not None else {}
    client_id, scope = validate_client_id(client_id), validate_scope(scope)
    transport_mode = _transport_mode(transport_mode, transport_factory)
    if session_root is None:
        raise ValidationError("Device SSO requires an explicit persistent private session root")
    if idcs_origin is not None:
        idcs_origin = _origin(idcs_origin)
    directory = _private_session_directory(session_root)
    path = directory / "device-login.json"
    if idcs_origin is None:
        idcs_origin = discover_idcs_origin(base, transport_factory=transport_factory, staging_parent=directory)
    tx = {"schema_version": 1, "status": "authorizing", "epm_base_url": base,
          **business_metadata, "client_id": client_id, "scope": scope, "idcs_origin": _origin(idcs_origin),
          "transport_mode": transport_mode}
    opener = _opener(tx, purpose="device_authorization", staging_parent=directory, transport_factory=transport_factory)
    _save_json(path, tx)  # No automatic retry if its outcome becomes uncertain.
    created_at = time.time()
    status, result = _post(opener, origin=idcs_origin, endpoint="/oauth2/v1/device", fields={
        "response_type": "device_code", "client_id": client_id, "scope": scope,
    })
    if status != 200 or "error" in result:
        raise AuthenticationError("IDCS rejected device authorization; check the configured public client and start a fresh sign-in", request_sent=True)
    device_code, user_code = result.get("device_code"), result.get("user_code")
    ttl, interval = result.get("expires_in"), result.get("interval", 5)
    if (not _valid_device_code(device_code) or not isinstance(user_code, str) or not USER_CODE.fullmatch(user_code)
            or not _number(ttl) or not 0 < ttl <= TRANSACTION_TTL_MAX
            or not _number(interval) or interval < 1 or not math.isfinite(created_at + ttl)
            or time.time() >= created_at + ttl):
        raise AuthenticationError("IDCS returned invalid device-authorization metadata; start a fresh sign-in", request_sent=True)
    verification_uri = _verification_uri(result.get("verification_uri"), origin=idcs_origin, device_code=device_code)
    if device_code in user_code or device_code in verification_uri:
        raise AuthenticationError("IDCS returned unsafe device-authorization metadata; start a fresh sign-in", request_sent=True)
    tx.update(status="pending", device_code=device_code, user_code=user_code, verification_uri=verification_uri,
              created_at=created_at, expires_at=created_at + ttl, interval=float(interval), next_poll_at=time.time() + interval)
    _save_json(path, tx)
    return _summary(path, tx)


def _publish(path: Path, tx: dict[str, Any], *, allow_refresh_only: bool = False) -> dict[str, Any]:
    from .auth_session import create_refresh_session
    from .oauth_refresh import initialize_login_tokens
    journal = _read_json(path.parent / "device-issuance.json")
    if not journal or not isinstance(journal.get("token_response"), dict):
        raise UnknownOutcome("Device SSO has no recoverable token response; do not replay its last poll")
    refresh_file = path.parent / "refresh-token.secret"
    initialize_login_tokens(epm_base_url=tx["epm_base_url"], client_id=tx["client_id"],
                            refresh_token_file=refresh_file, idcs_origin=tx["idcs_origin"],
                            token_response=journal["token_response"], received_at=journal["received_at"],
                            allow_refresh_only=allow_refresh_only)
    session = create_refresh_session(epm_base_url=tx["epm_base_url"], business=tx.get("business"),
                                     client_id=tx["client_id"], refresh_token_file=refresh_file,
                                     session_root=path.parent.parent)
    session.update(sso_token_issued=True, oauth_request_sent=True, epm_request_sent=False)
    tx.pop("device_code", None)
    tx.update(status="completed", session=session)
    _save_json(path, tx)
    (path.parent / "device-issuance.json").unlink()
    _sync_directory(path.parent)
    return session


def _terminal(path: Path, tx: dict[str, Any], status: str) -> None:
    tx["status"] = status
    tx.pop("device_code", None)
    _save_json(path, tx)


def poll_device_login(transaction_path: str | Path, *, max_wait: float = 50.0,
                      transport_factory: Callable[..., Any] | None = None,
                      transport_mode: str = "direct") -> dict[str, Any]:
    """Poll within a bounded window; only definitive pending/slow_down permits another poll."""
    if not _number(max_wait) or not 0 <= max_wait <= 55:
        raise ValidationError("Device SSO polling wait must be between 0 and 55 seconds")
    transport_mode = _transport_mode(transport_mode, transport_factory)
    path = _transaction_path(transaction_path)
    deadline = time.monotonic() + max_wait
    with _locked(path):
        tx = _load_transaction(path)
        if tx["transport_mode"] != transport_mode:
            raise ValidationError("Device SSO polling must use the same selected transport route as login")
        if tx["status"] == "completed":
            return tx["session"]
        if tx["status"] == "issued":
            return _publish(path, tx)
        if tx["status"] == "polling":
            raise UnknownOutcome("The previous device-token poll has an uncertain outcome. Do not repeat it; recover saved issued tokens locally or start a fresh sign-in.")
        if tx["status"] != "pending":
            raise AuthenticationError("Device SSO is no longer pending; start a fresh sign-in")
        while True:
            now = time.time()
            if now < tx["created_at"] or now >= tx["expires_at"]:
                _terminal(path, tx, "expired")
                raise AuthenticationError("Device SSO authorization expired; start a fresh sign-in")
            delay = max(0.0, tx["next_poll_at"] - now)
            remaining = max(0.0, deadline - time.monotonic())
            if delay > remaining:
                return _summary(path, tx)
            if delay:
                time.sleep(delay)
            if time.time() >= tx["expires_at"]:
                _terminal(path, tx, "expired")
                raise AuthenticationError("Device SSO authorization expired; start a fresh sign-in")
            opener = _opener(tx, purpose="device_token", staging_parent=path.parent, transport_factory=transport_factory)
            tx["status"] = "polling"
            _save_json(path, tx)  # Journal before a poll could leave the process.
            issued_at = time.time()
            remaining = max(0.0, deadline - time.monotonic())
            try:
                status, result = _post(opener, origin=tx["idcs_origin"], endpoint="/oauth2/v1/token", fields={
                    "grant_type": DEVICE_GRANT, "client_id": tx["client_id"], "device_code": tx["device_code"],
                }, timeout=max(0.1, min(55.0, remaining)) if max_wait else 1.0)
            except (AuthenticationError, ValidationError) as exc:
                if not exc.request_sent:
                    tx["status"] = "pending"
                    _save_json(path, tx)
                raise
            error = result.get("error")
            if status == 400 and error in ("authorization_pending", "slow_down"):
                if error == "slow_down":
                    tx["interval"] += 5
                tx.update(status="pending", next_poll_at=time.time() + tx["interval"])
                _save_json(path, tx)
                if time.monotonic() >= deadline:
                    return _summary(path, tx)
                continue
            if status != 200 or error is not None:
                terminal = "denied" if error == "access_denied" else "expired" if error == "expired_token" else "rejected"
                _terminal(path, tx, terminal)
                raise AuthenticationError("Device SSO authorization was denied, expired, or rejected; start a fresh sign-in", request_sent=True)
            _save_json(path.parent / "device-issuance.json", {"token_response": _issuance_fields(result), "received_at": issued_at})
            tx["status"] = "issued"
            _save_json(path, tx)
            return _publish(path, tx)


def recover_device_login(transaction_path: str | Path) -> dict[str, Any]:
    """Publish a saved issuance locally, including a fresh refresh-only credential."""
    path = _transaction_path(transaction_path)
    with _locked(path):
        tx = _load_transaction(path)
        if tx["status"] == "completed":
            return tx["session"]
        if tx["status"] not in {"issued", "polling"}:
            raise AuthenticationError("Device SSO has no recoverable issued tokens")
        return _publish(path, tx, allow_refresh_only=True)


def device_login_transport_context(transaction_path: str | Path) -> dict[str, str]:
    """Return public route selection inside Auth, without exposing device credentials."""
    tx = _load_transaction(_transaction_path(transaction_path))
    return {"epm_base_url": tx["epm_base_url"], "transport_mode": tx["transport_mode"]}
