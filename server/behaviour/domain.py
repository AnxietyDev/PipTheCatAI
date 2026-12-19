from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

from server.behaviour.goap import Action, FactValue
from server.behaviour.utility import RESOURCE_GOALS
from server.core import config
from server.learning.skills import (
    ACTIVITY_SKILLS,
    ActionResult,
    practice_result,
    skilled_duration,
)
from server.world.cottage import Cottage

if TYPE_CHECKING:
    from server.core.creature import Creature


TRAVEL_SECONDS = 60.0


@dataclass(frozen=True)
class ExecutableAction:
    """A symbolic action bound to its real-world activity and execution."""

    action: Action
    description: str
    duration: float | None
    execute: Callable[["Creature"], ActionResult | None]


def world_facts(pip: "Creature", world: Cottage) -> dict[str, FactValue]:
    facts: dict[str, FactValue] = {
        "location": pip.location,
        "awake": not pip.sleeping,
    }
    facts.update({f"resource:{name}": room for name, room in world.resources.items()})
    return facts


def goal_facts(
    goal: str, target: str, opportunity_id: str | None = None
) -> dict[str, FactValue]:
    facts: dict[str, FactValue] = {
        "completed_goal": goal, "completed_at": target, "location": target,
    }
    if opportunity_id is not None:
        facts["observed_offer"] = opportunity_id
    return facts


def move_to(pip: "Creature", destination: str):
    pip.behaviour.previous_location = pip.location
    pip.location = destination
    visits = pip.behaviour.room_visits
    visits[destination] = visits.get(destination, 0) + 1


def play(pip: "Creature"):
    relief = min(pip.emotions.boredom, 22)
    pip.emotions.change("boredom", -relief)
    pip.emotions.change("happiness", relief * 0.10)
    pip.emotions.change("excitement", relief * 0.20)
    pip.emotions.change("satisfaction", relief * 0.15)
    return practice_result(pip, "play", 0.15)


def explore(pip: "Creature"):
    relief = min(pip.emotions.curiosity, 18)
    pip.emotions.change("curiosity", -relief)
    pip.emotions.change("boredom", -12)
    pip.emotions.change("satisfaction", relief * 0.12)
    pip.emotions.change("confidence", relief * 0.015)
    return practice_result(pip, "explore", 0.15)


def solve_puzzle(pip: "Creature") -> ActionResult:
    skill = pip.learning.proficiency("problem_solving")
    difficulty = 0.35 if skill < 0.3 else 0.6 if skill < 0.65 else 0.85
    result = practice_result(pip, "puzzle", difficulty)
    if result.outcome == "completed":
        relief = min(pip.emotions.boredom, 16)
        curiosity = min(pip.emotions.curiosity, 8)
        pip.emotions.change("boredom", -relief)
        pip.emotions.change("curiosity", -curiosity)
        pip.emotions.change("satisfaction", relief * 0.12 + curiosity * 0.15)
        pip.emotions.change("happiness", relief * 0.08)
        pip.emotions.change("confidence", difficulty * 0.5)
        result.summary = "Solved a puzzle"
    else:
        pip.emotions.change("frustration", 2)
        pip.emotions.change("confidence", -0.5)
        result.summary = "Tried a puzzle and could not solve it"
        result.observations.append({
            "subject": "resource:puzzle",
            "predicate": "located_at",
            "value": pip.location,
        })
    return result


def observe_lesson(pip: "Creature", offer_id: str) -> ActionResult:
    offer = pip.learning.offers.pop(offer_id)
    skill = ACTIVITY_SKILLS[offer.activity]
    pip.emotions.change("curiosity", -min(pip.emotions.curiosity, 4))
    pip.emotions.change("satisfaction", 0.5 * offer.quality)
    return ActionResult(
        skill_evidence={
            "skill": skill,
            "source": "observation",
            "performance": offer.quality,
            "difficulty": 0.4,
        },
        summary=f"Observed a demonstration of {offer.activity} in {offer.location}",
        observations=[{
            "subject": f"skill:{skill}",
            "predicate": "demonstrated_at",
            "value": offer.location,
        }],
    )


def idle(pip: "Creature"):
    """Pass time; physiology and emotion are advanced by the controller."""


def build_actions(pip: "Creature", world: Cottage) -> dict[str, ExecutableAction]:
    """Bind symbolic action definitions to the current cottage and execution."""
    actions = {}
    travel_duration = TRAVEL_SECONDS * (1 - 0.15 * pip.learning.proficiency("navigation"))
    for origin, neighbours in world.rooms.items():
        for destination in neighbours:
            if destination not in world.rooms:
                continue
            name = f"move:{origin}:{destination}"
            action = Action(
                name,
                {"location": origin, "awake": True},
                {"location": destination},
                travel_duration,
            )
            actions[name] = ExecutableAction(
                action,
                f"Walking to {destination}",
                travel_duration,
                lambda creature, room=destination: move_to(creature, room),
            )

    sleep_cost = max(
        TRAVEL_SECONDS,
        (config.WAKE_THRESHOLD - pip.energy) / config.ENERGY_RECOVERY * 3600,
    )
    play_duration = skilled_duration(pip, "play", 20 * 60)
    explore_duration = skilled_duration(pip, "explore", 15 * 60)
    puzzle_duration = skilled_duration(pip, "puzzle", 18 * 60)
    interactions = {
        "eat": ("Eating", 5 * 60, 5 * 60, lambda creature: creature.eat()),
        "drink": ("Drinking", 2 * 60, 2 * 60, lambda creature: creature.drink()),
        "sleep": ("Sleeping", None, sleep_cost, lambda creature: creature.sleep()),
        "play": ("Playing", play_duration, play_duration, play),
        "explore": ("Exploring", explore_duration, explore_duration, explore),
        "puzzle": ("Solving a puzzle", puzzle_duration, puzzle_duration, solve_puzzle),
        "idle": ("Looking around", 10 * 60, 10 * 60, idle),
    }
    for goal, (description, duration, cost, execute) in interactions.items():
        resource = RESOURCE_GOALS.get(goal)
        if resource is not None:
            room = world.resources.get(resource)
            rooms = (room,) if room in world.rooms else ()
        elif goal == "explore":
            rooms = tuple(world.rooms)
        else:
            # Idling remains possible even when the current room is unknown.
            rooms = tuple(world.rooms)
            if pip.location not in world.rooms:
                rooms += (pip.location,)

        for room in rooms:
            name = f"{goal}:{room}"
            preconditions = {"location": room, "awake": True}
            if resource is not None:
                preconditions[f"resource:{resource}"] = room
            action = Action(
                name,
                preconditions,
                {"completed_goal": goal, "completed_at": room},
                cost,
            )
            actions[name] = ExecutableAction(action, description, duration, execute)

    for offer in pip.learning.offers.values():
        if offer.activity not in ACTIVITY_SKILLS or offer.location not in world.rooms:
            continue
        resource = RESOURCE_GOALS.get(offer.activity)
        if resource is not None and world.resources.get(resource) != offer.location:
            continue
        name = f"observe:{offer.offer_id}"
        duration = 5 * 60
        action = Action(
            name,
            {"location": offer.location, "awake": True},
            {"completed_goal": "observe", "completed_at": offer.location,
             "observed_offer": offer.offer_id},
            duration,
        )
        actions[name] = ExecutableAction(
            action,
            f"Observing {offer.activity}",
            duration,
            lambda creature, offer_id=offer.offer_id: observe_lesson(creature, offer_id),
        )
    return actions
