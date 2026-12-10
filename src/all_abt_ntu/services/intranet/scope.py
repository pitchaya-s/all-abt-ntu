"""Which addresses belong to the Student Intranet, and how to name them safely."""

from __future__ import annotations

import re
from urllib.parse import quote, unquote, urlsplit

from .models import IntranetError

HOST = "entuedu.sharepoint.com"
SITE_PATH = "/sites/Student"
# A call that names a path outside these roots is refused. The same search over
# the whole tenant also returns files outside the intranet, so every result is
# checked against them too.
ROOTS = (SITE_PATH,)
_SHARING = re.compile(r"^/:[a-z]:/[a-z](?=/)", re.I)
_CONTROL = re.compile(r"[\x00-\x1f\x7f\\]")


def within(path: str) -> bool:
    lower = path.lower()
    return any(
        lower == root.lower() or lower.startswith(root.lower() + "/") for root in ROOTS
    )


def server_path(value: str, *, relative_to: str = SITE_PATH) -> str:
    """Return the canonical, decoded server-relative path a name points to.

    Accepts an intranet URL, a path that starts with /sites/, or a path relative
    to relative_to such as dept/sasd/oas.
    """
    if not isinstance(value, str) or not value.strip() or _CONTROL.search(value):
        raise IntranetError("Give an intranet address or a path inside it.")
    value = value.strip()
    if "://" in value or value.startswith("//"):
        try:
            parts = urlsplit(value)
            valid = (
                parts.scheme == "https"
                and parts.hostname == HOST
                and parts.port in (None, 443)
                and parts.username is None
                and parts.password is None
            )
        except ValueError:
            valid = False
        if not valid:
            raise IntranetError(
                f"Only https://{HOST}{SITE_PATH}/ addresses belong to the Student Intranet."
            )
        path = parts.path
    else:
        path = value.split("#", 1)[0].split("?", 1)[0]
        if not path.startswith("/"):
            path = relative_to.rstrip("/") + "/" + path
    path = _SHARING.sub("", unquote(path))
    if _CONTROL.search(path):
        raise IntranetError("Give an intranet address or a path inside it.")
    segments = [segment for segment in path.split("/") if segment]
    if any(segment in (".", "..") for segment in segments):
        raise IntranetError("Paths cannot contain . or .. segments.")
    normal = "/" + "/".join(segments)
    if not within(normal):
        raise IntranetError(
            f"That is outside the Student Intranet ({SITE_PATH}). Nothing was requested."
        )
    # Use the canonical spelling of the root so one site has one name.
    return SITE_PATH + normal[len(SITE_PATH) :]


def literal(path: str) -> str:
    """Encode a server-relative path for a quoted string in a REST function call."""
    return quote(path.replace("'", "''"), safe="/()-_.~!,")


def literal_web(path: str) -> str:
    """Encode a web path for the address of a request."""
    return quote(path, safe="/()-_.~!,")


def absolute(path: str) -> str:
    return f"https://{HOST}" + quote(path, safe="/()-_.~!,@:'")


def odata_string(value: str) -> str:
    """Escape text for a quoted OData string such as substringof('...', Title)."""
    return value.replace("'", "''")
