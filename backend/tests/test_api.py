import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

os.environ.setdefault("SUPABASE_URL", "https://unit-test.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "unit-test-key")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app as api_module  # noqa: E402


class Result:
    def __init__(self, data, count=None):
        self.data = data
        self.count = count


class Query:
    def __init__(self, client, table):
        self.client = client
        self.table = table
        self.filters = []
        self.operation = "select"
        self.payload = None
        self.count_requested = False
        self.limit_count = None

    def select(self, _columns="*", count=None):
        self.count_requested = count == "exact"
        return self

    def eq(self, field, value):
        self.filters.append((field, value, False))
        return self

    def ilike(self, field, value):
        self.filters.append((field, value, True))
        return self

    def order(self, _field):
        return self

    def limit(self, amount):
        self.limit_count = amount
        return self

    def insert(self, payload):
        self.operation, self.payload = "insert", deepcopy(payload)
        return self

    def update(self, payload):
        self.operation, self.payload = "update", deepcopy(payload)
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def execute(self):
        rows = self.client.tables[self.table]
        matches = [row for row in rows if self._matches(row)]
        count = len(matches) if self.count_requested else None
        if self.operation == "select":
            if self.limit_count is not None:
                matches = matches[: self.limit_count]
            return Result(deepcopy(matches), count)
        if self.operation == "insert":
            row = deepcopy(self.payload)
            row.setdefault("id", str(uuid4()))
            if self.table == "registrations":
                row.setdefault("created_at", "2026-12-30T00:00:00+00:00")
            rows.append(row)
            return Result([deepcopy(row)])
        if self.operation == "update":
            for row in matches:
                row.update(self.payload)
            return Result(deepcopy(matches))
        for row in matches:
            rows.remove(row)
        return Result(deepcopy(matches))

    def _matches(self, row):
        for field, value, insensitive in self.filters:
            actual = row.get(field)
            if insensitive:
                if str(actual).lower() != str(value).lower():
                    return False
            elif actual != value:
                return False
        return True


class RpcQuery:
    def __init__(self, client, function, params):
        self.client, self.function, self.params = client, function, params

    def execute(self):
        p = self.params
        if self.function == "register_for_event":
            user = next((u for u in self.client.tables["users"] if u["id"] == p["p_user_id"]), None)
            event = next((e for e in self.client.tables["events"] if e["id"] == p["p_event_id"]), None)
            if not user or user["role"].lower() != "student":
                raise RuntimeError("A valid student user is required")
            if not event:
                raise RuntimeError("Event not found")
            if event["status"].lower() not in {"upcoming", "open", "published"}:
                raise RuntimeError("Registration is closed")
            if any(r["user_id"] == p["p_user_id"] and r["event_id"] == p["p_event_id"] for r in self.client.tables["registrations"]):
                raise RuntimeError("User is already registered")
            count = sum(r["event_id"] == p["p_event_id"] for r in self.client.tables["registrations"])
            if count >= event["capacity"]:
                raise RuntimeError("Event is full")
            return Query(self.client, "registrations").insert({"user_id": p["p_user_id"], "event_id": p["p_event_id"]}).execute()
        if self.function == "cancel_event_registration":
            query = Query(self.client, "registrations").eq("user_id", p["p_user_id"]).eq("event_id", p["p_event_id"])
            removed = query.delete().execute().data
            if not removed:
                raise RuntimeError("Registration not found")
            return Result({"deleted": True})
        if self.function == "delete_event_and_registrations":
            event = next((e for e in self.client.tables["events"] if e["id"] == p["p_event_id"]), None)
            if not event or event["organizer_id"] != p["p_organizer_id"]:
                raise RuntimeError("Organizer does not own this event")
            Query(self.client, "registrations").eq("event_id", event["id"]).delete().execute()
            Query(self.client, "events").eq("id", event["id"]).delete().execute()
            return Result({"deleted": True})
        raise RuntimeError(f"Unknown RPC: {self.function}")


class FakeSupabase:
    def __init__(self):
        self.tables = {
            "users": [
                {"id": "org-1", "email": "organizer@campus.test", "role": "organizer"},
                {"id": "student-1", "email": "one@campus.test", "role": "student"},
                {"id": "student-2", "email": "two@campus.test", "role": "student"},
            ],
            "events": [
                {"id": "event-1", "organizer_id": "org-1", "title": "Open event", "capacity": 1, "status": "upcoming"},
                {"id": "event-closed", "organizer_id": "org-1", "title": "Closed event", "capacity": 4, "status": "closed"},
            ],
            "registrations": [],
        }

    def table(self, name):
        return Query(self, name)

    def rpc(self, function, params):
        return RpcQuery(self, function, params)


class ApiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.database = FakeSupabase()
        api_module.supabase = self.database
        self.client = api_module.app.test_client()

    def test_user_switch_sources_and_events_include_live_capacity_counts(self):
        self.assertEqual(len(self.client.get("/api/users?role=student").json), 2)
        response = self.client.get("/api/events")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json[0]["registration_count"], 0)
        self.assertEqual(response.json[0]["organizer"]["email"], "organizer@campus.test")

    def test_cors_preflight_allows_frontend_methods_and_headers(self):
        response = self.client.options(
            "/api/registrations",
            headers={
                "Origin": "https://campusconnect.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "*")
        self.assertIn("POST", response.headers["Access-Control-Allow-Methods"])
        self.assertIn("Content-Type", response.headers["Access-Control-Allow-Headers"])

    def test_registration_duplicate_full_cancel_and_reuse_seat(self):
        body = {"user_id": "student-1", "event_id": "event-1"}
        self.assertEqual(self.client.post("/api/registrations", json=body).status_code, 201)
        self.assertEqual(self.client.post("/api/registrations", json=body).status_code, 409)
        full = self.client.post("/api/registrations", json={"user_id": "student-2", "event_id": "event-1"})
        self.assertEqual(full.status_code, 409)
        self.assertEqual(self.client.delete("/api/registrations/event-1/student-1").status_code, 200)
        available_again = self.client.post("/api/registrations", json={"user_id": "student-2", "event_id": "event-1"})
        self.assertEqual(available_again.status_code, 201)
        self.assertEqual(self.client.get("/api/events").json[0]["registration_count"], 1)
        missing_cancel = self.client.delete("/api/registrations/event-1/student-1")
        self.assertEqual(missing_cancel.status_code, 404)

    def test_closed_event_rejects_registration(self):
        response = self.client.post("/api/registrations", json={"user_id": "student-1", "event_id": "event-closed"})
        self.assertEqual(response.status_code, 409)

    def test_organizer_create_edit_capacity_guard_attendees_close_and_delete(self):
        created = self.client.post("/api/events", json={"title": "New event", "capacity": 3, "organizer_id": "org-1"})
        self.assertEqual(created.status_code, 201)
        event_id = created.json["id"]
        self.assertEqual(self.client.post("/api/registrations", json={"user_id": "student-1", "event_id": event_id}).status_code, 201)
        too_small = self.client.patch(f"/api/events/{event_id}", json={"organizer_id": "org-1", "capacity": 0})
        self.assertEqual(too_small.status_code, 409)
        changed = self.client.patch(f"/api/events/{event_id}", json={"organizer_id": "org-1", "title": "Updated", "capacity": 2})
        self.assertEqual(changed.json["title"], "Updated")
        attendees = self.client.get(f"/api/events/{event_id}/registrations?organizer_id=org-1")
        self.assertEqual(attendees.json[0]["user"]["email"], "one@campus.test")
        closed = self.client.patch(f"/api/events/{event_id}", json={"organizer_id": "org-1", "status": "closed"})
        self.assertEqual(closed.json["status"], "closed")
        self.assertEqual(self.client.post("/api/registrations", json={"user_id": "student-2", "event_id": event_id}).status_code, 409)
        deleted = self.client.delete(f"/api/events/{event_id}?organizer_id=org-1")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(any(event["id"] == event_id for event in self.database.tables["events"]))
        self.assertFalse(any(reg["event_id"] == event_id for reg in self.database.tables["registrations"]))


if __name__ == "__main__":
    unittest.main()
