"""Student Intranet search and subsite discovery over SharePoint."""

from __future__ import annotations

from typing import TYPE_CHECKING

from all_abt_ntu.shared.microsoft.sharepoint import SharePointTransport

from . import parser, scope
from .models import IntranetError, IntranetSite

if TYPE_CHECKING:
    from all_abt_ntu.services.outlook.browser.session import OutlookSession

_ENTRY = f"https://{scope.HOST}{scope.SITE_PATH}"
_SELECT = "Title,Path,FileType,LastModifiedTime,SiteTitle,HitHighlightedSummary,Description,contentclass"


class SharePoint(SharePointTransport):
    def __init__(self, session: OutlookSession) -> None:
        super().__init__(
            session,
            site_path=scope.SITE_PATH,
            name="Student Intranet",
            error=IntranetError,
        )

    async def _search(
        self,
        text: str,
        *,
        start: int = 0,
        limit: int = 10,
        refiners: str | None = None,
        properties: str = _SELECT,
    ) -> dict:
        params = {
            "querytext": "'" + scope.odata_string(text) + "'",
            "startrow": str(start),
            "rowlimit": str(limit),
            "selectproperties": "'" + properties + "'",
            "trimduplicates": "false",
            "summarylength": "300",
        }
        if refiners:
            params["refiners"] = "'" + refiners + "'"
        return await self._json(scope.SITE_PATH, "search/query", params)

    @staticmethod
    def _within(path: str) -> str:
        return f'path:"https://{scope.HOST}{path}"'

    async def _sites(self) -> list[IntranetSite]:
        async def load() -> list[IntranetSite]:
            sites: dict[str, IntranetSite] = {}
            for start in range(0, 500, 100):
                text = f"contentclass:STS_Web {self._within(scope.SITE_PATH)}"
                data = await self._search(
                    text, start=start, limit=100, properties="Title,Path"
                )
                rows, total = parser.search_table(data)
                for row in rows:
                    site = parser.site_of(row)
                    if (
                        site is not None
                        and site.path.lower() != scope.SITE_PATH.lower()
                    ):
                        sites[site.path.lower()] = site
                if start + len(rows) >= total:
                    break
                if len(rows) < 100:
                    raise IntranetError(
                        "The Student Intranet ended its site listing early."
                    )
            else:
                raise IntranetError(
                    "The Student Intranet site listing exceeds the retrieval limit."
                )
            return sorted(sites.values(), key=lambda site: site.path.lower())

        return await self._cached("sites", 3600, load)

    async def _web_of(self, path: str) -> str:
        """The site that owns a path. A subsite answers for its own pages, files and lists."""
        owner = scope.SITE_PATH
        for site in await self._sites():
            lower = site.path.lower()
            if path.lower().startswith(lower + "/") and len(site.path) > len(owner):
                owner = site.path
        return owner
