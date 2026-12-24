from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
import time
from typing import Literal

from ..runtime import scoped_cache
from .cache import cache_ttl_seconds, CACHE_TTL_SECONDS, MAX_CACHE_ENTRIES
from .http import NTURequestError, _fetch_html_request, form_request
from .validation import _academic_term, validate_course_code
from ..domain import Course
from ..parser import (
    CourseUnavailable,
    NTUPageError,
    parse_course_description,
    parse_course_page,
    parse_course_prerequisite_metadata,
)

# How long a course is kept when its description could not be read.
_DESCRIPTION_RETRY_SECONDS = 60

_cache_lock = Lock()
_cache: dict[tuple[int, str, str], tuple[float, Course]] = {}
_prerequisite_cache: dict[tuple[int, str, str], tuple[float, dict[str, object]]] = {}

BASE_URL = "https://wish.wis.ntu.edu.sg/webexe/owa/AUS_SCHEDULE_NEW.main_display1"

SCHEDULE_FORM_URL = "https://wish.wis.ntu.edu.sg/webexe/owa/AUS_schedule_NEW.class"

COURSE_CONTENT_URL = (
    "https://wish.wis.ntu.edu.sg/webexe/owa/AUS_SUBJ_CONT.main_display1"
)

COURSE_CONTENT_FORM_URL = "https://wish.wis.ntu.edu.sg/webexe/owa/aus_subj_cont.main"


def _fetch_html(
    acadsem: str, course_code: str, *, study_mode: str = "F"
) -> tuple[str, str]:
    request = form_request(
        BASE_URL,
        {
            "acadsem": acadsem,
            "r_course_yr": "",
            "r_subj_code": course_code,
            "r_search_type": study_mode,
            "boption": "Search",
            # This is the hidden value in NTU's public form; no credentials are sent.
            "staff_access": "true",
        },
        SCHEDULE_FORM_URL,
    )
    return _fetch_html_request(request, f"class schedule for {course_code}"), BASE_URL


def _fetch_course_content_html(
    year: int, semester: str, course_code: str
) -> tuple[str, str]:
    request = form_request(
        COURSE_CONTENT_URL,
        {
            "acad": year,
            "semester": semester,
            "acadsem": f"{year}_{semester}",
            "r_course_yr": "",
            "r_subj_code": course_code,
            "boption": "Search",
        },
        COURSE_CONTENT_FORM_URL,
    )
    return _fetch_html_request(
        request, f"course content for {course_code}"
    ), COURSE_CONTENT_URL


def get_course(course_code: str, academic_year: int, semester: int | str) -> Course:
    ttl = cache_ttl_seconds(CACHE_TTL_SECONDS)
    lock, cache = scoped_cache("courses.get_course", _cache_lock, _cache)
    code = validate_course_code(course_code)
    year, semester_text, acadsem = _academic_term(academic_year, semester)
    key = (year, semester_text, code)
    now = time.monotonic()
    if ttl:
        with lock:
            cached = cache.get(key)
            if cached and now - cached[0] < ttl:
                return cached[1]

    try:
        html, source_url = _fetch_html(acadsem, code)
        try:
            course = parse_course_page(html, code)
        except CourseUnavailable:
            # Part-time courses can appear in search without a full-time schedule.
            html, source_url = _fetch_html(acadsem, code, study_mode="P")
            course = parse_course_page(html, code)
    except CourseUnavailable as error:
        raise NTURequestError(str(error)) from error
    except NTUPageError as error:
        raise NTURequestError(
            f"Could not safely parse NTU's response for {code}: {error}"
        ) from error

    description: str | None = None
    description_status: Literal["available", "not_listed", "unavailable"] = (
        "unavailable"
    )
    description_source = COURSE_CONTENT_URL
    try:
        content_html, description_source = _fetch_course_content_html(
            year, semester_text, code
        )
        description = parse_course_description(content_html, code)
        description_status = "available" if description else "not_listed"
    except (NTURequestError, NTUPageError):
        pass

    course = course.with_request_metadata(
        academic_year=year,
        semester=semester_text,
        retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        source_url=source_url,
    ).with_course_description(
        description=description,
        status=description_status,
        source_url=description_source,
    )
    if ttl:
        with lock:
            cached_at = time.monotonic()
            for expired in [
                cache_key
                for cache_key, (created_at, _) in cache.items()
                if cached_at - created_at >= ttl
            ]:
                del cache[expired]
            if key not in cache and len(cache) >= MAX_CACHE_ENTRIES:
                oldest = min(cache, key=lambda cache_key: cache[cache_key][0])
                del cache[oldest]
            if description_status == "unavailable":
                # Read the description again soon instead of leaving it out for a full TTL.
                cached_at -= max(0, ttl - _DESCRIPTION_RETRY_SECONDS)
            cache[key] = (cached_at, course)
    return course


def get_course_prerequisite_metadata(
    course_code: str, academic_year: int, semester: int | str
) -> dict[str, object]:
    """Read prerequisite metadata even when the course is not offered in the selected term."""
    ttl = cache_ttl_seconds(CACHE_TTL_SECONDS)
    lock, cache = scoped_cache(
        "courses.get_course_prerequisite_metadata", _cache_lock, _prerequisite_cache
    )
    code = validate_course_code(course_code)
    year, semester_text, _ = _academic_term(academic_year, semester)
    key = (year, semester_text, code)
    now = time.monotonic()
    if ttl:
        with lock:
            cached = cache.get(key)
            if cached and now - cached[0] < ttl:
                return deepcopy(cached[1])

    html, source_url = _fetch_course_content_html(year, semester_text, code)
    try:
        metadata = parse_course_prerequisite_metadata(html, code)
    except NTUPageError as error:
        raise NTURequestError(
            f"Could not safely parse NTU's course content for {code}: {error}"
        ) from error
    if metadata is None:
        raise NTURequestError(
            f"NTU has no course-content record for {code} in the requested term."
        )

    result: dict[str, object] = {
        **metadata,
        "academic_year": year,
        "semester": semester_text,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_url": source_url,
    }
    if ttl:
        with lock:
            cached_at = time.monotonic()
            for expired in [
                cache_key
                for cache_key, (created_at, _) in cache.items()
                if cached_at - created_at >= ttl
            ]:
                del cache[expired]
            if key not in cache and len(cache) >= MAX_CACHE_ENTRIES:
                oldest = min(
                    cache,
                    key=lambda cache_key: cache[cache_key][0],
                )
                del cache[oldest]
            cache[key] = (cached_at, deepcopy(result))
    return result
