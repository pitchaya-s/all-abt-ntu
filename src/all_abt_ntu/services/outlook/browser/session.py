"""Keep an Outlook browser session for one local CLI or MCP application."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Collection
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass, field
import logging
import re
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from all_abt_ntu.shared.browser import IdleRelease
from all_abt_ntu.shared.chromium import Chromium, browser_operations
from all_abt_ntu.shared.credentials import (
    CredentialError,
    Credentials,
    read_credentials,
)
from all_abt_ntu.shared.errors import OperationError, describe_failure
from all_abt_ntu.shared.microsoft.login import (
    APPROVAL_NEXT_STEP,
    AUTHENTICATOR_APPROVAL,
    SIGN_IN_HINT,
    AccountChoice,
    MicrosoftAuthStatus,
    MicrosoftInteractionRequired,
    MicrosoftLoginError,
    _https_host,
    approval_prompt,
    microsoft_browser,
    sign_in,
)
from all_abt_ntu.shared.microsoft.profile import (
    MicrosoftProfile,
    MicrosoftProfileError,
    forget_saved_profiles,
)

from ..models import InboxSnapshot, OutlookArea, OutlookEventPreview

if TYPE_CHECKING:
    from playwright.async_api import Page, Request


_ENTRY_URL = "https://outlook.office.com/mail/"
_OUTLOOK_HOSTS = {"outlook.office.com", "outlook.cloud.microsoft"}
# The number can render a moment after the approval text, so an approval
# without one is reported only after this many seconds.
_NUMBER_GRACE = 3.0
# How long starting a sign-in waits for the approval prompt or the result.
_START_WAIT = 20.0


class OutlookError(OperationError):
    """A safe error from the Outlook browser session or mailbox."""


async def _mailbox_open(page: Page) -> bool:
    return (
        urlsplit(page.url).path.startswith("/mail/")
        and await page.get_by_role(
            "button", name=re.compile(r"^New (?:mail|message|email)$", re.I)
        ).first.is_visible()
    )


async def verify_login(credentials: Credentials) -> None:
    """Attempt Outlook sign-in and stop at the first interactive challenge."""
    credentials.require_login()
    async with microsoft_browser(headless=True) as context:
        await sign_in(
            await context.new_page(),
            credentials,
            entry_url=_ENTRY_URL,
            service_hosts=_OUTLOOK_HOSTS,
            signed_in=_mailbox_open,
        )


@dataclass
class OutlookBrowser:
    page: Page
    active_area: OutlookArea | None = None
    event_draft: tuple[Page, OutlookEventPreview] | None = None
    # The folder or search each listed message came from, newest last.
    listed: dict[str, tuple[str, str]] = field(default_factory=dict)
    # When each message was last moved. Its new folder lists it a moment later.
    moved: dict[str, float] = field(default_factory=dict)

    def remember(
        self, snapshot: InboxSnapshot, origin: tuple[str, str]
    ) -> InboxSnapshot:
        """Record which list returned each message, so its row can be found again."""
        for message in snapshot.messages:
            if message.message_id:
                self.listed.pop(message.message_id, None)
                self.listed[message.message_id] = origin
        while len(self.listed) > 2000:
            del self.listed[next(iter(self.listed))]
        return snapshot

    async def discard_event(self) -> None:
        if self.event_draft is not None:
            editor, _ = self.event_draft
            self.event_draft = None
            await editor.close()

    async def has_open_editor(self) -> bool:
        """Whether closing the browser would discard unsent or unsaved work."""
        if self.event_draft is not None:
            return True
        from playwright.async_api import Error as BrowserError

        from .controls import named

        try:
            return await named(self.page, "Send", "button").count() > 0
        except BrowserError:
            return False


@browser_operations
class OutlookSession:
    def __init__(self, browser_owner: Chromium | None = None) -> None:
        self.browser_owner = browser_owner
        self._lock = asyncio.Lock()
        self._browser = AsyncExitStack()
        self._workspace: OutlookBrowser | None = None
        self._listed: dict[str, tuple[str, str]] = {}
        self._login: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._revision: str | None = None
        self._profile: MicrosoftProfile | None = None
        self._status = MicrosoftAuthStatus(state="signed_out")
        self._approval_seen: float | None = None
        self._closed = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._idle = IdleRelease(self._schedule_idle_release)

    def _schedule_idle_release(self) -> None:
        # Runs on a timer thread; the browser belongs to the event loop.
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(
                lambda: asyncio.ensure_future(self._release_idle())
            )

    async def _release_idle(self) -> None:
        async with self._lock:
            # Only a remembered sign-in resumes without the person approving again.
            if (
                self._closed
                or not self._idle.expired()
                or self._status.state != "signed_in"
                or self._profile is None
            ):
                return
            if self._workspace is not None and await self._workspace.has_open_editor():
                # A message or event is still being written; look again later.
                self._idle.touch()
                return
            await self._close_browser()
            self._status = MicrosoftAuthStatus(state="signed_out")

    async def _close_browser(self) -> None:
        self._workspace = None
        self._profile = None
        with suppress(MicrosoftLoginError, MicrosoftProfileError):
            await self._browser.aclose()

    async def _reset(self) -> None:
        if self._login is not None:
            self._login.cancel()
            await asyncio.gather(self._login, return_exceptions=True)
            self._login = None
        await self._close_browser()
        self._listed.clear()
        self._revision = None
        self._status = MicrosoftAuthStatus(state="signed_out")

    @property
    def signed_in(self) -> bool:
        """Whether the session was signed in when it was last used."""
        return self._status.state == "signed_in"

    async def _credentials(self) -> Credentials:
        if self._closed:
            raise OutlookError("The Outlook session is closed.")
        try:
            credentials = await asyncio.to_thread(read_credentials)
            credentials.require_login()
        except CredentialError as error:
            await self._reset()
            raise OutlookError(str(error)) from None
        if self._revision is not None and credentials.revision != self._revision:
            await self._reset()
        if self._status.state == "signed_in" and (
            self._workspace is None
            or self._workspace.page.is_closed()
            or _https_host(self._workspace.page.url) not in _OUTLOOK_HOSTS
        ):
            # The sign-in ran out or the page was lost. The account is the same,
            # so the messages it listed are still found where they were.
            listed = dict(self._listed)
            await self._reset()
            self._listed.update(listed)
        return credentials

    async def account_revision(self) -> str:
        """Check the saved account before a service reuses its own HTTP state."""
        async with self._lock:
            credentials = await self._credentials()
            problem = self.sign_in_problem(credentials.revision)
            if problem is not None:
                raise OutlookError(problem)
            return credentials.revision

    def sign_in_problem(self, revision: str) -> str | None:
        """Why services cannot use this account's Microsoft sign-in, if they cannot."""
        if self.signed_in or MicrosoftProfile(revision).remembered():
            return None
        return (
            self._status.error
            or self._status.prompt
            or f"Microsoft sign-in is required. {SIGN_IN_HINT}"
        )

    def _challenge(self, method: str, number: str | None) -> None:
        if method != AUTHENTICATOR_APPROVAL:
            raise MicrosoftInteractionRequired(
                f"{method} requires browser interaction.", method=method
            )
        if number is None:
            if self._status.approval_number is not None:
                return
            if self._approval_seen is None:
                self._approval_seen = time.monotonic()
            if time.monotonic() - self._approval_seen < _NUMBER_GRACE:
                return
        self._status = MicrosoftAuthStatus(
            state="approval_required",
            method=method,
            approval_number=number,
            prompt=approval_prompt(number),
            next_step=APPROVAL_NEXT_STEP,
        )
        self._ready.set()

    async def _connect(
        self,
        credentials: Credentials,
        *,
        remember: bool = False,
        resume_only: bool = False,
    ) -> None:
        try:
            profile = MicrosoftProfile(credentials.revision)
            self._profile = profile if remember or profile.remembered() else None
            context = await self._browser.enter_async_context(
                microsoft_browser(headless=True, profile=self._profile)
                if self._profile is not None
                else microsoft_browser(headless=True)
            )
            page = await context.new_page()
            await sign_in(
                page,
                credentials,
                entry_url=_ENTRY_URL,
                service_hosts=_OUTLOOK_HOSTS,
                signed_in=_mailbox_open,
                allow_interaction=not resume_only,
                on_challenge=self._challenge,
                remember=self._profile is not None,
                resume_only=resume_only,
            )
            if self._profile is not None:
                self._profile.mark_remembered()
            # Message origins outlive a browser that was closed while idle.
            self._workspace = OutlookBrowser(page, listed=self._listed)
            self._status = MicrosoftAuthStatus(
                state="signed_in", remembered=self._profile is not None
            )
            self._loop = asyncio.get_running_loop()
            self._idle.touch()
        except Exception as error:
            if not isinstance(error, (MicrosoftLoginError, MicrosoftProfileError)):
                logging.getLogger(__name__).warning(
                    "Outlook sign-in failed with %s", describe_failure(error)
                )
            await self._close_browser()
            self._status = MicrosoftAuthStatus(
                state="signed_out",
                method=(
                    error.method
                    if isinstance(error, MicrosoftInteractionRequired)
                    else None
                ),
                error=(
                    str(error)
                    if isinstance(error, (MicrosoftLoginError, MicrosoftProfileError))
                    else "Microsoft sign-in failed."
                ),
            )
        finally:
            self._ready.set()

    async def start_login(self, remember: bool = False) -> MicrosoftAuthStatus:
        """Start Microsoft sign-in through Outlook for this browser session."""
        async with self._lock:
            credentials = await self._credentials()
            if self._status.state == "signed_in" and remember and self._profile is None:
                await self._reset()
            if self._status.state in ("signed_in", "approval_required"):
                return self._status
            if self._login is None or self._login.done():
                self._ready = asyncio.Event()
                self._revision = credentials.revision
                self._status = MicrosoftAuthStatus(state="signing_in")
                self._approval_seen = None
                self._login = asyncio.create_task(
                    self._connect(credentials, remember=remember)
                )
            ready = self._ready
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(ready.wait(), timeout=_START_WAIT)
        return await self.auth_status()

    async def auth_status(self) -> MicrosoftAuthStatus:
        """Check the current Outlook sign-in and any pending approval."""
        async with self._lock:
            try:
                credentials = await self._credentials()
            except OutlookError as error:
                return MicrosoftAuthStatus(state="signed_out", error=str(error))
            return self._status.model_copy(
                update={
                    "remembered": MicrosoftProfile(credentials.revision).remembered()
                }
            )

    async def wait_for_login(self) -> None:
        if self._login is not None:
            await asyncio.shield(self._login)

    async def wait_for_progress(self, timeout: float) -> None:
        """Wait for a running sign-in to ask for approval, or to finish once it has."""
        login = self._login
        if login is None or login.done():
            return
        if self._status.state == "signing_in":
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._ready.wait(), timeout)
        else:
            await asyncio.wait({login}, timeout=timeout)

    async def discard_prepared_event(self) -> None:
        """Close any unsaved calendar editor owned by this browser."""
        async with self._lock:
            if self._workspace is not None:
                await self._workspace.discard_event()

    @asynccontextmanager
    async def operation(self) -> AsyncIterator[OutlookBrowser]:
        """Hold the authenticated browser for one Outlook operation."""
        async with self._authenticated() as (workspace, _):
            yield workspace

    @asynccontextmanager
    async def _authenticated(
        self, expected_revision: str | None = None
    ) -> AsyncIterator[tuple[OutlookBrowser, Credentials]]:
        async with self._lock:
            credentials = await self._credentials()
            if (
                expected_revision is not None
                and credentials.revision != expected_revision
            ):
                raise OutlookError(
                    "The saved NTU account changed during sign-in. Try again."
                )
            if (
                self._status.state == "signed_out"
                and MicrosoftProfile(credentials.revision).remembered()
            ):
                self._revision = credentials.revision
                await self._connect(credentials, resume_only=True)
            if self._status.state != "signed_in" or self._workspace is None:
                raise OutlookError(
                    self._status.error
                    or self._status.prompt
                    or f"Outlook requires sign-in. {SIGN_IN_HINT}"
                )
            self._loop = asyncio.get_running_loop()
            self._idle.touch()
            yield self._workspace, credentials

    @asynccontextmanager
    async def _site_page(
        self,
        entry_url: str,
        *,
        hosts: Collection[str],
        ready: Callable[[Page], Awaitable[bool]],
        choice: AccountChoice | None = None,
        prepare: Callable[[Page], None] | None = None,
        expected_revision: str | None = None,
    ) -> AsyncIterator[Page]:
        """Sign another Microsoft-backed site in, in a new page of this browser.

        The page reuses this browser's sign-in, so the profile stays owned by one
        browser, and it is closed when the caller is done with it.
        """
        async with self._authenticated(expected_revision) as (browser, credentials):
            page = await browser.page.context.new_page()
            try:
                if prepare is not None:
                    prepare(page)
                await sign_in(
                    page,
                    credentials,
                    entry_url=entry_url,
                    service_hosts=hosts,
                    signed_in=ready,
                    resume_only=True,
                    remember=self._profile is not None,
                    choice=choice,
                )
                yield page
            finally:
                await page.close()

    async def site_session(
        self,
        entry_url: str,
        *,
        hosts: Collection[str],
        ready: Callable[[Page], Awaitable[bool]],
        expected_revision: str | None = None,
    ) -> list[dict[str, Any]]:
        """Sign another Microsoft-backed site in and return the cookies its address receives, for a browser of its own. Cookies of Microsoft and of other sites stay here."""
        async with self._site_page(
            entry_url, hosts=hosts, ready=ready, expected_revision=expected_revision
        ) as page:
            context = page.context
            cookies = [dict(cookie) for cookie in await context.cookies(entry_url)]
            # LibAuth, which LibFacilities passes through, counts sign-ins in a cookie
            # and refuses a sixth in five minutes even though the others succeeded.
            # This sign-in is finished, so the saved profile need not keep its cookies.
            for host in set(hosts) - {_https_host(entry_url)}:
                await context.clear_cookies(domain=host)
            return cookies

    async def site_cookies(
        self,
        entry_url: str,
        *,
        hosts: Collection[str],
        ready: Callable[[Page], Awaitable[bool]],
        names: Collection[str],
        expected_revision: str | None = None,
    ) -> dict[str, str]:
        """Sign another Microsoft-backed site in and return its named cookies; no other cookie leaves the browser."""
        async with self._site_page(
            entry_url, hosts=hosts, ready=ready, expected_revision=expected_revision
        ) as page:
            cookies = await page.context.cookies(entry_url)
        found = {
            c["name"]: c["value"] for c in cookies if c["name"] in names and c["value"]
        }
        if len(found) < len(names):
            raise OutlookError("The site did not complete its Microsoft sign-in.")
        return found

    async def site_bearer(
        self,
        entry_url: str,
        *,
        hosts: Collection[str],
        api_hosts: Collection[str],
        choice: AccountChoice | None = None,
        expected_revision: str | None = None,
    ) -> str:
        """Sign another Microsoft-backed site in and return the bearer token its page sends to its APIs.

        The site is signed in once its page has sent the token to one of the API
        hosts. Only that header value leaves the browser.
        """
        found: list[str] = []

        def seen(request: Request) -> None:
            value = request.headers.get("authorization", "")
            token = value.removeprefix("Bearer ").strip()
            if (
                not found
                and value.startswith("Bearer ")
                and token
                and _https_host(request.url) in api_hosts
            ):
                found.append(token)

        async def ready(_: Page) -> bool:
            return bool(found)

        def prepare(page: Page) -> None:
            page.on("request", seen)

        async with self._site_page(
            entry_url,
            hosts=hosts,
            ready=ready,
            choice=choice,
            prepare=prepare,
            expected_revision=expected_revision,
        ):
            pass
        if not found:
            raise OutlookError("The site did not complete its Microsoft sign-in.")
        return found[0]

    async def forget_microsoft_login(self) -> MicrosoftAuthStatus:
        """Close Outlook and remove the saved Microsoft browser profiles."""
        async with self._lock:
            await self._reset()
            # Profiles of an earlier or deleted saved account go too. No saved
            # account can use them again, but they still hold its cookies.
            if self.browser_owner is not None:
                await self.browser_owner.forget_microsoft()
            else:
                forget_saved_profiles()
            return self._status

    async def close(self) -> None:
        self._idle.cancel()
        async with self._lock:
            self._closed = True
            await self._reset()
