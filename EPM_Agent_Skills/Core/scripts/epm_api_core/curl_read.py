"""Explicit, single-attempt curl transports for registered JSON requests.

Read and approved-mutation entry points have independent scope checks. The
mutation adapter conservatively reserves its one-time approval immediately
before launching curl, after local preparation. It cannot inspect curl's TLS
send boundary, so a failed launch or transfer never releases that approval.

Curl uses its native certificate/hostname verification with the fixed Python
context's trust roots, including its fixed OpenSSL certificate directory.
Python-specific X509 verification flags are not
reproduced by the curl CLI. No ambient CA, proxy, config, or key-log settings are
inherited by the subprocess.
"""

from __future__ import annotations

import email.parser
import io
import logging
import os
import re
import selectors
import ssl
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from .canonical import canonical_json
from .diagnostics import log_cleanup_failure
from .errors import LocalTransportIOError, ValidationError
from .planner import validate_plan
from .platform_security import is_private_same_owner
from .redaction import materialize_env
from .registry import Registry
from .trusted_proxy import TrustedMutationProxy, TrustedReadProxy


CURL_EXECUTABLE = "/usr/bin/curl"
HEADER_LIMIT = 64 * 1024
BODY_LIMIT = 16 * 1024 * 1024
CONFIG_LIMIT = 128 * 1024
REQUEST_BODY_LIMIT = 1024 * 1024
CA_BUNDLE_LIMIT = 8 * 1024 * 1024
CA_CERTIFICATE_FILE_LIMIT = 64 * 1024
CA_DIRECTORY_ENTRY_LIMIT = 4096
CA_HASH_ENTRY = re.compile(r"[0-9a-f]{8}\.[0-9]+\Z")
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+\Z")
logger = logging.getLogger(__name__)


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


class _CurlResponse(io.BytesIO):
    def __init__(self, status: int, headers: Any, body: bytes):
        super().__init__(body)
        self.status = status
        self.headers = headers


