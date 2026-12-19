from dataclasses import dataclass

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

    @property
    def age_days(self):
        return int(self.age_seconds // 86400)

    def update(self, simulated_seconds: float):

        self.age_seconds += simulated_seconds

        hours = simulated_seconds / 3600

        self.hunger = clamp(
            self.hunger + config.HUNGER_RATE * hours
        )

        self.thirst = clamp(
            self.thirst + config.THIRST_RATE * hours
        )

        if self.sleeping:
            self.recover_energy(hours)
        else:
            self.consume_energy(hours)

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
        self.hunger = clamp(self.hunger - 60)

    def drink(self):
        self.thirst = clamp(self.thirst - 70)