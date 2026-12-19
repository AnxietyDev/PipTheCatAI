import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from server import main
from server.behaviour.controller import BehaviourController
from server.behaviour.utility import score_goals
from server.cognition.emotions import Emotions
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.intelligence.ollama_client import OllamaClient, OllamaError
from server.intelligence.reflection import (
    Candidate,
    MemoryExcerpt,
    ReflectionResult,
    build_context,
    generate_reflection,
    retrieve_memories,
    validate_response,
)
from server.intelligence.scheduler import Completion, ReflectionScheduler
from server.intelligence.settings import ReflectionSettings
from server.intelligence.state import GoalSuggestion, Intention, Reflection
from server.memory.recorder import MemoryRecorder
from server.memory.store import MemoryStore
from server.world.cottage import Cottage, DEFAULT_COTTAGE


class FakeClient:
    def __init__(self):
        self.started = Event()
        self.release = Event()
        self.calls = 0
        self.data = None

    def chat(self, messages, schema):
        self.calls += 1
        self.data = json.loads(messages[-1]["content"])
        self.started.set()
        if not self.release.wait(3):
            raise RuntimeError("Test client was not released")
        options = self.data["context"]["available_leisure_goals"]
        suggestion = next((item["id"] for item in options if item["activity"] == "play"), None)
        memories = self.data["context"]["memories"]
        intentions = self.data["context"]["possible_follow_up_goals"]
        return json.dumps({
            "thought": "I would like to explore and play.",
            "suggested_goal": suggestion,
            "intention_goal": intentions[0]["id"] if intentions else None,
            "memory_refs": [memories[0]["id"]] if memories else [],
        })