class _CurlOpener:
    """Shared preparation and response handling; subclasses enforce scope."""

    def __init__(
        self, plan: dict[str, Any], registry: Registry, *, context: ssl.SSLContext,
        trusted_proxy: TrustedReadProxy | TrustedMutationProxy,
        approval_gate: Any = None,
    ) -> None:
        if os.name != "posix":
            raise ValidationError("Curl transport currently requires a POSIX runtime")
        self._plan = plan
        self._registry = registry
        self._proxy = trusted_proxy
        self._approval_gate = approval_gate
        validate_plan(plan, registry)
        self._validate_scope()
        request_plan = plan["request"]
        if (
            request_plan.get("response_mode") != "auto"
            or request_plan.get("body_encoding", "json") != "json"
            or request_plan.get("files")
        ):
            raise ValidationError("Curl transport supports registered JSON requests without file transfers only")
        if (
            context.verify_mode != ssl.CERT_REQUIRED or context.check_hostname is not True
            or context.minimum_version < ssl.TLSVersion.TLSv1_2
            or context.keylog_filename is not None
        ):
            raise ValidationError("Curl requests require the fixed verified TLS context")
        self._ca_bundle = _fixed_ca_bundle(context)
        self._tls_min = "tlsv1.3" if context.minimum_version == ssl.TLSVersion.TLSv1_3 else "tlsv1.2"
        self._tls_max = "1.2" if context.maximum_version == ssl.TLSVersion.TLSv1_2 else "1.3"

    def _validate_scope(self) -> None:
        raise NotImplementedError

    def open(self, request: Request, timeout: float = 60.0) -> _CurlResponse:
        # Recheck at use; callers cannot mutate the plan between construction/send.
        validate_plan(self._plan, self._registry)
        self._validate_scope()
        from .client import NoRedirectHandler, _encode_query_value

        request_plan = materialize_env(self._plan["request"])
        pairs = [(key, _encode_query_value(value)) for key, value in sorted(request_plan.get("query", {}).items())]
        expected_url = self._plan["base_url"] + request_plan["path"]
        if pairs:
            expected_url += "?" + urlencode(pairs)
        expected_body = (
            canonical_json(request_plan["body"]).encode("utf-8")
            if request_plan.get("body") or request_plan.get("send_empty_json_body")
            else None
        )
        if (
            request.full_url != expected_url or request.get_method() != request_plan["method"]
            or request.data != expected_body
            or (request.data is not None and (not isinstance(request.data, bytes) or len(request.data) > REQUEST_BODY_LIMIT))
        ):
            raise ValidationError("Curl request does not match its validated registered plan")
        if not isinstance(timeout, (int, float)) or not 0 < timeout <= 600:
            raise ValidationError("Curl request timeout must be between zero and 600 seconds")
        maximum = request_plan.get("max_response_bytes")
        if type(maximum) is not int or not 0 < maximum <= BODY_LIMIT:
            raise ValidationError("Curl response limit is unsupported")
        header_lines = []
        authorization_present = False
        content_length_present = False
        for name, value in request.header_items():
            if not HEADER_NAME.fullmatch(name) or name.lower() in {"cookie", "proxy-authorization", "host", "transfer-encoding"}:
                raise ValidationError("Curl request includes an unsupported header")
            if name.lower() == "authorization":
                authorization_present = bool(re.fullmatch(r"(?:Basic|Bearer) [\x21-\x7e]+", value))
            if name.lower() == "content-length":
                content_length_present = True
                if value != str(len(request.data) if request.data is not None else 0):
                    raise ValidationError("Curl request has an inconsistent content length")
            header_lines.append("header = " + _config_value(name + ": " + value))
        if not authorization_present:
            raise ValidationError("Curl requests require the bound authorization header")
        if request.data is None and request.get_method() in {"POST", "PUT", "PATCH"} and not content_length_present:
            header_lines.append('header = "Content-Length: 0"')
        directory = None
        preparation_complete = False
        transfer_started = False
        primary_error = False
        operation = "validate_session_directory"
        try:
            # CLI plans bind their already validated private session directory.
            # Keep request staging beside that durable session instead of an
            # unrelated ambient or cached temporary parent. Standalone callers
            # without this binding retain the standard temporary-directory API.
            context = self._plan.get("context", {})
            session_parent = None
            if "approval_state_dir" in context:
                configured = context["approval_state_dir"]
                if not isinstance(configured, str) or not Path(configured).is_absolute():
                    raise ValidationError("Curl session directory binding must be an absolute canonical directory")
                session_parent = Path(configured)
                metadata = session_parent.lstat()
                if not stat.S_ISDIR(metadata.st_mode) or not is_private_same_owner(metadata):
                    raise ValidationError("Curl session directory binding must be a private same-owner directory")
                if str(session_parent.resolve(strict=True)) != configured:
                    raise ValidationError("Curl session directory binding must be an absolute canonical directory")
            operation = "create_request_directory"
            directory = tempfile.TemporaryDirectory(prefix="oracle-epm-curl-request-", dir=session_parent)
            root = Path(directory.name)
            operation = "verify_request_directory"
            metadata = root.lstat()
            if not stat.S_ISDIR(metadata.st_mode) or not is_private_same_owner(metadata):
                raise ValidationError("Curl request directory must be private and owned by the current user")
            operation = "write_trust_bundle"
            _private_write(root / "trust.pem", self._ca_bundle)
            operation = "create_empty_ca_directory"
            (root / "empty-ca-directory").mkdir(mode=0o700)
            lines = [
                "silent", "no-show-error", "http1.1", "globoff",
                "no-location", "max-redirs = 0", "retry = 0", "no-netrc", "no-ca-native",
                "include", "suppress-connect-headers", 'output = "-"',
                'proto = "=https"', 'proto-redir = "=https"',
                self._tls_min, 'tls-max = "' + self._tls_max + '"',
                'noproxy = ""', "proxy = " + _config_value(self._proxy.proxy_url),
                "url = " + _config_value(expected_url),
                "request = " + _config_value(request.get_method()),
                "cacert = " + _config_value(str(root / "trust.pem")),
                "capath = " + _config_value(str(root / "empty-ca-directory")),
                "max-time = " + str(timeout), "connect-timeout = " + str(timeout),
                "max-filesize = " + str(maximum),
                'header = "Connection: close"', 'header = "Accept-Encoding: identity"',
                *header_lines,
            ]
            if request.data is not None:
                operation = "write_request_body"
                _private_write(root / "request.body", request.data)
                lines.append("data-binary = " + _config_value("@" + str(root / "request.body")))
            config = ("\n".join(lines) + "\n").encode("utf-8")
            if len(config) > CONFIG_LIMIT:
                raise ValidationError("Curl configuration exceeds the safe size limit")
            preparation_complete = True
            # Curl CLI has no supported post-TLS/pre-HTTP callback. Reserve at
            # the last Python boundary before the subprocess may send anything.
            # Never return this approval to the unused state, even when curl
            # fails before connecting or the subprocess cannot be started.
            if self._approval_gate is not None:
                self._validate_scope()
                self._approval_gate.reserve()
                if self._approval_gate.consumed is not True:
                    raise ValidationError("Curl approval reservation did not complete")
            transfer_started = True
            raw = _run_once(config, limit=HEADER_LIMIT + maximum, timeout=float(timeout))
            status, headers, _, body = _split_response(raw, maximum)
            media_type = headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if status < 300 and body and not (
                media_type == "application/json" or media_type.endswith("+json")
                or body[:1] in {b"{", b"["}
            ):
                raise URLError(OSError("The curl request did not return a JSON response"))
            # Curl's bounded stdout already contains the complete response.
            # Keep it in memory so consuming a valid response cannot fail when
            # the request's temporary directory has disappeared.
            response = _CurlResponse(status, headers, body)
            if 300 <= status < 400:
                try:
                    NoRedirectHandler().redirect_request(request, response, status, "", headers, headers.get("Location", ""))
                finally:
                    response.close()
            if status >= 400:
                raise HTTPError(expected_url, status, "HTTP response", headers, response)
            return response
        except BaseException as exc:
            primary_error = True
            if isinstance(exc, OSError) and not preparation_complete:
                raise LocalTransportIOError(
                    stage="local_preparation", request_may_have_been_sent=False,
                    operation=operation, error=exc,
                ) from None
            raise
        finally:
            # The returned response owns only its memory buffer. Trust/request
            # files are no longer needed once the one transfer has completed.
            # Cleanup failures cannot turn success into false success or hide
            # an existing transport/HTTP failure.
            if directory is not None:
                try:
                    directory.cleanup()
                except OSError as cleanup_error:
                    if primary_error:
                        log_cleanup_failure(logger, "Failed to remove private curl request files", cleanup_error)
                    else:
                        raise LocalTransportIOError(
                            stage="local_cleanup", request_may_have_been_sent=transfer_started,
                            operation="cleanup_request_directory", error=cleanup_error,
                        ) from None


