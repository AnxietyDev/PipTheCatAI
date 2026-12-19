from dataclasses import dataclass, field


@dataclass
class BehaviourState:
    goal: str | None = None
    target: str | None = None
    remaining_seconds: float = 0.0
    previous_location: str | None = None
    room_visits: dict[str, int] = field(default_factory=dict)
    plan: list[str] = field(default_factory=list)
    opportunity_id: str | None = None
