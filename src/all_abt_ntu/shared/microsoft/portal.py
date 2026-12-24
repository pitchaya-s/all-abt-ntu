"""Service browsers that are signed in by the shared Microsoft session."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Any

from ..browser import PinnedBrowser
from ..credentials import CredentialError, Credentials, read_credentials
from ..errors import OperationError
from .login import _https_host

if TYPE_CHECKING:
    from all_abt_ntu.services.outlook.browser.session import OutlookSession

    from ..chromium import Chromium

_LOAD_SECONDS = 20.0


class MicrosoftPortal(PinnedBrowser):
    """An isolated service browser for a site that signs in through Microsoft.

    The Microsoft browser completes the site's sign-in, and only the cookies that
    the site itself receives are copied here. The password is never entered on the
    site's behalf, and Microsoft's own cookies stay in the Microsoft browser.
    """

    _name: str
    _error: type[OperationError]
    # The site's own hosts, and any it passes through on the way back from Microsoft.
    _hosts: frozenset[str]
    # A JavaScript function of the requested path: whether the site is signed in there.
    _ready: str

    def __init__(
        self, microsoft: OutlookSession, browser_owner: Chromium | None = None
    ) -> None:
        super().__init__(browser_owner)
        self._microsoft = microsoft
        self._revision: str | None = None

    def _credentials(self) -> Credentials:
        """The saved account, once its Microsoft sign-in can be used."""
        try:
            credentials = read_credentials()
            credentials.require_login()
        except CredentialError as error:
            self._dispose()
            raise self._error(str(error)) from None
        if self._revision != credentials.revision:
            self._dispose()
            self._revision = credentials.revision
        problem = self._microsoft.sign_in_problem(credentials.revision)
        if problem is not None:
            self._dispose()
            raise self._error(problem)
        return credentials

    def _sign_in(self, url: str) -> None:
        from playwright.async_api import Error as BrowserError

        path = _path(url)

        async def ready(page: Any) -> bool:
            try:
                return await page.evaluate(self._ready, path) is True
            except BrowserError:
                # The page is being replaced by the next step of the sign-in.
                return False

        try:
            cookies = asyncio.run(
                self._microsoft.site_session(
                    url,
                    hosts=self._hosts,
                    ready=ready,
                    expected_revision=self._revision,
                )
            )
        except OperationError as error:
            raise self._error(str(error)) from None
        self._open(revision=self._revision)
        self._context.add_cookies(cookies)

    def _arrived(self, url: str) -> bool:
        """Wait for the signed-in page, or for the site to ask for a sign-in."""
        from playwright.sync_api import Error as BrowserError

        path = _path(url)
        deadline = time.monotonic() + _LOAD_SECONDS
        while time.monotonic() < deadline:
            if _https_host(self._page.url) not in self._hosts:
                return False
            try:
                if self._page.evaluate(self._ready, path) is True:
                    return True
            except BrowserError:
                # A redirect replaced the page while it was read.
                pass
            self._page.wait_for_timeout(200)
        raise self._error(f"{self._name} did not finish loading; retry later.")

    def _visit(self, url: str) -> None:
        """Open a page of the site, signing in through Microsoft if it asks."""
        # A new context has no session yet, so asking the site first would only
        # cost a redirect to Microsoft.
        for sign_in in (True,) if self._context is None else (False, True):
            if sign_in:
                self._sign_in(url)
            self._pace()
            response = self._page.goto(
                url, wait_until="domcontentloaded", timeout=30000
            )
            if response is not None and response.status >= 400:
                raise self._error(
                    f"{self._name} returned HTTP {response.status}; retry later."
                )
            if self._arrived(url):
                return
        raise self._error(
            f"{self._name} did not accept the Microsoft sign-in; retry later."
        )


def _path(url: str) -> str:
    return "/" + url.split("://", 1)[1].partition("/")[2].partition("?")[0]
