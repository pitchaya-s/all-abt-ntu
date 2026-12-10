"""Results and errors of the NTU InPlace operations."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from all_abt_ntu.shared.errors import OperationError


class InPlaceError(OperationError):
    """A safe failure from InPlace."""


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


Moment = str | None
PlacementStatus = Literal["all", "upcoming", "current", "to_be_finalised", "completed"]
ApplicationWindow = Literal["open", "not_yet_open", "closed"]
EventKind = Literal["placement", "engagement", "appointment"]


# ---- overview and filters ---------------------------------------------------


class ToDo(Model):
    description: str
    kind: str | None = Field(description="InPlace's name for the kind of item.")
    due: Moment = Field(description="Singapore time, ISO 8601.")
    closes: Moment
    submitted: Moment
    actioned: bool


class Notification(Model):
    title: str | None
    text: str | None
    kind: str | None


class Count(Model):
    total: int
    new: int


class OpportunityType(Model):
    type_id: str = Field(description="Pass as type_id to inplace_list_opportunities.")
    name: str
    total: int
    new: int


class OpportunityCounts(Model):
    total: int
    new: int
    types: list[OpportunityType]


class Overview(Model):
    to_dos: list[ToDo]
    notifications: list[Notification]
    opportunities: OpportunityCounts
    confirmed_placements: Count
    confirmed_applications: Count
    portal_url: str


class Tag(Model):
    tag_id: str = Field(description="Pass in tag_ids to inplace_list_opportunities.")
    name: str


class Filters(Model):
    opportunity_types: list[OpportunityType]
    tags: list[Tag]
    application_windows: list[ApplicationWindow]
    application_statuses: list[str]
    placement_statuses: list[PlacementStatus]


# ---- opportunities ------------------------------------------------------------


class OpportunitySummary(Model):
    opportunity_id: str = Field(description="Pass to inplace_get_opportunity.")
    name: str
    type: str | None
    agency: str | None
    new: bool
    shortlisted: bool
    application_status: str | None = Field(
        description="Your application's state, such as Viewed or Applied; null when you have not opened it."
    )
    starts: Moment
    ends: Moment
    durations: list[str]
    applications_open: Moment
    applications_close: Moment
    can_apply: bool
    places: int | None
    places_available: int | None
    applications: int | None = Field(description="Applications made so far.")
    salary: str | None
    url: str


class OpportunityList(Model):
    total: int = Field(description="Matches, before paging.")
    opportunities: list[OpportunitySummary]
    next_offset: int | None = Field(
        description="Pass as offset for the next results; null when none follow."
    )


class ShortlistResult(Model):
    opportunity_id: str
    shortlisted: bool = Field(
        description="The opportunity's state on your shortlist now."
    )
    url: str


class Contact(Model):
    name: str | None
    title: str | None
    email: str | None
    phone: str | None


class FileRef(Model):
    file_id: str = Field(
        description="Pass to inplace_read_file or inplace_download_file."
    )
    name: str


class Opportunity(Model):
    opportunity_id: str
    title: str
    type: str | None
    agency: str | None
    description: str
    tags: list[str]
    experiences: list[str]
    durations: list[str]
    starts: Moment
    ends: Moment
    applications_open: Moment
    applications_close: Moment
    applications_not_yet_open: bool
    application_limit_reached: bool
    can_apply: bool
    can_withdraw: bool
    application_status: str | None
    application_instructions: str | None
    application_requirements: str | None
    places_available: int | None
    team_applications_only: bool
    salary: str | None
    contacts: list[Contact]
    coordinators: list[Contact]
    attachments: list[FileRef]
    url: str


# ---- requirements, placements and calendar -------------------------------------


class RequirementRule(Model):
    duration: str
    experiences: list[str] = Field(description="Experience codes that count.")
    minimum: float | None
    maximum: float | None
    unit: str | None
    cumulative: bool


class RequirementGroup(Model):
    name: str
    rules: list[RequirementRule]
    placements: int
    percent_logged: float | None
    percent_allocated: float | None


class Requirements(Model):
    unit: str | None
    required: float | None
    completed: float | None
    allocated: float | None
    remaining: float | None
    groups: list[RequirementGroup]


class Placement(Model):
    title: str | None
    status: str | None
    starts: Moment
    ends: Moment
    durations: list[str]
    new: bool
    supervisors: list[str]


class Placements(Model):
    status: PlacementStatus
    placements: list[Placement]
    applications: list[Placement] = Field(
        description="Confirmed applications to opportunities, such as volunteering."
    )


class CalendarEvent(Model):
    title: str | None
    kind: EventKind | None
    starts: Moment
    ends: Moment
    all_day: bool
    location: str | None
    host: str | None
    description: str | None
    meeting_link: str | None
    placement_group: str | None
    placement_status: str | None


class Calendar(Model):
    start: str
    end: str
    events: list[CalendarEvent]


# ---- shared documents and files ---------------------------------------------------


class SharedDocument(Model):
    file_id: str = Field(
        description="Pass to inplace_read_file or inplace_download_file."
    )
    title: str
    file_name: str | None
    source: str | None
    uploaded: Moment
    last_viewed: Moment
    archived: bool


class SharedDocuments(Model):
    total: int
    documents: list[SharedDocument]


class FileText(Model):
    file_id: str
    name: str
    text: str
    truncated: bool
    pages_read: int | None = None
    total_pages: int | None = None


class DownloadResult(Model):
    file_id: str
    name: str
    path: str
    bytes_written: int
