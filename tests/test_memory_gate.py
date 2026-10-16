"""Behavioral checks for provenance, isolation, TTL and incomplete decisions."""
import asyncio
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from memory_gate.gate import evaluate
from memory_gate.graphiti_adapter import export_active, namespace
from memory_gate.models import Candidate, Context, Source, timestamp
from memory_gate.store import MemoryStore

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "travel.json"


class MemoryGateTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_text())
        self.context = Context.parse(self.data["context"])
        self.sources = {item["source_id"]: Source.parse(item) for item in self.data["sources"]}
        self.now = timestamp(self.data["demo_now"])
        self.store = MemoryStore()
        self.addCleanup(self.store.close)

    def outcome(self, index, decision=None, candidate=None, context=None):
        raw = self.data["candidates"][index]
        candidate = candidate or Candidate.parse({key: value for key, value in raw.items() if key != "decision"})
        return evaluate(candidate, raw["decision"] if decision is None else decision,
                        self.sources, context or self.context, self.now)

    def fill(self):
        for index in range(3):
            self.store.put(self.outcome(index).memory)

    def test_rejects_forged_or_missing_source(self):
        raw = Candidate.parse({key: value for key, value in self.data["candidates"][0].items() if key != "decision"})
        self.assertEqual(self.outcome(0, candidate=replace(raw, source_id="missing")).reason, "unknown_source")
        self.assertEqual(self.outcome(4).reason, "evidence_not_in_source")

    def test_application_envelope_blocks_trip_to_user_promotion(self):
        self.assertEqual(self.outcome(3).reason, "scope_exceeds_source_envelope")
        self.assertTrue(self.outcome(1).accepted)

    def test_missing_nonfinite_out_of_range_or_boolean_signal_fails_closed(self):
        self.assertFalse(self.outcome(5).accepted)
        base = self.data["candidates"][0]["decision"]
        for field in ("support_probability", "scope_probability", "reuse_risk_probability"):
            for bad in (None, float("nan"), float("inf"), -0.1, 1.1, True, "0.99"):
                with self.subTest(field=field, bad=bad):
                    self.assertFalse(self.outcome(0, {**base, field: bad}).accepted)

    def test_low_support_uncertainty_and_high_risk_rejected(self):
        base = self.data["candidates"][0]["decision"]
        for field, bad in (("support_probability", 0.2), ("scope_probability", 0.2), ("reuse_risk_probability", 0.9)):
            self.assertFalse(self.outcome(0, {**base, field: bad}).accepted)

    def test_other_user_or_trip_source_cannot_be_ingested(self):
        self.assertEqual(self.outcome(0, context=replace(self.context, user_id="another-user")).reason,
                         "source_user_mismatch")
        self.assertEqual(self.outcome(1, context=replace(self.context, trip_id="another-trip")).reason,
                         "source_trip_mismatch")

    def test_recall_filters_user_trip_and_session(self):
        self.fill()
        self.assertEqual(len(self.store.active(self.context, self.now)), 3)
        self.assertEqual(len(self.store.active(replace(self.context, user_id="someone-else"), self.now)), 0)
        self.assertEqual([m.scope for m in self.store.active(replace(self.context, trip_id="trip-beta"), self.now)], ["user"])
        self.assertEqual(sorted(m.scope for m in self.store.active(replace(self.context, session_id="session-two"), self.now)), ["trip", "user"])

    def test_expiry_is_exclusive_and_purge_removes_only_expired(self):
        self.fill()
        session_end = timestamp(self.context.session_ends_at)
        trip_end = timestamp(self.context.trip_ends_at)
        self.assertEqual(sorted(m.scope for m in self.store.active(self.context, session_end)), ["trip", "user"])
        self.assertEqual([m.scope for m in self.store.active(self.context, trip_end)], ["user"])
        self.assertEqual(self.store.purge_expired(trip_end), 2)
        self.assertEqual(self.store.purge_expired(trip_end), 0)

    def test_session_cannot_outlive_trip(self):
        context = replace(self.context, session_ends_at="2030-04-09T12:00:00Z")
        memory = self.outcome(2, context=context).memory
        self.assertEqual(timestamp(memory.expires_at), timestamp(self.context.trip_ends_at))

    def test_replay_does_not_duplicate_or_extend_memory(self):
        memory = self.outcome(1).memory
        self.store.put(memory)
        self.store.put(replace(memory, expires_at="2031-01-01T00:00:00Z"))
        self.assertEqual(len(self.store.active(self.context, self.now)), 1)
        self.assertEqual(self.store.active(self.context, self.now)[0].expires_at, memory.expires_at)

    def test_sqlite_survives_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "memory.db")
            first = MemoryStore(path)
            first.put(self.outcome(0).memory)
            first.close()
            second = MemoryStore(path)
            try:
                self.assertEqual(len(second.active(self.context, self.now)), 1)
            finally:
                second.close()

    def test_graphiti_exports_only_active_non_session_memories_with_namespaces(self):
        self.fill()
        calls = []
        class Client:
            async def add_episode(self, **kwargs):
                calls.append(kwargs)
        exported = asyncio.run(export_active(Client(), self.store, self.context, self.now, "json"))
        self.assertEqual(exported, 2)
        self.assertEqual(len({call["group_id"] for call in calls}), 2)
        self.assertEqual({json.loads(call["episode_body"])["scope"] for call in calls}, {"user", "trip"})
        calls.clear()
        exported = asyncio.run(export_active(Client(), self.store, self.context, timestamp(self.context.trip_ends_at), "json"))
        self.assertEqual(exported, 1)
        self.assertEqual(json.loads(calls[0]["episode_body"])["scope"], "user")

    def test_empty_evidence_cannot_enter_contract(self):
        with self.assertRaises(ValueError):
            Candidate.parse({"candidate_id": "x", "source_id": "x", "fact": "x", "evidence": ""})


if __name__ == "__main__":
    unittest.main()
