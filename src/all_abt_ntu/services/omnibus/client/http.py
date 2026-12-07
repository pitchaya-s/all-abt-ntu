"""Bounded public HTTP transport for Omnibus."""

import logging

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
from .constants import _ALLOWED_HOSTS, _MAX_ATTEMPTS, _MAX_RESPONSE_BYTES

_REJECTIONS = {
    "url": "NTU Omnibus returned an unexpected redirect; retrieval stopped.",
    "redirect": "NTU Omnibus returned an incomplete redirect; retrieval stopped.",
    "redirects": "NTU Omnibus returned too many redirects; retrieval stopped.",
    "size": "NTU Omnibus response exceeded the 8 MB limit.",
}


class HTTPMethods:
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
        self._lta.http.close()

    def _get_bytes(self, url):
        response = self._read(url)
        if isinstance(response, tuple):
            code, _ = response
            raise OmnibusError(
                f"NTU Omnibus returned HTTP {code} while loading public app data."
            )
        return response
