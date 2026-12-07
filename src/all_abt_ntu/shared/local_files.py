"""Approved local directories for files that tools read or create."""

import os
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .errors import OperationError
from .paths import config_dir
from .settings import setting_value

_CONFINED: ContextVar[bool] = ContextVar("ntu_confined_downloads", default=False)


@contextmanager
def confined_downloads():
    """Keep download destinations inside the download directory for one MCP call."""
    token = _CONFINED.set(True)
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
    if not isinstance(path, str) or not Path(path).expanduser().is_absolute():
        raise error("Choose an explicit absolute path to the file to upload.")
    p = Path(path).expanduser()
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
        with os.fdopen(descriptor, "rb") as f:
            metadata = os.fstat(f.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > maximum:
                raise error(
                    "The upload is not a regular file or exceeds the size limit."
                )
            data = f.read(maximum + 1)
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
    path inside the download directory; a relative path is taken from there.
    """
    if not isinstance(value, str) or not value or "\0" in value:
        raise OperationError("Choose a destination for the download.")
    path = Path(value).expanduser()
    if _CONFINED.get():
        root = download_directory()
        path = (root / path).resolve()
        if path != root and root not in path.parents:
            raise OperationError(
                f"Downloads requested through MCP are saved inside {root}. Use a "
                "file name or a path inside it, or change the directory with "
                "`ntu config set downloads.dir <directory>`."
            )
        return path
    # Keep a final symbolic link visible so the caller can refuse it.
    if path.is_symlink():
        return path.parent.resolve() / path.name
    return path.resolve()