class CurlReadOpener(_CurlOpener):
    """Strictly read-only entry point, with no approval-gate override."""

    def __init__(
        self, plan: dict[str, Any], registry: Registry, *, context: ssl.SSLContext,
        trusted_read_proxy: TrustedReadProxy,
    ) -> None:
        super().__init__(plan, registry, context=context, trusted_proxy=trusted_read_proxy)

    def _validate_scope(self) -> None:
        if (
            not isinstance(self._proxy, TrustedReadProxy)
            or self._approval_gate is not None
            or self._plan.get("effect") != "read"
            or self._plan.get("state_changing") is not False
            or self._plan.get("approval_required") is not False
        ):
            raise ValidationError("Curl reads require a read-only plan and an explicitly selected trusted proxy")
        self._proxy.validate_plan_scope(self._plan)


class CurlApprovedOpener(_CurlOpener):
    """One explicitly approved mutation, reserved before the single curl launch."""

    def __init__(
        self, plan: dict[str, Any], registry: Registry, *, context: ssl.SSLContext,
        trusted_mutation_proxy: TrustedMutationProxy,
        approval_gate: Any,
    ) -> None:
        super().__init__(
            plan, registry, context=context,
            trusted_proxy=trusted_mutation_proxy, approval_gate=approval_gate,
        )

    def _validate_scope(self) -> None:
        from .client import _ApprovalSendGate

        if (
            not isinstance(self._proxy, TrustedMutationProxy)
            or not isinstance(self._approval_gate, _ApprovalSendGate)
            or self._approval_gate.consumed is not False
            or self._plan.get("effect") == "read"
            or self._plan.get("state_changing") is not True
            or self._plan.get("approval_required") is not True
        ):
            raise ValidationError("Curl approved execution requires an unused approval gate and a scoped mutation proxy")
        self._proxy.validate_plan_scope(self._plan)
