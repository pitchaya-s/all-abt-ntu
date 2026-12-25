"""Approved local directories for files that tools read or create."""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from typing import BinaryIO

from .errors import OperationError
from .paths import config_dir
from .settings import setting_value

_CONFINED: ContextVar[bool] = ContextVar("ntu_confined_downloads", default=False)


@contextmanager
def confined_downloads(enabled: bool = True):
    """Keep download destinations inside the download directory for one MCP call."""
    token = _CONFINED.set(enabled)
    try:
        yield
    finally:
        _CONFINED.reset(token)


def upload_directory(
    setting: str, default_name: str, error: type[OperationError] = OperationError
) -> Path:
    """Return the only directory a service may read uploads from."""
    configured = setting_value(setting, None)
    directory = (
        config_dir() / default_name
        if configured is None
        else Path(configured).expanduser()
    )
    if configured == "" or not directory.is_absolute():
        raise error(
            f"Uploads are disabled. Set {setting} to an approved absolute directory."
        )
    if configured is None:
        try:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if directory.is_symlink():
                raise error("The approved upload directory cannot be a symbolic link.")
        except OSError:
            raise error("The default upload directory could not be created.") from None
    return directory


def read_upload(
    path,
    directory: Path,
    maximum: int,
    error: type[OperationError] = OperationError,
) -> tuple[str, bytes]:
    """Read a regular file that is a direct child of the approved directory."""
    if not isinstance(path, str) or "\0" in path:
        raise error("Choose an explicit absolute path to the file to upload.")
    try:
        p = Path(path).expanduser()
    except RuntimeError:
        raise error("The upload filename could not be resolved.") from None
    if not p.is_absolute() or p.name in {"", ".", ".."}:
        raise error("Choose an explicit absolute path to the file to upload.")
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise error(
            "Safe upload directory enforcement is unavailable on this platform."
        )
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_DIRECTORY", 0)
        dirfd = os.open(directory, flags)
        try:
            parentfd = os.open(p.parent, flags)
            try:
                approved, requested = os.fstat(dirfd), os.fstat(parentfd)
                if (
                    not stat.S_ISDIR(approved.st_mode)
                    or not stat.S_ISDIR(requested.st_mode)
                    or (approved.st_dev, approved.st_ino)
                    != (requested.st_dev, requested.st_ino)
                ):
                    raise error(
                        f"The upload must be a direct child of the approved upload directory, {directory}."
                    )
            finally:
                os.close(parentfd)
            descriptor = os.open(
                p.name,
                os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
                dir_fd=dirfd,
            )
        finally:
            os.close(dirfd)
        try:
            metadata = os.fstat(descriptor)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum:
                raise error(
                    "The upload is not a regular file or exceeds the size limit."
                )
            with os.fdopen(descriptor, "rb", closefd=False) as file:
                data = file.read(maximum + 1)
        finally:
            os.close(descriptor)
    except OSError:
        raise error("The selected upload file could not be read.") from None
    if len(data) > maximum:
        raise error("The upload exceeds the size limit.")
    return p.name, data


def download_directory() -> Path:
    """Return the directory that MCP tool calls may save downloads in."""
    configured = setting_value("NTU_DOWNLOAD_DIR", None)
    directory = (
        Path(configured).expanduser()
        if configured
        else Path.home() / "Downloads" / "all-abt-ntu"
    )
    if not directory.is_absolute():
        raise OperationError("Set NTU_DOWNLOAD_DIR to an absolute directory.")
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        return directory.resolve(strict=True)
    except OSError:
        raise OperationError("The download directory could not be created.") from None


def download_path(value: str) -> Path:
    """Resolve a download destination.

    The CLI accepts any path the person typed. An MCP call may only name a
    path inside the download directory; a relative path is taken from there,
    and folders missing from it are created.
    """
    if not isinstance(value, str) or not value or "\0" in value:
        raise OperationError("Choose a destination for the download.")
    root = download_directory() if _CONFINED.get() else None
    try:
        path = Path(value).expanduser()
        if root is not None:
            path = root / path
        # Resolve the parent only if the final component is a symlink.
        path = (
            path.parent.resolve() / path.name if path.is_symlink() else path.resolve()
        )
    except (OSError, RuntimeError):
        raise OperationError(
            "The download destination could not be resolved."
        ) from None
    if root is not None and path != root and root not in path.parents:
        raise OperationError(
            f"Downloads requested through MCP are saved inside {root}. Use a "
            "file name or a path inside it, or change the directory with "
            "`ntu config set downloads.dir <directory>`."
        )
    if root is not None and path != root:
        # An MCP client has no other way to create a folder for its downloads.
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            raise OperationError(
                "The folder for this download could not be created."
            ) from None
    return path


@contextmanager
def download_parent(target: Path) -> Iterator[int | None]:
    """Open a confined destination's parent without following replacement symlinks."""
    if not _CONFINED.get():
        yield None
        return
    parent = target.parent
    root = download_directory()
    if not parent.is_relative_to(root) or ".." in parent.parts:
        raise OSError("The download destination is outside the approved directory.")
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        if parent.resolve(strict=True) != parent:
            raise OSError("The download directory changed.")
        yield None
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    descriptor = os.open(parent.anchor, flags)
    try:
        for part in parent.parts[1:]:
            child = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        yield descriptor
    finally:
        os.close(descriptor)


@contextmanager
def open_download(target: Path) -> Iterator[BinaryIO]:
    """Create a private file exclusively and remove incomplete output on failure."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with download_parent(target) as parent:
        path = target if parent is None else Path(target.name)
        descriptor = os.open(path, flags, 0o600, dir_fd=parent)
        identity = None
        try:
            identity = os.fstat(descriptor)
            with os.fdopen(descriptor, "wb", closefd=False) as output:
                yield output
        except BaseException:
            with suppress(OSError):
                current = os.stat(path, dir_fd=parent, follow_symlinks=False)
                if identity is not None and os.path.samestat(identity, current):
                    os.unlink(path, dir_fd=parent)
            raise
        finally:
            os.close(descriptor)


def write_download(target: Path, body: bytes) -> None:
    with open_download(target) as output:
        output.write(body)
