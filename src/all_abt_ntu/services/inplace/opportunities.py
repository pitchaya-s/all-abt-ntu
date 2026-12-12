"""InPlace opportunities, such as Care Serve Learn volunteering, and their filters."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, get_args

from pydantic import Field

from . import parser
from .arguments import GUID, DateText, OpportunityId, TagId, TypeId
from .models import (
    ApplicationWindow,
    Filters,
    InPlaceError,
    Opportunity,
    OpportunityCounts,
    OpportunityList,
    OpportunitySummary,
    PlacementStatus,
    ShortlistResult,
)
from .transport import OPPORTUNITY_API, InPlaceAPI


def _window(item: OpportunitySummary | Opportunity, now: str) -> ApplicationWindow:
    if item.applications_open is not None and now < item.applications_open:
        return "not_yet_open"
    if item.applications_close is not None and item.applications_close < now:
        return "closed"
    return "open"


class Opportunities(InPlaceAPI):
    async def _counts(self) -> OpportunityCounts:
        async def load() -> OpportunityCounts:
            data = await self._json(
                OPPORTUNITY_API + "candidate/dashboard/recommended/counts"
            )
            return parser.opportunity_counts(data)

        return await self._cached("counts", 60, load)

    async def list_filters(self) -> Filters:
        """List the opportunity types and tags that inplace_list_opportunities filters by, with the values its other filters and inplace_list_placements accept."""
        revision = await self._account_revision()
        counts = await self._counts()

        async def load_tags():
            return parser.tags(
                await self._json(OPPORTUNITY_API + "candidate/opportunities/keywords")
            )

        tags = await self._cached("tags", 3600, load_tags)
        self._check_account(revision)
        return Filters(
            opportunity_types=counts.types,
            tags=tags,
            application_windows=list(get_args(ApplicationWindow)),
            application_statuses=list(parser.APPLICATION_STATUSES),
            placement_statuses=list(get_args(PlacementStatus)),
        )

    async def list_opportunities(
        self,
        query: Annotated[
            str | None,
            Field(
                min_length=1,
                max_length=100,
                description="Words InPlace looks for in the opportunities, such as a place or an organisation.",
            ),
        ] = None,
        type_id: TypeId | None = None,
        tag_ids: Annotated[
            list[TagId] | None,
            Field(
                max_length=10,
                description="Only opportunities with every one of these tags, such as a day of the week or a region.",
            ),
        ] = None,
        applications: Annotated[
            ApplicationWindow | None,
            Field(
                description="Only opportunities whose application period is open now, not yet open, or closed."
            ),
        ] = None,
        new_only: bool = False,
        shortlisted_only: bool = False,
        include_past_applications: Annotated[
            bool,
            Field(description="Also list opportunities you have applied to before."),
        ] = False,
        starts_after: DateText | None = None,
        starts_before: DateText | None = None,
        limit: Annotated[int, Field(ge=1, le=50, strict=True)] = 20,
        offset: Annotated[int, Field(ge=0, le=5000, strict=True)] = 0,
    ) -> OpportunityList:
        """List the opportunities InPlace offers you, such as Care Serve Learn volunteering, in InPlace's order. Times are Singapore time. Listing leaves no trace in InPlace; open one with inplace_get_opportunity for its description, contacts and attachments."""
        for value in (type_id, *(tag_ids or [])):
            if value is not None and not GUID.fullmatch(value):
                raise InPlaceError("Use type and tag ids from inplace_list_filters.")
        try:
            after = starts_after and date.fromisoformat(starts_after).isoformat()
            before = starts_before and date.fromisoformat(starts_before).isoformat()
        except ValueError:
            raise InPlaceError("Use real dates as YYYY-MM-DD.") from None
        params: list[tuple[str, str]] = []
        if query is not None and query.strip():
            params.append(("keyword", query.strip()))
        if type_id is not None:
            params.append(("opportunityTypeId", type_id.lower()))
        for tag in sorted({tag.lower() for tag in tag_ids or []}):
            params.append(("keywordIds", tag))
        if shortlisted_only:
            params.append(("showShortlistedOnly", "true"))
        if include_past_applications:
            params.append(("includePastApplications", "true"))

        async def load() -> list[OpportunitySummary]:
            data = await self._json(
                OPPORTUNITY_API + "candidate/dashboard/recommended", params
            )
            if data is None:
                return []
            if not isinstance(data, list) or any(
                not isinstance(item, dict) for item in data
            ):
                raise InPlaceError("InPlace returned an unexpected opportunity list.")
            return [
                found for item in data if (found := parser.opportunity_summary(item))
            ]

        items = await self._cached(("opportunities", tuple(params)), 120, load)
        now = datetime.now(parser.SINGAPORE).isoformat(timespec="seconds")
        matches = [
            item
            for item in items
            if (not new_only or item.new)
            and (applications is None or _window(item, now) == applications)
            and (not after or (item.starts or "")[:10] >= after)
            and (not before or (item.starts or "9999")[:10] <= before)
        ]
        page = [
            item.model_copy(
                update={"can_apply": item.can_apply and _window(item, now) == "open"}
            )
            for item in matches[offset : offset + limit]
        ]
        return OpportunityList(
            total=len(matches),
            opportunities=page,
            next_offset=offset + limit if offset + limit < len(matches) else None,
        )

    async def _opportunity(self, opportunity_id: str) -> Opportunity:
        if not GUID.fullmatch(opportunity_id):
            raise InPlaceError("Use an opportunity_id from inplace_list_opportunities.")
        data = await self._json(
            OPPORTUNITY_API + f"candidate/opportunities/{opportunity_id.lower()}/detail"
        )
        if not isinstance(data, dict):
            raise InPlaceError("InPlace has no such opportunity.")
        item = parser.opportunity(data, opportunity_id.lower())
        window = _window(
            item, datetime.now(parser.SINGAPORE).isoformat(timespec="seconds")
        )
        not_yet_open = item.applications_not_yet_open or window == "not_yet_open"
        return item.model_copy(
            update={
                "applications_not_yet_open": not_yet_open,
                "can_apply": item.can_apply and window == "open" and not not_yet_open,
            }
        )

    async def get_opportunity(self, opportunity_id: OpportunityId) -> Opportunity:
        """Open one opportunity: its description, tags, dates, places, application rules, contacts and attachments, in Singapore time. InPlace records the opportunity as Viewed for you, as opening it in the portal does. Read an attachment with inplace_read_file."""
        return await self._opportunity(opportunity_id)

    async def shortlist_opportunity(
        self,
        opportunity_id: OpportunityId,
        shortlisted: Annotated[
            bool,
            Field(description="false takes the opportunity off your shortlist."),
        ] = True,
    ) -> ShortlistResult:
        """Add an opportunity to your InPlace shortlist or take it off. This does not apply: you review the shortlist in the portal and apply there. Setting the state it already has changes nothing."""
        if not GUID.fullmatch(opportunity_id):
            raise InPlaceError("Use an opportunity_id from inplace_list_opportunities.")
        opportunity_id = opportunity_id.lower()
        data = await self._json(
            OPPORTUNITY_API + f"candidate/opportunity/{opportunity_id}/shortlist",
            payload={"opportunityId": opportunity_id, "shortListed": shortlisted},
        )
        self._clear_cache()
        if not isinstance(data, dict) or data.get("isSuccess") is not True:
            reason = parser.errors(data)
            raise InPlaceError(
                "InPlace did not change the shortlist"
                + (f": {reason}" if reason else ".")
            )
        return ShortlistResult(
            opportunity_id=opportunity_id,
            shortlisted=shortlisted,
            url=parser.opportunity_url(opportunity_id),
        )
