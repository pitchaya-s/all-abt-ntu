"""An opt-in, account-bound Chromium profile for Microsoft-backed services."""

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sqlite3

from ..errors import OperationError
from ..paths import state_dir


class MicrosoftProfileError(OperationError):
    """A failure accessing the machine-local Microsoft browser profile."""


def _private_directory(path: Path) -> None:
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise MicrosoftProfileError(
            "Microsoft profile storage must be a local directory."
        )
    if os.name != "nt":
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise MicrosoftProfileError(
                "Microsoft profile storage must be private to your OS account."
            )


class MicrosoftProfile:
    def __init__(self, revision: str) -> None:
        self.root = state_dir() / "microsoft"
        name = sha256(revision.encode()).hexdigest()
        self.directory = self.root / name
        self.marker = self.root / (name + ".remembered")

    def remembered(self) -> bool:
        return (
            not self.root.is_symlink()
            and not self.directory.is_symlink()
            and not self.marker.is_symlink()
            and self.directory.is_dir()
            and self.marker.is_file()
        )

    @contextmanager
    def own(self):
        """Serialize browser ownership and profile removal across local processes."""
        try:
            _private_directory(self.root)
            lock = self.root / "profile-lock.sqlite3"
            if lock.is_symlink():
                raise MicrosoftProfileError(
                    "Microsoft profile storage has an invalid lock path."
                )
            connection = sqlite3.connect(lock, timeout=0)
        except (OSError, sqlite3.Error):
            raise MicrosoftProfileError(
                "Could not open private Microsoft profile storage."
            ) from None
        try:
            try:
                connection.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError:
                raise MicrosoftProfileError(
                    "The Microsoft browser profile is already in use by another local process."
                ) from None
            yield
        finally:
            connection.close()

    def prepare(self) -> None:
        _private_directory(self.directory)

    def mark_remembered(self) -> None:
        if self.marker.is_symlink():
            raise MicrosoftProfileError(
                "Microsoft profile storage has an invalid marker path."
            )
        self.marker.touch(mode=0o600, exist_ok=True)

    def forget(self) -> None:
        with self.own():
            try:
                if self.directory.is_symlink():
                    raise MicrosoftProfileError(
                        "Microsoft profile storage has an invalid profile path."
                    )
                if self.directory.is_dir():
                    shutil.rmtree(self.directory)
                self.marker.unlink(missing_ok=True)
            except OSError:
                raise MicrosoftProfileError(
                    "Could not remove the saved Microsoft profile."
                ) from None
