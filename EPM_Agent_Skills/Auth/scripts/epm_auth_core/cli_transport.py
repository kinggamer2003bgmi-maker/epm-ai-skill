"""Explicit runtime-proxy transport for the shared Auth command-line login.

This module does not import a domain. Its neutral curl primitives are adapted
verbatim from Core/scripts/epm_api_core/curl_read.py (the audited fixed-trust,
bounded single-transfer implementation). Keep security fixes synchronized until
those primitives are consolidated in a future shared transport refactor.
OAuthTransport still owns all destination/form/redirect/replay validation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import email.parser
import ipaddress
import os
from pathlib import Path
import re
import selectors
import ssl
import stat
import subprocess
import time
from typing import Any
from urllib.error import URLError
from urllib.parse import urlsplit

from .basic_session import normalize_epm_base_url
from .support import ValidationError, _fixed_system_tls_context

CURL_EXECUTABLE = "/usr/bin/curl"
HEADER_LIMIT = 64 * 1024
CONFIG_LIMIT = 128 * 1024
CA_BUNDLE_LIMIT = 8 * 1024 * 1024
CA_CERTIFICATE_FILE_LIMIT = 64 * 1024
CA_DIRECTORY_ENTRY_LIMIT = 4096
CA_HASH_ENTRY = re.compile(r"[0-9a-f]{8}\.[0-9]+\Z")


def _config_value(value: str) -> str:
    if not isinstance(value, str) or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValidationError("Curl configuration contains an invalid value")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _private_write(path: Path, value: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(value)


def _fixed_ca_bundle(context: ssl.SSLContext) -> bytes:
    """Export fixed trust, including certificates OpenSSL has not loaded yet.

    Only the fixed capath recorded by the TLS-context constructor is eligible.
    Hashed certificate symlinks are normal OpenSSL store entries; unrelated
    PEM files and CRLs are not imported. No network, ambient trust discovery,
    or curl-native trust authority is involved.
    """

    roots = list(context.get_ca_certs(binary_form=True))
    capath = getattr(context, "_epm_fixed_openssl_capath", None)
    if capath is not None:
        if not isinstance(capath, str) or not Path(capath).is_absolute():
            raise ValidationError("Curl requests require a validated fixed-system certificate directory")
        try:
            # Unlike load_verify_locations(capath=...), cadata loads eagerly.
            # A fresh context validates the selected certificate bytes without
            # adding certificates from any default or environment trust store.
            directory_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            directory_context.keylog_filename = None
            total_bytes = 0
            with os.scandir(capath) as entries:
                for number, entry in enumerate(entries, 1):
                    if number > CA_DIRECTORY_ENTRY_LIMIT:
                        raise ValidationError("Fixed TLS certificate directory exceeds the safe entry limit")
                    if CA_HASH_ENTRY.fullmatch(entry.name) is None:
                        continue
                    descriptor = os.open(entry.path, os.O_RDONLY | os.O_NONBLOCK)
                    with os.fdopen(descriptor, "rb") as handle:
                        metadata = os.fstat(handle.fileno())
                        if not stat.S_ISREG(metadata.st_mode):
                            raise ValidationError("Fixed TLS certificate entry is not a regular file")
                        if metadata.st_size > CA_CERTIFICATE_FILE_LIMIT:
                            raise ValidationError("Fixed TLS certificate entry exceeds the safe size limit")
                        certificate = handle.read(CA_CERTIFICATE_FILE_LIMIT + 1)
                    total_bytes += len(certificate)
                    if len(certificate) > CA_CERTIFICATE_FILE_LIMIT or total_bytes > CA_BUNDLE_LIMIT:
                        raise ValidationError("Fixed TLS certificate directory exceeds the safe size limit")
                    directory_context.load_verify_locations(cadata=certificate.decode("ascii"))
            roots.extend(directory_context.get_ca_certs(binary_form=True))
        except (OSError, ValueError, UnicodeError):
            raise ValidationError("Cannot export the fixed-system TLS certificate directory") from None
    if not roots:
        raise ValidationError("Curl requests require fixed-system trust certificates in the configured file or directory")
    bundle = bytearray()
    seen: set[bytes] = set()
    for certificate in roots:
        if certificate in seen:
            continue
        seen.add(certificate)
        bundle.extend(ssl.DER_cert_to_PEM_cert(certificate).encode("ascii"))
        if len(bundle) > CA_BUNDLE_LIMIT:
            raise ValidationError("Fixed TLS trust bundle exceeds the safe size limit")
    return bytes(bundle)


def _run_once(config: bytes, *, limit: int, timeout: float) -> bytes:
    """Bound stdout while curl runs; stderr is never retained or rendered."""

    process = None
    deadline = time.monotonic() + timeout + 2
    try:
        process = subprocess.Popen(
            [CURL_EXECUTABLE, "-q", "--config", "-"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"},
            shell=False,
        )
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(config)
        process.stdin.close()
        chunks: list[bytes] = []
        total = 0
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("The curl transfer timed out")
                events = selector.select(min(remaining, 0.25))
                if not events:
                    continue
                chunk = os.read(process.stdout.fileno(), min(65536, limit + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > limit:
                    raise URLError(OSError("Curl response exceeded the safe size limit"))
        return_code = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        if return_code == 28:
            raise TimeoutError("The curl transfer timed out")
        if return_code != 0:
            # Never parse or expose curl stderr, which may include private URLs.
            raise URLError(OSError("Curl transfer did not complete"))
        return b"".join(chunks)
    except subprocess.TimeoutExpired:
        raise TimeoutError("The curl transfer timed out") from None
    except (URLError, TimeoutError):
        raise
    except OSError:
        raise URLError(OSError("Cannot complete the curl transport")) from None
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            for handle in (process.stdin, process.stdout):
                if handle is not None:
                    handle.close()


def _split_response(raw: bytes, maximum: int) -> tuple[int, Any, bytes, bytes]:
    consumed = 0
    while True:
        end = raw.find(b"\r\n\r\n", consumed)
        if end < 0 or end + 4 > HEADER_LIMIT:
            raise URLError(OSError("Curl response headers were missing or exceeded the safe limit"))
        header = raw[consumed:end + 4]
        first_line, _, fields = header.partition(b"\r\n")
        match = re.fullmatch(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?: [^\r\n]*)?", first_line)
        if match is None:
            raise URLError(OSError("Curl returned an invalid HTTP response"))
        status = int(match.group(1))
        consumed = end + 4
        if 100 <= status < 200 and status != 101:
            continue
        if status == 101:
            raise URLError(OSError("Protocol upgrades are not supported for curl requests"))
        body = raw[consumed:]
        if len(body) > maximum:
            raise URLError(OSError("Curl response exceeded the safe size limit"))
        headers = email.parser.BytesParser().parsebytes(fields)
        return status, headers, header, body


@dataclass(frozen=True)
class RuntimeOAuthProxy:
    """One exact EPM binding; the route itself is private process state."""
    epm_origin: str
    proxy_url: str = field(repr=False)

    def __post_init__(self):
        if normalize_epm_base_url(self.epm_origin) != self.epm_origin:
            raise ValidationError("OAuth proxy scope must be an exact normalized EPM origin")
        if (not isinstance(self.proxy_url, str)
                or not re.fullmatch(r"http://[A-Za-z0-9.-]+:[0-9]{1,5}", self.proxy_url)):
            raise ValidationError("Runtime OAuth proxy must be an HTTP CONNECT host and port without credentials")
        try:
            parsed = urlsplit(self.proxy_url)
            host, port = parsed.hostname or "", parsed.port
            if (port is None or not 1 <= port <= 65535 or len(host) > 253
                    or any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                           for label in host.split("."))):
                raise ValueError
            if re.fullmatch(r"[0-9.]+", host):
                ipaddress.IPv4Address(host)
        except ValueError:
            raise ValidationError("Runtime OAuth proxy host or port is invalid") from None


def _runtime_proxy(epm_origin: str) -> RuntimeOAuthProxy:
    # Match the existing explicit runtime route: lowercase precedence includes an
    # empty lowercase value. Never inspect unrelated proxy or NO_PROXY settings.
    value = os.environ.get("https_proxy") if "https_proxy" in os.environ else os.environ.get("HTTPS_PROXY")
    if not value:
        raise ValidationError("Runtime proxy mode requires a configured HTTPS proxy; no request was sent")
    if (len(value) > 4096 or any(ord(char) <= 0x20 or ord(char) > 0x7E for char in value)):
        raise ValidationError("Runtime HTTPS proxy configuration is invalid")
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "http"
                or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", parsed.netloc)
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or "?" in value or "#" in value):
            raise ValueError
        port = parsed.port if parsed.port is not None else 80
        normalized = f"http://{parsed.hostname}:{port}"
    except ValueError:
        raise ValidationError("Runtime HTTPS proxy must be an HTTP CONNECT host with no credentials or extra components") from None
    return RuntimeOAuthProxy(epm_origin, normalized)


def _validate_proxy(proxy, origin):
    if type(proxy) is not RuntimeOAuthProxy or proxy.epm_origin != origin:
        raise ValidationError("OAuth CLI transport requires its selected exact-origin runtime proxy")
    RuntimeOAuthProxy(proxy.epm_origin, proxy.proxy_url)


def runtime_oauth_transport_factory(epm_origin: str):
    """Select the explicit cloud route once, returning an Auth transport factory.

    Call only for an explicitly selected --use-runtime-proxy invocation. The
    returned callable never discovers a different route or falls back to direct.
    Proxy URLs stay in memory and must not be serialized into login transactions.
    """
    origin = normalize_epm_base_url(epm_origin)
    proxy = _runtime_proxy(origin)

    def factory(**kwargs):
        from .oauth_transport import OAuthTransport

        requested_origin = kwargs.pop("epm_origin", None)
        if requested_origin != origin:
            raise ValidationError("OAuth CLI transport does not match its bound EPM origin")
        if kwargs.pop("trusted_proxy", None) is not None:
            raise ValidationError("OAuth CLI transport cannot replace its selected proxy")
        curl_selection = kwargs.pop("use_curl_transport", False)
        if type(curl_selection) is not bool:
            raise ValidationError("OAuth CLI transport selection must be explicit")
        if set(kwargs) - {"staging_parent"}:
            raise ValidationError("OAuth CLI transport received unsupported settings")
        backend = {
            "fixed_tls_context": _fixed_system_tls_context,
            "validate_proxy": _validate_proxy,
            "config_limit": CONFIG_LIMIT,
            "header_limit": HEADER_LIMIT,
            "config_value": _config_value,
            "fixed_ca_bundle": _fixed_ca_bundle,
            "private_write": _private_write,
            "run_once": _run_once,
            "split_response": _split_response,
        }
        return OAuthTransport(epm_origin=origin, trusted_proxy=proxy,
                              use_curl_transport=True, backend=backend, **kwargs)

    return factory
