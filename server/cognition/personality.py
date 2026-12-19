from dataclasses import dataclass
from math import isfinite


@dataclass
class Personality:

    # Exploration
    curiosity: float = 0.92
    openness: float = 0.85

    # Creativity
    creativity: float = 0.78
    playfulness: float = 0.90

    # Problem solving
    persistence: float = 0.45
    patience: float = 0.30

    # Social
    sociability: float = 0.65
    affection: float = 0.75
    independence: float = 0.70

    # Emotional sensitivity
    sensitivity: float = 0.65
    cautiousness: float = 0.55

    # Personal development
    adaptability: float = 0.85

    def change(self, trait: str, amount: float):
        """Apply a bounded trait adjustment from a learning experience."""
        if trait not in self.__dataclass_fields__:
            raise ValueError(f"Unknown personality trait: {trait}")
        if not isfinite(amount):
            raise ValueError("Personality change must be finite")

        current = getattr(self, trait)
        setattr(self, trait, max(0.0, min(1.0, current + amount)))