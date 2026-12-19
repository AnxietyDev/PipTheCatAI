import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server.behaviour.controller import BehaviourController
from server.behaviour.domain import build_actions, goal_facts, world_facts
from server.behaviour.goap import Action, PlanningLimitExceeded, find_plan, matches
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.world.cottage import Cottage, DEFAULT_COTTAGE


class PlannerTests(unittest.TestCase):
    def test_multi_step_plan_satisfies_multiple_goal_facts(self):
        initial = {
            "location": "hall",
            "has_key": False,
            "door_open": False,
            "has_tool": False,
            "fixed": False,
        }
        actions = [
            Action("repair", {"has_tool": True, "location": "hall"}, {"fixed": True}),
            Action("return", {"location": "workshop"}, {"location": "hall"}),
            Action("take tool", {"location": "workshop"}, {"has_tool": True}),
            Action("enter", {"location": "hall", "door_open": True}, {"location": "workshop"}),
            Action("unlock", {"has_key": True, "location": "hall"}, {"door_open": True}),
            Action("take key", {"location": "hall"}, {"has_key": True}),
        ]
        goal = {"fixed": True, "location": "hall"}
        plan = find_plan(initial, goal, actions)
        self.assertEqual(
            [action.name for action in plan],
            ["take key", "unlock", "enter", "take tool", "return", "repair"],
        )
        projected = initial
        for action in plan:
            projected = action.apply(projected)
        self.assertTrue(matches(projected, goal))
        self.assertFalse(initial["fixed"])
        self.assertFalse(initial["has_key"])

    def test_cheapest_plan_can_have_more_steps(self):
        actions = [
            Action("expensive direct", {"location": "A"}, {"location": "D"}, 10),
            Action("first", {"location": "A"}, {"location": "B"}, 1),
            Action("second", {"location": "B"}, {"location": "C"}, 1),
            Action("third", {"location": "C"}, {"location": "D"}, 1),
        ]
        plan = find_plan({"location": "A"}, {"location": "D"}, actions)
        self.assertEqual([action.name for action in plan], ["first", "second", "third"])
        self.assertEqual(sum(action.cost for action in plan), 3)

    def test_cycles_do_not_prevent_unreachable_result(self):
        actions = [
            Action("go", {"location": "A"}, {"location": "B"}, 0),
            Action("return", {"location": "B"}, {"location": "A"}, 0),
            Action("noop", {}, {}, 0),
        ]
        self.assertIsNone(find_plan({"location": "A"}, {"location": "C"}, actions))

    def test_already_satisfied_goal(self):
        self.assertEqual(find_plan({"ready": True}, {"ready": True}, []), [])

    def test_false_and_missing_facts_are_distinct(self):
        self.assertFalse(matches({}, {"open": False}))
        self.assertFalse(matches({}, {"item": None}))
        self.assertTrue(matches({"open": False}, {"open": False}))
        action = Action("close", {"open": True}, {"open": False})
        self.assertEqual(find_plan({"open": True}, {"open": False}, [action]), [action])
        with self.assertRaises(ValueError):
            action.apply({"open": False})

    def test_invalid_costs_and_search_limit(self):
        for cost in (-1, math.inf, math.nan):
            with self.subTest(cost=cost), self.assertRaises(ValueError):
                Action("invalid", {}, {}, cost)
        actions = [
            Action("first", {"stage": 0}, {"stage": 1}),
            Action("second", {"stage": 1}, {"stage": 2}),
        ]
        with self.assertRaises(PlanningLimitExceeded):
            find_plan({"stage": 0}, {"stage": 2}, actions, max_expansions=1)

    def test_equal_cost_plans_use_stable_action_order(self):
        first = Action("first", {}, {"done": True})
        second = Action("second", {}, {"done": True})
        self.assertEqual(find_plan({}, {"done": True}, [first, second]), [first])


