"""LibFacilities' signed-in browser and read-only daily time grids."""

from collections import OrderedDict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import math
import re
import time
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlsplit

from all_abt_ntu.shared.microsoft.portal import MicrosoftPortal
from . import BASE, requested_time
from ..models import Day, FacilityID, FacilitySchedule, LibraryError, SpaceSchedule
from .schedule import parse_slots, schedule_path

if TYPE_CHECKING:
    from all_abt_ntu.services.outlook.browser.session import OutlookSession


class FacilitySession(MicrosoftPortal):
    _thread_name = "libfacilities"
    _name = "LibFacilities"
    _error = LibraryError
    # LibAuth passes the browser between LibFacilities and Microsoft.
    _hosts = frozenset({"libcalendar.ntu.edu.sg", "au.libauth.com"})
    # The page for an unknown ID is signed in as well; it just has no springyPage.
    _ready = """path => location.pathname === path
        && (typeof springyPage === 'undefined' ? document.readyState === 'complete'
            : springyPage.locationId > 0)"""

    def __init__(self, microsoft: "OutlookSession", browser_owner=None):
        super().__init__(microsoft, browser_owner)
        self._cache: OrderedDict[tuple[str, str], tuple[float, FacilitySchedule]] = (
            OrderedDict()
        )

    def _closed_error(self):
        return LibraryError("The library session is closed; restart the MCP server.")

    def _failure(self, error):
        # Playwright errors can contain credentials, session URLs, and page content.
        return LibraryError(
            "LibFacilities returned an unexpected page or a connection failed; retry later."
        )

    def _launch_failure(self, error):
        return LibraryError(
            "LibFacilities could not start Playwright Chromium. Install the personal extra "
            "and its matching Chromium build with `ntu cli setup` or run "
            "`python -m playwright install chromium` in the same environment."
        )

    def _dispose(self):
        super()._dispose()
        self._cache.clear()

    def get_schedule(
        self,
        date: Day,
        space_id: FacilityID | None = None,
        location_id: FacilityID | None = None,
        group_id: FacilityID | None = None,
        refresh: bool = False,
    ) -> FacilitySchedule:
        """Read a day's LibFacilities room/seat time grid, room description and source status classes. Supply space_id, or both location_id and group_id, from facility/map results. Uses the shared Microsoft sign-in and Chromium. Reuses an in-memory session and caches for 60 seconds. No booking, cart, checkout, loan, or hold is submitted. Missing slots are unknown, not free."""
        requested_time(date, "00:00")
        path = schedule_path(space_id, location_id, group_id)
        return self._run(self._get_schedule, path, date, refresh)

    def _get_schedule(self, path, day, refresh):
        self._credentials()
        key = (path, day)
        cached = self._cache.get(key)
        if not refresh and cached and time.monotonic() - cached[0] < 60:
            result = deepcopy(cached[1])
            result.cached = True
            self._cache.move_to_end(key)
            return result
        for attempt in range(2):
            self._visit(BASE + path)
            page = self._page
            settings = page.evaluate(
                "typeof springyPage === 'undefined' ? null : ({lid:springyPage.locationId,gid:springyPage.groupId,eid:springyPage.itemId,seat:springyPage.isSeatBooking,seatId:springyPage.seatId,zone:springyPage.zoneId,pageSize:springyPage.pageSize,count:springyPage.resourceCount})"
            )
            if settings is None:
                raise LibraryError(
                    "LibFacilities has no bookable space with these IDs. Use the IDs "
                    "from the facility list or a library map."
                )
            if (
                any(
                    type(settings[k]) is not int or settings[k] < 0
                    for k in (
                        "lid",
                        "gid",
                        "seat",
                        "seatId",
                        "zone",
                        "pageSize",
                        "count",
                    )
                )
                or type(settings["eid"]) is not int
                or settings["eid"] < -1
                or settings["pageSize"] == 0
                or settings["count"] > 180
            ):
                raise LibraryError(
                    "LibFacilities returned an unsupported resource list; request a specific space_id."
                )
            if path.startswith("/space/"):
                matches = settings["eid"] == int(path.rsplit("/", 1)[1])
            else:
                query = parse_qs(urlsplit(path).query)
                matches = settings["lid"] == int(query["lid"][0]) and settings[
                    "gid"
                ] == int(query["gid"][0])
            if not matches:
                raise LibraryError(
                    "LibFacilities returned a different facility than requested."
                )
            title = " ".join(page.locator("h1").first.inner_text().split())
            description = (
                page.locator("#s-lc-group-description").inner_text()
                if page.locator("#s-lc-group-description").count()
                else None
            )
            resources = page.evaluate(
                "resources.map(r=>[String(r.id).replace(/^eid_/,''),typeof r.title==='string'?r.title:null])"
            )
            names = dict(resources)
            if (
                len(names) != len(resources)
                or len(names) != settings["count"]
                or any(not re.fullmatch(r"[1-9][0-9]*", key) for key in names)
            ):
                raise LibraryError(
                    "LibFacilities returned an inconsistent resource list."
                )
            all_slots = []
            expired = False
            window_end = None
            for index in range(
                max(1, math.ceil(settings["count"] / settings["pageSize"]))
            ):
                self._pace()
                response = self._context.request.post(
                    BASE + "/spaces/availability/grid",
                    form={
                        **{
                            k: settings[k]
                            for k in (
                                "lid",
                                "gid",
                                "eid",
                                "seat",
                                "seatId",
                                "zone",
                                "pageSize",
                            )
                        },
                        "start": day,
                        "end": (
                            date.fromisoformat(day) + timedelta(days=1)
                        ).isoformat(),
                        "pageIndex": index,
                    },
                    headers={
                        "X-Requested-With": "XMLHttpRequest",
                        "Origin": BASE,
                        "Referer": BASE + path,
                    },
                    max_redirects=0,
                    timeout=30000,
                )
                try:
                    if response.status in (301, 302, 303, 307, 308, 401):
                        expired = True
                        break
                    if (
                        response.status != 200
                        or "application/json"
                        not in response.headers.get("content-type", "")
                    ):
                        raise LibraryError(
                            f"LibFacilities did not return a readable availability grid (HTTP {response.status}); retry later."
                        )
                    if len(response.body()) > 5_000_000:
                        raise LibraryError(
                            "LibFacilities time grid exceeded the 5 MB limit; request one space."
                        )
                    data = response.json()
                    all_slots.extend(parse_slots(data, {}, day))
                    window_end = data.get("windowEnd")
                finally:
                    response.dispose()
            if expired:
                if attempt == 0:
                    self._cache.clear()
                    self._context.clear_cookies()
                    continue
                raise LibraryError("LibFacilities session expired again; retry later.")
            if len({s.item_id for s in all_slots}) != len(all_slots):
                raise LibraryError(
                    "LibFacilities repeated resources across pages; no complete timetable was inferred."
                )
            for item in all_slots:
                item.name = names.get(item.item_id)
                if item.item_id not in names:
                    raise LibraryError(
                        "LibFacilities returned slots for an unexpected resource."
                    )
            known = {item.item_id for item in all_slots}
            all_slots.extend(
                SpaceSchedule(item_id=key, name=name, slots=[])
                for key, name in names.items()
                if key not in known
            )
            result = FacilitySchedule(
                date=day,
                title=title,
                description=description,
                spaces=all_slots,
                window_end=window_end,
                retrieved_at=datetime.now(timezone.utc),
                source_url=BASE + path,
                cached=False,
            )
            self._cache[key] = (time.monotonic(), result)
            while len(self._cache) > 32:
                self._cache.popitem(last=False)
            return deepcopy(result)
