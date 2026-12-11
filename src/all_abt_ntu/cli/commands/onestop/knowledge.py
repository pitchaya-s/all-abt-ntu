"""One Stop knowledge commands."""

from typing import Annotated

import typer

from ...execution import application_scope
from ...helpers import group
from ...renderers import onestop as views
from ...services import invoke

app = group(default=False)


@app.command("search")
def cmd_knowledge_search(
    query: str = typer.Argument(..., help="Search text or keywords."),
    limit: int = typer.Option(20, "--limit", "-l", help="Maximum number of results."),
    offset: int = typer.Option(0, "--offset", help="Number of results to skip."),
    refresh: bool = typer.Option(
        False, "--refresh", "-r", help="Fetch fresh data instead of cached results."
    ),
    json_output: bool = typer.Option(
        False, "--json", "-j", help="Write JSON to stdout."
    ),
):
    """Search the signed-in student's One Stop knowledge base."""
    with application_scope() as application:
        return invoke(
            application.onestop.search_knowledge,
            {"query": query, "limit": limit, "offset": offset, "refresh": refresh},
            json_output,
            presenter=views.knowledge_search,
        )


@app.command("article")
def cmd_knowledge_article(
    article_id: Annotated[
        str,
        typer.Argument(
            help="The article ID returned by the relevant listing or details command."
        ),
    ],
    offset: int = typer.Option(
        0, "--offset", help="Number of article characters to skip."
    ),
    max_chars: Annotated[
        int,
        typer.Option(
            help="Maximum number of text characters to return. Default: 12000."
        ),
    ] = 12000,
    refresh: bool = typer.Option(
        False, "--refresh", "-r", help="Fetch fresh data instead of cached results."
    ),
    json_output: bool = typer.Option(
        False, "--json", "-j", help="Write JSON to stdout."
    ),
):
    """Read a knowledge article's text, text-template sections or wiki body by article_id from search_knowledge, with text pagination and source links."""
    with application_scope() as application:
        return invoke(
            application.onestop.get_knowledge_article,
            {
                "article_id": article_id,
                "offset": offset,
                "max_chars": max_chars,
                "refresh": refresh,
            },
            json_output,
            presenter=views.knowledge_article,
        )
