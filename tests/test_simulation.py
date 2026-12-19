import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

from server import main
from server.cognition.emotions import Emotions
from server.cognition.personality import Personality
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.memory.store import MemoryStore


class ClockTests(unittest.TestCase):
    def test_time_multiplier(self):
        for multiplier in (6, 360):
            with self.subTest(multiplier=multiplier):
                clock = WorldClock()
                start = clock.total_seconds
                with patch.object(config, "TIME_MULTIPLIER", multiplier):
                    clock.update(86400 / multiplier)
                self.assertEqual(clock.total_seconds - start, 86400)

    def test_calendar_boundaries(self):
        clock = WorldClock(total_seconds=30 * 86400)
        self.assertEqual((clock.day, clock.season, clock.year), (31, "Summer", 1))
        clock.total_seconds = 120 * 86400
        self.assertEqual((clock.day, clock.season, clock.year), (121, "Spring", 2))
        self.assertEqual(clock.formatted_time, "00:00:00")
        self.assertEqual(clock.time_of_day, "Night")

    def test_invalid_elapsed_time(self):
        for seconds in (-1, math.inf, math.nan):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                WorldClock().update(seconds)


class CreatureTests(unittest.TestCase):
    def test_biological_rates(self):
        pip = Creature()
        pip.update(3600)
        self.assertAlmostEqual(pip.age_seconds, 3600)
        self.assertAlmostEqual(pip.energy, 94.5)
        self.assertAlmostEqual(pip.hunger, 14)
        self.assertAlmostEqual(pip.thirst, 15)

    def test_sleep_and_wake(self):
        pip = Creature(energy=16)
        pip.update(3600)
        self.assertTrue(pip.sleeping)
        self.assertEqual(pip.activity, "Sleeping")
        pip.energy = 90
        pip.update(3600)
        self.assertFalse(pip.sleeping)
        self.assertEqual(pip.activity, "Stretching")

    def test_long_update_matches_small_steps(self):
        long_tick = Creature(energy=25)
        small_ticks = Creature(energy=25)
        long_tick.update(86400)
        for _ in range(1440):
            small_ticks.update(60)
        self.assertEqual(long_tick, small_ticks)
        self.assertEqual(long_tick.age_days, 1)
        for value in asdict(long_tick.emotions).values():
            self.assertGreaterEqual(value, 0)
            self.assertLessEqual(value, 100)

    def test_invalid_and_zero_elapsed_time(self):
        pip = Creature()
        for seconds in (-1, math.inf, math.nan):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                pip.update(seconds)
        pip.update(0)
        self.assertEqual(pip, Creature())

    def test_food_and_water_provide_emotional_relief(self):
        pip = Creature(hunger=100, thirst=100, emotions=Emotions(stress=50))
        pip.eat()
        pip.drink()
        self.assertEqual((pip.hunger, pip.thirst), (40, 30))
        self.assertGreater(pip.emotions.satisfaction, 20)
        self.assertGreater(pip.emotions.happiness, 65)
        self.assertLess(pip.emotions.stress, 50)

        pip.hunger = pip.thirst = 0
        before = asdict(pip.emotions)
        pip.eat()
        pip.drink()
        self.assertEqual(asdict(pip.emotions), before)

    def test_needs_remain_bounded(self):
        pip = Creature(hunger=99, thirst=99)
        pip.update(3600)
        self.assertEqual((pip.hunger, pip.thirst), (100, 100))
        for _ in range(3):
            pip.eat()
            pip.drink()
        self.assertEqual((pip.hunger, pip.thirst), (0, 0))


