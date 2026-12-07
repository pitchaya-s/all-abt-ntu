"""Browser checks and idle release shared by the signed-in browser sessions."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from threading import Lock, Timer
import time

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
    """Ask a session to close its browser once nothing has used it for a while.

    A headless Chromium holds a few hundred megabytes for as long as it is
    open. `release` runs on a timer thread, so it must hand the work to the
    thread or event loop that owns the browser and check `expired()` there.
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
