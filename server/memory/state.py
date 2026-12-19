from dataclasses import dataclass, field
from typing import TypedDict


class Observation(TypedDict):
    subject: str
    predicate: str
    value: str


class SkillEvidence(TypedDict):
    skill: str
    source: str
    performance: float
    difficulty: float


@dataclass
class ActiveExperience:
    action_id: str
    goal: str | None
    location: str
    started_age_seconds: float
    emotions: dict[str, float]
    needs: dict[str, float]


@dataclass
class MemoryEvent:
    event_id: str
    action: str
    goal: str | None
    outcome: str
    location: str
    summary: str
    started_age_seconds: float
    age_seconds: float
    world_seconds: float
    importance: float
    valence: float
    emotions_before: dict[str, float]
    emotions_after: dict[str, float]
    needs_before: dict[str, float]
    needs_after: dict[str, float]
    observations: list[Observation] = field(default_factory=list)
    # Immediate emotional change caused by a completed action's effects.
    # Older episodes lack this field and are evaluated with lower confidence.
    effect_valence: float | None = None
    skill_evidence: SkillEvidence | None = None


@dataclass
class MemoryState:
    # The snapshot outbox holds experiences until SQLite commits them.
    pending: list[MemoryEvent] = field(default_factory=list)
    active: ActiveExperience | None = None

    @classmethod
    def from_dict(cls, data: dict):
        active = data.get("active")
        return cls(
            pending=[MemoryEvent(**event) for event in data.get("pending", [])],
            active=ActiveExperience(**active) if active is not None else None,
        )
