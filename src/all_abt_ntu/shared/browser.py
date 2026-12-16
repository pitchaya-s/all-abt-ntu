"""Browser checks and the lifecycle shared by the signed-in browser sessions."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from contextvars import copy_context
from pathlib import Path
from threading import Lock, RLock, Timer
import time
from typing import Any

from .chromium import Chromium, SyncContext
from .errors import OperationError
from .settings import SettingsError, setting_value

IDLE_SECONDS = 900.0


def idle_seconds() -> float:
    """How long a signed-in browser may sit unused before it is closed."""
    raw = setting_value("NTU_BROWSER_IDLE_SECONDS", None)
    if raw is None:
        return IDLE_SECONDS
    try:
        seconds = float(raw)
    except ValueError:
        seconds = -1.0
    if not 60 <= seconds <= 86400:
        raise SettingsError("NTU_BROWSER_IDLE_SECONDS must be from 60 to 86400.")
    return seconds


class IdleRelease:
    """Release an idle service session without closing other browser contexts.

    The timer hands cleanup to the session worker or event loop, which checks
    `expired()` again in case another operation arrived in the meantime.
    """

    def __init__(self, release: Callable[[], object], seconds: float | None = None):
        self._release = release
        self._seconds = idle_seconds() if seconds is None else seconds
        self._lock = Lock()
        self._timer: Timer | None = None
        self._last_used = time.monotonic()
        self._cancelled = False

    def touch(self) -> None:
        """Record use when a browser operation starts."""
        with self._lock:
            self._last_used = time.monotonic()
            if self._timer is None and not self._cancelled:
                self._start(self._seconds)

    def expired(self) -> bool:
        with self._lock:
            return time.monotonic() - self._last_used >= self._seconds

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def _start(self, delay: float) -> None:
        self._timer = Timer(delay, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self) -> None:
        with self._lock:
            self._timer = None
            if self._cancelled:
                return
            remaining = self._last_used + self._seconds - time.monotonic()
            if remaining > 0:
                self._start(remaining)
                return
        # The owner may already be shut down.
        with suppress(RuntimeError):
            self._release()


def chromium_installed() -> bool:
    # Playwright's synchronous API cannot start in a running asyncio loop.
    def inspect_browser():
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            return Path(playwright.chromium.executable_path).is_file()

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(inspect_browser).result()
    except Exception:
        return False


class PinnedBrowser(ABC):
    """An isolated browser context for a synchronous service.

    Each service serializes its operations on its own worker. The browser
    owner runs Playwright on one shared event loop. A session adds its
    sign-in and page logic and words the three errors below.
    """

    _thread_name = "ntu-browser"

    def __init__(self, browser_owner: Chromium | None = None) -> None:
        self._owns_browser = browser_owner is None
        self._owner = browser_owner or Chromium()
        self._executor: ThreadPoolExecutor | None = None
        self._lock = RLock()
        self._closed = False
        self._context: Any = None
        self._page: Any = None
        self._last_request = 0.0
        self._idle = IdleRelease(self._release_idle)

    @abstractmethod
    def _closed_error(self) -> Exception: ...

    @abstractmethod
    def _failure(self, error: Exception) -> Exception:
        """A safe replacement for an unexpected error, which may hold page text."""

    @abstractmethod
    def _launch_failure(self, error: Exception) -> Exception: ...

    def _pending_work(self) -> bool:
        """Whether closing the browser would discard something still wanted."""
        return False

    def _run(self, function, *args, **kwargs):
        """Run on the worker thread. Only safe errors reach the caller."""

        def run():
            try:
                if isinstance(self._context, SyncContext) and self._page.is_closed():
                    self._dispose()
                return function(*args, **kwargs)
            finally:
                self._idle.touch()

        with self._lock:
            if self._closed:
                raise self._closed_error()
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix=self._thread_name
                )
            self._idle.touch()
            future = self._executor.submit(copy_context().run, run)
        try:
            return future.result()
        except OperationError:
            raise
        except Exception as error:
            raise self._failure(error) from None

    def _open(self, *, revision: str | None = None, **context_options) -> Any:
        """Open a private context and page on first use."""
        if self._context is not None:
            return self._page
        try:
            self._context = self._owner.open_sync(revision=revision, **context_options)
            self._page = self._context.new_page()
        except Exception as error:
            self._dispose()
            raise self._launch_failure(error) from None
        return self._page

    def _pace(self, interval: float = 0.5) -> None:
        time.sleep(max(0, interval - (time.monotonic() - self._last_request)))
        self._last_request = time.monotonic()

    def _dispose(self) -> None:
        """Drop this service's context without disturbing other sessions."""
        if self._context is not None:
            with suppress(Exception):
                self._context.close()
        self._context = self._page = None

    def _dispose_if_idle(self) -> None:
        if not self._idle.expired():
            return
        if self._pending_work():
            # Look again after another idle period.
            self._idle.touch()
        else:
            self._dispose()

    def _release_idle(self) -> None:
        # Runs on a timer thread; the worker serializes session cleanup.
        with self._lock:
            if self._executor is not None and not self._closed:
                self._executor.submit(self._dispose_if_idle)

    def close(self) -> None:
        self._idle.cancel()
        with self._lock:
            if self._closed:
                return
            self._closed = True
            executor = self._executor
        try:
            if executor is None:
                self._dispose()
            else:
                executor.submit(self._dispose).result()
        finally:
            if executor is not None:
                executor.shutdown()
            if self._owns_browser:
                self._owner.close()
