"""Pooled public HTML requests for STARS data endpoints."""

import atexit
import logging
from collections.abc import Mapping
from concurrent.futures import Future, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from threading import Lock
from urllib.parse import urlencode, urlsplit

import httpx

from all_abt_ntu.public_http_client import (
    RejectedResponse,
    defer_host_requests,
    host_request_slot,
    max_retry_delay,
    public_timeout,
    read_response,
)
from all_abt_ntu.shared.errors import OperationError
from all_abt_ntu.shared.http import (
    failed_request_url,
    remaining_time,
    request_budget,
    retryable_connection_error,
)
from all_abt_ntu.shared.http import NoCookies as _NoCookies
from ..runtime import current_resources, scoped_cache

USER_AGENT = "all-abt-ntu-mcp/0.1 (NTU timetable lookup)"
REQUEST_TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 5_000_000
MAX_RETRIES = 2
_ALLOWED_HOSTS = frozenset({"wis.ntu.edu.sg", "wish.wis.ntu.edu.sg"})
_REJECTIONS = {
    "url": "NTU returned an unexpected URL or redirect; retrieval stopped.",
    "redirect": "NTU returned an incomplete redirect for {page}.",
    "redirects": "NTU returned too many redirects for {page}; retrieval stopped.",
    "content_type": "NTU returned {content_type!r}; expected HTML for {page}.",
    "size": "NTU's {page} page exceeded the 5 MB safety limit.",
    "encoding": "NTU returned an unsupported response encoding for {page}.",
}

_READ_FORMS = frozenset(
    {
        "aus_schedule_new.main_display1",
        "aus_subj_cont.main_display1",
        "aus_vacancy.check_vacancy2",
        "exam_timetable_und.mainsubmit",
        "exam_timetable_und.query_page",
        "exam_timetable_und.get_detail",
    }
)


class NTURequestError(OperationError):
    """A safe, user-facing STARS failure."""


@dataclass(frozen=True)
class PageRequest:
    """One WISH page to read: a GET, or a form POST when `data` is set."""

    url: str
    data: bytes | None = None
    referer: str | None = None

    @property
    def method(self) -> str:
        return "GET" if self.data is None else "POST"

    @property
    def headers(self) -> dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        if self.data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if self.referer is not None:
            headers["Referer"] = self.referer
        return headers


def form_request(url: str, fields: Mapping[str, object], referer: str) -> PageRequest:
    return PageRequest(url, urlencode(fields).encode(), referer)


def create_public_client() -> httpx.Client:
    client = httpx.Client(
        timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS, connect=10.0),
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
    )
    client.cookies.jar.set_policy(_NoCookies())
    return client


_public_client: httpx.Client | None = None
_client_lock = Lock()


def _request_client() -> httpx.Client:
    resources = current_resources()
    if resources is not None:
        return resources.client
    global _public_client
    with _client_lock:
        if _public_client is None:
            _public_client = create_public_client()
            atexit.register(_public_client.close)
        return _public_client


_inflight_lock = Lock()
_inflight: dict[tuple[object, ...], Future[str]] = {}
_WISH_URL = "https://wish.wis.ntu.edu.sg/"


def _wait_for_request_slot() -> None:
    """Pace a browser request to WISH with the scheduler HTTP requests use."""
    with host_request_slot(_WISH_URL):
        pass


def _request_html(
    client: httpx.Client,
    request: PageRequest,
    page_description: str,
    attempt: int,
    attempts: int,
):
    try:
        return read_response(
            client,
            request.url,
            hosts=_ALLOWED_HOSTS,
            content_types=("text/html",),
            max_bytes=MAX_RESPONSE_BYTES,
            timeout=public_timeout(),
            retry_fallback=min(4.0, 2.0**attempt),
            may_retry=attempt + 1 < attempts,
            retry_limit=max_retry_delay(),
            method=request.method,
            content=request.data,
            headers=request.headers,
        )
    except RejectedResponse as rejected:
        raise NTURequestError(
            _REJECTIONS[rejected.reason].format(
                page=page_description, content_type=rejected.content_type
            )
        ) from None


def _decode_html(body: bytes, headers: httpx.Headers) -> str:
    charset = None
    for parameter in headers.get("content-type", "").split(";")[1:]:
        name, separator, value = parameter.strip().partition("=")
        if separator and name.casefold() == "charset":
            charset = value.strip().strip("\"'")
            break
    try:
        return body.decode(charset or "windows-1252", errors="replace")
    except LookupError:
        return body.decode("windows-1252", errors="replace")


def _await_inflight(flight: Future[str]) -> str:
    try:
        return flight.result(timeout=remaining_time())
    except FutureTimeoutError:
        raise NTURequestError("NTU's lookup ran out of time; try again.") from None


def _fetch_html_request(
    request: PageRequest, page_description: str, client: httpx.Client | None = None
) -> str:
    with request_budget():
        return _fetch_shared(request, page_description, client)


def _fetch_shared(request, page_description, client):
    request_client = client or _request_client()
    lock, flights = scoped_cache("http.inflight", _inflight_lock, _inflight)
    key = (id(request_client), request, page_description)
    with lock:
        flight = flights.get(key)
        owner = flight is None
        if owner:
            flight = Future()
            flights[key] = flight
    if flight is None:
        raise RuntimeError("The STARS request flight was not initialized.")

    if not owner:
        return _await_inflight(flight)

    try:
        result = _fetch_html_request_once(request, page_description, request_client)
    except BaseException as error:
        with lock:
            if flights.get(key) is flight:
                del flights[key]
            flight.set_exception(error)
        raise
    with lock:
        if flights.get(key) is flight:
            del flights[key]
        flight.set_result(result)
    return result


def _fetch_html_request_once(
    request: PageRequest, page_description: str, request_client: httpx.Client
) -> str:
    last_error = "network error"
    path = urlsplit(request.url).path.lower().rsplit("/", 1)[-1]
    safe_read = request.method == "GET" or path in _READ_FORMS
    attempts = MAX_RETRIES + 1 if safe_read else 1

    for attempt in range(attempts):
        try:
            status, headers, body, retry = _request_html(
                request_client, request, page_description, attempt, attempts
            )
        except httpx.RequestError as error:
            if not retryable_connection_error(error) or attempt + 1 == attempts:
                break
            failure_url = failed_request_url(error, request.url)
            defer_host_requests(failure_url, min(4.0, 2.0**attempt))
            continue
        if status < 400:
            return _decode_html(body, headers)
        if status == 429:
            logging.getLogger(__name__).warning("STARS upstream returned HTTP 429")
        last_error = f"HTTP {status}"
        if not retry:
            break

    raise NTURequestError(
        f"Could not retrieve {page_description} from NTU after {attempt + 1} attempt(s): {last_error}."
    )
