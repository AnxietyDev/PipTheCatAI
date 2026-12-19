from dataclasses import asdict
from typing import TYPE_CHECKING
from uuid import uuid4

from server.behaviour.utility import RESOURCE_GOALS
from server.memory.state import ActiveExperience, MemoryEvent, Observation

if TYPE_CHECKING:
    from server.core.creature import Creature
    from server.learning.skills import ActionResult


def needs_snapshot(pip: "Creature") -> dict[str, float]:
    return {"energy": pip.energy, "hunger": pip.hunger, "thirst": pip.thirst}


def emotional_valence(before: dict[str, float], after: dict[str, float]) -> float:
    positive = ("happiness", "satisfaction", "confidence")
    negative = ("stress", "frustration", "fear", "boredom")
    gain = sum(after[name] - before[name] for name in positive)
    distress = sum(after[name] - before[name] for name in negative)
    return max(-1.0, min(1.0, (gain - distress) / 400))


def latest_observation(pip: "Creature", fact: Observation) -> str | None:
    for event in reversed(pip.memory.pending):
        for previous in reversed(event.observations):
            if previous["subject"] == fact["subject"] and previous["predicate"] == fact["predicate"]:
                return previous["value"]
    return pip.learning.recall(fact["subject"], fact["predicate"])


class MemoryRecorder:
    def __init__(self, world_time_offset: float):
        self.world_time_offset = world_time_offset

    def begin(self, pip: "Creature", action_id: str, goal: str | None):
        active = pip.memory.active
        if active is not None:
            if active.action_id == action_id and active.goal == goal:
                return
            self.finish(pip, "interrupted", "Plan changed")

        # Routine idle ticks do not constitute meaningful experiences.
        if action_id.split(":", 1)[0] == "idle":
            return

        pip.memory.active = ActiveExperience(
            action_id=action_id,
            goal=goal,
            location=pip.location,
            started_age_seconds=pip.age_seconds,
            emotions=asdict(pip.emotions),
            needs=needs_snapshot(pip),
        )

    def finish(
        self,
        pip: "Creature",
        outcome: str = "completed",
        reason: str = "",
        before_effect: dict[str, float] | None = None,
        result: "ActionResult | None" = None,
        environmental_observations: list[Observation] | None = None,
    ):
        active = pip.memory.active
        if active is None:
            return
        pip.memory.active = None

        if result is not None:
            outcome = result.outcome
        action = active.action_id.split(":", 1)[0]
        arrival = action == "move" and outcome == "completed"
        discovery = arrival and pip.behaviour.room_visits.get(pip.location, 0) == 1
        observed = environmental_observations or []
        new_observation = any(
            latest_observation(pip, fact) != fact["value"]
            for fact in observed
        )
        # Remember discoveries and interrupted travel, rather than every routine walk.
        if arrival and not discovery and not new_observation:
            return

        observations: list[Observation] = []
        if outcome == "completed":
            observations.append({
                "subject": f"location:{pip.location}",
                "predicate": "visited",
                "value": "true",
            })
            resource = RESOURCE_GOALS.get(action)
            # Unplanned exhaustion can cause sleep away from the bed.
            if resource is not None and (action != "sleep" or active.goal == "sleep"):
                observations.append({
                    "subject": f"resource:{resource}",
                    "predicate": "located_at",
                    "value": pip.location,
                })
        if result is not None:
            observations.extend(result.observations)
        if outcome == "completed":
            observations.extend(observed)

        emotions_after = asdict(pip.emotions)
        needs_after = needs_snapshot(pip)
        valence = emotional_valence(active.emotions, emotions_after)
        effect_valence = (
            emotional_valence(before_effect, emotions_after)
            if before_effect is not None else None
        )
        baseline = 0.8 if discovery else {"interrupted": 0.7, "failed": 0.6}.get(outcome, 0.4)
        importance = min(1.0, baseline + abs(valence) * 0.4)

        if result is not None and result.summary is not None:
            summary = result.summary
        elif discovery:
            summary = f"Discovered {pip.location}"
        elif arrival:
            summary = f"Observed resources in {pip.location}"
        elif outcome == "completed":
            summary = f"Completed {action} in {pip.location}"
        else:
            summary = f"{action.capitalize()} {outcome} in {pip.location}"
            if reason:
                summary += f" ({reason})"

        pip.memory.pending.append(MemoryEvent(
            event_id=uuid4().hex,
            action=action,
            goal=active.goal,
            outcome=outcome,
            location=pip.location,
            summary=summary,
            started_age_seconds=active.started_age_seconds,
            age_seconds=pip.age_seconds,
            world_seconds=pip.age_seconds + self.world_time_offset,
            importance=importance,
            valence=valence,
            emotions_before=active.emotions,
            emotions_after=emotions_after,
            needs_before=active.needs,
            needs_after=needs_after,
            observations=observations,
            effect_valence=effect_valence,
            skill_evidence=result.skill_evidence if result is not None else None,
        ))
