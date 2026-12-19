import json

from dataclasses import asdict

from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature


def save_state(clock: WorldClock, creature: Creature):

    state = {
        "version": 1,
        "clock": asdict(clock),
        "creature": asdict(creature)
    }

    temporary_file = config.SAVE_FILE.with_suffix(".tmp")

    with temporary_file.open("w", encoding="utf-8") as file:
        json.dump(state, file, indent=4)

    temporary_file.replace(config.SAVE_FILE)


def load_state():

    if not config.SAVE_FILE.exists():
        return WorldClock(), Creature()

    with config.SAVE_FILE.open("r", encoding="utf-8") as file:
        state = json.load(file)

    clock = WorldClock(**state["clock"])

    creature = Creature(**state["creature"])

    return clock, creature