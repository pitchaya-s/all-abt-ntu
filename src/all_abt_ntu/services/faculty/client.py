from urllib.parse import urlencode
from uuid import UUID

from all_abt_ntu.public_http_client import PublicHTTPClient

from . import parser
from .models import FacultyError, Interests

DIRECTORY = "https://www.ntu.edu.sg/research/faculty-directory/"
API = DIRECTORY + "GetAcademicProfiles/"


def query_text(value):
    if (
        not isinstance(value, str)
        or len(value) > 200
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise FacultyError(
            "query must be at most 200 characters without control characters; omit it to browse."
        )
    return value.strip()


from typing import Annotated
from pydantic import Field
from .models import SearchResults

Query = Annotated[str, Field(max_length=200)]
InterestID = Annotated[
    str,
    Field(
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    ),
]


class FacultyClient:
    def __init__(self):
        self.http = PublicHTTPClient(
            "NTU faculty directory",
            ["www.ntu.edu.sg"],
            {"application/json", "text/html"},
        )

    def _interests(self, refresh):
        with self.http.parsed_response(DIRECTORY, refresh) as (body, snapshot):
            return parser.interest_options(body), snapshot

    def list_interests(
        self,
        query: Query = "",
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 50,
        offset: Annotated[int, Field(ge=0, strict=True)] = 0,
        refresh: bool = False,
    ) -> Interests:
        "List current faculty research-interest labels and filter IDs from NTU's directory form. Optional query matches labels by case-insensitive substring. Follow next_offset for remaining labels, then pass one interest_id to faculty_search."
        query = query_text(query).casefold()
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or type(offset) is not int
            or offset < 0
        ):
            raise FacultyError("Use limit 1–100 and a non-negative offset.")
        options, snapshot = self._interests(refresh)
        options = [item for item in options if query in item.name.casefold()]
        end = offset + limit
        return Interests(
            interests=options[offset:end],
            total_count=len(options),
            next_offset=end if end < len(options) else None,
            **snapshot,
        )

    def _page(self, query, interest_id, page, refresh):
        url = (
            API
            + "?"
            + urlencode(
                {
                    "interests": interest_id or "all",
                    "page": page,
                    "searchFaculty": query,
                }
            )
        )
        with self.http.parsed_response(url, refresh) as (body, snapshot):
            return parser.search_results(body, snapshot, page)

    def search(
        self,
        query: Query = "",
        interest_id: InterestID | None = None,
        page: Annotated[int, Field(ge=1, le=10000, strict=True)] = 1,
        refresh: bool = False,
    ) -> SearchResults:
        "Search NTU's public faculty directory by name, optionally filtered by one research interest. Omit query to browse. Copy interest_id from faculty_list_interests. Returns names, schools, public emails, appointments, interests, abbreviated biographies and profile links. Pages start at 1, with up to ten profiles; follow next_page."
        query = query_text(query)
        if type(page) is not int or not 1 <= page <= 10000:
            raise FacultyError(
                "page must be an integer from 1 to 10000; follow next_page."
            )
        if interest_id is not None:
            try:
                interest_id = str(UUID(interest_id))
            except (ValueError, TypeError, AttributeError):
                raise FacultyError(
                    "Use an interest_id returned by faculty_list_interests."
                ) from None
            options, _ = self._interests(refresh)
            if interest_id not in {item.interest_id for item in options}:
                raise FacultyError(
                    "Unknown interest_id; use faculty_list_interests to find current filter IDs."
                )
        first = self._page(query, interest_id, 1, refresh)
        if page == 1:
            return first
        if page > first.total_pages:
            raise FacultyError(
                f"Page exceeds this search's {first.total_pages} pages; start at page 1 and follow next_page."
            )
        result = self._page(query, interest_id, page, refresh)
        if (result.total_count, result.total_pages) != (
            first.total_count,
            first.total_pages,
        ):
            self.http.invalidate(first.source_url, retrieved_at=first.retrieved_at)
            self.http.invalidate(result.source_url, retrieved_at=result.retrieved_at)
            raise FacultyError(
                "NTU faculty results changed between pages; retry with refresh=true."
            )
        return result
