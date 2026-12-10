"""NTU Student Intranet operations over SharePoint's REST and search APIs."""

from __future__ import annotations

import asyncio
import re
from datetime import date
from typing import TYPE_CHECKING, Annotated
from urllib.parse import parse_qs, urlsplit

from pydantic import Field

from . import parser, scope
from .arguments import DateText, Kind, SiteName
from .events import Events
from .models import (
    DocumentList,
    EService,
    EServiceList,
    FilterValues,
    IntranetError,
    Navigation,
    PageList,
    SearchResults,
    SiteList,
)
from .reading import Reading

if TYPE_CHECKING:
    from all_abt_ntu.services.outlook.browser.session import OutlookSession

_CURSOR = re.compile(r"[A-Za-z0-9=&_.:%+\-]{1,400}")


def _words(query: str) -> str:
    """Search words that cannot close the scope the query is placed in."""
    query = re.sub(r"[()\x00-\x1f\x7f]", " ", query)
    if query.count('"') % 2:
        query = query.replace('"', " ")
    return " ".join(query.split())


class IntranetClient(Events, Reading):
    def __init__(self, session: "OutlookSession") -> None:
        super().__init__(session)
        self._keywords: dict[int, str] = {}

    async def search(
        self,
        query: Annotated[str, Field(min_length=1, max_length=200)],
        kind: Kind | None = None,
        site: SiteName | None = None,
        file_type: Annotated[
            str | None,
            Field(
                pattern=r"^[A-Za-z0-9]{1,6}$",
                description="A file extension such as pdf, docx or aspx.",
            ),
        ] = None,
        modified_after: DateText | None = None,
        modified_before: DateText | None = None,
        limit: Annotated[int, Field(ge=1, le=25, strict=True)] = 10,
        start: Annotated[int, Field(ge=0, le=5000, strict=True)] = 0,
    ) -> SearchResults:
        """Search the Student Intranet's pages, documents, events and sites. Returns each match's title, address, kind, site, date and a snippet. kind narrows to page, document, event or site; site limits the search to one office or school (a path from intranet_list_sites); file_type, modified_after and modified_before narrow it further. Follow next_start for more results."""
        words = _words(query)
        if not words:
            raise IntranetError("Give some words to search for.")
        where = scope.server_path(site) if site else scope.SITE_PATH
        parts = [f"({words})", self._within(where)]
        if kind:
            parts.append(f"contentclass:{parser.KINDS[kind]}")
        if file_type:
            parts.append(f"FileType:{file_type.lower()}")
        for bound, symbol in ((modified_after, ">="), (modified_before, "<=")):
            if bound:
                try:
                    date.fromisoformat(bound)
                except ValueError:
                    raise IntranetError("Dates are written YYYY-MM-DD.") from None
                parts.append(f"LastModifiedTime{symbol}{bound}")
        # Restrictions joined only by spaces can be ignored: FileType is.
        data = await self._search(" AND ".join(parts), start=start, limit=limit)
        rows, total = parser.search_table(data)
        hits = []
        outside = 0
        for row in rows:
            hit = parser.search_hit(row)
            if hit is None:
                outside += 1
            else:
                hits.append(hit)
        following = start + len(rows)
        return SearchResults(
            query=query,
            scope=scope.absolute(where),
            total=total,
            results=hits,
            next_start=following if rows and following < total else None,
            omitted_outside_scope=outside,
        )

    async def list_sites(
        self,
        query: Annotated[str | None, Field(max_length=100)] = None,
    ) -> SiteList:
        """List the office, school and programme sites under the Student Intranet, such as the Office of Academic Services, each school and the colleges. Pass a returned path as site to other intranet tools. Optionally filter by words in the title or path."""
        sites = await self._sites()
        if query:
            needle = query.casefold()
            sites = [
                s
                for s in sites
                if needle in s.title.casefold() or needle in s.path.casefold()
            ]
        return SiteList(total=len(sites), sites=sites)

    async def list_filters(self) -> FilterValues:
        """List the values the other intranet tools accept: the site paths for search and listing, the kinds and file types search can filter on, and the categories, schools and offices of the E-Services catalogue."""
        sites, catalogue, data = await asyncio.gather(
            self._sites(),
            self._catalogue(),
            self._search(
                self._within(scope.SITE_PATH),
                limit=1,
                refiners="FileType,contentclass",
                properties="Title",
            ),
        )

        def distinct(values) -> list[str]:
            return sorted(
                {value for group in values for value in group}, key=str.casefold
            )

        return FilterValues(
            sites=sites,
            kinds=list(parser.KINDS),
            file_types=parser.refiner_counts(data, "FileType"),
            eservice_categories=distinct(s.categories for s in catalogue),
            eservice_schools=distinct(s.schools for s in catalogue),
            eservice_offices=distinct(s.offices for s in catalogue),
        )

    # ---- e-services and navigation -------------------------------------------

    async def _catalogue(self) -> list[EService]:
        async def load() -> list[EService]:
            data = await self._json(
                scope.SITE_PATH,
                "web/lists/getByTitle('E-Services%20Page%20Application%20List')/items",
                {
                    "$select": "ID,field_1,field_2,field_3,field_4,field_5,field_6,Keywords",
                    "$top": "5000",
                },
            )
            items = [
                (parser.eservice(item), parser.clean(item.get("Keywords")))
                for item in data["value"]
            ]
            self._keywords = {entry.id: words for entry, words in items}
            return [entry for entry, _ in items if entry.name]

        return await self._cached("catalogue", 900, load)

    async def list_eservices(
        self,
        query: Annotated[str | None, Field(max_length=100)] = None,
        category: Annotated[str | None, Field(max_length=100)] = None,
        school: Annotated[str | None, Field(max_length=50)] = None,
        office: Annotated[str | None, Field(max_length=50)] = None,
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 25,
        offset: Annotated[int, Field(ge=0, le=1000, strict=True)] = 0,
    ) -> EServiceList:
        """List the Student Intranet's E-Services catalogue of student applications and systems, with the address each entry links to. Filter by words in the name, description or keywords, by category, by school code such as CCDS, or by office code such as OAS; intranet_list_filters gives the values. The addresses are listed as the intranet has them and are not opened."""
        catalogue = await self._catalogue()

        def has(values: list[str], wanted: str | None) -> bool:
            return wanted is None or wanted.casefold() in (
                value.casefold() for value in values
            )

        needle = query.casefold() if query else None
        matches = [
            entry
            for entry in catalogue
            if has(entry.categories, category)
            and has(entry.schools, school)
            and has(entry.offices, office)
            and (
                needle is None
                or needle in entry.name.casefold()
                or needle in entry.description.casefold()
                or needle in self._keywords.get(entry.id, "").casefold()
            )
        ]
        page = matches[offset : offset + limit]
        following = offset + len(page)
        return EServiceList(
            total=len(catalogue),
            matched=len(matches),
            services=page,
            next_offset=following if following < len(matches) else None,
        )

    async def get_navigation(self) -> Navigation:
        """Read the Student Intranet's menus: the top menu, and the side menu with the E-Services categories, colleges and schools, and clubs and societies. Each entry has its address."""
        top, side = await asyncio.gather(
            self._json(
                scope.SITE_PATH,
                "web/navigation/TopNavigationBar",
                {"$expand": "Children"},
            ),
            self._json(
                scope.SITE_PATH, "web/navigation/QuickLaunch", {"$expand": "Children"}
            ),
        )
        return Navigation(
            top=parser.navigation(top["value"]),
            side=[
                item
                for item in parser.navigation(side["value"])
                if item.title != "Recent"
            ],
        )

    # ---- browsing -----------------------------------------------------------

    async def list_pages(
        self,
        site: SiteName | None = None,
        title_contains: Annotated[str | None, Field(max_length=100)] = None,
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 25,
        cursor: Annotated[str | None, Field(max_length=400)] = None,
    ) -> PageList:
        """List the pages and page folders of the Student Intranet or of one office or school site, newest change first. Omit site for the main intranet. title_contains filters by words in the title. When next_cursor is set, call again with the same arguments and cursor set to it."""
        web = scope.server_path(site) if site else scope.SITE_PATH
        params = {
            "$select": "Title,FileRef,FileSystemObjectType,Modified",
            "$orderby": "Modified desc",
            "$top": str(limit),
        }
        if title_contains:
            params["$filter"] = (
                f"substringof('{scope.odata_string(title_contains)}',Title)"
            )
        if cursor:
            if not _CURSOR.fullmatch(cursor):
                raise IntranetError(
                    "cursor must be a next_cursor value from an earlier call."
                )
            params["$skiptoken"] = cursor
        data = await self._json(
            web, f"web/GetList('{scope.literal(web + '/SitePages')}')/items", params
        )
        pages = [entry for entry in map(parser.page_entry, data["value"]) if entry]
        token = parse_next(data.get("odata.nextLink"))
        return PageList(site=scope.absolute(web), pages=pages, next_cursor=token)

    async def list_documents(
        self,
        folder: SiteName | None = None,
        limit: Annotated[int, Field(ge=1, le=200, strict=True)] = 100,
    ) -> DocumentList:
        """List the sub-folders and files in one document folder of the Student Intranet. folder is a path such as dept/sasd/oas/Shared Documents or dept/sasd/oas/Shared Documents/CourseRegistration; omit it for the main intranet's Shared Documents. Each file has its address, size and date; open it with intranet_read_document or intranet_download_file."""
        path = (
            scope.server_path(folder)
            if folder
            else scope.SITE_PATH + "/Shared Documents"
        )
        fields = "Name,ItemCount,ServerRelativeUrl"
        data = await self._json(
            await self._web_of(path),
            f"web/GetFolderByServerRelativeUrl('{scope.literal(path)}')",
            {
                "$expand": "Folders,Files",
                "$select": f"{fields},Folders/Name,Folders/ItemCount,Folders/ServerRelativeUrl,Folders/TimeLastModified,"
                "Files/Name,Files/Length,Files/ServerRelativeUrl,Files/TimeLastModified",
            },
        )
        folders, files = parser.folder_entries(data)
        total = len(folders) + len(files)
        return DocumentList(
            folder=scope.absolute(path),
            folders=folders[:limit],
            files=files[: max(0, limit - len(folders))],
            total=total,
            truncated=total > limit,
        )


def parse_next(link: str | None) -> str | None:
    if not link:
        return None
    token = parse_qs(urlsplit(link).query).get("$skiptoken", [None])[0]
    return token if token and _CURSOR.fullmatch(token) else None
