"""Terminal views for NTU InPlace commands. InPlace's times are Singapore time."""

from .common import clock, details, entry, file_text, pagination, span, table, text
from .common import download as download

read = file_text


def _count(data):
    new = data.get("new")
    return f"{data.get('total', 0)}" + (f" ({new} new)" if new else "")


def overview(console, data):
    todos = data.get("to_dos") or []
    table(
        console,
        "To do",
        [
            {**item, "due": clock(item.get("due")), "closes": clock(item.get("closes"))}
            for item in todos
        ],
        ("description", "due", "closes", "actioned"),
    )
    table(console, "Notifications", data.get("notifications"), ("title", "text"))
    for key in ("opportunities", "confirmed_placements", "confirmed_applications"):
        name = key.replace("_", " ").capitalize()
        console.print(f"{name}: {_count(data.get(key) or {})}")
    if data.get("portal_url"):
        console.print(f"Portal: {data['portal_url']}", soft_wrap=True)


def filters(console, data):
    table(
        console,
        "Opportunity types",
        data.get("opportunity_types"),
        ("name", "total", "type_id"),
    )
    table(console, "Tags", data.get("tags"), ("name", "tag_id"))
    for key in ("application_windows", "application_statuses", "placement_statuses"):
        console.print(f"{key.replace('_', ' ').capitalize()}: {text(data.get(key))}")


def _application(item):
    window = span(item.get("applications_open"), item.get("applications_close"))
    state = "can apply now" if item.get("can_apply") else "cannot apply now"
    return f"Applications: {window or 'no dates given'}; {state}"


def _places(item):
    free, places = item.get("places_available"), item.get("places")
    if free is None:
        return None
    return f"Places available: {free}" + (f" of {places}" if places else "")


def opportunities(console, data):
    rows = data.get("opportunities") or []
    if not rows:
        console.print("Opportunities: No results.")
    for item in rows:
        marks = [
            item.get("application_status"),
            "New" if item.get("new") else None,
            "On your shortlist" if item.get("shortlisted") else None,
        ]
        entry(
            console,
            item.get("name"),
            " · ".join(
                part for part in (item.get("agency"), item.get("type"), *marks) if part
            ),
            " · ".join(
                part
                for part in (
                    span(item.get("starts"), item.get("ends")),
                    text(item.get("durations")),
                    item.get("salary"),
                )
                if part
            ),
            _application(item),
            _places(item),
            f"ID: {item.get('opportunity_id')}",
        )
    console.print(f"Total: {data.get('total', 0)}")
    pagination(console, data)


def opportunity(console, data):
    entry(
        console,
        data.get("title"),
        " · ".join(part for part in (data.get("agency"), data.get("type")) if part),
        " · ".join(
            part
            for part in (
                span(data.get("starts"), data.get("ends")),
                text(data.get("durations")),
                data.get("salary"),
            )
            if part
        ),
        _application(data),
        "You have reached the application limit."
        if data.get("application_limit_reached")
        else None,
        "Only teams can apply." if data.get("team_applications_only") else None,
        _places(data),
        f"Your application: {data['application_status']}"
        if data.get("application_status")
        else None,
        f"Tags: {text(data['tags'])}" if data.get("tags") else None,
        f"Experiences: {text(data['experiences'])}"
        if data.get("experiences")
        else None,
        url=data.get("url"),
    )
    for key in (
        "description",
        "application_requirements",
        "application_instructions",
    ):
        if data.get(key):
            console.rule(key.replace("_", " ").capitalize())
            console.print(data[key])
    for key in ("contacts", "coordinators"):
        if data.get(key):
            table(
                console,
                key.capitalize(),
                data[key],
                ("name", "title", "email", "phone"),
            )
    if data.get("attachments"):
        table(console, "Attachments", data["attachments"], ("name", "file_id"))


def shortlist(console, data):
    state = "on" if data.get("shortlisted") else "not on"
    entry(console, f"The opportunity is {state} your shortlist.", url=data.get("url"))


def requirements(console, data):
    details(
        console,
        "Requirements",
        data,
        ("unit", "required", "completed", "allocated", "remaining"),
    )
    for group in data.get("groups") or []:
        table(
            console,
            group.get("name") or "Requirement group",
            group.get("rules"),
            ("duration", "experiences", "minimum", "maximum", "unit", "cumulative"),
        )
        details(
            console,
            "Progress",
            group,
            ("placements", "percent_logged", "percent_allocated"),
        )


def placements(console, data):
    for key in ("placements", "applications"):
        table(
            console,
            f"Confirmed {key}",
            [
                {**row, "dates": span(row.get("starts"), row.get("ends"))}
                for row in data.get(key) or []
            ],
            ("title", "status", "dates", "durations", "supervisors"),
        )


def calendar(console, data):
    events = data.get("events") or []
    if not events:
        console.print("Calendar: No events.")
    for event in events:
        entry(
            console,
            event.get("title"),
            span(event.get("starts"), event.get("ends"))
            + (" (all day)" if event.get("all_day") else ""),
            " · ".join(
                part
                for part in (
                    event.get("kind"),
                    event.get("location"),
                    event.get("host"),
                    event.get("placement_group"),
                    event.get("placement_status"),
                )
                if part
            ),
            event.get("description"),
            url=event.get("meeting_link"),
        )
    console.print(f"Period: {data.get('start')} to {data.get('end')}")


def documents(console, data):
    rows = data.get("documents") or []
    table(
        console,
        "Shared documents",
        [{**row, "uploaded": clock(row.get("uploaded"))} for row in rows],
        ("title", "source", "uploaded", "archived", "file_id"),
    )
    total = data.get("total", len(rows))
    console.print(f"Total: {total}")
    if total > len(rows):
        console.print("Results may be incomplete.")
