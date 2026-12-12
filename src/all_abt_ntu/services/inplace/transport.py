"""Authenticated access to NTU InPlace's student APIs."""

from __future__ import annotations

import asyncio
import base64
import json
import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx

from all_abt_ntu.shared.errors import OperationError
from all_abt_ntu.shared.http import (
    TRANSIENT_STATUS,
    NoCookies,
    allowed_https_url,
    remaining_time,
    request_timeout,
    retry_after_seconds,
)
from all_abt_ntu.shared.microsoft.account import AccountBoundClient
from all_abt_ntu.shared.microsoft.login import AccountChoice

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
        expiry = float(data["exp"])
        return expiry - time.time() if math.isfinite(expiry) else _LIFETIME
    except (IndexError, KeyError, TypeError, ValueError, OverflowError):
        return _LIFETIME


@dataclass(frozen=True)
class Reply:
    body: bytes | None
    headers: httpx.Headers


class InPlaceAPI(AccountBoundClient):
    def __init__(self, session: "OutlookSession") -> None:
        super().__init__(session, InPlaceError)
        self._http: httpx.AsyncClient | None = None
        self._token: str | None = None
        self._renew_at = 0.0
        self._fetched = 0.0
        self._refresh_lock = asyncio.Lock()

    async def close(self) -> None:
        client, self._http = self._http, None
        self._clear_account()
        if client is not None:
            await client.aclose()

    def _clear_account(self) -> None:
        super()._clear_account()
        self._token = None

    async def _refresh(self, revision: str, stale: str | None) -> None:
        async with self._refresh_lock:
            self._check_account(revision)
            if self._token is not stale and time.monotonic() < self._renew_at:
                return
            try:
                token = await self._session.site_bearer(
                    ENTRY,
                    hosts=_SITE_HOSTS,
                    api_hosts=_API_HOSTS,
                    choice=_CHOICE,
                    expected_revision=revision,
                )
            except OperationError as error:
                raise InPlaceError(str(error)) from None
            self._check_account(revision)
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
        expected_revision: str | None = None,
    ) -> Reply:
        """One authenticated GET, or a POST of a JSON body, renewing the token once if InPlace refuses it.

        Requests are retried after a transient failure, so a POST must set a state,
        not add to it.
        """
        if not allowed_https_url(url, _API_HOSTS):
            raise InPlaceError("Only InPlace's own services can be requested.")
        revision = await self._account_revision()
        if expected_revision is not None:
            self._check_account(expected_revision)
        # A list keeps repeated names, as InPlace's multi-value filters need.
        query = httpx.QueryParams(tuple(params) if isinstance(params, list) else params)
        if self._http is None:
            self._http = httpx.AsyncClient(follow_redirects=False)
            self._http.cookies.jar.set_policy(NoCookies())
        client = self._http
        renewed = False
        attempts = 0
        while True:
            self._check_account(revision)
            if self._token is None or time.monotonic() >= self._renew_at:
                await self._refresh(revision, self._token)
            token, fetched = self._token, self._fetched
            assert token is not None
            try:
                async with client.stream(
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
                        self._check_account(revision)
                        return Reply(None, response.headers)
                    if status == 200:
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            remaining_time()
                            if len(body) + len(chunk) > limit:
                                raise InPlaceError(
                                    "The response is larger than this tool reads."
                                )
                            body.extend(chunk)
                        self._check_account(revision)
                        return Reply(bytes(body), response.headers)
                    retry_after = response.headers.get("retry-after")
            except httpx.RequestError:
                raise InPlaceError("InPlace could not be reached.") from None
            if status == 401:
                if renewed or time.monotonic() - fetched < _FRESH:
                    raise InPlaceError(_SIGN_IN)
                renewed = True
                await self._refresh(revision, token)
                continue
            if status == 403:
                raise InPlaceError(
                    "InPlace refused this request. The item may not exist or may not be open to your account."
                )
            if status == 404:
                raise InPlaceError("InPlace has no such item.")
            if status in TRANSIENT_STATUS and attempts < 2:
                attempts += 1
                delay = retry_after_seconds(retry_after, float(attempts))
                remaining = remaining_time()
                if delay <= 10 and (remaining is None or delay < remaining):
                    await asyncio.sleep(delay)
                    continue
            raise InPlaceError(f"InPlace answered with status {status}.")

    async def _json(
        self, url: str, params: Params = None, *, payload: dict[str, Any] | None = None
    ) -> Any:
        reply = await self._request(url, params, payload=payload)
        if reply.body is None:
            return None
        try:
            return json.loads(reply.body)
        except ValueError:
            raise InPlaceError("InPlace returned an unexpected response.") from None
