"""Local persistent HR review queue and reviewer audit trail."""
import json
import math
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class QueueItemNotFound(LookupError):
    pass


class QueueItemClosed(ValueError):
    pass


class ReviewerForbidden(PermissionError):
    pass


def route_question(question):
    """Route questions about amounts, eligibility, or entitlements to senior HR."""
    senior_terms = (
        r"\bhow much\b",
        r"\bhow many\b",
        r"\b(amount|cost|rupees?|rs\.?|₹|limit|maximum|minimum|budget|allowance|bonus|salary)\b",
        r"\b(entitled|entitlement|eligible|eligibility|benefit|accrue|carry forward|leave)\b",
        r"\b(allowed|permitted|claim|reimburse)\b",
        r"\b(days?|weeks?|months?|years?)\b",
    )
    text = question.lower()
    return "senior_hr" if any(re.search(term, text) for term in senior_terms) else "first_line"


class ReviewQueue:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS review_items (
                    query_id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    draft_answer TEXT NOT NULL,
                    citations_json TEXT NOT NULL,
                    source_dates_json TEXT NOT NULL DEFAULT '{}',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    source_status TEXT NOT NULL,
                    requester_id TEXT,
                    route TEXT NOT NULL CHECK (route IN ('first_line', 'senior_hr')),
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS review_items_pending_order
                    ON review_items(status, route, created_at, query_id);
                CREATE TABLE IF NOT EXISTS review_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query_id TEXT NOT NULL REFERENCES review_items(query_id),
                    action TEXT NOT NULL,
                    reviewer TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(review_items)")}
            if "source_dates_json" not in columns:
                db.execute("ALTER TABLE review_items ADD COLUMN source_dates_json TEXT NOT NULL DEFAULT '{}'")
            if "warnings_json" not in columns:
                db.execute("ALTER TABLE review_items ADD COLUMN warnings_json TEXT NOT NULL DEFAULT '[]'")
            if "requester_id" not in columns:
                db.execute("ALTER TABLE review_items ADD COLUMN requester_id TEXT")

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 10000")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="microseconds")

    @staticmethod
    def _item(row):
        item = dict(row)
        item["citations"] = json.loads(item.pop("citations_json"))
        item["source_dates"] = json.loads(item.pop("source_dates_json"))
        item["warnings"] = json.loads(item.pop("warnings_json"))
        item.pop("requester_id", None)
        return item

    def submit(self, response, route, source_status=None, source_dates=None, warnings=None, requester_id=None):
        now = self._now()
        with self._connect() as db:
            db.execute(
                """INSERT INTO review_items
                   (query_id, question, draft_answer, citations_json, source_dates_json,
                    warnings_json, source_status, requester_id, route, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                (
                    response["query_id"],
                    response["question"],
                    response["answer"],
                    json.dumps(response["citations"], ensure_ascii=False),
                    json.dumps(source_dates or {}, ensure_ascii=False),
                    json.dumps(warnings or [], ensure_ascii=False),
                    source_status or response["status"],
                    requester_id,
                    route,
                    now,
                    now,
                ),
            )
            db.execute(
                """INSERT INTO review_audit
                   (query_id, action, reviewer, detail_json, created_at)
                   VALUES (?, 'submitted', 'policydesk', '{}', ?)""",
                (response["query_id"], now),
            )

    def list_items(self, status="pending", route=None):
        query = "SELECT * FROM review_items"
        clauses, params = [], []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if route:
            clauses.append("route = ?")
            params.append(route)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at ASC, rowid ASC"
        with self._connect() as db:
            return [self._item(row) for row in db.execute(query, params).fetchall()]

    def wait_estimate(self, route):
        if route not in ("first_line", "senior_hr"):
            raise ValueError(f"Unknown review route: {route}")
        with self._connect() as db:
            pending = db.execute(
                "SELECT COUNT(*) FROM review_items WHERE status = 'pending'"
            ).fetchone()[0]
        extra_days = max(0, math.ceil((pending - 20) / 20))
        target_hours = 4 if route == "first_line" else 8
        estimated_hours = target_hours + extra_days * 8
        if estimated_hours < 8:
            estimate = f"about {estimated_hours} working hours"
        elif estimated_hours % 8 == 0:
            days = estimated_hours // 8
            estimate = f"about {days} working " + ("day" if days == 1 else "days")
        else:
            days, hours = divmod(estimated_hours, 8)
            estimate = f"about {days} working " + ("day" if days == 1 else "days")
            estimate += f" and {hours} working hours"
        return {
            "route": route,
            "pending_questions": pending,
            "estimated_wait": estimate,
            "over_daily_capacity": pending > 20,
        }

    def get_item(self, query_id):
        with self._connect() as db:
            row = db.execute("SELECT * FROM review_items WHERE query_id = ?", (query_id,)).fetchone()
        if row is None:
            raise QueueItemNotFound(query_id)
        return self._item(row)

    def employee_status(self, query_id, requester_id):
        with self._connect() as db:
            row = db.execute(
                "SELECT query_id, status, draft_answer, citations_json, requester_id "
                "FROM review_items WHERE query_id = ?",
                (query_id,),
            ).fetchone()
        if row is None or not row["requester_id"] or not secrets.compare_digest(row["requester_id"], requester_id):
            raise QueueItemNotFound(query_id)
        if row["status"] == "approved":
            return {
                "query_id": row["query_id"],
                "status": "approved",
                "answer": row["draft_answer"],
                "citations": json.loads(row["citations_json"]),
            }
        if row["status"] == "rejected":
            return {
                "query_id": row["query_id"],
                "status": "rejected",
                "message": "HR could not approve this draft. Please contact HR.",
            }
        return {"query_id": row["query_id"], "status": "pending_review"}

    def audit_events(self, query_id):
        with self._connect() as db:
            if db.execute("SELECT 1 FROM review_items WHERE query_id = ?", (query_id,)).fetchone() is None:
                raise QueueItemNotFound(query_id)
            rows = db.execute(
                "SELECT action, reviewer, detail_json, created_at FROM review_audit "
                "WHERE query_id = ? ORDER BY id ASC",
                (query_id,),
            ).fetchall()
        return [
            {
                "action": row["action"],
                "reviewer": row["reviewer"],
                "detail": json.loads(row["detail_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def _pending_item(self, db, query_id, role):
        row = db.execute("SELECT * FROM review_items WHERE query_id = ?", (query_id,)).fetchone()
        if row is None:
            raise QueueItemNotFound(query_id)
        if row["status"] != "pending":
            raise QueueItemClosed(query_id)
        if row["route"] == "senior_hr" and role != "senior_hr":
            raise ReviewerForbidden(query_id)
        return row

    def edit(self, query_id, reviewer, role, answer):
        now = self._now()
        with self._connect() as db:
            row = self._pending_item(db, query_id, role)
            db.execute("UPDATE review_items SET draft_answer = ?, updated_at = ? WHERE query_id = ?",
                       (answer, now, query_id))
            db.execute(
                """INSERT INTO review_audit
                   (query_id, action, reviewer, detail_json, created_at)
                   VALUES (?, 'edited', ?, ?, ?)""",
                (query_id, reviewer, json.dumps({"previous_answer": row["draft_answer"], "new_answer": answer}), now),
            )
        return self.get_item(query_id)

    def decide(self, query_id, reviewer, role, action, reason=""):
        if action not in ("approved", "rejected"):
            raise ValueError(f"Unsupported review decision: {action}")
        now = self._now()
        with self._connect() as db:
            self._pending_item(db, query_id, role)
            db.execute("UPDATE review_items SET status = ?, updated_at = ? WHERE query_id = ?",
                       (action, now, query_id))
            db.execute(
                """INSERT INTO review_audit
                   (query_id, action, reviewer, detail_json, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (query_id, action, reviewer, json.dumps({"reason": reason}), now),
            )
        return self.get_item(query_id)
