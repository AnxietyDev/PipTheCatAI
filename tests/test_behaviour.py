import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from server.behaviour.controller import BehaviourController
from server.behaviour.state import BehaviourState
from server.behaviour.utility import score_goals
from server.cognition.emotions import Emotions
from server.cognition.personality import Personality
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.world.cottage import Cottage, DEFAULT_COTTAGE


class UtilityTests(unittest.TestCase):
    def test_urgent_needs_win_over_leisure(self):
        for goal, fields in (
            ("eat", {"hunger": 100}),
            ("drink", {"thirst": 100}),
            ("sleep", {"energy": 20}),
        ):
            with self.subTest(goal=goal):
                pip = Creature(**fields)
                self.assertEqual(score_goals(pip)[0].name, goal)

    def test_traits_influence_leisure_scores(self):
        playful = Creature(personality=Personality(playfulness=1, openness=0.1))
        curious = Creature(personality=Personality(playfulness=0.1, openness=1))
        playful_scores = {option.name: option.score for option in score_goals(playful)}
        curious_scores = {option.name: option.score for option in score_goals(curious)}
        self.assertGreater(playful_scores["play"], curious_scores["play"])
        self.assertGreater(curious_scores["explore"], playful_scores["explore"])

    def test_boredom_can_motivate_play(self):
        pip = Creature(emotions=Emotions(boredom=100, curiosity=0))
        self.assertEqual(score_goals(pip)[0].name, "play")

    def test_unreachable_resources_are_excluded(self):
        world = Cottage(
            rooms={"Bedroom": (), "Kitchen": ()},
            resources={"food": "Kitchen"},
        )
        pip = Creature(hunger=100)
        self.assertEqual([option.name for option in score_goals(pip, world)], ["idle"])

    def test_exploration_prefers_unfamiliar_rooms(self):
        pip = Creature(location="Living Room")
        pip.behaviour.previous_location = "Bedroom"
        pip.behaviour.room_visits = {"Kitchen": 5, "Bedroom": 0}
        option = next(option for option in score_goals(pip) if option.name == "explore")
        self.assertEqual(option.target, "Garden")


class ControllerTests(unittest.TestCase):
    def test_route_follows_connected_rooms(self):
        self.assertEqual(
            DEFAULT_COTTAGE.route("Bedroom", "Kitchen"),
            ("Living Room", "Kitchen"),
        )
        self.assertEqual(DEFAULT_COTTAGE.route("Bedroom", "Bedroom"), ())
        self.assertIsNone(DEFAULT_COTTAGE.route("Kitchen", "Unknown"))

    def test_eating_requires_travel_and_action_completion(self):
        pip = Creature(hunger=100)
        controller = BehaviourController()
        controller.advance(pip, 30)
        self.assertEqual(pip.location, "Bedroom")
        self.assertEqual(pip.behaviour.goal, "eat")
        self.assertEqual(pip.hunger, 100)
        controller.advance(pip, 30)
        self.assertEqual(pip.location, "Living Room")
        controller.advance(pip, 60)
        self.assertEqual(pip.location, "Kitchen")
        controller.advance(pip, 299)
        self.assertEqual(pip.activity, "Eating")
        self.assertEqual(pip.hunger, 100)
        controller.advance(pip, 1)
        self.assertEqual(pip.hunger, 40)
        self.assertIsNone(pip.behaviour.goal)

    def test_drinking_reduces_thirst_after_duration(self):
        pip = Creature(thirst=100, location="Kitchen")
        controller = BehaviourController()
        controller.advance(pip, 119)
        self.assertEqual(pip.thirst, 100)
        controller.advance(pip, 1)
        self.assertEqual(pip.thirst, 30)

    def test_sleep_goal_travels_to_bed_and_wakes(self):
        pip = Creature(energy=40, location="Kitchen")
        controller = BehaviourController()
        controller.advance(pip, 120)
        self.assertEqual(pip.location, "Bedroom")
        self.assertFalse(pip.sleeping)
        controller.advance(pip, 60)
        self.assertTrue(pip.sleeping)
        self.assertGreater(pip.energy, 39)
        pip.energy = 94.99
        controller.advance(pip, 60)
        self.assertFalse(pip.sleeping)
        self.assertIsNone(pip.behaviour.goal)

    def test_exhaustion_interrupts_incomplete_action(self):
        pip = Creature(energy=15.01, hunger=100, location="Kitchen")
        controller = BehaviourController()
        controller.advance(pip, 60)
        self.assertTrue(pip.sleeping)
        self.assertEqual(pip.hunger, 100)
        self.assertIsNone(pip.behaviour.goal)

    def test_removed_resource_cancels_plan(self):
        pip = Creature(hunger=100, location="Kitchen")
        controller = BehaviourController()
        controller.advance(pip, 30)
        self.assertEqual(pip.behaviour.goal, "eat")
        world = Cottage(DEFAULT_COTTAGE.rooms, {})
        BehaviourController(world).advance(pip, 300)
        self.assertNotEqual(pip.behaviour.goal, "eat")
        self.assertEqual(pip.hunger, 100)

    def test_play_relieves_boredom(self):
        pip = Creature(
            location="Living Room",
            emotions=Emotions(boredom=80, curiosity=0),
        )
        BehaviourController().advance(pip, 20 * 60)
        self.assertLess(pip.emotions.boredom, 65)
        self.assertGreater(pip.emotions.satisfaction, 20)

    def test_existing_sleeping_creature_can_resume(self):
        pip = Creature(sleeping=True, energy=94.99, activity="Sleeping")
        BehaviourController().advance(pip, 60)
        self.assertFalse(pip.sleeping)
        self.assertEqual(pip.behaviour, BehaviourState())

    def test_committed_goal_survives_save_and_reload(self):
        pip = Creature(hunger=100)
        controller = BehaviourController()
        controller.advance(pip, 90)
        self.assertEqual(pip.location, "Living Room")
        self.assertEqual(pip.behaviour.remaining_seconds, 30)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pip.json"
            with patch.object(config, "SAVE_FILE", path):
                save_state(WorldClock(), pip)
                _, restored = load_state()
        self.assertEqual(pip, restored)
        controller.advance(pip, 330)
        controller.advance(restored, 330)
        self.assertEqual(pip, restored)
        self.assertEqual(restored.location, "Kitchen")
        self.assertEqual(restored.hunger, 40)

    def test_independent_behaviour_state(self):
        first, second = Creature(), Creature()
        BehaviourController().advance(first, 120)
        self.assertEqual(second.behaviour, BehaviourState())

    def test_multiple_days_support_needs_and_varied_activities(self):
        pip = Creature()
        controller = BehaviourController()
        activities = Counter()
        for _ in range(7 * 1440):
            controller.advance(pip, 60)
            activities[pip.activity] += 1
            self.assertLess(pip.hunger, 85)
            self.assertLess(pip.thirst, 85)
            self.assertGreater(pip.energy, 15)
        for activity in ("Eating", "Drinking", "Sleeping", "Playing", "Exploring", "Looking around"):
            with self.subTest(activity=activity):
                self.assertGreater(activities[activity], 0)
        self.assertIn("Garden", pip.behaviour.room_visits)
        self.assertEqual(pip.age_days, 7)
        self.assertLess(pip.emotions.mood, 95)


if __name__ == "__main__":
    unittest.main()
