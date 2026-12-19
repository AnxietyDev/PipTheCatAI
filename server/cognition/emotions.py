from dataclasses import dataclass
from math import expm1, isfinite

from server.cognition.personality import Personality


def clamp(value, minimum=0.0, maximum=100.0):
    return max(minimum, min(maximum, value))


@dataclass
class Emotions:

    # Positive emotions
    happiness: float = 65.0
    curiosity: float = 85.0
    excitement: float = 15.0
    satisfaction: float = 20.0
    affection: float = 30.0

    # Negative emotions
    frustration: float = 0.0
    fear: float = 5.0
    boredom: float = 10.0
    stress: float = 0.0
    loneliness: float = 5.0

    # Self perception
    confidence: float = 35.0

    # Long-term emotional state
    mood: float = 65.0

    def change(self, emotion: str, amount: float):

        if emotion not in self.__dataclass_fields__:
            raise ValueError(f"Unknown emotion: {emotion}")
        if not isfinite(amount):
            raise ValueError("Emotional change must be finite")

        current_value = getattr(self, emotion)

        setattr(
            self,
            emotion,
            clamp(current_value + amount)
        )

    def approach(self, emotion, target, speed, hours):

        current = getattr(self, emotion)

        # Exponential relaxation keeps decay consistent at different tick rates.
        factor = -expm1(-speed * hours)

        new_value = current + (target - current) * factor

        setattr(self, emotion, clamp(new_value))

    def update(
        self,
        simulated_seconds: float,
        personality: Personality,
        energy: float,
        hunger: float,
        thirst: float,
        sleeping: bool
    ):

        if not isfinite(simulated_seconds) or simulated_seconds < 0:
            raise ValueError("Simulated elapsed time must be finite and non-negative")

        hours = simulated_seconds / 3600

        self.apply_decay(hours, personality)

        self.apply_physical_influences(
            hours,
            energy,
            hunger,
            thirst,
            sleeping
        )

        self.update_mood(hours)

    def apply_decay(self, hours, personality):

        self.approach(
            "happiness", 60, 0.10, hours
        )

        self.approach(
            "curiosity",
            personality.curiosity * 100,
            0.15,
            hours
        )

        self.approach(
            "excitement", 5, 0.60, hours
        )

        self.approach(
            "frustration", 0, 0.35, hours
        )

        self.approach(
            "fear", 0, 0.50, hours
        )

        self.approach(
            "stress", 0, 0.20, hours
        )

        self.approach(
            "satisfaction", 10, 0.12, hours
        )

        # Social feelings and confidence persist longer than immediate emotions.
        self.approach("affection", personality.affection * 40, 0.015, hours)
        self.approach("loneliness", 5, 0.04, hours)
        self.approach("confidence", 35, 0.02, hours)

    def relieve_need(self, amount: float):
        """Reward actual biological relief, measured in percentage points."""
        self.change("satisfaction", amount * 0.20)
        self.change("happiness", amount * 0.10)
        self.change("stress", -amount * 0.10)
        self.change("frustration", -amount * 0.05)

    def apply_physical_influences(
        self,
        hours,
        energy,
        hunger,
        thirst,
        sleeping
    ):

        hunger_pressure = max(
            0, (hunger - 60) / 40
        )

        thirst_pressure = max(
            0, (thirst - 60) / 40
        )

        tiredness = max(
            0, (40 - energy) / 40
        )

        discomfort = (
            hunger_pressure +
            thirst_pressure +
            tiredness
        ) / 3

        if sleeping:

            self.change("stress", -5 * hours)
            self.change("frustration", -6 * hours)
            self.change("boredom", -8 * hours)

            return

        self.change(
            "stress",
            discomfort * 8 * hours
        )

        self.change(
            "happiness",
            -discomfort * 5 * hours
        )

        self.change(
            "curiosity",
            -tiredness * 6 * hours
        )

        self.change(
            "frustration",
            discomfort * 4 * hours
        )

        self.change(
            "boredom",
            3 * hours
        )

    def update_mood(self, hours):

        positive = (
            self.happiness * 0.45 +
            self.satisfaction * 0.20 +
            self.curiosity * 0.15 +
            self.confidence * 0.10 +
            self.affection * 0.10
        )

        negative = (
            self.stress * 0.30 +
            self.frustration * 0.25 +
            self.fear * 0.20 +
            self.loneliness * 0.15 +
            self.boredom * 0.10
        )

        target_mood = clamp(
            25 + positive - negative
        )

        self.approach(
            "mood",
            target_mood,
            0.08,
            hours
        )

    @property
    def mood_description(self):

        if self.mood >= 85:
            return "Delighted"

        if self.mood >= 70:
            return "Happy"

        if self.mood >= 55:
            return "Content"

        if self.mood >= 40:
            return "Neutral"

        if self.mood >= 25:
            return "Unhappy"

        return "Distressed"