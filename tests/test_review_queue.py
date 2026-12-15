import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from policydesk.review_queue import (
    QueueItemClosed,
    QueueItemNotFound,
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

    def test_requester_only_sees_answer_after_approval(self):
        requester_id = hashlib.sha256(b"opaque-browser-token").hexdigest()
        response = {
            "query_id": "q_private",
            "question": "Where is the policy?",
            "answer": "Approved answer",
            "citations": [{"document": "Policy.pdf", "section": "1", "passage": "Source"}],
            "status": "pending_review",
        }
        self.queue.submit(response, "first_line", requester_id=requester_id)

        pending = self.queue.employee_status("q_private", requester_id)
        self.assertEqual(pending, {"query_id": "q_private", "status": "pending_review"})
        with self.assertRaises(QueueItemNotFound):
            self.queue.employee_status("q_private", hashlib.sha256(b"other-token").hexdigest())
        self.assertNotIn("requester_id", self.queue.get_item("q_private"))

        self.queue.decide("q_private", "reviewer-a", "first_line", "approved")
        approved = self.queue.employee_status("q_private", requester_id)
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["answer"], "Approved answer")
        self.assertEqual(approved["citations"][0]["document"], "Policy.pdf")

    def test_rejection_does_not_expose_draft_answer(self):
        requester_id = hashlib.sha256(b"opaque-browser-token").hexdigest()
        self.queue.submit(
            {
                "query_id": "q_rejected",
                "question": "Where is the policy?",
                "answer": "Unapproved draft",
                "citations": [{"document": "Policy.pdf", "section": "1", "passage": "Source"}],
                "status": "pending_review",
            },
            "first_line",
            requester_id=requester_id,
        )
        self.queue.decide("q_rejected", "reviewer-a", "first_line", "rejected", "Needs correction")

        rejected = self.queue.employee_status("q_rejected", requester_id)
        self.assertEqual(rejected["status"], "rejected")
        self.assertNotIn("answer", rejected)
        self.assertNotIn("citations", rejected)

    def test_existing_queue_database_adds_requester_column(self):
        database = Path(self.tempdir.name) / "existing.sqlite3"
        with sqlite3.connect(database) as db:
            db.execute(
                """CREATE TABLE review_items (
                    query_id TEXT PRIMARY KEY, question TEXT NOT NULL, draft_answer TEXT NOT NULL,
                    citations_json TEXT NOT NULL, source_status TEXT NOT NULL, route TEXT NOT NULL,
                    status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                )"""
            )

        ReviewQueue(database)
        with sqlite3.connect(database) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(review_items)")}
        self.assertIn("requester_id", columns)


if __name__ == "__main__":
    unittest.main()
