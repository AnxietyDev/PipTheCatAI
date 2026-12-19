from dataclasses import dataclass, field
from math import isfinite
from typing import TYPE_CHECKING

from server.learning.state import Skill
from server.memory.state import Observation, SkillEvidence

if TYPE_CHECKING:
    from server.core.creature import Creature


ACTIVITY_SKILLS = {
    "play": "coordination",
    "explore": "navigation",
    "puzzle": "problem_solving",
}


@dataclass
class ActionResult:
    outcome: str = "completed"
    skill_evidence: SkillEvidence | None = None
    summary: str | None = None
    observations: list[Observation] = field(default_factory=list)


def bounded(value: float) -> float:
    return max(0.0, min(1.0, value))


def skilled_duration(pip: "Creature", activity: str, duration: float) -> float:
    skill = ACTIVITY_SKILLS.get(activity)
    return duration * (1 - 0.2 * pip.learning.proficiency(skill)) if skill else duration


def performance(pip: "Creature", skill: str) -> float:
    return bounded(
        0.25 + 0.65 * pip.learning.proficiency(skill)
        + 0.20 * pip.energy / 100 - 0.15 * pip.emotions.stress / 100
    )


def practice_result(pip: "Creature", activity: str, difficulty: float) -> ActionResult:
    skill = ACTIVITY_SKILLS[activity]
    quality = performance(pip, skill)
    return ActionResult(
        outcome="completed" if quality >= difficulty else "failed",
        skill_evidence={
            "skill": skill,
            "source": "practice",
            "performance": quality,
            "difficulty": difficulty,
        },
    )


def learn_skill(pip: "Creature", evidence: SkillEvidence, duration: float, outcome: str):
    quality = evidence["performance"]
    difficulty = evidence["difficulty"]
    if not all(isfinite(value) and 0 <= value <= 1 for value in (quality, difficulty)):
        return
    if evidence["source"] not in ("practice", "observation"):
        return

    if evidence["source"] == "observation":
        if outcome != "completed":
            return
        skill = pip.learning.skills.setdefault(evidence["skill"], Skill())
        skill.demonstrations += 1
        gain = 0.008 * quality
    else:
        if outcome not in ("completed", "failed"):
            return
        skill = pip.learning.skills.setdefault(evidence["skill"], Skill())
        skill.attempts += 1
        skill.successes += int(outcome == "completed")
        skill.simulated_seconds += duration
        skill.last_performance = quality
        skill.last_difficulty = difficulty
        # Challenge, effort and feedback shape learning, with diminishing gains.
        gain = 0.015 * min(duration / 1200, 1) * (0.35 + 0.65 * quality)
        gain *= (0.5 + 0.5 * difficulty) * (1 if outcome == "completed" else 0.6)
    skill.proficiency = bounded(skill.proficiency + gain * (1 - skill.proficiency))
