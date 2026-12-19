import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from server import main
from server.behaviour.controller import BehaviourController
from server.behaviour.domain import move_to
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.memory.recorder import MemoryRecorder
from server.memory.store import MemorySchemaError, MemoryStore, sync_pending
from server.world.cottage import Cottage, DEFAULT_COTTAGE


class RecorderTests(unittest.TestCase):
    def test_completed_action_records_experience_and_observation(self):
        pip = Creature(hunger=100)
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 420)
        self.assertEqual([event.action for event in pip.memory.pending], ["move", "move", "eat"])
        event = pip.memory.pending[-1]
        self.assertEqual(event.location, "Kitchen")
        self.assertEqual(event.goal, "eat")
        self.assertEqual(event.outcome, "completed")
        self.assertEqual(event.started_age_seconds, 120)
        self.assertEqual(event.age_seconds, 420)
        self.assertEqual(event.world_seconds, 29220)
        self.assertEqual(event.needs_before["hunger"], 100)
        self.assertEqual(event.needs_after["hunger"], 40)
        self.assertGreater(event.valence, 0)
        self.assertIn(
            {"subject": "resource:food", "predicate": "located_at", "value": "Kitchen"},
            event.observations,
        )
        self.assertIsNone(pip.memory.active)

    def test_active_experience_resumes_after_snapshot_reload(self):
        pip = Creature(thirst=100, location="Kitchen")
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 119)
        self.assertEqual(pip.memory.pending, [])
        self.assertIsNotNone(pip.memory.active)
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(config, "SAVE_FILE", Path(directory) / "pip.json"):
                save_state(WorldClock(total_seconds=28919), pip)
                clock, restored = load_state()
        self.assertEqual(restored.memory, pip.memory)
        BehaviourController(
            recorder=MemoryRecorder(clock.total_seconds - restored.age_seconds)
        ).advance(restored, 1)
        event = restored.memory.pending[0]
        self.assertEqual(event.action, "drink")
        self.assertEqual(event.started_age_seconds, 0)
        self.assertEqual(event.age_seconds, 120)
        self.assertEqual(event.world_seconds, 28920)
        self.assertEqual(event.needs_after["thirst"], 30)

    def test_interrupted_action_does_not_teach_a_resource_fact(self):
        pip = Creature(hunger=100, location="Kitchen")
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 299)
        controller.world = Cottage(
            DEFAULT_COTTAGE.rooms,
            {name: room for name, room in DEFAULT_COTTAGE.resources.items() if name != "food"},
        )
        controller.advance(pip, 1)
        event = pip.memory.pending[0]
        self.assertEqual(event.action, "eat")
        self.assertEqual(event.outcome, "interrupted")
        self.assertEqual(event.observations, [])
        self.assertEqual(pip.hunger, 100)

    def test_exhaustion_does_not_teach_incorrect_bed_location(self):
        pip = Creature(energy=15.01, hunger=100, location="Kitchen")
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 60)
        self.assertEqual(pip.memory.pending[0].outcome, "interrupted")
        pip.energy = 94.99
        controller.advance(pip, 60)
        event = pip.memory.pending[-1]
        self.assertEqual(event.action, "sleep")
        self.assertEqual(event.outcome, "completed")
        self.assertNotIn("resource:bed", [fact["subject"] for fact in event.observations])

    def test_planned_sleep_remembers_bed_and_recovery(self):
        pip = Creature(energy=40)
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 60)
        pip.energy = 94.99
        controller.advance(pip, 60)
        event = pip.memory.pending[-1]
        self.assertEqual(event.action, "sleep")
        self.assertGreater(event.needs_after["energy"], event.needs_before["energy"])
        self.assertIn(
            {"subject": "resource:bed", "predicate": "located_at", "value": "Bedroom"},
            event.observations,
        )

    def test_routine_idle_and_repeat_walks_are_filtered(self):
        pip = Creature()
        recorder = MemoryRecorder(28800)
        recorder.begin(pip, "idle:Bedroom", "idle")
        recorder.finish(pip)
        self.assertEqual(pip.memory.pending, [])
        for _ in range(2):
            recorder.begin(pip, "move:Bedroom:Living Room", "explore")
            move_to(pip, "Living Room")
            recorder.finish(pip)
            pip.location = "Bedroom"
        self.assertEqual(len(pip.memory.pending), 1)
        self.assertEqual(pip.memory.pending[0].summary, "Discovered Living Room")


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pip.memory.sqlite3"
        self.save_path = Path(directory.name) / "pip.json"
        override = patch.object(config, "SAVE_FILE", self.save_path)
        override.start()
        self.addCleanup(override.stop)

    def eating_experience(self):
        pip = Creature(hunger=100, location="Kitchen")
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        return pip, pip.memory.pending[0]

    def test_reopen_and_query_all_memory_types(self):
        _, event = self.eating_experience()
        self.assertEqual(MemoryStore(self.path).record([event]), 1)
        reopened = MemoryStore(self.path)
        self.assertEqual(reopened.episodes(action="eat", location="Kitchen"), [event])
        self.assertEqual(reopened.episodes(outcome="interrupted"), [])
        fact = reopened.latest_fact("resource:food", "located_at")
        self.assertEqual(fact.value, "Kitchen")
        self.assertEqual(fact.observations, 1)
        association = reopened.associations("eat")[0]
        self.assertEqual(association.location, "Kitchen")
        self.assertAlmostEqual(association.mean_valence, event.valence)
        self.assertEqual(reopened.stats().episodes, 1)
        self.assertEqual(reopened.stats().latest_summary, event.summary)

    def test_duplicate_replay_never_increments_aggregates_twice(self):
        _, event = self.eating_experience()
        store = MemoryStore(self.path)
        self.assertEqual(store.record([event, event]), 1)
        self.assertEqual(store.record([event]), 0)
        self.assertEqual(store.latest_fact("resource:food", "located_at").observations, 1)
        self.assertEqual(store.associations("eat")[0].observations, 1)

    def test_atomic_batch_rolls_back_on_error(self):
        _, event = self.eating_experience()
        invalid = replace(event, event_id="invalid", importance=2)
        store = MemoryStore(self.path)
        with self.assertRaises(sqlite3.IntegrityError):
            store.record([event, invalid])
        stats = store.stats()
        self.assertEqual((stats.episodes, stats.facts, stats.associations), (0, 0, 0))
        self.assertEqual(store.record([event]), 1)

    def test_latest_observation_and_historical_facts(self):
        _, original = self.eating_experience()
        moved = replace(
            original,
            event_id="moved",
            location="Garden",
            world_seconds=original.world_seconds + 1000,
            observations=[
                {"subject": "resource:food", "predicate": "located_at", "value": "Garden"},
            ],
        )
        store = MemoryStore(self.path)
        store.record([moved, original])
        self.assertEqual(store.latest_fact("resource:food", "located_at").value, "Garden")
        self.assertEqual({fact.value for fact in store.facts("resource:food")}, {"Kitchen", "Garden"})
        self.assertEqual(store.episodes(limit=1), [moved])

    def test_importance_and_emotional_association_retrieval(self):
        _, first = self.eating_experience()
        second = replace(
            first,
            event_id="second",
            importance=0.9,
            valence=-0.5,
            world_seconds=first.world_seconds - 10,
        )
        store = MemoryStore(self.path)
        store.record([first, second])
        self.assertEqual(store.episodes(most_important=True, limit=1), [second])
        self.assertEqual(store.episodes(min_importance=0.8), [second])
        association = store.associations("eat")[0]
        self.assertEqual(association.observations, 2)
        self.assertAlmostEqual(association.mean_valence, (first.valence - 0.5) / 2)

    def test_checkpoint_recovery_and_idempotent_replay(self):
        pip, event = self.eating_experience()
        save_state(WorldClock(), pip)
        # A restart before SQLite receives the batch recovers it from the snapshot.
        _, recovered = load_state()
        self.assertEqual(recovered.memory.pending, [event])
        self.assertEqual(sync_pending(recovered.memory, self.path).episodes, 1)
        self.assertEqual(recovered.memory.pending, [])

        # A restart after commit but before the next JSON checkpoint replays safely.
        _, recovered_again = load_state()
        self.assertEqual(sync_pending(recovered_again.memory, self.path).episodes, 1)
        self.assertEqual(MemoryStore(self.path).associations("eat")[0].observations, 1)

    def test_unsupported_database_leaves_pending_experiences_available(self):
        pip, event = self.eating_experience()
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA user_version = 99")
        connection.close()
        previous = self.path.read_bytes()
        with self.assertRaises(MemorySchemaError):
            sync_pending(pip.memory, self.path)
        self.assertEqual(pip.memory.pending, [event])
        self.assertEqual(self.path.read_bytes(), previous)

    def test_terminal_preserves_outbox_when_memory_database_unavailable(self):
        clock, pip = WorldClock(), Creature()
        save_state(clock, pip)
        output = io.StringIO()
        with (
            patch.object(config, "TIME_MULTIPLIER", 6),
            patch.object(main.time, "monotonic", side_effect=[0, 30]),
            patch.object(main.time, "sleep", side_effect=KeyboardInterrupt),
            patch.object(main.os, "system"),
            patch.object(main, "sync_pending", side_effect=sqlite3.OperationalError("unavailable")),
            redirect_stdout(output),
        ):
            main.main()

        _, restored = load_state()
        self.assertGreater(len(restored.memory.pending), 0)
        self.assertIn("Memory storage unavailable", output.getvalue())
        stats, error = main.refresh_memory(restored)
        self.assertIsNone(error)
        self.assertGreater(stats.episodes, 0)
        self.assertEqual(restored.memory.pending, [])


if __name__ == "__main__":
    unittest.main()