class CognitionTests(unittest.TestCase):
    def test_awake_discomfort_and_boredom(self):
        pip = Creature(hunger=100, thirst=100)
        pip.update(3600)
        self.assertGreater(pip.emotions.stress, 0)
        self.assertLess(pip.emotions.happiness, 65)
        self.assertGreater(pip.emotions.boredom, 10)

    def test_sleeping_recovers_and_updates_mood(self):
        pip = Creature(
            energy=30,
            sleeping=True,
            emotions=Emotions(stress=50, frustration=50, boredom=50, mood=10),
        )
        pip.update(3600)
        self.assertTrue(pip.sleeping)
        self.assertLess(pip.emotions.stress, 50)
        self.assertLess(pip.emotions.frustration, 50)
        self.assertLess(pip.emotions.boredom, 50)
        self.assertGreater(pip.emotions.mood, 10)

    def test_decay_is_time_consistent(self):
        long_tick = Emotions(excitement=90)
        small_ticks = Emotions(excitement=90)
        long_tick.approach("excitement", 5, 0.6, 2)
        for _ in range(120):
            small_ticks.approach("excitement", 5, 0.6, 1 / 60)
        self.assertAlmostEqual(long_tick.excitement, small_ticks.excitement)

    def test_slow_emotions_decay(self):
        emotions = Emotions(affection=80, loneliness=80, confidence=80)
        emotions.apply_decay(1, Personality())
        for name in ("affection", "loneliness", "confidence"):
            with self.subTest(emotion=name):
                self.assertLess(getattr(emotions, name), 80)
                self.assertGreater(getattr(emotions, name), 70)

    def test_personality_influences_curiosity(self):
        curious = Creature(personality=Personality(curiosity=1.0))
        cautious = Creature(personality=Personality(curiosity=0.1))
        curious.update(3600)
        cautious.update(3600)
        self.assertGreater(curious.emotions.curiosity, cautious.emotions.curiosity)

    def test_bounded_trait_and_emotion_updates(self):
        personality = Personality()
        emotions = Emotions()
        personality.change("curiosity", 10)
        emotions.change("happiness", 150)
        self.assertEqual(personality.curiosity, 1)
        self.assertEqual(emotions.happiness, 100)
        personality.change("curiosity", -10)
        emotions.change("happiness", -150)
        self.assertEqual(personality.curiosity, 0)
        self.assertEqual(emotions.happiness, 0)
        for target in (personality, emotions):
            with self.assertRaises(ValueError):
                target.change("missing", 1)
        with self.assertRaises(ValueError):
            personality.change("curiosity", math.nan)
        with self.assertRaises(ValueError):
            emotions.change("happiness", math.inf)

    def test_mood_is_slower_than_immediate_emotions(self):
        emotions = Emotions(mood=50, excitement=100)
        emotions.apply_decay(1, Personality())
        emotions.update_mood(1)
        self.assertGreater(100 - emotions.excitement, abs(50 - emotions.mood))

    def test_creatures_have_independent_cognition(self):
        first, second = Creature(), Creature()
        first.personality.change("curiosity", -0.5)
        first.emotions.change("happiness", -20)
        self.assertEqual(second.personality, Personality())
        self.assertEqual(second.emotions, Emotions())


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.save_file = Path(directory.name) / "pip.json"
        override = patch.object(config, "SAVE_FILE", self.save_file)
        override.start()
        self.addCleanup(override.stop)

    def test_new_save(self):
        self.assertEqual(load_state(), (WorldClock(), Creature()))

    def test_legacy_save_round_trip(self):
        clock = WorldClock(total_seconds=145166)
        original = Creature(age_seconds=116366, energy=42, hunger=100, thirst=100)
        legacy_creature = asdict(original)
        del legacy_creature["personality"]
        del legacy_creature["emotions"]
        del legacy_creature["behaviour"]
        del legacy_creature["memory"]
        del legacy_creature["learning"]
        del legacy_creature["intelligence"]
        self.save_file.write_text(
            json.dumps({"version": 1, "clock": asdict(clock), "creature": legacy_creature}),
            encoding="utf-8",
        )

        loaded_clock, pip = load_state()
        self.assertEqual((loaded_clock, pip), (clock, original))
        pip.personality.change("curiosity", -0.12)
        pip.emotions.change("confidence", 15)
        save_state(loaded_clock, pip)
        self.assertEqual(load_state(), (loaded_clock, pip))

    def test_unsupported_version_preserves_save(self):
        payload = '{"version": 999}'
        self.save_file.write_text(payload, encoding="utf-8")
        with self.assertRaises(ValueError):
            load_state()
        self.assertEqual(self.save_file.read_text(encoding="utf-8"), payload)

    def test_invalid_snapshot_preserves_previous_save(self):
        clock, pip = WorldClock(), Creature()
        save_state(clock, pip)
        previous = self.save_file.read_bytes()
        pip.emotions.happiness = math.nan
        with self.assertRaises(ValueError):
            save_state(clock, pip)
        self.assertEqual(self.save_file.read_bytes(), previous)

    def test_non_finite_saved_numbers_are_rejected(self):
        for value in ("NaN", "Infinity", "1e400"):
            with self.subTest(value=value):
                payload = f'{{"version": 1, "clock": {{"total_seconds": {value}}}, "creature": {{}}}}'
                self.save_file.write_text(payload, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_state()
                self.assertEqual(self.save_file.read_text(encoding="utf-8"), payload)

    def test_terminal_error_preserves_last_good_save(self):
        save_state(WorldClock(), Creature())
        previous = self.save_file.read_bytes()
        with (
            patch.object(main.time, "monotonic", side_effect=[0, 1]),
            patch.object(main, "display", side_effect=RuntimeError("display failure")),
            self.assertRaises(RuntimeError),
        ):
            main.main()
        self.assertEqual(self.save_file.read_bytes(), previous)

    def test_terminal_loop_autosaves_and_stops_cleanly(self):
        clock = WorldClock()
        pip = Creature()
        save_state(clock, pip)
        output = io.StringIO()
        with (
            patch.object(config, "TIME_MULTIPLIER", 6),
            patch.object(main.time, "monotonic", side_effect=[0, 30]),
            patch.object(main.time, "sleep", side_effect=KeyboardInterrupt),
            patch.object(main.os, "system"),
            redirect_stdout(output),
        ):
            main.main()

        saved_clock, saved_pip = load_state()
        self.assertEqual(saved_clock.total_seconds - clock.total_seconds, 180)
        self.assertEqual(saved_pip.age_seconds, 180)
        self.assertIn("EMOTIONAL STATE", output.getvalue())
        self.assertIn("PERSONALITY", output.getvalue())
        self.assertIn("Plan:", output.getvalue())
        self.assertIn("MEMORY", output.getvalue())
        self.assertIn("REFLECTION", output.getvalue())
        memory_path = self.save_file.with_suffix(".memory.sqlite3")
        self.assertTrue(memory_path.exists())
        self.assertGreater(MemoryStore(memory_path).stats().episodes, 0)
        self.assertIn("Pip's state has been saved.", output.getvalue())


if __name__ == "__main__":
    unittest.main()
