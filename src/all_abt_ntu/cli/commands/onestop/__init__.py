"""Commands for the One Stop student portal."""

import typer

from ...execution import application_scope
from ...renderers import onestop as views
from ...services import invoke
from . import (
    appointments,
    attachments,
    auth,
    catalog,
    knowledge,
    payments,
    requests,
)

app = typer.Typer(
    no_args_is_help=True,
    help="Access One Stop requests, appointments, and payments.",
)
app.add_typer(
    appointments.app, name="appointments", help="Book an appointment from a form."
)
app.add_typer(
    attachments.app,
    name="attachments",
    help="List, download, upload or delete attachments.",
)
app.add_typer(auth.app, name="auth", help="Check One Stop authentication.")
app.add_typer(catalog.app, name="catalog", help="Browse catalog categories and forms.")
app.add_typer(
    knowledge.app, name="knowledge", help="Search and read knowledge articles."
)
app.add_typer(
    payments.app,
    name="payments",
    help="Explore payment services and prepare checkout links.",
)
app.add_typer(
    requests.app, name="requests", help="Browse requests or apply for a service."
)


@app.command("dashboard")
def cmd_dashboard(
    json_output: bool = typer.Option(
        False, "--json", "-j", help="Write JSON to stdout."
    ),
):
    """Read your One Stop homepage: announcements, pending actions, upcoming appointments and popular links."""
    with application_scope() as application:
        return invoke(
            application.onestop_portal.dashboard,
            {},
            json_output,
            presenter=views.dashboard,
        )
