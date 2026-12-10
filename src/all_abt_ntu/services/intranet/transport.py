"""Authenticated access to the Student Intranet's SharePoint REST and search APIs.

The intranet signs in through the same shared Microsoft browser as Outlook. That
browser is used only to obtain the site's two session cookies; every request after
that is a plain HTTPS call that carries them and goes to one host.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from all_abt_ntu.shared.http import request_timeout, retry_after_seconds

from . import parser, scope
from .models import IntranetError, IntranetSite

if TYPE_CHECKING:
    from playwright.async_api import Page

    from all_abt_ntu.services.outlook.browser.session import OutlookSession

_JSON = {"Accept": "application/json;odata=nometadata"}
_COOKIES = ("FedAuth", "rtFa")
_ENTRY = f"https://{scope.HOST}{scope.SITE_PATH}"
# Seconds after a sign-in during which a refusal is the answer, not a stale cookie.
_FRESH = 30.0
_MAX_JSON = 8_000_000
_MAX_FILE = 50_000_000
_SIGN_IN = "The Student Intranet needs a Microsoft sign-in. Start it with microsoft_auth_start over MCP, or run `ntu auth microsoft login` in a terminal."
_SELECT = "Title,Path,FileType,LastModifiedTime,SiteTitle,HitHighlightedSummary,Description,contentclass"


async def _signed_in(page: "Page") -> bool:
    parts = urlsplit(page.url)
    return (
        parts.hostname == scope.HOST
        and scope.within(parts.path)
        and "/_layouts/15/authenticate" not in parts.path.lower()
    )


class SharePoint:
    def __init__(self, session: "OutlookSession") -> None:
        self._session = session
        self._http: httpx.AsyncClient | None = None
        self._fetched = 0.0
        self._refresh_lock = asyncio.Lock()
        self._cache: dict[str, tuple[float, Any]] = {}

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    # ---- access -------------------------------------------------------------

    async def _refresh(self, stale: httpx.AsyncClient | None) -> None:
        async with self._refresh_lock:
            if self._http is not stale:
                return  # another call renewed the cookies while this one waited
            from all_abt_ntu.services.outlook.browser.session import OutlookError

            try:
                found = await self._session.site_cookies(
                    _ENTRY, hosts={scope.HOST}, ready=_signed_in, names=_COOKIES
                )
            except OutlookError as error:
                raise IntranetError(str(error)) from None
            jar = httpx.Cookies()
            for name, value in found.items():
                jar.set(name, value, domain=scope.HOST)
            await self.close()
            self._http = httpx.AsyncClient(
                cookies=jar, headers=_JSON, follow_redirects=False
            )
            self._fetched = time.monotonic()

    async def _get(
        self, url: str, params: dict[str, str] | None = None, *, limit: int = _MAX_JSON
    ) -> bytes:
        """One authenticated GET, renewing the cookies once if the site refuses them."""
        if urlsplit(url).hostname != scope.HOST or not url.startswith("https://"):
            raise IntranetError("Only the Student Intranet can be requested.")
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
                                raise IntranetError(
                                    "The response is larger than this tool reads."
                                )
                        return bytes(body)
                    retry_after = response.headers.get("retry-after")
            except httpx.RequestError:
                raise IntranetError(
                    "The Student Intranet could not be reached."
                ) from None
            if status in (401, 403) or 300 <= status < 400:
                recent = time.monotonic() - self._fetched < _FRESH
                if renewed or recent:
                    if status in (401, 403):
                        raise IntranetError(
                            "The Student Intranet refused this request. The site or item may be restricted to other accounts."
                        )
                    raise IntranetError(_SIGN_IN)
                renewed = True
                await self._refresh(client)
                continue
            if status == 404:
                raise IntranetError(
                    "The Student Intranet has no such site, list, page or file."
                )
            if status in (429, 500, 502, 503, 504) and attempts < 2:
                attempts += 1
                await asyncio.sleep(
                    min(retry_after_seconds(retry_after, 1.0 * attempts), 10.0)
                )
                continue
            raise IntranetError(f"The Student Intranet answered with status {status}.")

    async def _json(
        self, web: str, tail: str, params: dict[str, str] | None = None
    ) -> Any:
        body = await self._get(
            f"https://{scope.HOST}{scope.literal_web(web)}/_api/{tail}", params
        )
        try:
            return json.loads(body)
        except ValueError:
            raise IntranetError(
                "The Student Intranet returned an unexpected response."
            ) from None

    async def _cached(
        self, key: str, ttl: float, make: Callable[[], Awaitable[Any]]
    ) -> Any:
        stored = self._cache.get(key)
        if stored is not None and time.monotonic() - stored[0] < ttl:
            return stored[1]
        value = await make()
        self._cache[key] = (time.monotonic(), value)
        return value

    async def _search(
        self,
        text: str,
        *,
        start: int = 0,
        limit: int = 10,
        refiners: str | None = None,
        properties: str = _SELECT,
    ) -> dict:
        params = {
            "querytext": "'" + scope.odata_string(text) + "'",
            "startrow": str(start),
            "rowlimit": str(limit),
            "selectproperties": "'" + properties + "'",
            "trimduplicates": "false",
            "summarylength": "300",
        }
        if refiners:
            params["refiners"] = "'" + refiners + "'"
        return await self._json(scope.SITE_PATH, "search/query", params)

    @staticmethod
    def _within(path: str) -> str:
        return f'path:"https://{scope.HOST}{path}"'

    async def _sites(self) -> list[IntranetSite]:
        async def load() -> list[IntranetSite]:
            sites: dict[str, IntranetSite] = {}
            for start in range(0, 500, 100):
                text = f"contentclass:STS_Web {self._within(scope.SITE_PATH)}"
                data = await self._search(
                    text, start=start, limit=100, properties="Title,Path"
                )
                rows, total = parser.search_table(data)
                for row in rows:
                    site = parser.site_of(row)
                    if (
                        site is not None
                        and site.path.lower() != scope.SITE_PATH.lower()
                    ):
                        sites[site.path.lower()] = site
                if start + len(rows) >= total or not rows:
                    break
            return sorted(sites.values(), key=lambda site: site.path.lower())

        return await self._cached("sites", 3600, load)

    async def _web_of(self, path: str) -> str:
        """The site that owns a path. A subsite answers for its own pages, files and lists."""
        owner = scope.SITE_PATH
        for site in await self._sites():
            lower = site.path.lower()
            if path.lower().startswith(lower + "/") and len(site.path) > len(owner):
                owner = site.path
        return owner
