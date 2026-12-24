from functools import partial
import unittest
from unittest.mock import patch

from pydantic import ValidationError, validate_call

from all_abt_ntu.services.ntulearn.client.client import LearnClient
from all_abt_ntu.services.ntulearn.models import LearnError
from all_abt_ntu.services.ntulearn.services import content

from .fixtures import CONTENT, COURSE, PREFIX, RESPONSES, FixtureSession


class ContentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = FixtureSession()
        self.client = LearnClient(self.session)

    async def test_tree_depth_node_budget_and_cycles_are_explicit(self):
        result = await content.get_content_tree(self.client, COURSE)
        self.assertTrue(result.complete)
        self.assertEqual(result.contents[0].children[0].id, "_202_1")
        self.assertTrue(result.contents[0].children_complete)
        for kwargs in ({"max_depth": 1}, {"max_nodes": 1}, {"max_requests": 1}):
            result = await content.get_content_tree(self.client, COURSE, **kwargs)
            self.assertFalse(result.complete)
            self.assertTrue(result.issues)
            self.assertLessEqual(result.requests_used, kwargs.get("max_requests", 100))
        path = f"{PREFIX}/courses/{COURSE}/contents/{CONTENT}/children"
        cycle = {"results": [{"id": CONTENT, "title": "Cycle", "hasChildren": True}]}
        with patch.dict(RESPONSES, {path: cycle}):
            result = await content.get_content_tree(self.client, COURSE)
            self.assertFalse(result.complete)
            self.assertIn("cyclic", result.issues[0].message)

    async def test_search_recurses_with_breadcrumbs_and_global_limits(self):
        result = await content.search_all_courses(self.client, "SLIDES", [COURSE])
        self.assertTrue(result.complete)
        self.assertEqual(result.matches[0].breadcrumb, ["Week 1", "Example slides"])
        self.assertEqual(result.matches[0].course_id, COURSE)
        result = await content.search_all_courses(self.client, "hello", None)
        self.assertEqual(result.courses_searched, [COURSE])
        self.assertEqual(result.matches[0].content_id, "_201_1")
        self.assertFalse(
            (
                await content.search_all_courses(
                    self.client, "e", [COURSE], max_results=1
                )
            ).complete
        )
        for query in ("", " ", "x" * 201):
            with self.assertRaises((LearnError, ValidationError)):
                await validate_call(partial(content.search_all_courses, self.client))(
                    query, [COURSE]
                )

    async def test_course_codes_share_a_lookup_and_count_toward_the_scan_budget(self):
        result = await content.search_all_courses(
            self.client, "slides", ["sc0001", COURSE, "SC0001"], max_requests=3
        )
        self.assertTrue(result.complete)
        self.assertEqual(result.courses_searched, [COURSE])
        self.assertEqual(result.matches[0].course_id, COURSE)
        self.assertEqual(result.requests_used, 3)
        partial = await content.search_course_content(
            self.client, "SC0001", "slides", max_requests=1
        )
        self.assertFalse(partial.complete)
        self.assertEqual(partial.requests_used, 1)

    async def test_denied_child_retains_other_content_and_reports_partial(self):
        original = self.client.get_course_contents

        async def lookup(course_id, parent_id=None, **kwargs):
            if parent_id:
                raise LearnError("NTULearn denied access (HTTP 403).")
            return await original(course_id, parent_id, **kwargs)

        with patch.object(self.client, "get_course_contents", side_effect=lookup):
            result = await content.get_content_tree(self.client, COURSE)
        self.assertFalse(result.complete)
        self.assertEqual(len(result.contents), 2)
        self.assertFalse(result.contents[0].children_complete)
        self.assertIn("403", result.issues[0].message)

    async def test_the_text_of_an_ultra_document_carries_the_document_title(self):
        path = f"{PREFIX}/courses/{COURSE}/contents/{CONTENT}/children"
        body = {
            "id": "_203_1",
            "parentId": CONTENT,
            "title": "ultraDocumentBody",
            "body": "<p>Read chapter two.</p>",
        }
        with patch.dict(RESPONSES, {path: {"results": [body]}}):
            tree = await content.get_content_tree(self.client, COURSE)
            self.assertEqual(tree.contents[0].children[0].title, "Week 1")
            found = await content.search_course_content(self.client, COURSE, "chapter")
            self.assertEqual(
                [(match.title, match.breadcrumb) for match in found.matches],
                [("Week 1", ["Week 1"])],
            )
            # One hit for the title, and none for Blackboard's own placeholder.
            for query, hits in (("week 1", [CONTENT]), ("documentbody", [])):
                with self.subTest(query=query):
                    found = await content.search_course_content(
                        self.client, COURSE, query
                    )
                    self.assertEqual(
                        [match.content_id for match in found.matches], hits
                    )
