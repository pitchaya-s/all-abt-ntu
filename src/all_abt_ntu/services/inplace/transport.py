"""Authenticated access to NTU InPlace's student APIs.

InPlace signs in through the same shared Microsoft browser as Outlook: a page of
that browser opens the student portal and presses its "Staff and Students" button,
and the bearer token the portal then sends to its APIs is the only thing that
leaves the browser. It is kept in memory, never saved. Every request after that is
a plain HTTPS call to one of InPlace's API hosts.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx

from all_abt_ntu.shared.http import request_timeout, retry_after_seconds
from all_abt_ntu.shared.microsoft.login import AccountChoice, MicrosoftLoginError

from .models import InPlaceError

if TYPE_CHECKING:
    from all_abt_ntu.services.outlook.browser.session import OutlookSession

ENTRY = "https://inplace.ntu.edu.sg/"
PORTAL = "https://sg-ntu-prod-student.inplacesoftware.com"
STUDENT_API = "https://inplace-sg-stuapi1.inplacesoftware.com/api/v1/"
ALLOCATIONS_API = "https://inplace-sg-allapi1.inplacesoftware.com/"
OPPORTUNITY_API = "https://inplace-sg-opportunities-prod-app.inplacesoftware.com/api/"
# Documents InPlace fills in for the student, such as placement letters.
TEMPLATE_API = "https://inplace.ntu.edu.sg/inplace/api/v1/"
_API_HOSTS = frozenset(
    urlsplit(url).hostname or ""
    for url in (STUDENT_API, ALLOCATIONS_API, OPPORTUNITY_API, TEMPLATE_API)
)
_SITE_HOSTS = frozenset(
    {"inplace.ntu.edu.sg", "sg-ntu-prod-student.inplacesoftware.com"}
)
_CHOICE = AccountChoice("auth-sg.inplacesoftware.com", "Staff and Students")
# A token is renewed this many seconds before it expires, as the portal does.
_EARLY = 120.0
# Assumed lifetime of a token whose expiry cannot be read.
_LIFETIME = 1800.0
# Seconds after a sign-in during which a refusal is the answer, not a stale token.
_FRESH = 30.0
_MAX_JSON = 8_000_000
MAX_FILE = 50_000_000
_SIGN_IN = "InPlace needs a Microsoft sign-in. Start it with microsoft_auth_start over MCP, or run `ntu auth microsoft login` in a terminal."

Params = list[tuple[str, str]] | dict[str, str] | None


def _lifetime(token: str) -> float:
    """Seconds until the token expires, read from its own claims."""
    try:
        claims = token.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
        return float(data["exp"]) - time.time()
    except (IndexError, KeyError, TypeError, ValueError):
        return _LIFETIME


class Reply:
    """A successful response: its body, or None when InPlace had nothing to send."""

    def __init__(self, body: bytes | None, headers: httpx.Headers) -> None:
        self.body = body
        self.headers = headers


class InPlaceAPI:
    def __init__(self, session: "OutlookSession") -> None:
        self._session = session
        self._http: httpx.AsyncClient | None = None
        self._token: str | None = None
        self._renew_at = 0.0
        self._fetched = 0.0
        self._refresh_lock = asyncio.Lock()
        self._cache: dict[Any, tuple[float, Any]] = {}

    async def close(self) -> None:
        self._token = None
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    # ---- access -------------------------------------------------------------

    async def _refresh(self, stale: str | None) -> None:
        async with self._refresh_lock:
            if self._token is not stale and time.monotonic() < self._renew_at:
                return  # another call renewed the token while this one waited
            from all_abt_ntu.services.outlook.browser.session import OutlookError

            try:
                token = await self._session.site_bearer(
                    ENTRY, hosts=_SITE_HOSTS, api_hosts=_API_HOSTS, choice=_CHOICE
                )
            except (OutlookError, MicrosoftLoginError) as error:
                raise InPlaceError(str(error)) from None
            self._token = token
            self._fetched = time.monotonic()
            self._renew_at = self._fetched + max(_lifetime(token) - _EARLY, _FRESH)

    async def _request(
        self,
        url: str,
        params: Params = None,
        *,
        limit: int = _MAX_JSON,
        payload: dict[str, Any] | None = None,
    ) -> Reply:
        """One authenticated GET, or a POST of a JSON body, renewing the token once if InPlace refuses it.

        Requests are retried after a transient failure, so a POST must set a state,
        not add to it.
        """
        if urlsplit(url).hostname not in _API_HOSTS or not url.startswith("https://"):
            raise InPlaceError("Only InPlace's own services can be requested.")
        # A list keeps repeated names, as InPlace's multi-value filters need.
        query = httpx.QueryParams(tuple(params) if isinstance(params, list) else params)
        if self._http is None:
            self._http = httpx.AsyncClient(follow_redirects=False)
        renewed = False
        attempts = 0
        while True:
            if self._token is None or time.monotonic() >= self._renew_at:
                await self._refresh(self._token)
            token = self._token
            assert token is not None
            try:
                async with self._http.stream(
                    "GET" if payload is None else "POST",
                    url,
                    params=query,
                    json=payload,
                    headers={
                        "Authorization": "Bearer " + token,
                        "Accept": "application/json, */*",
                    },
                    timeout=request_timeout(60),
                ) as response:
                    status = response.status_code
                    if status == 204:
                        return Reply(None, response.headers)
                    if status == 200:
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body += chunk
                            if len(body) > limit:
                                raise InPlaceError(
                                    "The response is larger than this tool reads."
                                )
                        return Reply(bytes(body), response.headers)
                    retry_after = response.headers.get("retry-after")
            except httpx.RequestError:
                raise InPlaceError("InPlace could not be reached.") from None
            if status == 401:
                if renewed or time.monotonic() - self._fetched < _FRESH:
                    raise InPlaceError(_SIGN_IN)
                renewed = True
                await self._refresh(token)
                continue
            if status == 403:
                raise InPlaceError(
                    "InPlace refused this request. The item may not exist or may not be open to your account."
                )
            if status == 404:
                raise InPlaceError("InPlace has no such item.")
            if status in (429, 500, 502, 503, 504) and attempts < 2:
                attempts += 1
                await asyncio.sleep(
                    min(retry_after_seconds(retry_after, 1.0 * attempts), 10.0)
                )
                continue
            raise InPlaceError(f"InPlace answered with status {status}.")

    async def _json(self, url: str, params: Params = None) -> Any:
        """The decoded JSON of a GET, or None when InPlace had nothing to send."""
        reply = await self._request(url, params)
        if reply.body is None:
            return None
        try:
            return json.loads(reply.body)
        except ValueError:
            raise InPlaceError("InPlace returned an unexpected response.") from None

    async def _post_json(self, url: str, body: dict[str, Any]) -> Any:
        reply = await self._request(url, payload=body)
        try:
            return json.loads(reply.body) if reply.body else None
        except ValueError:
            raise InPlaceError("InPlace returned an unexpected response.") from None

    async def _cached(
        self, key: Any, ttl: float, make: Callable[[], Awaitable[Any]]
    ) -> Any:
        stored = self._cache.get(key)
        if stored is not None and time.monotonic() - stored[0] < ttl:
            return stored[1]
        value = await make()
        self._cache[key] = (time.monotonic(), value)
        return value
