import json
import math

from dataclasses import asdict

from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.behaviour.state import BehaviourState
from server.cognition.emotions import Emotions
from server.cognition.personality import Personality
from server.memory.state import MemoryState
from server.learning.state import LearningState
from server.intelligence.state import IntelligenceState


SAVE_VERSION = 1


def parse_finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite number in save: {value}")
    return number


def save_state(clock: WorldClock, creature: Creature):

    state = {
        "version": SAVE_VERSION,
        "clock": asdict(clock),
        "creature": asdict(creature)
    }

    temporary_file = config.SAVE_FILE.with_suffix(".tmp")

    with temporary_file.open("w", encoding="utf-8") as file:
        json.dump(state, file, indent=4, allow_nan=False)

    temporary_file.replace(config.SAVE_FILE)


def load_state():

    if not config.SAVE_FILE.exists():
        return WorldClock(), Creature()

    with config.SAVE_FILE.open("r", encoding="utf-8") as file:
        state = json.load(
            file,
            parse_float=parse_finite_float,
            parse_constant=parse_finite_float,
        )

    if state.get("version", SAVE_VERSION) != SAVE_VERSION:
        raise ValueError(f"Unsupported save version: {state['version']}")

    clock = WorldClock(**state["clock"])

    creature_data = state["creature"]

    creature_data["personality"] = Personality(
        **creature_data.get("personality", {})
    )

    creature_data["emotions"] = Emotions(
        **creature_data.get("emotions", {})
    )
    creature_data["behaviour"] = BehaviourState(
        **creature_data.get("behaviour", {})
    )
    creature_data["memory"] = MemoryState.from_dict(creature_data.get("memory", {}))
    creature_data["learning"] = LearningState.from_dict(creature_data.get("learning", {}))
    creature_data["intelligence"] = IntelligenceState.from_dict(creature_data.get("intelligence", {}))

    creature = Creature(**creature_data)

    return clock, creature
