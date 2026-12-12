"""The pooled Omnibus HTTP session and its public app metadata."""

import json
import logging
import re
import time
import weakref
from threading import RLock
from typing import Any, TypedDict
from urllib.parse import unquote

import httpx

from all_abt_ntu.public_http_client import (
    RejectedResponse,
    defer_host_requests,
    max_retry_delay,
    public_timeout,
    read_response,
)
from all_abt_ntu.shared.http import (
    allowed_https_url,
    failed_request_url,
    request_budget,
    retryable_connection_error,
)
from ..models import OmnibusError
from .constants import (
    _ALLOWED_HOSTS,
    _ASSETS,
    _BASE,
    _CALL_PATTERN,
    _MAX_ATTEMPTS,
    _MAX_RESPONSE_BYTES,
    _ORIGIN,
)

_REJECTIONS = {
    "url": "NTU Omnibus returned an unexpected redirect; retrieval stopped.",
    "redirect": "NTU Omnibus returned an incomplete redirect; retrieval stopped.",
    "redirects": "NTU Omnibus returned too many redirects; retrieval stopped.",
    "size": "NTU Omnibus response exceeded the 8 MB limit.",
    "encoding": "NTU Omnibus returned an unsupported response encoding.",
}


_READ_ACTIONS = frozenset(
    {
        "DataActionGetRoutesList",
        "GetRoutesCodejson",
        "DataActionGetActiveBusServicesData",
        "DataActionGetPickupCheckPoints",
        "GetETAAndNextETA_FMS",
        "GetRoutesMinMax",
        "CheckPHSpecialDay",
        "GetTempMessages",
    }
)


class _Endpoint(TypedDict):
    type: str
    path: str
    api_version: str


class _Metadata(TypedDict):
    module_version: str
    endpoints: dict[str, _Endpoint]


