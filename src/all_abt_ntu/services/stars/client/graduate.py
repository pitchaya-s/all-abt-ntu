from __future__ import annotations

from copy import deepcopy
from threading import Lock
import time
from urllib.parse import urlencode

from ..runtime import scoped_cache
from .cache import cache_ttl_seconds, CACHE_TTL_SECONDS, MAX_CACHE_ENTRIES
from .http import NTURequestError, PageRequest, _fetch_html_request
from .validation import validate_course_code
from ..parser import CourseUnavailable, NTUPageError, parse_graduate_course_page
from ..parser.graduate import GraduateScheduleUnpublished, parse_graduate_course_codes

_cache_lock = Lock()
_graduate_cache: dict[str, tuple[float, dict[str, object]]] = {}

GRADUATE_SCHEDULE_URL = (
    "https://wish.wis.ntu.edu.sg/pls/webexe/pgr$subrs_timetable.examTimetable"
)
_GRADUATE_MENU_URL = "https://wish.wis.ntu.edu.sg/pls/webexe/pgr$subrs_timetable.mmenu"


def get_graduate_course_schedule(course_code: str) -> dict[str, object]:
    ttl = cache_ttl_seconds(CACHE_TTL_SECONDS)
    lock, cache = scoped_cache(
        "graduate.get_graduate_course_schedule", _cache_lock, _graduate_cache
    )
    code = validate_course_code(course_code)
    now = time.monotonic()
    if ttl:
        with lock:
            cached = cache.get(code)
            if cached and now - cached[0] < ttl:
                return deepcopy(cached[1])

    query = urlencode({"bOption": "Next", "choiceSubj": code})
    source_url = f"{GRADUATE_SCHEDULE_URL}?{query}"
    html = _fetch_html_request(
        PageRequest(source_url), f"graduate class schedule for {code}"
    )
    try:
        result = parse_graduate_course_page(html, code)
    except GraduateScheduleUnpublished as error:
        # GSLink serves the same notice for missing codes and unpublished schedules.
        try:
            codes = parse_graduate_course_codes(
                _fetch_html_request(
                    PageRequest(_GRADUATE_MENU_URL), "graduate course selector"
                )
            )
        except (NTURequestError, NTUPageError):
            raise NTURequestError(str(error)) from error
        if code not in codes:
            raise NTURequestError(
                f"NTU does not list {code} in its graduate course selector for the currently published timetable."
            ) from error
        raise NTURequestError(str(error)) from error
    except CourseUnavailable as error:
        raise NTURequestError(str(error)) from error
    except NTUPageError as error:
        raise NTURequestError(
            f"Could not safely parse NTU's graduate timetable for {code}: {error}"
        ) from error
    result["source_url"] = source_url

    if ttl:
        with lock:
            cached_at = time.monotonic()
            for expired in [
                key
                for key, (created_at, _) in cache.items()
                if cached_at - created_at >= ttl
            ]:
                del cache[expired]
            if code not in cache and len(cache) >= MAX_CACHE_ENTRIES:
                oldest = min(cache, key=lambda key: cache[key][0])
                del cache[oldest]
            cache[code] = (cached_at, deepcopy(result))
    return result
