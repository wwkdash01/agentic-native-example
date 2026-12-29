"""Exercise real HTTP handlers, SQLite transactions, and local MCP stdio."""
import asyncio
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from demo.client import call
from server.http.app import app
from server.domain.checklist import Checklist, Conflict, Draft

ENTRY = {"operation_id": "one", "title": "Review", "note": "v1"}


class ChecklistTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.dict(os.environ, DEMO_DB=str(Path(temp.name) / "app.db")))
        self.client = self.enterContext(TestClient(app))
        self.client.headers["X-Demo-User"] = "alice"
        self.initial = self.state()
        self.store = Checklist("alice")

    def state(self):
        return self.client.get("/api/state").json()

    def test_http_and_mcp_share_domain(self):
        response = self.client.post("/api/demo", json={"mode": "query", "operation_id": "q"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.state(), self.initial)
        response = self.client.post("/api/demo", json={"mode": "create", "operation_id": "agent"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.post("/api/items", json=ENTRY).status_code, 200)
        result = asyncio.run(call("alice", "list_items", {}))
        self.assertEqual(result["items"], self.state()["items"])
        self.assertEqual(len(result["items"]), len(self.initial["items"]) + 2)

    def test_takeover_blocks_other_page_and_preserves_fields(self):
        response = self.client.post("/api/demo", json={"mode": "preview", "operation_id": "one"})
        self.assertEqual(response.status_code, 200, response.text)
        before = self.state()["pending"]
        route = "/api/operations/one/"
        self.assertEqual(self.client.post(route + "takeover", json={"version": before["version"]}).status_code, 200)
        taken = self.state()["pending"]
        self.assertEqual(taken["status"], "taken")
        self.assertEqual(before["title"], taken["title"])
        for version in (before["version"], taken["version"]):
            self.assertEqual(self.client.post(route + "confirm", json={"version": version}).status_code, 409)
        self.assertEqual(self.initial["items"], self.state()["items"])
        self.assertEqual(self.client.post("/api/items", json=ENTRY).status_code, 409)
        saved = self.client.post("/api/items", json={**ENTRY, "version": taken["version"]})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertIsNone(self.state()["pending"])
        self.assertEqual(self.state()["items"][0]["title"], ENTRY["title"])

    def test_same_operation_one_record_even_if_receipt_is_lost(self):
        with ThreadPoolExecutor(4) as pool:
            records = list(pool.map(lambda _: self.store.create(Draft(**ENTRY)), range(6)))
        self.assertEqual(len({r["item"]["id"] for r in records}), 1)
        self.assertEqual(len(self.state()["items"]), len(self.initial["items"]) + 1)
        self.assertEqual(self.client.get("/api/operations/one").json(), records[0])
        self.assertEqual(self.client.post("/api/items", json={**ENTRY, "note": "changed"}).status_code, 409)

    def test_confirmation_and_cancellation(self):
        first = self.store.preview(Draft(**ENTRY))
        with self.assertRaises(Conflict):
            self.store.preview(Draft(**{**ENTRY, "operation_id": "two"}))
        with self.assertRaises(Conflict):
            self.store.create(Draft(**ENTRY))
        with self.assertRaises(Conflict):
            self.store.transition("one", "confirm", first["version"] + 1)
        self.store.transition("one", "cancel", first["version"])
        with self.assertRaises(Conflict):
            self.store.create(Draft(**ENTRY))
        new = self.store.preview(Draft(**{**ENTRY, "operation_id": "two"}))
        self.store.transition("two", "confirm", new["version"])
        self.assertEqual(len(self.state()["items"]), len(self.initial["items"]) + 1)

    def test_switch_and_stale_window(self):
        self.store.preview(Draft(**ENTRY))
        self.assertEqual(self.client.post("/api/switch", json={"user": "bob"}).status_code, 200)
        self.assertIsNone(self.state()["pending"])
        self.assertEqual(self.client.get("/api/operations/one").status_code, 404)
        self.assertEqual(self.client.post("/api/items", json=ENTRY).status_code, 403)
        self.client.headers["X-Demo-User"] = "bob"
        self.assertEqual(self.client.post("/api/items", json={**ENTRY, "user": "alice"}).status_code, 422)
        self.assertEqual(self.client.post("/api/items", json=ENTRY).status_code, 200)
        self.assertEqual(self.store.snapshot()["pending"]["status"], "pending")

    def test_switch_ends_old_stream_and_discards_late_writes(self):
        from server.http.app import snapshots, COOKIE
        original = Checklist("alice", self.client.cookies[COOKIE])

        async def scenario():
            stream = snapshots(original)
            self.assertIn('"user": "alice"', await anext(stream))
            self.store.preview(Draft(**ENTRY))
            self.assertIn('"operation_id": "one"', await anext(stream))
            self.client.post("/api/switch", json={"user": "bob"}).raise_for_status()
            with self.assertRaises(StopAsyncIteration):
                await anext(stream)
            with self.assertRaises(PermissionError):
                original.transition("one", "confirm", 1)
            self.assertIsNone(self.state()["pending"])

        asyncio.run(scenario())

    def test_confirm_and_takeover_compete_for_one_version(self):
        self.store.preview(Draft(**ENTRY))

        def attempt(action):
            try:
                return self.store.transition("one", action, 1)["status"]
            except Conflict:
                return "conflict"

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt, ("confirm", "takeover")))
        self.assertEqual(results.count("conflict"), 1)
        self.assertEqual(len(self.state()["items"]), int("committed" in results))

    def test_mcp_lost_receipt_is_recovered_with_no_second_write(self):
        asyncio.run(call("alice", "create_item", ENTRY))  # Discard the first reply.
        receipt = asyncio.run(call("alice", "get_operation", {"operation_id": "one"}))
        self.assertEqual(receipt["status"], "committed")
        self.assertEqual([receipt["item"]], self.state()["items"])
        self.assertEqual(asyncio.run(call("bob", "list_items", {})), {"items": []})

    def test_preview_rejects_writes_after_candidate_is_taken(self):
        self.store.preview(Draft(**ENTRY))
        self.store.transition("one", "takeover", 1)
        with self.assertRaises(Conflict):
            asyncio.run(call("alice", "create_item", ENTRY))
        self.assertEqual(self.state()["items"], [])
        self.assertEqual(self.store.receipt("one")["status"], "taken")

    def test_missing_identity_guard_and_validation(self):
        self.client.headers.pop("X-Demo-User")
        self.assertEqual(self.client.post("/api/items", json=ENTRY).status_code, 403)
        self.client.headers["X-Demo-User"] = "alice"
        for invalid in ({"operation_id": ""}, {"note": "n" * 501}, {"title": "  "}):
            self.assertEqual(self.client.post("/api/items", json={**ENTRY, **invalid}).status_code, 422)
        self.assertEqual(self.state(), self.initial)
