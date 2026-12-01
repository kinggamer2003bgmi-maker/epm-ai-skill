"""Standalone primitives for private authentication sessions.

These helpers deliberately have no dependency on any domain skill. Domain
transports may inject their own fixed-trust transport through the Auth bridge.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import ssl
import stat
import traceback
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

class EPMError(Exception):
    exit_code = 2

    def __init__(
        self,
        message: str = "",
        *,
        response: dict[str, Any] | None = None,
        request_sent: bool = False,
    ) -> None:
        super().__init__(message)
        self.response = response
        self.request_sent = request_sent

class ValidationError(EPMError):
    exit_code = 2

class LocalTransportIOError(OSError):
    """Internal, path-free evidence from a known local transport boundary."""

    def __init__(
        self, *, stage: str, request_may_have_been_sent: bool,
        operation: str | None = None, error: OSError | None = None,
    ) -> None:
        if stage not in {"local_preparation", "local_cleanup"}:
            raise ValueError("Unsupported local transport stage")
        if operation is not None and operation not in {
            "validate_session_directory", "create_request_directory",
            "verify_request_directory", "write_trust_bundle",
            "create_empty_ca_directory", "write_request_body",
            "cleanup_request_directory",
        }:
            raise ValueError("Unsupported local transport operation")
        super().__init__("Local transport filesystem operation failed")
        self.stage = stage
        self.request_may_have_been_sent = request_may_have_been_sent
        self.operation = operation
        self.error_type = None
        self.error_number = None
        if error is not None:
            category = type(error).__name__
            self.error_type = category if category in {
                "OSError", "FileNotFoundError", "FileExistsError", "PermissionError",
                "NotADirectoryError", "IsADirectoryError",
            } else "OSError"
            self.error_number = error.errno if type(error.errno) is int else None

class AuthenticationError(EPMError):
    exit_code = 5

class RemoteError(EPMError):
    exit_code = 6

class UnknownOutcome(RemoteError):
    exit_code = 8

def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )

def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()

def pretty_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"

def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).lower()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())

BUSINESS_ALIASES = {
    "planning": "Planning",
    "pbcs": "Planning",
    "epbcs": "Planning",
    "planning modules": "Planning",
    "freeform": "FreeForm",
    "free form": "FreeForm",
    "fccs": "FCCS",
    "financial consolidation": "FCCS",
    "financial consolidation and close": "FCCS",
    "trcs": "TRCS",
    "tax reporting": "TRCS",
    "pcm": "PCMCS",
    "pcmcs": "PCMCS",
    "profitability and cost management": "PCMCS",
    "epcm": "EPCMCS",
    "epcmcs": "EPCMCS",
    "enterprise profitability": "EPCMCS",
    "enterprise profitability and cost management": "EPCMCS",
    "arcs": "ARCS",
    "account reconciliation": "ARCS",
    "nr": "NR",
    "eprcs": "NR",
    "narrative reporting": "NR",
    "edm": "EDMCS",
    "edmcs": "EDMCS",
    "enterprise data management": "EDMCS",
}

def canonical_business(value: str) -> str:
    if not isinstance(value, str):
        raise ValidationError("EPM business process must be a known non-empty string")
    business = BUSINESS_ALIASES.get(normalize_text(value))
    if not business:
        raise ValidationError(f"Unknown EPM business process: {value}")
    return business

IS_WINDOWS = os.name == "nt"

def set_private_mode(path: Path, mode: int) -> None:
    """Apply POSIX privacy bits where they are meaningful."""

    if not IS_WINDOWS:
        os.chmod(path, mode)

def set_private_descriptor(descriptor: int, mode: int) -> None:
    """Apply POSIX descriptor permissions without assuming fchmod exists."""

    if not IS_WINDOWS and hasattr(os, "fchmod"):
        os.fchmod(descriptor, mode)

def is_private_same_owner(metadata: os.stat_result) -> bool:
    """Check portable private-artifact properties.

    Windows does not expose POSIX UID or mode semantics through ``stat``. Files
    created in the user's Windows profile inherit its NTFS DACL, while POSIX
    hosts retain the stricter owner-and-mode validation below.
    """

    if IS_WINDOWS:
        return True
    return metadata.st_uid == os.geteuid() and not metadata.st_mode & 0o077

def is_safe_nonsecret_file(metadata: os.stat_result) -> bool:
    """Check the writable-bit requirement for a non-secret POSIX registry."""

    return IS_WINDOWS or not metadata.st_mode & 0o022

def assert_private_directory(path: Path, *, message: str, error: type[Exception] = ValidationError) -> None:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise error(message) from exc
    if (
        stat.S_ISLNK(metadata.st_mode)
        or not stat.S_ISDIR(metadata.st_mode)
        or not is_private_same_owner(metadata)
    ):
        raise error(message)

def assert_private_regular_file(metadata: os.stat_result, *, label: str) -> None:
    if not stat.S_ISREG(metadata.st_mode):
        raise AuthenticationError(f"{label} must be a regular file")
    if not is_private_same_owner(metadata):
        raise AuthenticationError(f"{label} must be private and owned by the current user")

def log_cleanup_failure(
    logger: logging.Logger,
    action: str,
    error: BaseException,
    *,
    path: Path | None = None,
) -> None:
    """Log context and traceback locations without exception text or chaining."""

    # Cleanup often runs while a credential or HTTP error is being handled.
    # exc_info=True would also print that primary error, including raw remote
    # text. Keep diagnostic frame locations, but omit locals and source lines.
    frames = "\n".join(
        f'  File "{frame.f_code.co_filename}", line {line}, in {frame.f_code.co_name}'
        for frame, line in traceback.walk_tb(error.__traceback__)
    )
    context = action if path is None else f"{action}: {path}"
    detail = type(error).__name__
    if isinstance(error, OSError) and isinstance(error.errno, int):
        detail += f" (errno={error.errno})"
    logger.warning(
        "%s (%s)\nCleanup traceback:\n%s",
        context,
        detail,
        frames or "  <unavailable>",
    )

DNS_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

EPM_ORIGIN_PORTS: dict[str, frozenset[int] | None] = {
    "oraclecloud.com": frozenset({443}),
    "ocs.oc-test.com": None,
    "oraclevcn.com": None,
}

def epm_origin_family(host: str) -> str:
    """Return the exact allowlisted Oracle DNS family for a validated hostname."""

    normalized = host.lower()
    if "xn--" in normalized or len(normalized) > 253 or any(
        not DNS_LABEL.fullmatch(label) for label in normalized.split(".")
    ):
        raise ValidationError("Oracle EPM base URL host is not a valid DNS name")
    for suffix in EPM_ORIGIN_PORTS:
        if normalized.endswith(f".{suffix}"):
            if suffix != "oraclevcn.com" and not (
                normalized.startswith("epm-") or ".epm." in normalized
            ):
                raise ValidationError(
                    "Dynamic EPM targets must use a recognized Oracle EPM hostname"
                )
            return suffix
    raise ValidationError(
        "Oracle EPM base URL host must be a subdomain of an approved Oracle EPM DNS family"
    )

def validate_base_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("Oracle EPM base URL is required")
    if any(
        (ord(character) < 0x20 or ord(character) > 0x7E)
        and character != " "
        for character in value
    ):
        raise ValidationError("Oracle EPM base URL contains unsafe characters")
    supplied = value.strip()
    if (
        any(ord(character) < 0x20 or ord(character) > 0x7E for character in supplied)
        or "\\" in supplied
        or "%" in supplied
    ):
        raise ValidationError("Oracle EPM base URL contains unsafe characters")
    try:
        parsed = urlsplit(supplied)
        port = parsed.port
    except ValueError as exc:
        raise ValidationError("Oracle EPM base URL is not valid") from exc
    if parsed.scheme.lower() != "https":
        raise ValidationError("Oracle EPM base URL must use HTTPS")
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise ValidationError("Base URL must contain a host and no user information")
    before_fragment, fragment_separator, _ = supplied.partition("#")
    if fragment_separator or "?" in before_fragment:
        raise ValidationError("Base URL must not contain a query string or fragment")
    if parsed.path not in ("", "/"):
        raise ValidationError("Use the environment base URL before any context path")
    host = parsed.hostname.lower()
    family = epm_origin_family(host)
    effective_port = 443 if port is None else port
    allowed_ports = EPM_ORIGIN_PORTS[family]
    if (
        parsed.netloc.endswith(":")
        or not 1 <= effective_port <= 65535
        or (allowed_ports is not None and effective_port not in allowed_ports)
    ):
        raise ValidationError(
            f"Oracle EPM base URL port is not approved for {family}"
        )
    netloc = host if effective_port == 443 else f"{host}:{effective_port}"
    return urlunsplit(("https", netloc, "", "", ""))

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
