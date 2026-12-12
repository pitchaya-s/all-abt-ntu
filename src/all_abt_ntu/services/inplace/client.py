"""NTU InPlace: placements, internships, Care Serve Learn and their requirements, read-only."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from . import parser
from .arguments import DateText
from .files import Files
from .models import (
    Calendar,
    InPlaceError,
    Overview,
    Placements,
    PlacementStatus,
    Requirements,
)
from .transport import ALLOCATIONS_API, OPPORTUNITY_API, PORTAL, STUDENT_API

_PLACEMENT_STATUSES: dict[PlacementStatus, str | None] = {
    "all": None,
    "upcoming": "1",
    "current": "2",
    "to_be_finalised": "3",
    "completed": "4",
}
# The portal's calendar asks for every kind of event and of shift.
_CALENDAR_KINDS = [("selectedEventTypes", str(kind)) for kind in (0, 1, 2)] + [
    ("selectedShiftTypes", str(kind)) for kind in range(1, 8)
]
_MAX_DAYS = 366


class InPlaceClient(Files):
    async def get_overview(self) -> Overview:
        """Show your InPlace home page: to-do items, notifications, and counts of opportunities and confirmed placements and applications. Times are Singapore time."""
        revision = await self._account_revision()
        (
            todos,
            more,
            notes,
            placements,
            applications,
            opportunities,
        ) = await self._read_concurrently(
            self._json(STUDENT_API + "dashboard/me/todos"),
            self._json(ALLOCATIONS_API + "student/dashboard/todos"),
            self._json(STUDENT_API + "notifications"),
            self._json(ALLOCATIONS_API + "student/dashboard/confirmed/counts"),
            self._json(OPPORTUNITY_API + "candidate/dashboard/confirmed/counts"),
            self._counts(),
        )
        self._check_account(revision)
        return Overview(
            to_dos=parser.to_dos(todos, more),
            notifications=[
                found
                for item in (notes if isinstance(notes, list) else [])
                if isinstance(item, dict) and (found := parser.notification(item))
            ],
            opportunities=opportunities,
            confirmed_placements=parser.count(placements),
            confirmed_applications=parser.count(applications),
            portal_url=PORTAL + "/home",
        )

    async def get_requirements(self) -> Requirements:
        """Show the placement and volunteering hours or days your programme requires, how many are completed and allocated, and each requirement group with the experience codes that count towards it."""
        return parser.requirements(
            await self._json(STUDENT_API + "requirements/placement-summary")
        )

    async def list_placements(self, status: PlacementStatus = "all") -> Placements:
        """List your confirmed placements, such as internships, and your confirmed applications to opportunities, such as volunteering. Times are Singapore time."""
        if status not in _PLACEMENT_STATUSES:
            raise InPlaceError("Use a placement status from inplace_list_filters.")
        code = _PLACEMENT_STATUSES[status]
        params = {"experienceStatus": code} if code else None
        revision = await self._account_revision()
        placements, applications = await self._read_concurrently(
            self._json(ALLOCATIONS_API + "student/placements/confirmed", params),
            self._json(
                OPPORTUNITY_API + "candidate/opportunity/applications/confirmed", params
            ),
        )
        self._check_account(revision)
        return Placements(
            status=status,
            placements=parser.placements(placements),
            applications=parser.placements(applications),
        )

    async def list_calendar(
        self, start_date: DateText | None = None, end_date: DateText | None = None
    ) -> Calendar:
        """List your InPlace calendar: placement days, engagements and appointments, earliest first, in Singapore time. Without dates it covers the next 90 days; a range can span up to a year."""
        today = datetime.now(parser.SINGAPORE).date()
        try:
            first = date.fromisoformat(start_date) if start_date else today
            last = (
                date.fromisoformat(end_date) if end_date else first + timedelta(days=90)
            )
        except (ValueError, OverflowError):
            raise InPlaceError("Use real dates as YYYY-MM-DD.") from None
        if last < first or (last - first).days > _MAX_DAYS:
            raise InPlaceError(
                "Choose an end date on or after the start date and at most a year later."
            )
        data = await self._json(
            STUDENT_API + "calendars",
            _CALENDAR_KINDS
            + [
                ("start", f"{first.isoformat()}T00:00:00"),
                ("end", f"{last.isoformat()}T23:59:59"),
            ],
        )
        return Calendar(
            start=first.isoformat(),
            end=last.isoformat(),
            events=parser.calendar_events(data),
        )
