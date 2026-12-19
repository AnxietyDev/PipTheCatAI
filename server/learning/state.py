from dataclasses import dataclass, field
from math import isfinite


@dataclass
class Preference:
    value: float = 0.0
    observations: int = 0
    estimated_observations: int = 0
    last_reward: float = 0.0

    def observe(self, reward: float, weight: float = 1.0):
        if not isfinite(reward) or not 0 < weight <= 1:
            raise ValueError("Preference evidence must have a finite reward and weight in (0, 1]")
        reward = max(-1.0, min(1.0, reward))
        # A bounded moving average allows recent experiences to change interests.
        self.value = max(-1.0, min(1.0, self.value + 0.12 * weight * (reward - self.value)))
        self.observations += 1
        if weight < 1:
            self.estimated_observations += 1
        self.last_reward = reward


@dataclass
class Practice:
    completions: int = 0
    simulated_seconds: float = 0.0
    attempts: int = 0


@dataclass
class Skill:
    proficiency: float = 0.0
    attempts: int = 0
    successes: int = 0
    demonstrations: int = 0
    simulated_seconds: float = 0.0
    last_performance: float | None = None
    last_difficulty: float | None = None


@dataclass(frozen=True)
class LessonOffer:
    offer_id: str
    activity: str
    location: str
    quality: float = 0.8


@dataclass
class KnownFact:
    value: str
    observations: int
    last_seen: float


@dataclass
class LearningState:
    last_episode_sequence: int = 0
    last_episode_id: str | None = None
    processed_episodes: int = 0
    preferences: dict[str, Preference] = field(default_factory=dict)
    contexts: dict[str, dict[str, Preference]] = field(default_factory=dict)
    practice: dict[str, Practice] = field(default_factory=dict)
    skills: dict[str, Skill] = field(default_factory=dict)
    offers: dict[str, LessonOffer] = field(default_factory=dict)
    last_offer_sequence: int = 0
    last_offer_id: str | None = None
    knowledge: dict[str, dict[str, KnownFact]] = field(default_factory=dict)

    def recall(self, subject: str, predicate: str) -> str | None:
        fact = self.knowledge.get(subject, {}).get(predicate)
        return fact.value if fact is not None else None

    def remember(self, subject: str, predicate: str, value: str, world_seconds: float):
        facts = self.knowledge.setdefault(subject, {})
        previous = facts.get(predicate)
        if previous is not None and world_seconds < previous.last_seen:
            return
        if previous is not None and previous.value == value:
            previous.observations += 1
            previous.last_seen = world_seconds
        else:
            facts[predicate] = KnownFact(value, 1, world_seconds)

    def proficiency(self, skill: str) -> float:
        progress = self.skills.get(skill)
        return progress.proficiency if progress else 0.0

    def activity_preference(self, action: str) -> float:
        preference = self.preferences.get(action)
        return preference.value if preference else 0.0

    def context_preference(self, action: str, location: str) -> float:
        preference = self.contexts.get(action, {}).get(location)
        return preference.value if preference else 0.0

    def leisure_multiplier(self, action: str, location: str) -> float:
        return (
            1.0
            + 0.35 * self.activity_preference(action)
            + 0.15 * self.context_preference(action, location)
        )

    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            last_episode_sequence=data.get("last_episode_sequence", 0),
            last_episode_id=data.get("last_episode_id"),
            processed_episodes=data.get("processed_episodes", 0),
            preferences={
                name: Preference(**value)
                for name, value in data.get("preferences", {}).items()
            },
            contexts={
                action: {
                    location: Preference(**value)
                    for location, value in locations.items()
                }
                for action, locations in data.get("contexts", {}).items()
            },
            practice={
                name: Practice(**{"attempts": value.get("completions", 0), **value})
                for name, value in data.get("practice", {}).items()
            },
            skills={
                name: Skill(**value)
                for name, value in data.get("skills", {}).items()
            },
            offers={
                name: LessonOffer(**value)
                for name, value in data.get("offers", {}).items()
            },
            last_offer_sequence=data.get("last_offer_sequence", 0),
            last_offer_id=data.get("last_offer_id"),
            knowledge={
                subject: {predicate: KnownFact(**fact) for predicate, fact in facts.items()}
                for subject, facts in data.get("knowledge", {}).items()
            },
        )
