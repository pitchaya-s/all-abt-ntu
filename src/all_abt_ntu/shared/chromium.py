"""One lazy Playwright owner per application, with isolated context lifetimes."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack, ExitStack, asynccontextmanager, suppress
from contextvars import ContextVar
from functools import partial, wraps
import inspect
from threading import Lock
from typing import Any

from anyio import CancelScope
from anyio.from_thread import BlockingPortal, start_blocking_portal

from .microsoft.profile import (
    MicrosoftProfile,
    MicrosoftProfileError,
    forget_saved_profiles,
)
from .settings import setting_value

CHROMIUM_HINT = (
    "Run `ntu cli setup` in a terminal to install it. If your MCP client starts the "
    "server with uvx, use `uvx --python '>=3.10,<3.15' "
    "--from 'all-abt-ntu[cli,personal]@latest' ntu cli setup`."
)


def chromium_missing(error: BaseException) -> bool:
    """Whether Playwright has no browser, as after an upgrade that needs a newer build."""
    return "Executable doesn't exist at" in str(error)


_current: ContextVar[Chromium | None] = ContextVar("chromium", default=None)


class Chromium:
    """Keep all Playwright objects on one loop, even for synchronous callers."""

    def __init__(self, *, headless: bool | None = None):
        self._guard = Lock()
        self._threads = ExitStack()
        self._portal: BlockingPortal | None = None
        self._closed = False
        self._lock = asyncio.Lock()
        self._resources = AsyncExitStack()
        self._browser: Any = None
        self._persistent: Any = None
        self._profile: MicrosoftProfile | None = None
        self._revoked = False
        self._contexts: list[Any] = []
        # Visibility is a Chromium launch option shared by every context.
        self._headless = (
            headless
            if headless is not None
            else all(
                setting_value(name, "true").lower() != "false"
                for name in ("CAREERAXIS_HEADLESS", "NTULEARN_HEADLESS")
            )
        )

    def _worker(self) -> BlockingPortal:
        with self._guard:
            if self._closed:
                raise RuntimeError("The application browser is closed.")
            if self._portal is None:
                self._portal = self._threads.enter_context(start_blocking_portal())
            return self._portal

    async def run(self, function, *args, **kwargs):
        """Dispatch a whole async workflow so callbacks and pages share a loop."""
        if _current.get() is self:
            return await function(*args, **kwargs)

        async def invoke():
            token = _current.set(self)
            try:
                return await function(*args, **kwargs)
            finally:
                _current.reset(token)

        return await asyncio.wrap_future(self._worker().start_task_soon(invoke))

    async def _stop(self):
        self._browser = self._persistent = self._profile = None
        self._contexts.clear()
        try:
            await self._resources.aclose()
        finally:
            self._revoked = False

    def _after_profile_close(self, profile):
        if self._revoked:
            profile.erase_while_owned()

    async def _start(self, profile, *, remembered_only=False):
        from playwright.async_api import async_playwright

        async with AsyncExitStack() as resources:
            if profile is not None:
                resources.enter_context(profile.own())
                if remembered_only and not profile.remembered():
                    return
                self._revoked = False
                resources.callback(self._after_profile_close, profile)
            playwright = await resources.enter_async_context(async_playwright())
            if profile is not None:
                profile.prepare()
                persistent = await playwright.chromium.launch_persistent_context(
                    user_data_dir=profile.directory,
                    headless=self._headless,
                    locale="en-US",
                    ignore_default_args=[
                        "--password-store=basic",
                        "--use-mock-keychain",
                    ],
                )
                resources.push_async_callback(persistent.close)
                browser = persistent.browser
                if browser is None:
                    raise MicrosoftProfileError(
                        "Could not share the Microsoft browser."
                    )
                self._persistent = persistent
                self._profile = profile
            else:
                browser = await playwright.chromium.launch(headless=self._headless)
                resources.push_async_callback(browser.close)
            self._browser = browser
            self._resources = resources.pop_all()

    async def acquire(self, *, profile=None, revision=None, **options):
        async with self._lock:
            if self._browser is not None and not self._browser.is_connected():
                await self._stop()
            if self._browser is None:
                # The persistent profile can only be selected at launch. If a
                # different service arrives first, reserve the remembered profile
                # but give that service a fresh, unrelated context.
                if profile is None and revision:
                    saved = MicrosoftProfile(revision)
                    if saved.remembered():
                        with suppress(MicrosoftProfileError):
                            await self._start(saved, remembered_only=True)
                if self._browser is None:
                    await self._start(profile)
            try:
                if profile is not None:
                    if (
                        self._profile is None
                        or self._profile.directory != profile.directory
                    ):
                        raise MicrosoftProfileError(
                            "Finish other browser work and let those sessions go idle, "
                            "or restart the local server before opening this Microsoft profile."
                        )
                    context = self._persistent
                    if context in self._contexts:
                        raise MicrosoftProfileError(
                            "The Microsoft profile is already in use."
                        )
                else:
                    context = await self._browser.new_context(**options)
                self._contexts.append(context)
                return context
            except BaseException:
                if not self._contexts:
                    await self._stop()
                raise

    async def release(self, context):
        async with self._lock:
            if context not in self._contexts:
                return
            self._contexts.remove(context)
            if not self._contexts:
                await self._stop()
            elif context is self._persistent:
                # Closing Chromium's default context would kill every other service.
                for page in context.pages:
                    with suppress(Exception):
                        await page.close()
            else:
                await context.close()

    async def forget_microsoft(self):
        async with self._lock:
            if self._revoked:
                return
            if self._profile is None:
                forget_saved_profiles()
            else:
                # Chromium owns this directory until the last context closes.
                # Revoke reuse immediately and erase it before releasing the lock.
                self._profile.revoke()
                self._revoked = True
                self._profile = None
                if self._browser.is_connected():
                    await self._persistent.clear_cookies()

    def open_sync(self, **options):
        worker = self._worker()
        context = worker.call(partial(self.acquire, **options))
        return SyncContext(worker, context, self)

    @property
    def started(self):
        return self._portal is not None

    def close(self):
        with self._guard:
            self._closed = True
            portal, self._portal = self._portal, None
        if portal is not None:
            try:
                portal.call(self._stop)
            finally:
                self._threads.close()


@asynccontextmanager
async def browser_context(*, headless=True, profile=None, **options):
    """A short-lived context, also usable outside a CLI or MCP application."""
    owner = _current.get()
    if owner is None:
        owner = Chromium(headless=headless)
    with CancelScope(shield=True):
        context = await owner.acquire(profile=profile, **options)
    try:
        yield context
    finally:
        with CancelScope(shield=True):
            await owner.release(context)


def browser_operations(cls):
    """Run public coroutine methods of a browser client on its owner's loop."""

    def dispatch(function):
        @wraps(function)
        async def call(self, *args, **kwargs):
            if self.browser_owner is None or (
                function.__name__ == "close" and not self.browser_owner.started
            ):
                return await function(self, *args, **kwargs)
            return await self.browser_owner.run(function, self, *args, **kwargs)

        return call

    for name, method in vars(cls).items():
        if not name.startswith("_") and inspect.iscoroutinefunction(method):
            setattr(cls, name, dispatch(method))
    return cls


