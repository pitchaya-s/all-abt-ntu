"""An opt-in, account-bound Chromium profile for Microsoft-backed services."""

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import sqlite3

from ..errors import OperationError
from ..paths import state_dir


class MicrosoftProfileError(OperationError):
    """A failure accessing the machine-local Microsoft browser profile."""


# A profile directory, or the marker that says its sign-in was remembered.
_SAVED = re.compile(r"[0-9a-f]{64}(?:\.remembered)?")


def _root() -> Path:
    return state_dir() / "microsoft"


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


@contextmanager
def _own(root: Path):
    """Serialize browser ownership and profile removal across local processes."""
    try:
        _private_directory(root)
        lock = root / "profile-lock.sqlite3"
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
                "The Microsoft browser profile is already in use by another "
                "local process, such as a running MCP server or Outlook shell."
            ) from None
        yield
    finally:
        connection.close()


class MicrosoftProfile:
    def __init__(self, revision: str) -> None:
        self.root = _root()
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

    def own(self):
        return _own(self.root)

    def prepare(self) -> None:
        # Never reopen a profile left unmarked by logout, an interrupted
        # sign-in, or a previous process exiting before Chromium shut down.
        if (
            not self.remembered()
            and self.directory.is_dir()
            and not self.directory.is_symlink()
        ):
            try:
                shutil.rmtree(self.directory)
            except OSError:
                raise MicrosoftProfileError(
                    "Could not clear the old Microsoft profile."
                ) from None
        _private_directory(self.directory)

    def revoke(self) -> None:
        """Disable reuse while the shared Chromium still holds the directory."""
        try:
            self.marker.unlink(missing_ok=True)
        except OSError:
            raise MicrosoftProfileError(
                "Could not revoke the Microsoft profile."
            ) from None

    def erase_while_owned(self) -> bool:
        """Remove saved profiles after Chromium exits, still under own()."""
        return _erase_profiles(self.root)

    def mark_remembered(self) -> None:
        if self.marker.is_symlink():
            raise MicrosoftProfileError(
                "Microsoft profile storage has an invalid marker path."
            )
        self.marker.touch(mode=0o600, exist_ok=True)


def forget_saved_profiles() -> bool:
    """Remove every account's saved Microsoft profile and say whether one existed.

    Only one NTU account is saved at a time, and a profile is bound to the
    revision of the account that signed in, so a profile for any other revision
    is a leftover that still holds that account's Microsoft cookies.
    """
    root = _root()
    if not os.path.lexists(root):
        return False
    with _own(root):
        return _erase_profiles(root)


def _erase_profiles(root: Path) -> bool:
    try:
        saved = [entry for entry in root.iterdir() if _SAVED.fullmatch(entry.name)]
        # Markers go first: a profile whose removal fails is not remembered.
        saved.sort(key=lambda entry: not entry.name.endswith(".remembered"))
        for entry in saved:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
    except OSError:
        raise MicrosoftProfileError(
            "Could not remove the saved Microsoft profile."
        ) from None
    return bool(saved)
