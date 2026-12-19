from dataclasses import dataclass, field


@dataclass
class Reflection:
    thought: str
    context_age_seconds: float
    context_world_seconds: float
    received_age_seconds: float
    memory_ids: list[str] = field(default_factory=list)


@dataclass
class GoalSuggestion:
    name: str
    target: str
    opportunity_id: str | None
    expires_age_seconds: float

    def matches(self, name: str, target: str, opportunity_id: str | None, age: float) -> bool:
        return (
            age <= self.expires_age_seconds
            and self.name == name
            and self.target == target
            and self.opportunity_id == opportunity_id
        )


@dataclass
class Intention:
    name: str
    target: str
    formed_age_seconds: float
    expires_age_seconds: float
    memory_ids: list[str] = field(default_factory=list)

    def matches(self, name: str, target: str, age: float) -> bool:
        return age <= self.expires_age_seconds and self.name == name and self.target == target


@dataclass
class IntentionOutcome:
    name: str
    target: str
    outcome: str
    age_seconds: float
    formed_age_seconds: float | None = None
    memory_ids: list[str] = field(default_factory=list)


@dataclass
class IntelligenceState:
    reflections: list[Reflection] = field(default_factory=list)
    completed_reflections: int = 0
    last_requested_age_seconds: float | None = None
    suggestion: GoalSuggestion | None = None
    intention: Intention | None = None
    intention_history: list[IntentionOutcome] = field(default_factory=list)

    def bonus(self, name: str, target: str, opportunity_id: str | None, age: float) -> float:
        if self.suggestion and self.suggestion.matches(name, target, opportunity_id, age):
            return 3.0
        if self.intention and self.intention.matches(name, target, age):
            return 2.0
        return 0.0

    def consume_suggestion(self, name: str, target: str, opportunity_id: str | None, age: float):
        if self.suggestion and self.suggestion.matches(name, target, opportunity_id, age):
            self.suggestion = None

    def finish_intention(self, outcome: str, age: float):
        if self.intention is None:
            return
        self.intention_history.append(IntentionOutcome(
            self.intention.name, self.intention.target, outcome, age,
            self.intention.formed_age_seconds, list(self.intention.memory_ids),
        ))
        del self.intention_history[:-10]
        self.intention = None

    @classmethod
    def from_dict(cls, data: dict):
        suggestion = data.get("suggestion")
        intention = data.get("intention")
        return cls(
            reflections=[Reflection(**item) for item in data.get("reflections", [])],
            completed_reflections=data.get("completed_reflections", 0),
            last_requested_age_seconds=data.get("last_requested_age_seconds"),
            suggestion=GoalSuggestion(**suggestion) if suggestion is not None else None,
            intention=Intention(**intention) if intention is not None else None,
            intention_history=[IntentionOutcome(**item) for item in data.get("intention_history", [])],
        )