class _SyncObject:
    """Blocking view of Playwright's async API for the four worker-based portals.

    Only Playwright handles cross this boundary. Event listeners and predicates
    execute on Playwright's loop and receive the original event objects.
    """

    def __init__(self, worker, handle):
        self._worker = worker
        self._handle = handle

    def _wrap(self, result):
        if type(result).__module__.startswith("playwright."):
            return _SyncObject(self._worker, result)
        return result

    def __getattr__(self, name):
        async def read():
            value = getattr(self._handle, name)
            if inspect.isawaitable(value):
                value = await value
            return value

        # Resolve properties (including event.value) on the owner loop. Methods
        # need only one round trip for lookup and invocation together.
        if not inspect.isroutine(getattr(type(self._handle), name, None)):
            return self._wrap(self._worker.call(read))

        def invoke(*args, **kwargs):
            def call():
                return getattr(self._handle, name)(*args, **kwargs)

            return self._wrap(self._worker.call(call))

        return invoke

    def __enter__(self):
        return self._wrap(self._worker.call(self._handle.__aenter__))

    def __exit__(self, *args):
        return self._worker.call(self._handle.__aexit__, *args)


class SyncContext(_SyncObject):
    def __init__(self, worker, handle, owner):
        super().__init__(worker, handle)
        self._owner = owner

    def close(self):
        self._worker.call(self._owner.release, self._handle)