class OmnibusSession:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            timeout=httpx.Timeout(20.0, connect=10.0),
            follow_redirects=False,
            transport=transport,
            headers={
                "User-Agent": "all-abt-ntu-mcp/0.1 (public NTU shuttle lookup)",
                "Accept": "application/json, text/plain, */*",
            },
        )
        self._cookies = self._http.cookies.jar
        self._finalizer = weakref.finalize(self, self._http.close)
        self._closed = False
        self._lock = RLock()
        self._metadata_cache: _Metadata | None = None
        self._metadata_cached_at = 0.0
        self._bootstrapped = False

    def _read(self, url, *, body=None, headers=None, safe_read=False):
        with request_budget():
            return self._request(url, body, headers, safe_read or body is None)

    def _request(self, url, body, headers, retryable):
        if not allowed_https_url(url, _ALLOWED_HOSTS):
            raise OmnibusError(
                "NTU Omnibus returned an unexpected URL; retrieval stopped."
            )
        if self._closed:
            raise OmnibusError(
                "The NTU Omnibus HTTP client is closed; restart the MCP server."
            )
        request_headers = {
            "OutSystems-client-env": "browser",
        }
        if headers:
            request_headers.update(headers)
        method = "POST" if body is not None else "GET"
        attempts = _MAX_ATTEMPTS if retryable else 1
        for attempt in range(attempts):
            try:
                status, payload, retry = self._request_chain(
                    url, method, body, request_headers, attempt, attempts
                )
            except httpx.RequestError as error:
                if attempt + 1 < attempts and retryable_connection_error(error):
                    failure_url = failed_request_url(error, url)
                    defer_host_requests(failure_url, min(4.0, 2.0**attempt))
                    continue
                raise OmnibusError(
                    "Could not reach NTU Omnibus; try again later."
                ) from None
            except httpx.HTTPError:
                raise OmnibusError(
                    "NTU Omnibus returned an invalid HTTP response; retrieval stopped."
                ) from None

            if status == 429:
                logging.getLogger(__name__).warning(
                    "NTU Omnibus upstream returned HTTP 429"
                )
            if retry:
                continue
            if status >= 400:
                return status, payload
            return payload
        raise OmnibusError(
            "Could not reach NTU Omnibus after two attempts; try again later."
        )

    def _request_chain(self, url, method, body, headers, attempt, attempts):
        # Error bodies are kept: a 403 body says whether to refresh the session token.
        try:
            status, _, payload, retry = read_response(
                self._http,
                url,
                hosts=_ALLOWED_HOSTS,
                max_bytes=_MAX_RESPONSE_BYTES,
                timeout=public_timeout(),
                retry_fallback=min(4.0, 2.0**attempt),
                may_retry=attempt + 1 < attempts,
                retry_limit=max_retry_delay(),
                error_bodies=True,
                method=method,
                content=body,
                headers=headers,
            )
        except RejectedResponse as rejected:
            raise OmnibusError(_REJECTIONS[rejected.reason]) from None
        return status, payload, retry

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._http.close()
            self._finalizer.detach()

    def _get_bytes(self, url):
        response = self._read(url)
        if isinstance(response, tuple):
            code, _ = response
            raise OmnibusError(
                f"NTU Omnibus returned HTTP {code} while loading public app data."
            )
        return response

    def _bootstrap(self):
        if self._bootstrapped:
            return
        self._get_bytes(_BASE)
        self._bootstrapped = True

    def _metadata(self) -> _Metadata:
        if (
            self._metadata_cache is not None
            and time.monotonic() - self._metadata_cached_at < 300
        ):
            return self._metadata_cache
        self._bootstrap()
        raw = self._get_bytes(_BASE + "moduleservices/moduleinfo?latest")
        try:
            manifest = json.loads(raw)["manifest"]
            module_version = manifest["versionToken"]
            versions = manifest["urlVersions"]
            if (
                not isinstance(versions, dict)
                or not isinstance(module_version, str)
                or not module_version
            ):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise OmnibusError(
                "NTU Omnibus returned an unexpected public app manifest."
            ) from None

        endpoints: dict[str, _Endpoint] = {}
        for asset in _ASSETS:
            version = versions.get(asset)
            if not isinstance(version, str):
                continue
            script = self._get_bytes(_ORIGIN + asset + version).decode(
                "utf-8", "replace"
            )
            for call_type, name, path, api_version in _CALL_PATTERN.findall(script):
                endpoints.setdefault(
                    name, {"type": call_type, "path": path, "api_version": api_version}
                )

        if not endpoints:
            raise OmnibusError(
                "NTU Omnibus changed its public app API; endpoint discovery could not complete."
            )
        self._metadata_cache = {
            "module_version": module_version,
            "endpoints": endpoints,
        }
        self._metadata_cached_at = time.monotonic()
        return self._metadata_cache

    def _csrf_token(self):
        for cookie in self._cookies:
            if cookie.name != "nr2Users" or cookie.value is None:
                continue
            decoded = unquote(cookie.value)
            match = re.search(r"(?:^|[;%])crf=([^;%]+)", decoded)
            if match:
                return match.group(1)
        return None

    def _post(
        self,
        name,
        view_name,
        *,
        screen_variables=None,
        client_variables=None,
        inputs=None,
    ):
        with self._lock:
            metadata = self._metadata()
            try:
                endpoint = metadata["endpoints"][name]
            except KeyError:
                raise OmnibusError(
                    f"NTU Omnibus does not expose the {name} endpoint."
                ) from None
            payload: dict[str, Any] = {
                "versionInfo": {
                    "moduleVersion": metadata["module_version"],
                    "apiVersion": endpoint["api_version"],
                },
                "viewName": view_name,
            }
            if screen_variables is not None:
                payload["screenData"] = {"variables": screen_variables}
                payload["clientVariables"] = client_variables or {}
            if inputs is not None or endpoint["type"] == "callServerAction":
                payload["inputParameters"] = inputs or {}

            request_headers = {
                "Content-Type": "application/json",
                "Origin": _ORIGIN,
                "Referer": _BASE,
                "X-Requested-With": "XMLHttpRequest",
            }
            token = self._csrf_token()
            if token:
                request_headers["X-CSRFToken"] = token
            url = _BASE + endpoint["path"]
            for attempt in range(2):
                response = self._read(
                    url,
                    body=json.dumps(payload, separators=(",", ":")).encode(),
                    headers=request_headers,
                    safe_read=name in _READ_ACTIONS,
                )
                if isinstance(response, tuple):
                    code, raw = response
                    if code == 403 and attempt == 0 and self._is_invalid_login(raw):
                        token = self._csrf_token()
                        if token:
                            request_headers["X-CSRFToken"] = token
                            continue
                    raise OmnibusError(f"NTU Omnibus returned HTTP {code} for {name}.")
                try:
                    envelope = json.loads(response)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise OmnibusError(
                        f"NTU Omnibus returned invalid JSON for {name}."
                    ) from None
                if not isinstance(envelope, dict):
                    raise OmnibusError(
                        f"NTU Omnibus returned an unexpected response for {name}."
                    )
                exception = envelope.get("exception")
                if exception:
                    message = (
                        exception.get("message")
                        if isinstance(exception, dict)
                        else None
                    )
                    if message == "Invalid Login" and attempt == 0:
                        token = self._csrf_token()
                        if token:
                            request_headers["X-CSRFToken"] = token
                            continue
                    raise OmnibusError(
                        f"NTU Omnibus could not complete {name}; the app rejected the public request."
                    )
                result = envelope.get("data")
                if not isinstance(result, dict):
                    raise OmnibusError(
                        f"NTU Omnibus returned an unexpected response for {name}."
                    )
                return result, url
        raise OmnibusError(f"NTU Omnibus could not complete {name}.")

    @staticmethod
    def _is_invalid_login(raw):
        try:
            return (
                json.loads(raw).get("exception", {}).get("message") == "Invalid Login"
            )
        except (ValueError, AttributeError, TypeError):
            return False
