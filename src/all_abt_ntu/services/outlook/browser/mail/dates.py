"""Turn the dates Outlook displays into ISO 8601 text."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Literal

DateOrder = Literal["MD", "DM"]

_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_STATED = re.compile(
    r"^(?:(?P<weekday>Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?"
    r"(?P<first>\d{1,2})/(?P<second>\d{1,2})(?:/(?P<year>\d{4}|\d{2}))?"
    r"(?:,? (?P<hour>\d{1,2}):(?P<minute>\d{2})(?: ?(?P<half>[AP])M)?)?$",
    re.I,
)


def _candidates(
    text: str, today: date
) -> list[tuple[DateOrder, date, tuple[int, int] | None]]:
    stated = _STATED.fullmatch(" ".join(text.split()))
    if stated is None:
        return []
    first, second = int(stated["first"]), int(stated["second"])
    if stated["year"] is None:
        # Outlook leaves the year out of a date within about the last year.
        years = [today.year + 1, today.year, today.year - 1]
    else:
        year = int(stated["year"])
        years = [year + 2000 if year < 100 else year]
    time = None
    if stated["hour"] is not None:
        hour, minute = int(stated["hour"]), int(stated["minute"])
        if stated["half"]:
            if not 1 <= hour <= 12:
                return []
            hour = hour % 12 + (12 if stated["half"].upper() == "P" else 0)
        if hour > 23 or minute > 59:
            return []
        time = (hour, minute)
    weekday = (
        _WEEKDAYS.index(stated["weekday"][:3].lower()) if stated["weekday"] else None
    )
    found = []
    orders: list[tuple[DateOrder, int, int]] = [("MD", first, second)]
    if first != second:
        orders.append(("DM", second, first))
    for order, month, day in orders:
        for year in years:
            try:
                value = date(year, month, day)
            except ValueError:
                continue
            if weekday is not None and value.weekday() != weekday:
                continue
            if stated["year"] is None and (
                weekday is None or value > today + timedelta(days=1)
            ):
                # Without a year, only the weekday can tell which year is meant.
                continue
            found.append((order, value, time))
            break
    return found


def date_order(texts: list[str | None], today: date) -> DateOrder | None:
    """The order of day and month that a list's unambiguous dates agree on."""
    orders = set()
    for text in texts:
        found = _candidates(text, today) if text else []
        if len(found) == 1:
            orders.add(found[0][0])
    return next(iter(orders)) if len(orders) == 1 else None


def iso_time(
    text: str | None, today: date, order: DateOrder | None = None
) -> str | None:
    """An ISO 8601 date or date and time, or None when the text leaves either in doubt.

    Outlook writes "Tue 12/8/2026 8:04 AM", "Fri 11/27" or "9/25/2026" in the
    mailbox's own language and time zone. The weekday settles whether the day
    or the month comes first; without it, order says which the mailbox uses.
    """
    found = _candidates(text, today) if text else []
    if len(found) > 1:
        found = [entry for entry in found if entry[0] == order]
    if len(found) != 1:
        return None
    _, value, time = found[0]
    if time is None:
        return value.isoformat()
    return datetime(value.year, value.month, value.day, *time).isoformat(
        timespec="minutes"
    )
