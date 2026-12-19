import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from server import main
from server.behaviour.controller import BehaviourController
from server.behaviour.domain import build_actions
from server.behaviour.utility import score_goals
from server.cognition.emotions import Emotions
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.learning.__main__ import main as teaching_cli
from server.learning.engine import (
    consolidate, import_offers, learn_experience, refresh_semantic_recall,
)
from server.learning.state import LessonOffer, Skill
from server.learning.skills import performance
from server.memory.recorder import MemoryRecorder
from server.memory.store import MemoryStore, sync_pending
from server.world.cottage import DEFAULT_COTTAGE


class SkillAndGoalTests(unittest.TestCase):
    def test_successful_practice_develops_skill_and_shortens_activity(self):
        pip = Creature(location="Living Room", emotions=Emotions(boredom=80, curiosity=0))
        before = build_actions(pip, DEFAULT_COTTAGE)["play:Living Room"].duration
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, before)
        event = pip.memory.pending[0]
        self.assertEqual(event.action, "play")
        self.assertEqual(event.skill_evidence["skill"], "coordination")
        self.assertEqual(event.skill_evidence["source"], "practice")
        before_performance = performance(pip, "coordination")
        learn_experience(pip, event)
        skill = pip.learning.skills["coordination"]
        self.assertEqual((skill.attempts, skill.successes), (1, 1))
        self.assertGreater(skill.proficiency, 0)
        self.assertGreater(performance(pip, "coordination"), before_performance)
        self.assertLess(build_actions(pip, DEFAULT_COTTAGE)["play:Living Room"].duration, before)
        for _ in range(500):
            learn_experience(pip, event)
        self.assertGreater(skill.proficiency, 0.5)
        self.assertLessEqual(skill.proficiency, 1)

    def test_failed_puzzle_produces_feedback_and_learning(self):
        pip = Creature(
            location="Living Room", energy=35, emotions=Emotions(stress=90)
        )
        pip.behaviour.goal = "puzzle"
        pip.behaviour.target = "Living Room"
        pip.behaviour.plan = ["puzzle:Living Room"]
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 18 * 60)
        event = pip.memory.pending[0]
        self.assertEqual(event.action, "puzzle")
        self.assertEqual(event.outcome, "failed")
        self.assertLess(event.skill_evidence["performance"], event.skill_evidence["difficulty"])
        learn_experience(pip, event)
        skill = pip.learning.skills["problem_solving"]
        self.assertEqual((skill.attempts, skill.successes), (1, 0))
        self.assertGreater(skill.proficiency, 0)
        self.assertLess(pip.learning.activity_preference("puzzle"), 0)

    def test_puzzle_opportunity_is_discovered_and_recalled(self):
        pip = Creature()
        self.assertNotIn("puzzle", [option.name for option in score_goals(pip)])
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 60)
        self.assertEqual(pip.location, "Living Room")
        event = pip.memory.pending[0]
        learn_experience(pip, event)
        self.assertEqual(pip.learning.recall("resource:puzzle", "located_at"), "Living Room")
        pip.location = "Bedroom"
        pip.behaviour.room_visits.clear()
        self.assertIn("puzzle", [option.name for option in score_goals(pip)])

    def test_exploration_can_form_a_goal_in_a_distant_room(self):
        pip = Creature(location="Bedroom")
        pip.behaviour.room_visits = {"Living Room": 20, "Kitchen": 20}
        goal = next(option for option in score_goals(pip) if option.name == "explore")
        self.assertEqual(goal.target, "Garden")
        BehaviourController().advance(pip, 30)
        self.assertEqual(pip.behaviour.plan[:2], ["move:Bedroom:Living Room", "move:Living Room:Garden"])

    def test_teaching_is_an_option_but_does_not_override_hunger(self):
        pip = Creature(hunger=100)
        offer = LessonOffer("demo", "puzzle", "Living Room")
        pip.learning.offers[offer.offer_id] = offer
        self.assertIn("observe", [option.name for option in score_goals(pip)])
        self.assertEqual(score_goals(pip)[0].name, "eat")
        self.assertIn("demo", pip.learning.offers)


class TeachingPersistenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.save = Path(directory.name) / "pip.json"
        self.db = self.save.with_suffix(".memory.sqlite3")
        override = patch.object(config, "SAVE_FILE", self.save)
        override.start()
        self.addCleanup(override.stop)

    def test_optional_demonstration_is_observed_once_across_restart(self):
        store = MemoryStore(self.db)
        offer = store.offer_lesson("play", "Living Room")
        pip = Creature(location="Living Room")
        self.assertEqual(import_offers(pip, store), 1)
        self.assertEqual(import_offers(pip, store), 0)
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 120)
        self.assertEqual(pip.behaviour.goal, "observe")
        self.assertEqual(pip.behaviour.opportunity_id, offer.offer_id)
        self.assertEqual(pip.behaviour.remaining_seconds, 180)
        save_state(WorldClock(total_seconds=28920), pip)
        _, restored = load_state()
        self.assertEqual(import_offers(restored, store), 0)
        controller.advance(restored, 180)
        self.assertEqual(restored.learning.offers, {})
        event = restored.memory.pending[0]
        self.assertEqual(event.action, "observe")
        self.assertEqual(event.skill_evidence["source"], "observation")
        save_state(WorldClock(total_seconds=29100), restored)
        sync_pending(restored.memory, self.db)
        self.assertEqual(consolidate(restored, store), 1)
        self.assertEqual(consolidate(restored, store), 0)
        self.assertEqual(import_offers(restored, store), 0)
        skill = restored.learning.skills["coordination"]
        self.assertEqual((skill.demonstrations, skill.attempts), (1, 0))
        self.assertGreater(skill.proficiency, 0)
        self.assertEqual(restored.learning.preferences, {})
        self.assertEqual(
            restored.learning.recall("skill:coordination", "demonstrated_at"),
            "Living Room",
        )

    def test_planner_selects_the_specific_demonstration(self):
        store = MemoryStore(self.db)
        play = store.offer_lesson("play", "Living Room")
        puzzle = store.offer_lesson("puzzle", "Living Room")
        pip = Creature(location="Living Room")
        pip.learning.skills["coordination"] = Skill(proficiency=0.9)
        import_offers(pip, store)
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        self.assertIn(play.offer_id, pip.learning.offers)
        self.assertNotIn(puzzle.offer_id, pip.learning.offers)
        self.assertEqual(pip.memory.pending[-1].skill_evidence["skill"], "problem_solving")

    def test_cli_queues_an_offer_without_editing_snapshot(self):
        save_state(WorldClock(), Creature())
        snapshot = self.save.read_bytes()
        with patch("sys.argv", ["server.learning", "puzzle"]), redirect_stdout(io.StringIO()):
            teaching_cli()
        offers = MemoryStore(self.db).offers_after(0)
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0][1].activity, "puzzle")
        self.assertEqual(self.save.read_bytes(), snapshot)

    def test_version_one_database_migrates_without_losing_memories(self):
        store = MemoryStore(self.db)
        creature = Creature(location="Living Room", emotions=Emotions(boredom=80, curiosity=0))
        BehaviourController(recorder=MemoryRecorder(28800)).advance(creature, 1200)
        episode = creature.memory.pending[0]
        store.record([episode])
        with sqlite3.connect(self.db) as connection:
            connection.execute("DROP TABLE learning_offers")
            connection.execute("PRAGMA user_version = 1")
        connection.close()
        migrated = MemoryStore(self.db)
        self.assertEqual(migrated.episodes(), [episode])
        self.assertEqual(migrated.stats().episodes, 1)
        backups = list(self.db.parent.glob("*.v1-backup-*.sqlite3"))
        self.assertEqual(len(backups), 1)
        with sqlite3.connect(backups[0]) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM episodes").fetchone()[0], 1)
        connection.close()
        self.assertEqual(migrated.offers_after(0), [])
        migrated.offer_lesson("explore", "Garden")
        self.assertEqual(len(migrated.offers_after(0)), 1)

    def test_normal_main_imports_and_persists_observed_demonstration(self):
        save_state(WorldClock(), Creature(location="Living Room"))
        store = MemoryStore(self.db)
        store.offer_lesson("play", "Living Room")
        with (
            patch.object(config, "TIME_MULTIPLIER", 6),
            patch.object(main.time, "monotonic", side_effect=[0, 50]),
            patch.object(main.time, "sleep", side_effect=KeyboardInterrupt),
            patch.object(main.os, "system"),
            redirect_stdout(io.StringIO()),
        ):
            main.main()
        _, pip = load_state()
        self.assertEqual(pip.learning.skills["coordination"].demonstrations, 1)
        self.assertEqual(pip.learning.offers, {})
        self.assertEqual(import_offers(pip, store), 0)
        self.assertEqual(consolidate(pip, store), 0)

    def test_semantic_recall_recovers_knowledge_for_pre_existing_learning_cursor(self):
        pip = Creature(hunger=100, location="Kitchen")
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        store = MemoryStore(self.db)
        store.record(pip.memory.pending)
        consolidate(pip, store)
        pip.learning.knowledge.clear()  # Simulate an earlier Phase 6 snapshot.
        self.assertTrue(refresh_semantic_recall(pip, store))
        self.assertEqual(pip.learning.recall("resource:food", "located_at"), "Kitchen")
        self.assertFalse(refresh_semantic_recall(pip, store))


if __name__ == "__main__":
    unittest.main()
