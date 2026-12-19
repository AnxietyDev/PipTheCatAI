from dataclasses import dataclass, field
from math import isfinite

from server.behaviour.state import BehaviourState
from server.cognition.emotions import Emotions
from server.cognition.personality import Personality
from server.memory.state import MemoryState
from server.learning.state import LearningState
from server.intelligence.state import IntelligenceState

from server.core import config


def clamp(value, minimum=0.0, maximum=100.0):
    return max(minimum, min(maximum, value))


@dataclass
class Creature:

    # Identity
    name: str = config.CREATURE_NAME
    species: str = config.CREATURE_SPECIES

    # Lifetime
    age_seconds: float = 0.0

    # Physical state
    energy: float = 100.0
    hunger: float = 10.0
    thirst: float = 10.0

    # Current state
    sleeping: bool = False
    activity: str = "Looking around"
    location: str = "Bedroom"

    # Cognitive systems
    personality: Personality = field(
        default_factory=Personality
    )

    emotions: Emotions = field(
        default_factory=Emotions
    )

    behaviour: BehaviourState = field(default_factory=BehaviourState)
    memory: MemoryState = field(default_factory=MemoryState)
    learning: LearningState = field(default_factory=LearningState)
    intelligence: IntelligenceState = field(default_factory=IntelligenceState)

    @property
    def age_days(self):
        return int(self.age_seconds // 86400)

    def update(self, simulated_seconds: float):

        if not isfinite(simulated_seconds) or simulated_seconds < 0:
            raise ValueError("Simulated elapsed time must be finite and non-negative")

        # Bound integration intervals to handle accelerated time and delayed ticks.
        remaining = simulated_seconds
        while remaining > 0:
            step = min(remaining, config.MAX_SIMULATION_STEP)
            self._update_step(step)
            remaining -= step

    def _update_step(self, simulated_seconds: float):

        self.age_seconds += simulated_seconds

        hours = simulated_seconds / 3600

        self.hunger = clamp(
            self.hunger + config.HUNGER_RATE * hours
        )

        self.thirst = clamp(
            self.thirst + config.THIRST_RATE * hours
        )

        was_sleeping = self.sleeping
        if was_sleeping:
            self.recover_energy(hours)
        else:
            self.consume_energy(hours)

        # Account for the activity during this interval, even if its end
        # triggered a sleep or wake transition.
        self.emotions.update(
            simulated_seconds=simulated_seconds,
            personality=self.personality,
            energy=self.energy,
            hunger=self.hunger,
            thirst=self.thirst,
            sleeping=was_sleeping
        )

    def consume_energy(self, hours: float):

        self.energy = clamp(
            self.energy - config.ENERGY_DRAIN * hours
        )

        if self.energy <= config.SLEEP_THRESHOLD:
            self.sleep()

    def recover_energy(self, hours: float):

        self.energy = clamp(
            self.energy + config.ENERGY_RECOVERY * hours
        )

        if self.energy >= config.WAKE_THRESHOLD:
            self.wake_up()

    def sleep(self):
        self.sleeping = True
        self.activity = "Sleeping"

    def wake_up(self):
        self.sleeping = False
        self.activity = "Stretching"

    def eat(self):
        previous_hunger = self.hunger
        self.hunger = clamp(self.hunger - 60)
        self.emotions.relieve_need(previous_hunger - self.hunger)

    def drink(self):
        previous_thirst = self.thirst
        self.thirst = clamp(self.thirst - 70)
        self.emotions.relieve_need(previous_thirst - self.thirst)
