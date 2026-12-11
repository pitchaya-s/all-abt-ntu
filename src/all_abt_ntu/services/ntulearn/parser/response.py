"""Only known academic fields leave the local process; raw user/session payloads do not."""

from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from ..models import LearnError


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.ignored += 1
        elif tag in {"br", "p", "div", "li", "tr", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.ignored = max(0, self.ignored - 1)
        elif tag in {"p", "div", "li", "tr", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def text(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise LearnError("NTULearn returned an unexpected text field.")
    parser = _Text()
    parser.feed(value)
    return "\n".join(
        line
        for raw in "".join(parser.parts).splitlines()
        if (line := " ".join(raw.split()))
    )


def record_page(data, path):
    """Read the records and every parameter of a same-endpoint next page."""
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("results"), list)
        or any(not isinstance(item, dict) for item in data["results"])
    ):
        raise LearnError(
            "NTULearn returned an unfamiliar result list; no data was inferred."
        )
    paging = data.get("paging") or {}
    if not isinstance(paging, dict):
        raise LearnError("NTULearn returned unfamiliar pagination metadata.")
    next_page = paging.get("nextPage")
    if not next_page:
        return data["results"], None
    if not isinstance(next_page, str):
        raise LearnError("NTULearn returned an invalid next page.")
    url = urlsplit(next_page)
    if (url.scheme or url.netloc) and (
        url.scheme != "https" or url.netloc != "ntulearn.ntu.edu.sg"
    ):
        raise LearnError("NTULearn returned a next page outside its own HTTPS origin.")
    if url.path != path:
        raise LearnError("NTULearn returned a next page for a different endpoint.")
    params = parse_qs(url.query, keep_blank_values=True)
    if not params:
        raise LearnError("NTULearn returned a next page without a cursor.")
    return data["results"], params


def records(data, path):
    rows, params = record_page(data, path)
    offset = None
    if params is not None:
        try:
            offset = int(params["offset"][0])
            if offset < 0:
                raise ValueError
        except (KeyError, ValueError, IndexError) as error:
            raise LearnError(
                "NTULearn returned an invalid next-page offset."
            ) from error
    return rows, offset


def required(item, key):
    value = item.get(key)
    if not isinstance(value, str) or not value:
        raise LearnError(
            "NTULearn returned a record missing a required identifier or title."
        )
    return value
