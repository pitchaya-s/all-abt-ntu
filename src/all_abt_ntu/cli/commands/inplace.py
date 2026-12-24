"""NTU InPlace commands."""

from typing import Annotated, List, Literal, Optional

import typer

from ..execution import application_scope
from ..renderers import inplace as views
from ..services import invoke

app = typer.Typer(
    no_args_is_help=True,
    help="Read NTU InPlace placements, volunteering opportunities and requirements, and keep a shortlist, with your Microsoft sign-in.",
)

Json = Annotated[bool, typer.Option("--json", "-j", help="Write JSON to stdout.")]
FileId = Annotated[
    str,
    typer.Argument(
        help="A file id from `ntu inplace documents` or `ntu inplace opportunity`."
    ),
]


@app.command("overview")
def cmd_overview(json_output: Json = False):
    """Show your to-do items, notifications and counts."""
    with application_scope() as application:
        return invoke(
            application.inplace.get_overview, {}, json_output, presenter=views.overview
        )


@app.command("filters")
def cmd_filters(json_output: Json = False):
    """List the opportunity types and tags to filter by."""
    with application_scope() as application:
        return invoke(
            application.inplace.list_filters, {}, json_output, presenter=views.filters
        )


@app.command("opportunities")
def cmd_opportunities(
    query: Annotated[
        Optional[str], typer.Argument(help="Words to look for, such as a place.")
    ] = None,
    type_id: Annotated[
        Optional[str], typer.Option(help="A type id from `ntu inplace filters`.")
    ] = None,
    tag: Annotated[
        Optional[List[str]],
        typer.Option(help="A tag id from `ntu inplace filters`; repeat for more."),
    ] = None,
    applications: Annotated[
        Optional[Literal["open", "not_yet_open", "closed"]],
        typer.Option(
            help="Only opportunities whose application period is in this state."
        ),
    ] = None,
    new_only: Annotated[bool, typer.Option(help="Only new opportunities.")] = False,
    shortlisted_only: Annotated[
        bool, typer.Option(help="Only opportunities you shortlisted.")
    ] = False,
    include_past_applications: Annotated[
        bool, typer.Option(help="Also list ones you applied to before.")
    ] = False,
    starts_after: Annotated[Optional[str], typer.Option(help="YYYY-MM-DD.")] = None,
    starts_before: Annotated[Optional[str], typer.Option(help="YYYY-MM-DD.")] = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", help="Results to return.")
    ] = 20,
    offset: Annotated[int, typer.Option(help="Result to start from.")] = 0,
    json_output: Json = False,
):
    """List the opportunities InPlace offers you, such as Care Serve Learn volunteering."""
    with application_scope() as application:
        return invoke(
            application.inplace.list_opportunities,
            {
                "query": query,
                "type_id": type_id,
                "tag_ids": tag,
                "applications": applications,
                "new_only": new_only,
                "shortlisted_only": shortlisted_only,
                "include_past_applications": include_past_applications,
                "starts_after": starts_after,
                "starts_before": starts_before,
                "limit": limit,
                "offset": offset,
            },
            json_output,
            presenter=views.opportunities,
        )


@app.command("opportunity")
def cmd_opportunity(
    opportunity_id: Annotated[
        str, typer.Argument(help="An opportunity id from `ntu inplace opportunities`.")
    ],
    json_output: Json = False,
):
    """Open one opportunity. InPlace then shows it as Viewed, as the portal does."""
    with application_scope() as application:
        return invoke(
            application.inplace.get_opportunity,
            {"opportunity_id": opportunity_id},
            json_output,
            presenter=views.opportunity,
        )


@app.command("shortlist")
def cmd_shortlist(
    opportunity_id: Annotated[
        str, typer.Argument(help="An opportunity id from `ntu inplace opportunities`.")
    ],
    remove: Annotated[
        bool, typer.Option("--remove", help="Take it off your shortlist instead.")
    ] = False,
    json_output: Json = False,
):
    """Add an opportunity to your InPlace shortlist or take it off."""
    with application_scope() as application:
        return invoke(
            application.inplace.shortlist_opportunity,
            {"opportunity_id": opportunity_id, "shortlisted": not remove},
            json_output,
            side_effect=True,
            presenter=views.shortlist,
        )


@app.command("requirements")
def cmd_requirements(json_output: Json = False):
    """Show the placement and volunteering hours your programme requires."""
    with application_scope() as application:
        return invoke(
            application.inplace.get_requirements,
            {},
            json_output,
            presenter=views.requirements,
        )


@app.command("placements")
def cmd_placements(
    status: Annotated[
        Literal["all", "upcoming", "current", "to_be_finalised", "completed"],
        typer.Option(help="Only placements in this state."),
    ] = "all",
    json_output: Json = False,
):
    """List your confirmed placements and applications."""
    with application_scope() as application:
        return invoke(
            application.inplace.list_placements,
            {"status": status},
            json_output,
            presenter=views.placements,
        )


@app.command("calendar")
def cmd_calendar(
    start_date: Annotated[
        Optional[str], typer.Option(help="YYYY-MM-DD; default today.")
    ] = None,
    end_date: Annotated[
        Optional[str], typer.Option(help="YYYY-MM-DD; default 90 days on.")
    ] = None,
    json_output: Json = False,
):
    """List placement days, engagements and appointments in Singapore time."""
    with application_scope() as application:
        return invoke(
            application.inplace.list_calendar,
            {"start_date": start_date, "end_date": end_date},
            json_output,
            presenter=views.calendar,
        )


@app.command("documents")
def cmd_documents(
    archived: Annotated[
        bool, typer.Option(help="List archived documents instead.")
    ] = False,
    json_output: Json = False,
):
    """List the documents InPlace shares with you, such as placement letters."""
    with application_scope() as application:
        return invoke(
            application.inplace.list_documents,
            {"archived": archived},
            json_output,
            presenter=views.documents,
        )


@app.command("read")
def cmd_read(
    file_id: FileId,
    max_chars: Annotated[
        int, typer.Option(help="Characters of text to return.")
    ] = 20000,
    max_pages: Annotated[int, typer.Option(help="Pages to read.")] = 20,
    json_output: Json = False,
):
    """Read the text of a shared document or an opportunity's attachment."""
    with application_scope() as application:
        return invoke(
            application.inplace.read_file,
            {"file_id": file_id, "max_chars": max_chars, "max_pages": max_pages},
            json_output,
            presenter=views.read,
        )


@app.command("download")
def cmd_download(
    file_id: FileId,
    destination: Annotated[str, typer.Argument(help="A new local file path.")],
    json_output: Json = False,
):
    """Save a shared document or an opportunity's attachment to a new local file."""
    with application_scope() as application:
        return invoke(
            application.inplace.download_file,
            {"file_id": file_id, "destination": destination},
            json_output,
            side_effect=True,
            presenter=views.download,
        )