class ContextTests(unittest.TestCase):
    def test_context_snapshots_live_state_without_mutation(self):
        pip = Creature()
        clock = WorldClock()
        context = build_context(clock, pip)
        pip.location = "Garden"
        pip.emotions.happiness = 0
        clock.total_seconds += 500
        self.assertEqual(context.data["location"], "Bedroom")
        self.assertEqual(context.data["emotions"]["happiness"], 65)
        self.assertEqual(context.world_seconds, 28800)

    def test_memory_selection_is_bounded_and_read_only(self):
        pip = Creature(hunger=100, location="Kitchen")
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        event = pip.memory.pending[0]
        context = build_context(WorldClock(total_seconds=28800 + pip.age_seconds), pip)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.sqlite3"
            store = MemoryStore(path)
            store.record([event])
            previous = path.read_bytes()
            memories = retrieve_memories(context, path)
            self.assertEqual([memory.event_id for memory in memories], [event.event_id])
            self.assertEqual(path.read_bytes(), previous)
            missing = path.with_name("missing.sqlite3")
            self.assertEqual(retrieve_memories(context, missing), memories)
            self.assertFalse(missing.exists())

    def test_validator_rejects_invalid_and_unavailable_outputs(self):
        context = build_context(WorldClock(), Creature())
        references = {"m1": MemoryExcerpt("event1", "Visited the garden", 30000, 0.2)}
        good = {"thought": "I remember the garden.", "suggested_goal": None, "memory_refs": ["m1"]}
        result = validate_response(json.dumps(good), context, references)
        self.assertEqual(result.memory_ids, ["event1"])
        for changes in (
            {"thought": ""},
            {"thought": "a" * 361},
            {"thought": "\x1b[2J"},
            {"suggested_goal": "eat"},
            {"suggested_goal": []},
            {"intention_goal": "unavailable"},
            {"memory_refs": ["unknown"]},
            {"memory_refs": ["m1", "m1"]},
            {"memory_refs": [{}]},
            {"shell_command": "unrelated"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_response(json.dumps({**good, **changes}), context, references)
        with self.assertRaises(ValueError):
            validate_response("not json", context, references)

    def test_reflection_uses_real_memory_references(self):
        pip = Creature(hunger=100, location="Kitchen")
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        context = build_context(WorldClock(total_seconds=28800 + pip.age_seconds), pip)
        client = FakeClient()
        client.release.set()
        with tempfile.TemporaryDirectory() as directory:
            result = generate_reflection(client, context, Path(directory) / "missing.sqlite3")
        self.assertEqual(result.memory_ids, [pip.memory.pending[0].event_id])
        self.assertEqual(result.thought, "I would like to explore and play.")
        self.assertEqual(client.data["context"]["memories"][0]["summary"], pip.memory.pending[0].summary)
        self.assertNotIn("eat", [option["activity"] for option in client.data["context"]["available_leisure_goals"]])

    def test_ranked_recall_excludes_future_events_and_preserves_variety(self):
        pip = Creature(hunger=100, location="Kitchen")
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        template = pip.memory.pending[0]
        pip.memory.pending.clear()
        pip.location = "Living Room"
        pip.age_seconds = 11200
        pip.behaviour.goal = "play"
        context = build_context(WorldClock(total_seconds=40000), pip)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.sqlite3"
            store = MemoryStore(path)
            events = [
                replace(
                    template, event_id=f"play-{index}", action="play",
                    location="Living Room", world_seconds=39000 + index, importance=0.4,
                )
                for index in range(12)
            ]
            events.extend([
                replace(template, event_id="discovery", action="move", location="Garden",
                        world_seconds=30000, importance=0.95),
                replace(template, event_id="failure", action="puzzle", location="Living Room",
                        outcome="failed", world_seconds=35000, importance=0.7),
                replace(template, event_id="future", world_seconds=50000, importance=1),
            ])
            store.record(events)
            memories = retrieve_memories(context, path)
        ids = {memory.event_id for memory in memories}
        self.assertNotIn("future", ids)
        self.assertIn("discovery", ids)
        self.assertIn("failure", ids)
        self.assertLessEqual(len(memories), 8)

    def test_follow_up_candidates_are_known_and_validated(self):
        pip = Creature(location="Bedroom")
        pip.behaviour.room_visits = {"Garden": 1, "Living Room": 1}
        context = build_context(WorldClock(), pip)
        destinations = {
            candidate.target for candidate in context.intention_candidates
            if candidate.name == "explore"
        }
        self.assertEqual(destinations, {"Garden", "Living Room"})
        candidate = next(candidate for candidate in context.intention_candidates if candidate.target == "Garden")
        result = validate_response(json.dumps({
            "thought": "I want to visit the garden again later.",
            "suggested_goal": None,
            "intention_goal": candidate.reference,
            "memory_refs": [],
        }), context, {})
        self.assertEqual(result.intention, candidate)


class TransportTests(unittest.TestCase):
    def test_non_streaming_structured_request(self):
        opener = MagicMock()
        opener.open.return_value = io.BytesIO(json.dumps({
            "done": True, "done_reason": "stop", "message": {"content": '{"thought":"Hello"}'}
        }).encode())
        settings = ReflectionSettings()
        with patch("server.intelligence.ollama_client.build_opener", return_value=opener):
            response = OllamaClient(settings).chat([{"role": "user", "content": "test"}], {"type": "object"})
        request = opener.open.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(payload["model"], settings.model)
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["format"], {"type": "object"})
        self.assertEqual(response, '{"thought":"Hello"}')

    def test_connection_failure_and_incomplete_response(self):
        opener = MagicMock()
        opener.open.side_effect = URLError("unavailable")
        with patch("server.intelligence.ollama_client.build_opener", return_value=opener):
            with self.assertRaises(OllamaError):
                OllamaClient(ReflectionSettings()).chat([], {})
        for payload in (
            {"done": False, "message": {"content": "partial"}},
            {"done": True, "done_reason": "length", "message": {"content": "partial"}},
            {"done": True, "message": {}},
        ):
            opener = MagicMock()
            opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
            with patch("server.intelligence.ollama_client.build_opener", return_value=opener):
                with self.assertRaises(OllamaError):
                    OllamaClient(ReflectionSettings()).chat([], {})


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pip.memory.sqlite3"

    def test_single_flight_worker_never_blocks_simulation_and_respects_cooldown(self):
        pip = Creature(location="Living Room", emotions=Emotions(boredom=80, curiosity=0))
        clock = WorldClock()
        client = FakeClient()
        self.addCleanup(client.release.set)
        settings = ReflectionSettings(interval_seconds=60, minimum_real_interval=120)
        scheduler = ReflectionScheduler(settings, self.path, pip, client)
        self.addCleanup(scheduler.close)

        scheduler.tick(clock, pip, 0)
        self.assertFalse(scheduler.in_flight)
        pip.age_seconds = 60
        clock.total_seconds += 60
        scheduler.tick(clock, pip, 1)
        self.assertTrue(client.started.wait(1))
        self.assertTrue(scheduler.in_flight)
        # The model is still blocked; normal behaviour continues.
        BehaviourController().advance(pip, 60)
        clock.total_seconds += 60
        scheduler.tick(clock, pip, 10)
        self.assertEqual(client.calls, 1)
        self.assertEqual(pip.age_seconds, 120)
        self.assertEqual(pip.intelligence.reflections, [])

        client.release.set()
        completion = scheduler.results.get(timeout=2)
        scheduler.results.put_nowait(completion)
        scheduler.tick(clock, pip, 11)
        self.assertEqual(pip.intelligence.completed_reflections, 1)
        self.assertFalse(scheduler.in_flight)
        self.assertIsNotNone(pip.intelligence.suggestion)
        scheduler.tick(clock, pip, 100)
        self.assertEqual(client.calls, 1)

    def test_failed_requests_back_off_without_changing_creature_state(self):
        pip = Creature()
        scheduler = ReflectionScheduler(
            ReflectionSettings(minimum_real_interval=5), self.path, pip
        )
        scheduler.accept_completion(pip, Completion(error="Connection refused"), 10)
        self.assertEqual(scheduler.next_real, 40)
        scheduler.accept_completion(pip, Completion(error="Connection refused"), 40)
        self.assertEqual(scheduler.next_real, 100)
        self.assertEqual(pip.intelligence.completed_reflections, 0)
        self.assertEqual(pip.intelligence.suggestion, None)
        self.assertIn("Unavailable", scheduler.status)

    def test_stale_suggestion_is_discarded_but_reflection_preserved(self):
        pip = Creature(age_seconds=1000)
        scheduler = ReflectionScheduler(
            ReflectionSettings(suggestion_lifetime=100), self.path, pip
        )
        result = ReflectionResult(
            "I remember playing.", Candidate("g1", "play", "Living Room", None, 10),
            [], 0, 28800,
        )
        scheduler.accept_completion(pip, Completion(result), 1)
        self.assertEqual(pip.intelligence.completed_reflections, 1)
        self.assertIsNone(pip.intelligence.suggestion)

    def test_follow_up_intention_can_survive_an_aged_reflection(self):
        pip = Creature(age_seconds=20000, location="Living Room")
        pip.behaviour.room_visits["Garden"] = 1
        scheduler = ReflectionScheduler(ReflectionSettings(), self.path, pip)
        result = ReflectionResult(
            "I would like to revisit the garden.",
            Candidate("g1", "play", "Living Room", None, 10),
            ["old-memory"], 0, 28800,
            Candidate("i1", "explore", "Garden", None, 0),
        )
        scheduler.accept_completion(pip, Completion(result), 1)
        self.assertIsNone(pip.intelligence.suggestion)
        self.assertEqual(pip.intelligence.intention.target, "Garden")
        self.assertEqual(pip.intelligence.intention.memory_ids, ["old-memory"])
        second = replace(result, intention=Candidate("i2", "play", "Living Room", None, 0))
        scheduler.accept_completion(pip, Completion(second), 2)
        self.assertEqual(pip.intelligence.intention.target, "Garden")

    def test_intention_can_add_remembered_exploration_goal_without_override(self):
        pip = Creature(location="Living Room", hunger=100, thirst=100)
        pip.behaviour.room_visits = {"Garden": 20, "Bedroom": 1}
        pip.intelligence.intention = Intention("explore", "Garden", 0, 86400)
        options = score_goals(pip)
        self.assertTrue(any(option.name == "explore" and option.target == "Garden" for option in options))
        self.assertEqual(options[0].name, "drink")

    def test_intention_can_be_followed_after_urgent_needs(self):
        pip = Creature(location="Living Room", hunger=100, thirst=100)
        pip.behaviour.room_visits["Garden"] = 1
        pip.intelligence.intention = Intention("explore", "Garden", 0, 86400)
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        for _ in range(180):
            controller.advance(pip, 60)
            if pip.intelligence.intention is None:
                break
        self.assertIsNone(pip.intelligence.intention)
        self.assertEqual(pip.intelligence.intention_history[-1].outcome, "completed")
        outcomes = [(event.action, event.location) for event in pip.memory.pending]
        self.assertIn(("drink", "Kitchen"), outcomes)
        self.assertIn(("eat", "Kitchen"), outcomes)
        self.assertIn(("explore", "Garden"), outcomes)
        self.assertLess(outcomes.index(("drink", "Kitchen")), outcomes.index(("explore", "Garden")))

    def test_intention_is_fulfilled_by_real_completed_action(self):
        pip = Creature(location="Living Room", emotions=Emotions(boredom=80, curiosity=0))
        pip.intelligence.intention = Intention("play", "Living Room", 0, 86400)
        controller = BehaviourController(recorder=MemoryRecorder(28800))
        controller.advance(pip, 1199)
        self.assertIsNotNone(pip.intelligence.intention)
        controller.advance(pip, 1)
        self.assertIsNone(pip.intelligence.intention)
        self.assertEqual(pip.intelligence.intention_history[-1].outcome, "completed")
        self.assertEqual(pip.memory.pending[-1].action, "play")

    def test_failed_intention_records_actual_outcome(self):
        pip = Creature(location="Living Room", energy=35, emotions=Emotions(stress=90))
        pip.intelligence.intention = Intention("puzzle", "Living Room", 0, 86400, ["prior"])
        pip.behaviour.goal = "puzzle"
        pip.behaviour.target = "Living Room"
        pip.behaviour.plan = ["puzzle:Living Room"]
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 18 * 60)
        self.assertIsNone(pip.intelligence.intention)
        self.assertEqual(pip.intelligence.intention_history[-1].outcome, "failed")
        self.assertEqual(pip.intelligence.intention_history[-1].memory_ids, ["prior"])
        self.assertEqual(pip.memory.pending[-1].outcome, "failed")

    def test_unavailable_or_expired_intention_is_retired(self):
        pip = Creature(location="Living Room", age_seconds=100)
        pip.intelligence.intention = Intention("play", "Living Room", 0, 99)
        scheduler = ReflectionScheduler(ReflectionSettings(), self.path, pip)
        scheduler.tick(WorldClock(), pip, 1)
        self.assertEqual(pip.intelligence.intention_history[-1].outcome, "expired")
        pip.intelligence.intention = Intention("play", "Living Room", 100, 1000)
        scheduler.world = Cottage(DEFAULT_COTTAGE.rooms, {})
        scheduler.tick(WorldClock(), pip, 2)
        self.assertEqual(pip.intelligence.intention_history[-1].outcome, "unavailable")

    def test_follow_up_intention_persists(self):
        pip = Creature()
        pip.intelligence.intention = Intention("play", "Living Room", 10, 86400, ["event"])
        with patch.object(config, "SAVE_FILE", self.path.with_suffix(".json")):
            save_state(WorldClock(), pip)
            _, restored = load_state()
        self.assertEqual(restored.intelligence.intention, pip.intelligence.intention)

    def test_disabled_scheduler_clears_previous_suggestion(self):
        pip = Creature()
        pip.intelligence.suggestion = GoalSuggestion("play", "Living Room", None, 1000)
        client = FakeClient()
        scheduler = ReflectionScheduler(ReflectionSettings(enabled=False), self.path, pip, client)
        scheduler.tick(WorldClock(), pip, 1000)
        self.assertIsNone(pip.intelligence.suggestion)
        self.assertEqual(client.calls, 0)
        self.assertEqual(scheduler.status, "Disabled")

    def test_suggestion_is_bounded_consumed_and_does_not_change_survival_scores(self):
        pip = Creature(location="Living Room", emotions=Emotions(boredom=80, curiosity=0))
        before = {option.name: option.score for option in score_goals(pip)}
        pip.intelligence.suggestion = GoalSuggestion("play", "Living Room", None, 1000)
        after = {option.name: option.score for option in score_goals(pip)}
        self.assertGreater(after["play"], before["play"])
        self.assertLessEqual(after["play"] - before["play"], 3)
        BehaviourController().advance(pip, 1)
        self.assertEqual(pip.behaviour.goal, "play")
        self.assertIsNone(pip.intelligence.suggestion)
        pip.hunger = pip.thirst = 100
        pip.intelligence.suggestion = GoalSuggestion("play", "Living Room", None, 1000)
        self.assertEqual(score_goals(pip)[0].name, "drink")

    def test_reflections_and_request_checkpoint_persist(self):
        pip = Creature()
        pip.intelligence.reflections.append(Reflection("I am curious.", 50, 28850, 60, ["memory-id"]))
        pip.intelligence.completed_reflections = 1
        pip.intelligence.last_requested_age_seconds = 50
        pip.intelligence.suggestion = GoalSuggestion("play", "Living Room", None, 1000)
        with patch.object(config, "SAVE_FILE", self.path.with_suffix(".json")):
            save_state(WorldClock(), pip)
            _, restored = load_state()
        self.assertEqual(restored.intelligence, pip.intelligence)

    def test_normal_simulation_saves_completed_async_reflection(self):
        save = self.path.with_suffix(".json")
        pip = Creature(location="Living Room", emotions=Emotions(boredom=80, curiosity=0))
        clock = WorldClock()
        client = FakeClient()
        client.release.set()
        schedulers = []

        def make_scheduler(settings, path, creature):
            scheduler = ReflectionScheduler(
                ReflectionSettings(interval_seconds=1, minimum_real_interval=120),
                path, creature, client,
            )
            schedulers.append(scheduler)
            return scheduler

        sleeps = 0

        def advance_test(seconds):
            nonlocal sleeps
            sleeps += 1
            if sleeps == 1:
                completion = schedulers[0].results.get(timeout=2)
                schedulers[0].results.put_nowait(completion)
            else:
                raise KeyboardInterrupt

        with patch.object(config, "SAVE_FILE", save):
            save_state(clock, pip)
            with (
                patch.object(config, "TIME_MULTIPLIER", 6),
                patch.object(main, "ReflectionScheduler", side_effect=make_scheduler),
                patch.object(main.time, "monotonic", side_effect=[0, 1, 2]),
                patch.object(main.time, "sleep", side_effect=advance_test),
                patch.object(main.os, "system"),
                redirect_stdout(io.StringIO()),
            ):
                main.main()
            saved_clock, restored = load_state()
        self.assertEqual(restored.age_seconds, 12)
        self.assertEqual(saved_clock.total_seconds, clock.total_seconds + 12)
        self.assertEqual(restored.intelligence.completed_reflections, 1)
        self.assertEqual(restored.intelligence.reflections[0].thought, "I would like to explore and play.")
        self.assertIsNotNone(restored.intelligence.intention)

    def test_normal_simulation_continues_when_model_is_unavailable(self):
        save = self.path.with_suffix(".json")
        client = MagicMock()
        client.chat.side_effect = OllamaError("Connection refused")
        schedulers = []

        def make_scheduler(settings, path, creature):
            scheduler = ReflectionScheduler(
                ReflectionSettings(interval_seconds=1, minimum_real_interval=1),
                path, creature, client,
            )
            schedulers.append(scheduler)
            return scheduler

        sleeps = 0

        def advance_test(seconds):
            nonlocal sleeps
            sleeps += 1
            if sleeps == 1:
                completion = schedulers[0].results.get(timeout=2)
                schedulers[0].results.put_nowait(completion)
            elif sleeps == 3:
                raise KeyboardInterrupt

        output = io.StringIO()
        with patch.object(config, "SAVE_FILE", save):
            save_state(WorldClock(), Creature())
            with (
                patch.object(config, "TIME_MULTIPLIER", 6),
                patch.object(main, "ReflectionScheduler", side_effect=make_scheduler),
                patch.object(main.time, "monotonic", side_effect=[0, 1, 2, 3]),
                patch.object(main.time, "sleep", side_effect=advance_test),
                patch.object(main.os, "system"),
                redirect_stdout(output),
            ):
                main.main()
            clock, restored = load_state()
        self.assertEqual(restored.age_seconds, 18)
        self.assertEqual(clock.total_seconds, 28818)
        self.assertEqual(restored.intelligence.completed_reflections, 0)
        self.assertIn("Unavailable: Connection refused", output.getvalue())
        self.assertEqual(client.chat.call_count, 1)


if __name__ == "__main__":
    unittest.main()
