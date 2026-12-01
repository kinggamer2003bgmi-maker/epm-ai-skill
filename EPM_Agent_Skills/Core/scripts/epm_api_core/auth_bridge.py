"""One-way Core integration with the sibling Auth skill.

Auth is loaded only from this installed package. This adapter translates errors
at both immediate and deferred boundaries and supplies Core transport services.
"""
from __future__ import annotations

import sys
from dataclasses import replace
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from . import errors

_AUTH_SCRIPTS = Path(__file__).resolve().parents[3] / "Auth" / "scripts"
_AUTH_PACKAGE = _AUTH_SCRIPTS / "epm_auth_core"
if not (_AUTH_PACKAGE / "__init__.py").is_file():
    raise errors.ValidationError("The sibling Auth skill runtime is missing")
for candidate in (_AUTH_SCRIPTS.parent, _AUTH_SCRIPTS, _AUTH_PACKAGE):
    if candidate.is_symlink():
        raise errors.ValidationError("The sibling Auth skill runtime must not use symlinks")
_existing_auth = sys.modules.get("epm_auth_core")
if _existing_auth is not None and Path(getattr(_existing_auth, "__file__", "")).resolve() != (_AUTH_PACKAGE / "__init__.py").resolve():
    raise errors.ValidationError("An unrelated Auth runtime is already loaded")
_auth_path = str(_AUTH_SCRIPTS)
if _auth_path in sys.path:
    sys.path.remove(_auth_path)
sys.path.insert(0, _auth_path)
from epm_auth_core import credentials, provider, support

AuthorizationResult = credentials.AuthorizationResult
OAUTH_PRINCIPAL = credentials.OAUTH_PRINCIPAL


def _translate(error: BaseException, *, to_auth: bool = False) -> BaseException:
    target = support if to_auth else errors
    if isinstance(error, (support.LocalTransportIOError, errors.LocalTransportIOError)):
        translated = target.LocalTransportIOError(stage=error.stage,
            request_may_have_been_sent=error.request_may_have_been_sent, operation=error.operation)
        translated.error_type, translated.error_number = error.error_type, error.error_number
        return translated
    cls = getattr(target, type(error).__name__, target.AuthenticationError)
    return cls(str(error), response=getattr(error, "response", None), request_sent=getattr(error, "request_sent", False))


def _call(function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        return function(*args, **kwargs)
    except (support.EPMError, support.LocalTransportIOError) as exc:
        raise _translate(exc) from exc


def _callback(function: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(function)
    def invoke(*args: Any, **kwargs: Any) -> Any:
        try:
            return function(*args, **kwargs)
        except (errors.EPMError, errors.LocalTransportIOError) as exc:
            raise _translate(exc, to_auth=True) from exc
    return invoke


def _bound_result(result: AuthorizationResult) -> AuthorizationResult:
    # Refresh-token providers run after this bridge returns. Translate their
    # errors too so request-sent evidence and CLI exit semantics are preserved.
    return replace(result,
        header_provider=(None if result.header_provider is None else
            lambda: _call(result.header_provider)),
        transport_header_provider=(None if result.transport_header_provider is None else
            lambda **kwargs: _call(result.transport_header_provider, **kwargs)))


def _transport_factory(**kwargs: Any) -> Any:
    from epm_auth_core.oauth_transport import OAuthTransport
    from .client import _fixed_system_tls_context
    from . import curl_read
    from .trusted_proxy import TrustedReadProxy, TrustedMutationProxy

    def validate_proxy(proxy: Any, origin: str) -> None:
        if not isinstance(proxy, (TrustedReadProxy, TrustedMutationProxy)) or proxy.epm_origin != origin:
            raise errors.ValidationError("OAuth transport requires the selected proxy for the bound EPM origin")
        TrustedReadProxy(proxy.epm_origin, proxy.proxy_url)

    backend = {
        "fixed_tls_context": _callback(_fixed_system_tls_context),
        "validate_proxy": _callback(validate_proxy),
        "config_limit": curl_read.CONFIG_LIMIT,
        "header_limit": curl_read.HEADER_LIMIT,
        "config_value": _callback(curl_read._config_value),
        "fixed_ca_bundle": _callback(curl_read._fixed_ca_bundle),
        "private_write": _callback(curl_read._private_write),
        "run_once": _callback(curl_read._run_once),
        "split_response": _callback(curl_read._split_response),
    }
    return OAuthTransport(**kwargs, backend=backend)


def resolve_session(**kwargs: Any) -> AuthorizationResult:
    return _bound_result(_call(provider.resolve_session, **kwargs, transport_factory=_transport_factory))


def bind_basic(**kwargs: Any) -> AuthorizationResult:
    return _bound_result(_call(credentials.bind_basic, **kwargs))


def bind_oauth(**kwargs: Any) -> AuthorizationResult:
    return _bound_result(_call(credentials.bind_oauth, **kwargs))


def bind_refresh(**kwargs: Any) -> AuthorizationResult:
    return _bound_result(_call(credentials.bind_refresh, **kwargs, transport_factory=_transport_factory))


def _adapter(function: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(function)
    def invoke(*args: Any, **kwargs: Any) -> Any:
        return _call(function, *args, **kwargs)
    return invoke

load_password = _adapter(credentials.load_password)
load_access_token = _adapter(credentials.load_access_token)
load_binding_secret = _adapter(credentials.load_binding_secret)
validate_username = _adapter(credentials.validate_username)
validate_header = _adapter(credentials.validate_header)
validate_binding_secret = _adapter(credentials.validate_binding_secret)
validate_authentication_fields = _adapter(credentials.validate_authentication_fields)
read_regular_file = _adapter(credentials._read_regular_file)
session_credential_files = _adapter(provider.session_credential_files)
environment_sha256 = credentials.environment_sha256
