"""Bind authenticated HTTP state and cached results to the saved account."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Coroutine, Hashable
from typing import TYPE_CHECKING, Any

from ..errors import OperationError

if TYPE_CHECKING:
    from all_abt_ntu.services.outlook.browser.session import OutlookSession


class AccountBoundClient:
    def __init__(self, session: OutlookSession, error: type[OperationError]) -> None:
        self._session = session
        self._error = error
        self._revision: str | None = None
        self._cache: OrderedDict[Hashable, tuple[float, Any]] = OrderedDict()

    def _clear_cache(self) -> None:
        # In-flight reads from before an invalidation must not refill the cache.
        self._cache = OrderedDict()

    def _clear_account(self) -> None:
        self._revision = None
        self._clear_cache()

    async def _account_revision(self) -> str:
        try:
            revision = await self._session.account_revision()
        except OperationError as error:
            self._clear_account()
            raise self._error(str(error)) from None
        if revision != self._revision:
            self._clear_account()
            self._revision = revision
        return revision

    def _check_account(self, revision: str) -> None:
        if self._revision != revision:
            raise self._error(
                "The saved NTU account changed during the request. Try again."
            )

    async def _read_concurrently(self, *reads: Coroutine[Any, Any, Any]) -> list[Any]:
        tasks = [asyncio.create_task(read) for read in reads]
        try:
            return await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _cached(
        self, key: Hashable, ttl: float, load: Callable[[], Awaitable[Any]]
    ) -> Any:
        revision = await self._account_revision()
        cache = self._cache
        entry = cache.get(key)
        if entry is not None and time.monotonic() - entry[0] < ttl:
            cache.move_to_end(key)
            return entry[1]
        result = await load()
        self._check_account(revision)
        if cache is self._cache:
            cache[key] = time.monotonic(), result
            cache.move_to_end(key)
            while len(cache) > 64:
                cache.popitem(last=False)
        return result
