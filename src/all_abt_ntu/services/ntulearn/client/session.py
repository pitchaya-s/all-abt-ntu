"""Lifecycle coordinator for authenticated, read-only NTULearn operations."""

import asyncio
import os
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from all_abt_ntu.shared.credentials import credential_status
from all_abt_ntu.shared.local_files import download_parent

from ..models import AuthStatus, Download, LearnError
from .auth import Authenticator, SessionExpired
from .browser_cookies import BASE_URL, read_browser_cookie_sets
from .cache import ResponseCache
from .config import SessionConfig
from .http import (
    AuthGenerationChanged,
    LearnHTTP,
    LearnHTTPError,
    allowed_download_path,
    allowed_read_path,
    json_body,
)
from .sso import login
from .videos.session import VideoSession


class _Operation:
    def __init__(self):
        self.credential_check_lock = asyncio.Lock()
        self.credential_checked = False


class Session:
    def __init__(
        self,
        *,
        browser_cookie_reader=read_browser_cookie_sets,
        sso_login=login,
        browser_owner=None,
        transport=None,
        external_transport=None,
    ):
        self.config = SessionConfig.from_env()
        self.browser_owner = browser_owner
        if browser_owner is not None:
            sso_login = partial(browser_owner.run, sso_login)
        self.http = LearnHTTP(
            self.config,
            transport=transport,
            external_transport=external_transport,
        )
        self.cache = ResponseCache(self.config.cache_ttl_seconds)
        self.auth = Authenticator(
            self.http,
            self.config,
            browser_cookie_reader=browser_cookie_reader,
            sso_login=sso_login,
        )
        self._cache_generation = self.auth.generation
        self._operation: ContextVar[_Operation | None] = ContextVar(
            f"ntulearn-operation-{id(self)}", default=None
        )
        self._lifecycle = asyncio.Condition()
        self._active_operations = 0
        self._closing = False
        self._close_task: asyncio.Task[None] | None = None
        self._video = VideoSession(self)

    async def status(self) -> AuthStatus:
        """Report the current session without checking the keyring for cookie sessions."""
        state = self.auth.state
        if state is not None and state.method != "sso":
            return AuthStatus(
                credentials_configured=None,
                session_verified=True,
                authentication_method=state.method,
                last_verified_at=state.verified_at,
                cache_ttl_seconds=self.config.cache_ttl_seconds,
            )
        credentials = await asyncio.to_thread(credential_status)
        state = self.auth.state
        return AuthStatus(
            **credentials,
            session_verified=state is not None,
            authentication_method=state.method if state else None,
            last_verified_at=state.verified_at if state else None,
            cache_ttl_seconds=self.config.cache_ttl_seconds,
        )

    async def verify(self) -> AuthStatus:
        """Authenticate with NTULearn and report the verified session."""
        async with self.operation():
            await self._ensure_authenticated()
            return await self.status()

    @asynccontextmanager
    async def operation(self):
        """Share a credential check and lifetime across a multi-request workflow."""
        if self._operation.get() is not None:
            await self._begin_operation()
            try:
                yield
            finally:
                await self._end_operation()
            return
        await self._begin_operation()
        token = self._operation.set(_Operation())
        try:
            yield
        finally:
            self._operation.reset(token)
            await self._end_operation()

    async def get(
        self, path: str, params: dict[str, Any] | None = None, refresh: bool = False
    ):
        await self._begin_operation()
        try:
            return await self._get(path, params or {}, refresh)
        finally:
            await self._end_operation()

    async def _get(self, path: str, params: dict[str, Any], refresh: bool):
        if not allowed_read_path(path) or path.endswith("/download"):
            raise LearnError(
                "This NTULearn endpoint is not an academic JSON read endpoint."
            )
        state = await self._ensure_authenticated()
        key = (path, tuple(sorted(params.items())))
        cached = self.cache.get(key, refresh=refresh)
        if cached is not None:
            return cached

        reauthenticated = False
        generation_changes = 0
        while True:
            try:
                response = await self.http.get(
                    path,
                    params,
                    expected_generation=state.generation,
                )
            except AuthGenerationChanged:
                generation_changes += 1
                if generation_changes > 2:
                    raise LearnError(
                        "NTULearn authentication changed repeatedly; retry the request."
                    ) from None
                state = await self._ensure_authenticated()
                continue
            try:
                status = response.status_code
                content_type = response.headers.get("content-type", "").lower()
                expired = (
                    status == 401
                    or status in {301, 302, 303, 307, 308}
                    or (status == 200 and "text/html" in content_type)
                )
                if expired:
                    await response.aclose()
                    if reauthenticated:
                        raise LearnError(
                            "NTULearn's session expired again after reauthentication; retry later."
                        )
                    state = await self.auth.recover(state.generation)
                    self._sync_cache_generation()
                    reauthenticated = True
                    continue
                if status == 403:
                    raise LearnError(
                        "NTULearn denied access to this resource (HTTP 403); no alternate access was attempted."
                    )
                if status == 404:
                    raise LearnError(
                        "NTULearn did not find this resource, or it is not visible to your account (HTTP 404)."
                    )
                if status == 429:
                    raise LearnError(
                        "NTULearn is rate limited (HTTP 429); retry this read later."
                    )
                if status != 200:
                    raise LearnHTTPError(status)
                data = json_body(response)
                now = datetime.now(timezone.utc)
                # An account change can clear the cache while this request is
                # in flight. Do not let the old account repopulate it.
                if self.auth.generation == state.generation:
                    self.cache.put(key, data, now, size=len(response.content))
                return data, {
                    "retrieved_at": now,
                    "from_cache": False,
                    "cache_age_seconds": 0,
                }
            finally:
                await response.aclose()
        raise LearnError("NTULearn is temporarily unavailable.")

    async def download(
        self,
        path: str,
        destination: Path,
        max_bytes: int | None = None,
        *,
        expected_generation: int | None = None,
    ) -> Download:
        """Download to a path already resolved by the caller."""
        await self._begin_operation()
        try:
            return await self._download(
                path, destination, max_bytes, expected_generation
            )
        finally:
            await self._end_operation()

    async def get_webdav_wrapper(self, url: str) -> str:
        return await self._video.get_webdav_wrapper(url)

    async def get_browseandembed_page(self, url: str) -> str:
        return await self._video.get_browseandembed_page(url)

    async def download_kaltura_video(
        self, url: str, destination: str, max_bytes: int, referer: str
    ) -> Download:
        return await self._video.download_kaltura_video(
            url, destination, max_bytes, referer
        )

    async def _download(
        self,
        path: str,
        target: Path,
        max_bytes: int | None,
        expected_generation: int | None,
    ) -> Download:
        if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 1):
            raise LearnError("The file size limit must be a positive number of bytes.")
        if not allowed_download_path(path):
            raise LearnError("Use a Blackboard attachment download endpoint.")
        if target.exists() or target.is_symlink() or not target.parent.is_dir():
            raise LearnError(
                "Choose a new file path in an existing directory; existing files are never overwritten."
            )

        try:
            with TemporaryDirectory(prefix=".ntulearn-", dir=target.parent) as staging:
                staged = Path(staging) / "attachment"
                size = await self._fetch_attachment(
                    path, staged, max_bytes, expected_generation
                )
                # Publish the complete file without replacing a concurrent download.
                with download_parent(target) as parent:
                    if parent is None:
                        os.link(staged, target)
                    else:
                        os.link(
                            staged.relative_to(target.parent),
                            target.name,
                            src_dir_fd=parent,
                            dst_dir_fd=parent,
                            follow_symlinks=False,
                        )
        except OSError:
            raise LearnError(
                "Could not save the download. Check the destination and available space; existing files were not overwritten."
            ) from None
        return Download(
            path=str(target),
            bytes_written=size,
            downloaded_at=datetime.now(timezone.utc),
        )

    async def _fetch_attachment(
        self,
        path: str,
        staged: Path,
        max_bytes: int | None,
        expected_generation: int | None,
    ) -> int:
        state = await self._ensure_authenticated()
        reauthenticated = False
        generation_changes = 0
        for _ in range(4):
            if (
                expected_generation is not None
                and expected_generation != state.generation
            ):
                raise LearnError(
                    "NTULearn authentication changed after resolving this file; retry the download."
                )
            try:
                size = await self.http.download_to(
                    path,
                    staged,
                    max_bytes,
                    expected_generation=state.generation,
                )
                break
            except AuthGenerationChanged:
                generation_changes += 1
                if generation_changes > 2:
                    raise LearnError(
                        "NTULearn authentication changed repeatedly; retry the download."
                    ) from None
                state = await self._ensure_authenticated()
            except SessionExpired:
                if reauthenticated:
                    raise LearnError(
                        "NTULearn's session expired again during the download; retry later."
                    ) from None
                state = await self.auth.recover(state.generation)
                self._sync_cache_generation()
                reauthenticated = True
        else:
            raise LearnError(
                "NTULearn could not complete the attachment download; retry later."
            )

        if (
            expected_generation is not None
            and expected_generation != self.auth.generation
        ):
            raise LearnError(
                "NTULearn authentication changed during the download; retry the request."
            )
        return size

    async def _ensure_authenticated(self):
        try:
            operation = self._operation.get()
            if operation is None:
                return await self.auth.ensure()
            async with operation.credential_check_lock:
                check_credentials = not operation.credential_checked
                state = await self.auth.ensure(check_credentials=check_credentials)
                operation.credential_checked = True
                return state
        finally:
            self._sync_cache_generation()

    def _sync_cache_generation(self) -> None:
        if self._cache_generation != self.auth.generation:
            self.cache.clear()
            self._cache_generation = self.auth.generation

    async def _begin_operation(self) -> None:
        async with self._lifecycle:
            if self._closing and self._operation.get() is None:
                raise LearnError(
                    "The NTULearn session is closed; restart the MCP server."
                )
            self._active_operations += 1

    async def _end_operation(self) -> None:
        async with self._lifecycle:
            self._active_operations -= 1
            if self._active_operations == 0:
                self._lifecycle.notify_all()

    async def close(self) -> None:
        async with self._lifecycle:
            if self._close_task is None:
                self._closing = True
                self._close_task = asyncio.create_task(self._close_resources())
            task = self._close_task
        await asyncio.shield(task)

    async def _close_resources(self) -> None:
        async with self._lifecycle:
            await self._lifecycle.wait_for(lambda: self._active_operations == 0)
        try:
            await self.auth.close()
        finally:
            await self.http.aclose()
            self.cache.clear()


BASE = BASE_URL
