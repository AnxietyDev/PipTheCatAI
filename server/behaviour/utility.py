from dataclasses import dataclass
from typing import TYPE_CHECKING

from server.learning.skills import ACTIVITY_SKILLS
from server.world.cottage import Cottage, DEFAULT_COTTAGE

if TYPE_CHECKING:
    from server.core.creature import Creature


@dataclass(frozen=True)
class GoalOption:
    name: str
    target: str
    score: float
    opportunity_id: str | None = None


RESOURCE_GOALS = {
    "eat": "food",
    "drink": "water",
    "sleep": "bed",
    "play": "toy",
    "puzzle": "puzzle",
}


def knows_room(pip: "Creature", room: str) -> bool:
    return (
        room == pip.location
        or bool(pip.behaviour.room_visits.get(room, 0))
        or pip.learning.recall(f"location:{room}", "visited") == "true"
    )


def intention_available(pip: "Creature", world: Cottage, name: str, target: str) -> bool:
    if world.route(pip.location, target) is None:
        return False
    if name == "explore":
        return knows_room(pip, target)
    if name not in ("play", "puzzle"):
        return False
    resource = RESOURCE_GOALS[name]
    if world.resources.get(resource) != target:
        return False
    return (
        name != "puzzle"
        or knows_room(pip, target)
        or pip.learning.recall("resource:puzzle", "located_at") == target
    )


def score_goals(pip: "Creature", world: Cottage = DEFAULT_COTTAGE) -> list[GoalOption]:
    """Score available goals using biological urgency and intrinsic motivation."""
    energy = pip.energy / 100
    emotions = pip.emotions
    traits = pip.personality

    # Squaring the need signals makes them dominate leisure as urgency rises.
    scores = {
        "eat": 120 * (pip.hunger / 100) ** 2,
        "drink": 130 * (pip.thirst / 100) ** 2,
        "sleep": 110 * (1 - energy) ** 2,
        "play": energy * (
            0.40 * emotions.boredom + 0.03 * emotions.curiosity
            + 12 * traits.playfulness
        ),
        "explore": energy * (
            0.25 * emotions.curiosity + 0.12 * emotions.boredom
            + 4 * traits.openness
        ),
        "puzzle": energy * (
            0.13 * emotions.curiosity + 0.22 * emotions.boredom
            + 7 * traits.persistence
            + 5 * (1 - pip.learning.proficiency("problem_solving"))
        ),
        "idle": 10.0,
    }
    options = [GoalOption("idle", pip.location, scores["idle"])]
    for goal, resource in RESOURCE_GOALS.items():
        target = world.resources.get(resource)
        if target is not None and world.route(pip.location, target) is not None:
            if goal == "eat" and pip.hunger < 10:
                continue
            if goal == "drink" and pip.thirst < 10:
                continue
            if goal == "sleep" and pip.energy >= 95:
                continue
            if goal == "puzzle" and not intention_available(pip, world, goal, target):
                # The new puzzle becomes an opportunity after Pip sees its room.
                continue
            score = scores[goal]
            if goal in ACTIVITY_SKILLS:
                score = leisure_score(pip, goal, target, score)
            options.append(GoalOption(goal, target, score))

    routes = {
        room: route for room in world.rooms
        if room != pip.location and (route := world.route(pip.location, room)) is not None
    }
    if routes:
        # Balance novelty with observed location preferences, avoiding immediate
        # backtracking when possible.
        target = min(
            routes,
            key=lambda room: (
                room == pip.behaviour.previous_location,
                -(
                    1 / (1 + pip.behaviour.room_visits.get(room, 0))
                    + 0.35 * pip.learning.context_preference("explore", room)
                    - 0.08 * (len(routes[room]) - 1)
                ),
            ),
        )
        score = leisure_score(pip, "explore", target, scores["explore"])
        options.append(GoalOption("explore", target, score))

    intention = pip.intelligence.intention
    if (
        intention is not None
        and intention.name == "explore"
        and intention.expires_age_seconds >= pip.age_seconds
        and intention_available(pip, world, intention.name, intention.target)
        and not any(option.name == "explore" and option.target == intention.target for option in options)
    ):
        score = leisure_score(pip, "explore", intention.target, scores["explore"])
        options.append(GoalOption("explore", intention.target, score))

    for offer in pip.learning.offers.values():
        skill = ACTIVITY_SKILLS.get(offer.activity)
        resource = RESOURCE_GOALS.get(offer.activity)
        if skill is None or world.route(pip.location, offer.location) is None:
            continue
        if resource is not None and world.resources.get(resource) != offer.location:
            continue
        score = energy * (
            0.20 * emotions.curiosity + 8 * traits.openness
            + 10 * (1 - pip.learning.proficiency(skill))
        )
        options.append(GoalOption("observe", offer.location, min(60.0, score), offer.offer_id))

    options = [
        GoalOption(
            option.name, option.target,
            min(60.0, option.score + pip.intelligence.bonus(
                option.name, option.target, option.opportunity_id, pip.age_seconds
            )),
            option.opportunity_id,
        ) if option.name not in ("eat", "drink", "sleep", "idle") else option
        for option in options
    ]
    return sorted(options, key=lambda option: option.score, reverse=True)


def leisure_score(pip: "Creature", action: str, target: str, score: float) -> float:
    skill = ACTIVITY_SKILLS[action]
    # Enjoyed activities with room for improvement generate a mastery motive.
    mastery = (
        4 * max(0.0, pip.learning.activity_preference(action))
        * (1 - pip.learning.proficiency(skill)) * pip.personality.persistence
        * pip.energy / 100
    )
    return min(60.0, score * pip.learning.leisure_multiplier(action, target) + mastery)
