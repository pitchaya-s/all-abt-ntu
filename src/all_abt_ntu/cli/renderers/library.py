"""Terminal views for library commands."""

from .common import detail, listing, pagination, table

search = listing(
    "Library resources",
    "records",
    (
        "title",
        "authors",
        "publication_dates",
        "resource_types",
        "availability_label",
        "record_id",
        "context",
    ),
)
record = detail(
    "Library record",
    (
        "title",
        "authors",
        "resource_types",
        "publication_dates",
        "publishers",
        "editions",
        "languages",
        "subjects",
        "descriptions",
        "identifiers",
        "links",
        "catalogue_url",
        "record_id",
        "context",
    ),
    nested="record",
)
map_availability = listing(
    "Facility availability", "spaces", ("name", "status", "space_id")
)
exam_papers = listing(
    "Past Year Exam Papers",
    "papers",
    ("paper_id", "filename", "level", "folder_term", "term_mismatch"),
)
exam_paper_download = detail("Saved exam paper", ("path", "bytes_written"))


def exam_paper_text(console, data):
    console.print(data["paper"]["filename"])
    console.print(f"Read {data['pages_read']} of {data['total_pages']} pages.")
    console.print(data["text"] or "The selected pages have no extractable text.")
    if data["truncated"]:
        console.print("The text was limited by the requested page or character count.")


def availability(console, data):
    table(
        console,
        "Holdings",
        data.get("holdings"),
        ("library", "location", "call_number", "availability"),
    )
    table(
        console,
        "Electronic access",
        data.get("electronic_services"),
        ("name", "url", "notes"),
    )


def facilities_default(console, data):
    table(
        console,
        "Library facilities",
        data.get("facilities"),
        ("name", "library", "map_slug", "space_id", "location_id", "group_id", "url"),
    )
    for notice in data.get("notices") or []:
        console.print(f"Notice: {notice}")


def facilities_schedule(console, data):
    if data.get("title"):
        console.print(data["title"])
    if data.get("description"):
        console.print(data["description"])
    spaces = data.get("spaces") or []
    if not spaces:
        console.print("Facility schedule: No results.")
    for space in spaces:
        table(
            console,
            space.get("name") or "Facility",
            space.get("slots"),
            ("start", "end", "status"),
        )
    if data.get("window_end") and data.get("date"):
        console.print(
            f"LibFacilities takes no bookings after {data['date']}, and possibly none "
            "on it. Try an earlier date if no times are shown."
        )
    pagination(console, data)
