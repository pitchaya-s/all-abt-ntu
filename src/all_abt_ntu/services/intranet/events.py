"""Events that offices and schools publish on the Student Intranet."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from pydantic import Field

from . import parser, scope
from .arguments import DateText, SiteName
from .models import EventList, IntranetError, IntranetSite
from .transport import _ENTRY, SharePoint


def _day_start(day: date) -> str:
    moment = datetime(day.year, day.month, day.day, tzinfo=parser.SINGAPORE)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _first_error(failures: list[BaseException]) -> IntranetError:
    first = failures[0]
    if isinstance(first, IntranetError):
        return first
    return IntranetError("The Student Intranet's events could not be read.")


class Events(SharePoint):
    async def _event_lists(self) -> tuple[dict[str, tuple[str, str]], int]:
        """Each events list under the intranet, mapped to its site's path and title.

        The search index misses some of them, so every site is asked for its own
        lists. The count is of sites that could not be asked.
        """

        async def load() -> tuple[dict[str, tuple[str, str]], int]:
            sites = [
                IntranetSite(title="Student Intranet", url=_ENTRY, path=scope.SITE_PATH)
            ]
            sites += await self._sites()
            slots = asyncio.Semaphore(6)

            async def lists_of(site: IntranetSite):
                async with slots:
                    data = await self._json(
                        site.path,
                        "web/lists",
                        {
                            "$select": "RootFolder/ServerRelativeUrl",
                            "$expand": "RootFolder",
                            "$filter": "BaseTemplate eq 106 and Hidden eq false",
                        },
                    )
                return [
                    (item["RootFolder"]["ServerRelativeUrl"], site)
                    for item in data["value"]
                ]

            outcomes = await asyncio.gather(
                *(lists_of(s) for s in sites), return_exceptions=True
            )
            failures = [o for o in outcomes if isinstance(o, BaseException)]
            if len(failures) == len(outcomes):
                raise _first_error(failures)
            found: dict[str, tuple[str, str]] = {}
            for outcome in outcomes:
                if not isinstance(outcome, BaseException):
                    for path, site in outcome:
                        if scope.within(path):
                            found[path] = (site.path, site.title)
            return found, len(failures)

        lists, unreadable = await self._cached("event_lists", 3600, load)
        if unreadable:
            self._cache.pop(
                "event_lists", None
            )  # ask the missing sites again next time
        return lists, unreadable

    async def list_events(
        self,
        site: SiteName | None = None,
        start_date: DateText | None = None,
        end_date: DateText | None = None,
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 25,
    ) -> EventList:
        """List events that offices and schools publish on the Student Intranet, earliest first, from start_date (default today, Singapore time) to end_date. Optionally limit to one site from intranet_list_sites. Times are Singapore time."""
        try:
            first = (
                date.fromisoformat(start_date)
                if start_date
                else datetime.now(parser.SINGAPORE).date()
            )
            last = date.fromisoformat(end_date) if end_date else None
            end_boundary = _day_start(last + timedelta(days=1)) if last else None
            start_boundary = _day_start(first)
        except (ValueError, OverflowError):
            raise IntranetError(
                "Use valid dates in YYYY-MM-DD within the supported calendar."
            ) from None
        if last is not None and last < first:
            raise IntranetError("end_date is before start_date.")
        revision = await self._account_revision()
        lists, unreadable = await self._event_lists()
        if site:
            wanted = scope.server_path(site).lower()
            lists = {
                path: owner
                for path, owner in lists.items()
                if owner[0].lower() == wanted
            }
        condition = f"EndDate ge datetime'{start_boundary}'"
        if end_boundary is not None:
            condition += f" and EventDate lt datetime'{end_boundary}'"
        slots = asyncio.Semaphore(6)

        async def one(path: str, owner: tuple[str, str]):
            web, title = owner
            async with slots:
                data = await self._json(
                    web,
                    f"web/GetList('{scope.literal(path)}')/items",
                    {
                        "$select": "ID,Title,EventDate,EndDate,Location,Description,fAllDayEvent",
                        "$filter": condition,
                        "$orderby": "EventDate asc",
                        # One more than asked for shows that a list holds others.
                        "$top": str(limit + 1),
                    },
                    revision=revision,
                )
            return [parser.event(item, title, path) for item in data["value"]]

        outcomes = await asyncio.gather(
            *(one(path, owner) for path, owner in lists.items()), return_exceptions=True
        )
        self._check_account(revision)
        failures = [o for o in outcomes if isinstance(o, BaseException)]
        if lists and len(failures) == len(outcomes):
            raise _first_error(failures)
        events = sorted(
            (e for o in outcomes if not isinstance(o, BaseException) for e in o if e),
            key=lambda e: e.start,
        )
        return EventList(
            events=events[:limit],
            sites_checked=len(lists),
            sites_failed=len(failures) + (0 if site else unreadable),
            truncated=len(events) > limit,
        )
