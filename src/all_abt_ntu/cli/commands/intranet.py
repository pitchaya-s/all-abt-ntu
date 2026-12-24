"""Student Intranet commands."""

from typing import Annotated, Literal, Optional

import typer

from ..execution import application_scope
from ..renderers import intranet as views
from ..services import invoke

app = typer.Typer(
    no_args_is_help=True,
    help="Search and read the NTU Student Intranet with your Microsoft sign-in.",
)

Json = Annotated[bool, typer.Option("--json", "-j", help="Write JSON to stdout.")]
Site = Annotated[
    Optional[str],
    typer.Option(
        help="An office or school site, such as dept/sasd/oas. See `ntu intranet sites`."
    ),
]


@app.command("search")
def cmd_search(
    query: Annotated[str, typer.Argument(help="Words to search for.")],
    kind: Annotated[
        Optional[Literal["page", "document", "event", "site"]],
        typer.Option(help="Only pages, documents, events or sites."),
    ] = None,
    site: Site = None,
    file_type: Annotated[
        Optional[str], typer.Option(help="A file extension such as pdf or docx.")
    ] = None,
    modified_after: Annotated[Optional[str], typer.Option(help="YYYY-MM-DD.")] = None,
    modified_before: Annotated[Optional[str], typer.Option(help="YYYY-MM-DD.")] = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", help="Results to return.")
    ] = 10,
    start: Annotated[
        int, typer.Option(help="Result to start from, for the next page.")
    ] = 0,
    json_output: Json = False,
):
    """Search the Student Intranet's pages, documents, events and sites."""
    with application_scope() as application:
        return invoke(
            application.intranet.search,
            {
                "query": query,
                "kind": kind,
                "site": site,
                "file_type": file_type,
                "modified_after": modified_after,
                "modified_before": modified_before,
                "limit": limit,
                "start": start,
            },
            json_output,
            presenter=views.search,
        )


@app.command("filters")
def cmd_filters(json_output: Json = False):
    """List the site paths, kinds, file types and catalogue values the other commands accept."""
    with application_scope() as application:
        return invoke(
            application.intranet.list_filters, {}, json_output, presenter=views.filters
        )


@app.command("sites")
def cmd_sites(
    query: Annotated[
        Optional[str], typer.Argument(help="Words in the title or path.")
    ] = None,
    json_output: Json = False,
):
    """List the office, school and programme sites under the Student Intranet."""
    with application_scope() as application:
        return invoke(
            application.intranet.list_sites,
            {"query": query},
            json_output,
            presenter=views.sites,
        )


@app.command("eservices")
def cmd_eservices(
    query: Annotated[
        Optional[str],
        typer.Argument(help="Words in the name, description or keywords."),
    ] = None,
    category: Annotated[
        Optional[str], typer.Option(help="An E-Services category.")
    ] = None,
    school: Annotated[
        Optional[str], typer.Option(help="A school code such as CCDS.")
    ] = None,
    office: Annotated[
        Optional[str], typer.Option(help="An office code such as OAS.")
    ] = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", help="Results to return.")
    ] = 25,
    offset: Annotated[int, typer.Option(help="Result to start from.")] = 0,
    json_output: Json = False,
):
    """List the E-Services catalogue of student applications and systems."""
    with application_scope() as application:
        return invoke(
            application.intranet.list_eservices,
            {
                "query": query,
                "category": category,
                "school": school,
                "office": office,
                "limit": limit,
                "offset": offset,
            },
            json_output,
            presenter=views.eservices,
        )


@app.command("navigation")
def cmd_navigation(json_output: Json = False):
    """Show the Student Intranet's top and side menus."""
    with application_scope() as application:
        return invoke(
            application.intranet.get_navigation,
            {},
            json_output,
            presenter=views.navigation,
        )


@app.command("pages")
def cmd_pages(
    site: Site = None,
    title_contains: Annotated[
        Optional[str], typer.Option(help="Words in the page title.")
    ] = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", help="Results to return.")
    ] = 25,
    cursor: Annotated[
        Optional[str], typer.Option(help="next_cursor from the previous call.")
    ] = None,
    json_output: Json = False,
):
    """List the pages of the Student Intranet or of one site, newest change first."""
    with application_scope() as application:
        return invoke(
            application.intranet.list_pages,
            {
                "site": site,
                "title_contains": title_contains,
                "limit": limit,
                "cursor": cursor,
            },
            json_output,
            presenter=views.pages,
        )


@app.command("documents")
def cmd_documents(
    folder: Annotated[
        Optional[str],
        typer.Argument(help="A folder path such as dept/sasd/oas/Shared Documents."),
    ] = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", help="Results to return.")
    ] = 100,
    json_output: Json = False,
):
    """List the folders and files in one document folder."""
    with application_scope() as application:
        return invoke(
            application.intranet.list_documents,
            {"folder": folder, "limit": limit},
            json_output,
            presenter=views.documents,
        )


@app.command("page")
def cmd_page(
    url: Annotated[
        str, typer.Argument(help="A page address from a search or listing.")
    ],
    max_chars: Annotated[
        int, typer.Option(help="Characters of text to return.")
    ] = 20000,
    json_output: Json = False,
):
    """Read an intranet page's text and links."""
    with application_scope() as application:
        return invoke(
            application.intranet.read_page,
            {"url": url, "max_chars": max_chars},
            json_output,
            presenter=views.page,
        )


@app.command("read")
def cmd_read(
    url: Annotated[
        str, typer.Argument(help="A document address from a search or listing.")
    ],
    max_chars: Annotated[
        int, typer.Option(help="Characters of text to return.")
    ] = 20000,
    max_pages: Annotated[int, typer.Option(help="Pages to read.")] = 20,
    json_output: Json = False,
):
    """Read the text of a PDF, Word, PowerPoint or Excel document."""
    with application_scope() as application:
        return invoke(
            application.intranet.read_document,
            {"url": url, "max_chars": max_chars, "max_pages": max_pages},
            json_output,
            presenter=views.read,
        )


@app.command("download")
def cmd_download(
    url: Annotated[
        str, typer.Argument(help="A file address from a search or listing.")
    ],
    destination: Annotated[str, typer.Argument(help="A new local file path.")],
    json_output: Json = False,
):
    """Save an intranet file to a new local file."""
    with application_scope() as application:
        return invoke(
            application.intranet.download_file,
            {"url": url, "destination": destination},
            json_output,
            side_effect=True,
            presenter=views.download,
        )


@app.command("events")
def cmd_events(
    site: Site = None,
    start_date: Annotated[
        Optional[str], typer.Option(help="YYYY-MM-DD; default today.")
    ] = None,
    end_date: Annotated[Optional[str], typer.Option(help="YYYY-MM-DD.")] = None,
    limit: Annotated[
        int, typer.Option("--limit", "-l", help="Results to return.")
    ] = 25,
    json_output: Json = False,
):
    """List events that offices and schools publish, earliest first, in Singapore time."""
    with application_scope() as application:
        return invoke(
            application.intranet.list_events,
            {
                "site": site,
                "start_date": start_date,
                "end_date": end_date,
                "limit": limit,
            },
            json_output,
            presenter=views.events,
        )
