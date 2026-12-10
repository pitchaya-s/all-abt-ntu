"""Results and errors of the NTU Student Intranet operations."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from all_abt_ntu.shared.errors import OperationError


class IntranetError(OperationError):
    """A safe failure from the Student Intranet."""


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


ResultKind = Literal["page", "document", "event", "site", "other"]


class Link(Model):
    title: str
    url: str


class SearchHit(Model):
    title: str
    url: str
    kind: ResultKind
    file_type: str | None
    site: str | None = Field(description="Title of the office or school site.")
    modified: str | None = Field(description="Last modified time, UTC, ISO 8601.")
    snippet: str


class SearchResults(Model):
    query: str
    scope: str = Field(description="The part of the intranet that was searched.")
    total: int = Field(description="Matches in the scope, before paging.")
    results: list[SearchHit]
    next_start: int | None = Field(
        description="Pass as start for the next results; null when none follow."
    )
    omitted_outside_scope: int = Field(
        description="Results left out because they are not part of the Student Intranet."
    )


class IntranetSite(Model):
    title: str
    url: str
    path: str = Field(description="Pass as site to other intranet tools.")


class CountedValue(Model):
    value: str
    count: int | None = None


class FilterValues(Model):
    sites: list[IntranetSite]
    kinds: list[str]
    file_types: list[CountedValue]
    eservice_categories: list[str]
    eservice_schools: list[str]
    eservice_offices: list[str]


class EService(Model):
    id: int
    name: str
    description: str
    url: str | None = Field(
        description="The address the intranet lists. It is not checked or opened."
    )
    categories: list[str]
    schools: list[str]
    offices: list[str]


class EServiceList(Model):
    total: int = Field(description="Entries in the whole catalogue.")
    matched: int
    services: list[EService]
    next_offset: int | None


class NavigationItem(Model):
    title: str
    url: str | None
    children: list["NavigationItem"]


class Navigation(Model):
    top: list[NavigationItem] = Field(description="The menu across the top.")
    side: list[NavigationItem] = Field(description="The menu down the side.")


class SiteList(Model):
    total: int
    sites: list[IntranetSite]


class PageEntry(Model):
    title: str | None
    url: str
    kind: Literal["page", "folder"]
    modified: str | None


class PageList(Model):
    site: str
    pages: list[PageEntry]
    next_cursor: str | None


class DocumentEntry(Model):
    name: str
    url: str
    kind: Literal["file", "folder"]
    size_bytes: int | None
    modified: str | None
    item_count: int | None


class DocumentList(Model):
    folder: str
    folders: list[DocumentEntry]
    files: list[DocumentEntry]
    total: int
    truncated: bool


class PageContent(Model):
    title: str | None
    url: str
    modified: str | None
    text: str
    links: list[Link]
    truncated: bool


class DocumentText(Model):
    url: str
    name: str
    text: str
    truncated: bool
    pages_read: int | None
    total_pages: int | None


class DownloadResult(Model):
    url: str
    path: str
    bytes_written: int


class IntranetEvent(Model):
    title: str
    start: str = Field(description="Singapore time, ISO 8601.")
    end: str | None
    all_day: bool
    location: str | None
    description: str
    site: str
    url: str


class EventList(Model):
    events: list[IntranetEvent]
    sites_checked: int
    sites_failed: int
    truncated: bool
