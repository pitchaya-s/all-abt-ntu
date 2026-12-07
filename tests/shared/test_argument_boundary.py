"""Arguments are checked once, by each operation's own annotations.

The CLI and MCP both validate a call against the operation's signature before
it runs, so operations do not repeat range and type checks on their arguments.
These cases pin the constraints that the operations rely on.
"""

import asyncio
import inspect
import unittest

from pydantic import ValidationError, validate_call

from all_abt_ntu.services.campus.client import ServiceClient
from all_abt_ntu.services.careeraxis.client import CareerAxisClient
from all_abt_ntu.services.faculty.client import FacultyClient
from all_abt_ntu.services.news.client import NewsClient
from all_abt_ntu.services.ntulearn.services import content, files, overview
from all_abt_ntu.services.ntulearn.services.videos import download_video
from all_abt_ntu.services.omnibus.client import OmnibusClient
from all_abt_ntu.services.onestop.attachments.service import AttachmentService
from all_abt_ntu.services.onestop.client import OneStopClient
from all_abt_ntu.services.onestop.services.cart import CartService, FavouriteService
from all_abt_ntu.services.onestop.services.forms import FormService
from all_abt_ntu.services.onestop.services.knowledge import KnowledgeService
from all_abt_ntu.services.onestop.services.portal import PortalService
from all_abt_ntu.services.stars.tools import academic

ID = "0123456789abcdef0123456789abcdef"
ARTICLE = {"article_id": ID}
ATTACHMENT = {"course_id": "c1", "content_id": "c2", "attachment_id": "c3"}
VIDEO = {"course_id": "c1", "content_id": "c2", "destination": "video.mp4"}
COURSE = {"course_id": "c1", "destination": "downloads"}
NEWS = {"url": "https://www.ntu.edu.sg/news/detail/story"}
TERM = {"course_code": "SC1003", "academic_year": 2026, "semester": 1}
RENAME = {
    "target": {"kind": "request", "request_id": ID},
    "attachment_id": ID,
}

# (operation, valid arguments, argument, values that must be rejected)
CASES = [
    (ServiceClient.search, {}, "limit", [0, 101, True, "5"]),
    (ServiceClient.search, {}, "offset", [-1, 1.0]),
    (FacultyClient.list_interests, {}, "limit", [0, 101]),
    (FacultyClient.list_interests, {}, "offset", [-1]),
    (FacultyClient.search, {}, "page", [0, 10001, True]),
    (NewsClient.search, {}, "page", [0, 10001, True]),
    (NewsClient.search, {}, "sort", ["unsupported"]),
    (NewsClient.get_article, NEWS, "offset", [-1]),
    (NewsClient.get_article, NEWS, "max_chars", [0, 50001]),
    (OmnibusClient.list_stops, {}, "limit", [0, 101]),
    (OmnibusClient.list_stops, {}, "offset", [-1]),
    (CareerAxisClient.search_opportunities, {}, "query", ["x" * 201, 5]),
    (CareerAxisClient.search_opportunities, {}, "page", [0, 51, True]),
    (CareerAxisClient.search_opportunities, {}, "limit", [0, 51, "5"]),
    (CareerAxisClient.get_opportunity, {}, "url", ["x" * 1001, 5]),
    (CareerAxisClient.get_portal_record, {}, "url", ["x" * 1001, 5]),
    (files.read_file_content, ATTACHMENT, "max_chars", [0, 100001]),
    (files.read_file_content, ATTACHMENT, "max_pages", [0, 51]),
    (files.download_course, COURSE, "max_files", [0, 501]),
    (files.download_course, COURSE, "max_total_mb", [0, 501]),
    (overview.whats_new, {}, "max_items", [0, 501]),
    (download_video, VIDEO, "max_mb", [0, 2001]),
    (content.search_all_courses, {}, "query", ["", "x" * 201, 5]),
    (content.search_all_courses, {"query": "x"}, "max_results", [0, 201]),
    (OneStopClient.list_catalog_items, {}, "query", [5, "x" * 201]),
    (OneStopClient.get_knowledge_article, ARTICLE, "offset", [-1]),
    (OneStopClient.get_knowledge_article, ARTICLE, "max_chars", [0, 50001]),
    (
        KnowledgeService.set_comment_like,
        {**ARTICLE, "comment_id": ID},
        "liked",
        [None, "maybe"],
    ),
    (KnowledgeService.rate, ARTICLE, "rating", [0, 6, True, "5"]),
    (KnowledgeService.set_helpful, ARTICLE, "helpful", [None, "maybe"]),
    (KnowledgeService.set_subscription, ARTICLE, "subscribed", [None, "maybe"]),
    (
        KnowledgeService.set_subscription,
        {**ARTICLE, "subscribed": True},
        "include_knowledge_base",
        [None, "maybe"],
    ),
    (KnowledgeService.set_favourite, ARTICLE, "favourite", [None, "maybe"]),
    (CartService.save, {}, "name", ["", "x" * 101, 5]),
    (CartService.save, {"name": "x"}, "item_ids", ["abc", [5]]),
    (
        FavouriteService.set_catalog_favourite,
        {"category_id": ID, "item_id": ID},
        "favourite",
        [None, "maybe"],
    ),
    (
        FormService.search_references,
        {"draft_id": "d" * 16, "field_name": "f"},
        "query",
        ["", "x" * 101, 5],
    ),
    (
        FormService.search_references,
        {"draft_id": "d" * 16, "field_name": "f", "query": "x"},
        "limit",
        [0, 101],
    ),
    (PortalService.update_profile, {"value": "x"}, "field_name", [5]),
    (PortalService.update_profile, {"field_name": "f"}, "value", ["x" * 10001, 5]),
    (PortalService.set_notifications, {}, "enabled", [None, "maybe"]),
    (AttachmentService.rename, RENAME, "file_name", ["", "x" * 201, 5]),
    (academic.get_course_indexes, TERM, "limit", [0, 51, True]),
    (academic.get_course_indexes, TERM, "offset", [-1]),
]


class Unused:
    """Stands in for the service object: touching it means the operation ran."""

    def __getattr__(self, name):
        raise AssertionError(f"The operation ran and used {name!r}.")


def call(operation, arguments):
    """Call an operation as the CLI and MCP do, with its arguments validated."""
    first = next(iter(inspect.signature(operation).parameters))
    receiver = (Unused(),) if first in ("self", "client") else ()
    result = validate_call(operation)(*receiver, **arguments)
    return asyncio.run(result) if inspect.iscoroutine(result) else result


class ArgumentBoundaryTests(unittest.TestCase):
    def test_annotations_reject_what_operations_no_longer_recheck(self):
        for operation, valid, argument, rejected in CASES:
            for value in rejected:
                with self.subTest(
                    operation=operation.__qualname__, **{argument: value}
                ):
                    with self.assertRaises(ValidationError) as caught:
                        call(operation, {**valid, argument: value})
                    fields = {error["loc"][0] for error in caught.exception.errors()}
                    self.assertEqual(fields, {argument})
