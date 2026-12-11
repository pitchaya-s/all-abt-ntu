"""Bounded, authenticated reads from a scoped site in NTU SharePoint."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from httpx import AsyncClient, Cookies, RequestError

from ..errors import OperationError
from ..http import (
    TRANSIENT_STATUS,
    allowed_https_url,
    request_timeout,
    retry_after_seconds,
)
from .login import SIGN_IN_HINT

if TYPE_CHECKING:
    from playwright.async_api import Page

    from all_abt_ntu.services.outlook.browser.session import OutlookSession

HOST = "entuedu.sharepoint.com"
MAX_FILE_BYTES = 50_000_000
SKIP_TOKEN = re.compile(r"[A-Za-z0-9=&_.:%+\-]{1,400}")
_MAX_JSON_BYTES = 8_000_000
_COOKIES = ("FedAuth", "rtFa")
_JSON = {"Accept": "application/json;odata=nometadata"}
# A refusal just after sign-in is an access decision, not a stale cookie.
_FRESH = 30.0


def odata_path(path: str) -> str:
    """Encode a decoded server-relative path for a quoted REST function argument."""
    return quote(path.replace("'", "''"), safe="/()-_.~!,")


def next_skip_token(link: object) -> str | None:
    """Read the cursor without following a URL supplied by SharePoint."""
    if not isinstance(link, str):
        return None
    try:
        token = parse_qs(urlsplit(link).query).get("$skiptoken", [None])[0]
    except ValueError:
        return None
    return token if token and SKIP_TOKEN.fullmatch(token) else None


class SharePointTransport:
    def __init__(
        self,
        session: OutlookSession,
        *,
        site_path: str,
        name: str,
        error: type[OperationError],
        entry_path: str | None = None,
    ) -> None:
        self._session = session
        self._root = site_path.lower()
        self._entry_url = f"https://{HOST}{quote(entry_path or site_path)}"
        self._name = name
        self._error = error
        self._http: AsyncClient | None = None
        self._fetched = 0.0
        self._refresh_lock = asyncio.Lock()

    def _in_site(self, path: str) -> bool:
        path = path.lower()
        return path == self._root or path.startswith(self._root + "/")

    async def _signed_in(self, page: Page) -> bool:
        parts = urlsplit(page.url)
        return (
            parts.hostname == HOST
            and self._in_site(parts.path)
            and "/_layouts/15/authenticate" not in parts.path.lower()
        )

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _refresh(self, stale: AsyncClient | None) -> None:
        async with self._refresh_lock:
            if self._http is not stale:
                return
            try:
                found = await self._session.site_cookies(
                    self._entry_url, hosts={HOST}, ready=self._signed_in, names=_COOKIES
                )
            except OperationError as error:
                raise self._error(str(error)) from None
            jar = Cookies()
            for name in _COOKIES:
                jar.set(name, found[name], domain=HOST)
            await self.close()
            self._http = AsyncClient(cookies=jar, headers=_JSON, follow_redirects=False)
            self._fetched = time.monotonic()

    @staticmethod
    def _api_url(web: str, tail: str) -> str:
        return f"https://{HOST}{quote(web, safe='/()-_.~!,')}/_api/{tail}"

    async def _get(
        self,
        url: str,
        params: dict[str, str] | None = None,
        *,
        limit: int = _MAX_JSON_BYTES,
    ) -> bytes:
        """Read one REST response, renewing cookies once if they have expired."""
        if not allowed_https_url(url, {HOST}):
            raise self._error(f"Only the {self._name} can be requested.")
        web, marker, _ = unquote(urlsplit(url).path).partition("/_api/")
        if (
            not marker
            or not self._in_site(web)
            or "\\" in web
            or any(part in (".", "..") for part in web.split("/"))
        ):
            raise self._error(f"Only the {self._name} can be requested.")

        renewed = False
        attempts = 0
        while True:
            if self._http is None:
                await self._refresh(None)
            client = self._http
            assert client is not None
            try:
                async with client.stream(
                    "GET", url, params=params, timeout=request_timeout(30)
                ) as response:
                    status = response.status_code
                    if status == 200:
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body += chunk
                            if len(body) > limit:
                                raise self._error(
                                    "The response is larger than this tool reads."
                                )
                        return bytes(body)
                    retry_after = response.headers.get("retry-after")
            except RequestError:
                raise self._error(f"The {self._name} could not be reached.") from None
            if status in (401, 403) or 300 <= status < 400:
                if renewed or time.monotonic() - self._fetched < _FRESH:
                    if status in (401, 403):
                        raise self._error(
                            f"The {self._name} refused this request. The site or item may be restricted to other accounts."
                        )
                    raise self._error(
                        f"The {self._name} needs a Microsoft sign-in. {SIGN_IN_HINT}"
                    )
                renewed = True
                await self._refresh(client)
                continue
            if status == 404:
                raise self._error(
                    f"The {self._name} has no such site, list, page or file."
                )
            if status in TRANSIENT_STATUS and attempts < 2:
                attempts += 1
                await asyncio.sleep(
                    min(retry_after_seconds(retry_after, 1.0 * attempts), 10.0)
                )
                continue
            raise self._error(f"The {self._name} answered with status {status}.")

    async def _json(
        self, web: str, tail: str, params: dict[str, str] | None = None
    ) -> Any:
        body = await self._get(self._api_url(web, tail), params)
        try:
            return json.loads(body)
        except ValueError:
            raise self._error(
                f"The {self._name} returned an unexpected response."
            ) from None
