import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from server import main
from server.behaviour.controller import BehaviourController
from server.behaviour.utility import score_goals
from server.cognition.emotions import Emotions
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.learning.engine import LearningCursorError, consolidate, learn_experience
from server.learning.state import Preference
from server.memory.recorder import MemoryRecorder
from server.memory.store import MemoryStore, sync_pending


def play_experience():
    pip = Creature(
        location="Living Room",
        emotions=Emotions(boredom=80, curiosity=0),
    )
    BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 20 * 60)
    return pip.memory.pending[0]


class ExperienceLearningTests(unittest.TestCase):
    def test_effect_measurement_separates_passive_emotional_decay(self):
        pip = Creature(
            location="Living Room",
            emotions=Emotions(happiness=95, satisfaction=85, boredom=0, curiosity=0),
        )
        pip.behaviour.goal = "play"
        pip.behaviour.target = "Living Room"
        pip.behaviour.plan = ["play:Living Room"]
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 1200)
        event = pip.memory.pending[0]
        self.assertLess(event.valence, 0)
        self.assertGreater(event.effect_valence, 0)

        learner = Creature()
        learn_experience(learner, event)
        self.assertGreater(learner.learning.activity_preference("play"), 0)

        legacy_learner = Creature()
        learn_experience(legacy_learner, replace(event, effect_valence=None))
        preference = legacy_learner.learning.preferences["play"]
        self.assertGreater(preference.value, 0)
        self.assertEqual(preference.estimated_observations, 1)
        self.assertLess(preference.value, learner.learning.preferences["play"].value)

    def test_positive_and_negative_outcomes_can_reverse_an_interest(self):
        pip = Creature()
        event = replace(play_experience(), action="drawing", goal="drawing", effect_valence=0.04)
        for _ in range(20):
            learn_experience(pip, event)
        self.assertGreater(pip.learning.activity_preference("drawing"), 0.5)
        self.assertEqual(pip.learning.practice["drawing"].completions, 20)
        negative = replace(event, effect_valence=-0.04)
        for _ in range(30):
            learn_experience(pip, negative)
        self.assertLess(pip.learning.activity_preference("drawing"), -0.5)
        self.assertEqual(pip.learning.practice["drawing"].completions, 50)
        self.assertGreater(pip.learning.practice["drawing"].simulated_seconds, 0)

    def test_survival_actions_and_interrupted_actions_do_not_bias_hobbies(self):
        pip = Creature()
        event = play_experience()
        for action in ("eat", "drink", "sleep", "move", "idle"):
            learn_experience(pip, replace(event, action=action, effect_valence=-1))
        learn_experience(pip, replace(event, outcome="interrupted", effect_valence=-1))
        self.assertEqual(pip.learning.preferences, {})
        self.assertEqual(pip.learning.practice, {})

    def test_personality_changes_gradually_and_remains_bounded(self):
        pip = Creature()
        start = pip.personality.playfulness
        event = replace(play_experience(), effect_valence=1.0)
        learn_experience(pip, event)
        self.assertGreater(pip.personality.playfulness, start)
        self.assertLessEqual(pip.personality.playfulness - start, 0.002)
        for _ in range(1000):
            learn_experience(pip, event)
        self.assertEqual(pip.personality.playfulness, 1.0)
        self.assertLessEqual(pip.learning.activity_preference("play"), 1.0)
        self.assertEqual(pip.personality.creativity, Creature().personality.creativity)

    def test_preference_changes_available_goal_scores_without_overriding_needs(self):
        pip = Creature(energy=100, hunger=100, thirst=100)
        before = {option.name: option.score for option in score_goals(pip)}
        pip.learning.preferences["play"] = Preference(value=1)
        pip.learning.contexts["play"] = {"Living Room": Preference(value=1)}
        after = {option.name: option.score for option in score_goals(pip)}
        self.assertGreater(after["play"], before["play"])
        self.assertEqual(after["eat"], before["eat"])
        self.assertEqual(after["drink"], before["drink"])
        self.assertEqual(score_goals(pip)[0].name, "drink")
        self.assertLessEqual(after["play"], 60)

    def test_learned_location_preference_influences_exploration(self):
        pip = Creature(location="Living Room")
        pip.behaviour.room_visits = {"Bedroom": 10, "Kitchen": 10, "Garden": 10}
        pip.learning.contexts["explore"] = {
            "Bedroom": Preference(value=-0.8),
            "Garden": Preference(value=0.8),
        }
        target = next(option.target for option in score_goals(pip) if option.name == "explore")
        self.assertEqual(target, "Garden")


class ConsolidationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.save_path = Path(directory.name) / "pip.json"
        self.memory_path = self.save_path.with_suffix(".memory.sqlite3")
        override = patch.object(config, "SAVE_FILE", self.save_path)
        override.start()
        self.addCleanup(override.stop)

    def test_learning_replays_from_snapshot_exactly_once(self):
        pip = Creature()
        event = play_experience()
        store = MemoryStore(self.memory_path)
        store.record([event])
        save_state(WorldClock(), pip)
        self.assertEqual(consolidate(pip, store), 1)
        self.assertEqual(consolidate(pip, store), 0)

        # Simulate a crash before the updated learning state was checkpointed.
        _, recovered = load_state()
        self.assertEqual(consolidate(recovered, store), 1)
        self.assertEqual(recovered.learning, pip.learning)
        self.assertEqual(recovered.personality, pip.personality)
        save_state(WorldClock(), recovered)
        _, restored = load_state()
        self.assertEqual(consolidate(restored, store), 0)
        self.assertEqual(restored.learning.preferences["play"].observations, 1)

    def test_batches_process_in_insertion_order_and_skip_non_leisure(self):
        pip = Creature()
        event = play_experience()
        necessary = replace(event, event_id="necessary", action="eat")
        earlier_timestamp = replace(event, event_id="earlier", world_seconds=0)
        store = MemoryStore(self.memory_path)
        store.record([event, necessary, earlier_timestamp])
        self.assertEqual(consolidate(pip, store, limit=1), 1)
        self.assertEqual(pip.learning.last_episode_id, event.event_id)
        self.assertEqual(consolidate(pip, store, limit=1), 1)
        self.assertEqual(pip.learning.last_episode_id, "necessary")
        self.assertEqual(consolidate(pip, store, limit=1), 1)
        self.assertEqual(pip.learning.last_episode_id, "earlier")
        self.assertEqual(pip.learning.processed_episodes, 3)
        self.assertEqual(pip.learning.preferences["play"].observations, 2)
        self.assertEqual(consolidate(pip, store), 0)

    def test_mismatched_database_does_not_relearn_saved_experience(self):
        pip = Creature()
        event = play_experience()
        store = MemoryStore(self.memory_path)
        store.record([event])
        consolidate(pip, store)
        other = MemoryStore(self.memory_path.with_name("other.sqlite3"))
        other.record([replace(event, event_id="different")])
        with self.assertRaises(LearningCursorError):
            consolidate(pip, other)
        self.assertEqual(pip.learning.preferences["play"].observations, 1)

    def test_terminal_checkpoint_consolidates_and_persists_new_experiences(self):
        pip = Creature(
            location="Living Room",
            emotions=Emotions(boredom=80, curiosity=0),
        )
        save_state(WorldClock(), pip)
        output = io.StringIO()
        with (
            patch.object(config, "TIME_MULTIPLIER", 6),
            patch.object(main.time, "monotonic", side_effect=[0, 200]),
            patch.object(main.time, "sleep", side_effect=KeyboardInterrupt),
            patch.object(main.os, "system"),
            redirect_stdout(output),
        ):
            main.main()
        _, restored = load_state()
        self.assertIn("LEARNING", output.getvalue())
        self.assertEqual(restored.learning.preferences["play"].observations, 1)
        self.assertGreater(restored.learning.activity_preference("play"), 0)
        self.assertEqual(consolidate(restored, MemoryStore(self.memory_path)), 0)

    def test_startup_learns_existing_database_without_new_experience(self):
        pip = Creature()
        save_state(WorldClock(), pip)
        event = replace(play_experience(), effect_valence=None)
        store = MemoryStore(self.memory_path)
        store.record([event])
        with (
            patch.object(main.time, "monotonic", side_effect=[0, 0]),
            patch.object(main.time, "sleep", side_effect=KeyboardInterrupt),
            patch.object(main.os, "system"),
            redirect_stdout(io.StringIO()),
        ):
            main.main()
        _, restored = load_state()
        self.assertEqual(restored.learning.processed_episodes, 1)
        self.assertEqual(restored.learning.preferences["play"].estimated_observations, 1)
        self.assertEqual(consolidate(restored, store), 0)

    def test_legacy_database_payload_without_effect_field_is_compatible(self):
        pip = Creature()
        event = play_experience()
        store = MemoryStore(self.memory_path)
        store.record([event])
        with sqlite3.connect(self.memory_path) as connection:
            payload = json.loads(connection.execute("SELECT payload FROM episodes").fetchone()[0])
            del payload["effect_valence"]
            connection.execute(
                "UPDATE episodes SET payload = ? WHERE event_id = ?",
                (json.dumps(payload), event.event_id),
            )
        connection.close()
        self.assertEqual(consolidate(pip, store), 1)
        self.assertEqual(pip.learning.preferences["play"].estimated_observations, 1)


if __name__ == "__main__":
    unittest.main()