class CottagePlanningTests(unittest.TestCase):
    def test_planning_requires_interaction_at_target_room(self):
        pip = Creature(location="Bedroom")
        actions = build_actions(pip, DEFAULT_COTTAGE)
        plan = find_plan(
            world_facts(pip, DEFAULT_COTTAGE),
            goal_facts("explore", "Garden"),
            [spec.action for spec in actions.values()],
        )
        self.assertEqual(
            [action.name for action in plan],
            ["move:Bedroom:Living Room", "move:Living Room:Garden", "explore:Garden"],
        )
        self.assertEqual(pip.location, "Bedroom")
        self.assertEqual(pip.behaviour.room_visits, {})

    def test_controller_persists_full_action_queue(self):
        pip = Creature(hunger=100)
        controller = BehaviourController()
        controller.advance(pip, 30)
        self.assertEqual(
            pip.behaviour.plan,
            ["move:Bedroom:Living Room", "move:Living Room:Kitchen", "eat:Kitchen"],
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(config, "SAVE_FILE", Path(directory) / "pip.json"):
                save_state(WorldClock(), pip)
                _, restored = load_state()
        self.assertEqual(restored.behaviour, pip.behaviour)
        controller.advance(restored, 390)
        self.assertEqual(restored.location, "Kitchen")
        self.assertEqual(restored.hunger, 40)
        self.assertEqual(restored.behaviour.plan, [])

    def test_legacy_in_progress_action_keeps_elapsed_travel(self):
        pip = Creature(hunger=100)
        controller = BehaviourController()
        controller.advance(pip, 90)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pip.json"
            with patch.object(config, "SAVE_FILE", path):
                save_state(WorldClock(), pip)
                data = json.loads(path.read_text(encoding="utf-8"))
                del data["creature"]["behaviour"]["plan"]
                path.write_text(json.dumps(data), encoding="utf-8")
                _, restored = load_state()
        self.assertEqual(restored.behaviour.plan, [])
        self.assertEqual(restored.behaviour.remaining_seconds, 30)
        controller.advance(restored, 30)
        self.assertEqual(restored.location, "Kitchen")
        self.assertEqual(restored.behaviour.plan, ["eat:Kitchen"])

    def test_legacy_partial_interaction_keeps_elapsed_time(self):
        pip = Creature(thirst=100, location="Kitchen")
        controller = BehaviourController()
        controller.advance(pip, 90)
        pip.behaviour.plan.clear()
        controller.advance(pip, 30)
        self.assertEqual(pip.thirst, 30)
        self.assertEqual(pip.behaviour.plan, [])

    def test_blocked_connection_replans_and_restarts_changed_step(self):
        pip = Creature(hunger=100)
        controller = BehaviourController()
        controller.advance(pip, 90)
        self.assertEqual(pip.location, "Living Room")
        self.assertEqual(pip.behaviour.remaining_seconds, 30)

        controller.world = Cottage(
            rooms={
                "Bedroom": ("Living Room",),
                "Living Room": ("Bedroom", "Garden"),
                "Garden": ("Living Room", "Kitchen"),
                "Kitchen": ("Garden",),
            },
            resources=DEFAULT_COTTAGE.resources,
        )
        controller.advance(pip, 30)
        self.assertEqual(pip.location, "Living Room")
        self.assertEqual(pip.behaviour.plan[0], "move:Living Room:Garden")
        self.assertEqual(pip.behaviour.remaining_seconds, 30)
        controller.advance(pip, 90)
        self.assertEqual(pip.location, "Kitchen")
        controller.advance(pip, 300)
        self.assertEqual(pip.hunger, 40)

    def test_moved_resource_preserves_unchanged_current_step(self):
        pip = Creature(hunger=100)
        controller = BehaviourController()
        controller.advance(pip, 30)
        controller.world = Cottage(
            DEFAULT_COTTAGE.rooms,
            {**DEFAULT_COTTAGE.resources, "food": "Garden"},
        )
        controller.advance(pip, 30)
        self.assertEqual(pip.location, "Living Room")
        self.assertEqual(pip.behaviour.target, "Garden")
        self.assertEqual(
            pip.behaviour.plan,
            ["move:Living Room:Garden", "eat:Garden"],
        )
        controller.advance(pip, 360)
        self.assertEqual(pip.location, "Garden")
        self.assertEqual(pip.hunger, 40)

    def test_resource_removed_mid_interaction_never_applies_effect(self):
        pip = Creature(hunger=100, location="Kitchen")
        controller = BehaviourController()
        controller.advance(pip, 299)
        controller.world = Cottage(
            DEFAULT_COTTAGE.rooms,
            {name: room for name, room in DEFAULT_COTTAGE.resources.items() if name != "food"},
        )
        controller.advance(pip, 1)
        self.assertEqual(pip.hunger, 100)
        self.assertNotIn("eat:Kitchen", pip.behaviour.plan)


if __name__ == "__main__":
    unittest.main()
