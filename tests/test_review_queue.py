import tempfile
import unittest
from pathlib import Path

from policydesk.review_queue import (
    QueueItemClosed,
    ReviewerForbidden,
    ReviewQueue,
    route_question,
)
from policydesk.pipeline import Citation, PolicyDesk


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.queue = ReviewQueue(Path(self.tempdir.name) / "review.sqlite3")

    def tearDown(self):
        self.tempdir.cleanup()

    def submit(self, query_id, question, route=None):
        self.queue.submit(
            {
                "query_id": query_id,
                "question": question,
                "answer": "Draft response",
                "citations": [{"document": "Policy.pdf", "section": "1", "passage": "Text"}],
                "status": "pending_review",
            },
            route or route_question(question),
            "answered",
            {"Policy.pdf": "Undated"},
            ["Check version: no date/version found for Policy.pdf."],
        )

    def test_routes_entitlements_and_limits_to_senior_hr(self):
        self.assertEqual(route_question("How much leave can I carry forward?"), "senior_hr")
        self.assertEqual(route_question("Where can I find the travel policy?"), "first_line")
        self.assertEqual(route_question("When am I allowed to fly?"), "senior_hr")

    def test_items_persist_and_are_listed_oldest_first(self):
        self.submit("q_first", "Where is the policy?")
        self.submit("q_second", "What is my leave entitlement?")

        reopened = ReviewQueue(Path(self.tempdir.name) / "review.sqlite3")
        items = reopened.list_items()
        self.assertEqual([item["query_id"] for item in items], ["q_first", "q_second"])
        self.assertEqual(items[0]["citations"][0]["document"], "Policy.pdf")
        self.assertEqual(items[0]["source_dates"]["Policy.pdf"], "Undated")
        self.assertIn("Check version", items[0]["warnings"][0])
        self.assertEqual(items[1]["route"], "senior_hr")
        self.assertEqual(reopened.audit_events("q_first")[0]["action"], "submitted")

    def test_first_line_cannot_decide_senior_hr_item(self):
        self.submit("q_entitlement", "How many leave days do I get?")

        with self.assertRaises(ReviewerForbidden):
            self.queue.decide("q_entitlement", "reviewer-a", "first_line", "approved")

    def test_edit_and_decision_are_audited_and_closed_items_cannot_change(self):
        self.submit("q_location", "Where is the travel policy?")
        self.queue.edit("q_location", "reviewer-a", "first_line", "Corrected draft")
        item = self.queue.decide("q_location", "reviewer-a", "first_line", "approved")

        self.assertEqual(item["status"], "approved")
        events = self.queue.audit_events("q_location")
        self.assertEqual([event["action"] for event in events], ["submitted", "edited", "approved"])
        self.assertEqual(events[1]["detail"]["previous_answer"], "Draft response")
        with self.assertRaises(QueueItemClosed):
            self.queue.edit("q_location", "reviewer-a", "first_line", "Late edit")

    def test_source_metadata_flags_undated_and_conflicting_sources(self):
        desk = object.__new__(PolicyDesk)
        dates, warnings = desk.review_metadata(
            [
                Citation("Current_Policy_2025.pdf", "1", "Effective 1 April 2025. Policy text."),
                Citation("Unversioned.pdf", "1", "Policy text without a date."),
            ],
            "conflict",
        )

        self.assertEqual(dates["Current_Policy_2025.pdf"], "1 April 2025")
        self.assertEqual(dates["Unversioned.pdf"], "Undated")
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("Conflicting sources" in warning for warning in warnings))

    def test_wait_estimate_extends_when_backlog_exceeds_daily_capacity(self):
        self.submit("q_one", "Where is the policy?")
        self.assertEqual(
            self.queue.wait_estimate("first_line")["estimated_wait"],
            "about 4 working hours",
        )
        for index in range(2, 22):
            self.submit(f"q_{index}", "Where is the policy?")

        estimate = self.queue.wait_estimate("senior_hr")
        self.assertEqual(estimate["pending_questions"], 21)
        self.assertEqual(estimate["estimated_wait"], "about 2 working days")
        self.assertTrue(estimate["over_daily_capacity"])


if __name__ == "__main__":
    unittest.main()
