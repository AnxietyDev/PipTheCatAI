from dataclasses import asdict
from math import isfinite
from typing import TYPE_CHECKING

from server.behaviour.domain import (
    ExecutableAction,
    build_actions,
    goal_facts,
    world_facts,
)
from server.behaviour.goap import Facts, PlanningLimitExceeded, find_plan, matches
from server.behaviour.utility import RESOURCE_GOALS, score_goals
from server.core import config
from server.memory.recorder import MemoryRecorder
from server.world.cottage import Cottage, DEFAULT_COTTAGE

if TYPE_CHECKING:
    from server.core.creature import Creature


class BehaviourController:
    def __init__(
        self,
        world: Cottage = DEFAULT_COTTAGE,
        recorder: MemoryRecorder | None = None,
    ):
        self.world = world
        self.recorder = recorder

    def advance(self, pip: "Creature", simulated_seconds: float):
        """Advance needs and committed actions using the same simulation time."""
        if not isfinite(simulated_seconds) or simulated_seconds < 0:
            raise ValueError("Simulated elapsed time must be finite and non-negative")

        remaining = simulated_seconds
        while remaining > 0:
            if pip.sleeping:
                step = self.advance_sleeping(pip, remaining)
            else:
                step = self.advance_awake(pip, remaining)
            remaining -= step

    def advance_sleeping(self, pip: "Creature", remaining: float) -> float:
        if self.recorder is not None:
            self.recorder.begin(pip, f"sleep:{pip.location}", pip.behaviour.goal)
        step = min(remaining, config.MAX_SIMULATION_STEP)
        pip.update(step)
        if not pip.sleeping:
            if self.recorder is not None:
                self.recorder.finish(pip)
            self.finish_step(pip)
        return step

    def advance_awake(self, pip: "Creature", remaining: float) -> float:
        state = pip.behaviour
        actions = build_actions(pip, self.world)
        facts = world_facts(pip, self.world)
        self.ensure_plan(pip, actions, facts)
        current = actions[state.plan[0]]
        pip.activity = current.description
        if self.recorder is not None:
            self.recorder.begin(pip, current.action.name, state.goal)

        if current.duration is None:
            # Sleep starts immediately and ends at the biological wake threshold.
            current.execute(pip)
            return self.advance_sleeping(pip, remaining)

        if state.remaining_seconds <= 0:
            state.remaining_seconds = current.duration

        step = min(remaining, state.remaining_seconds, config.MAX_SIMULATION_STEP)
        pip.update(step)
        state.remaining_seconds = max(0, state.remaining_seconds - step)

        if pip.sleeping:
            # Exhaustion interrupts an action before its effects are applied.
            if self.recorder is not None:
                self.recorder.finish(pip, "interrupted", "Exhaustion")
            self.clear_goal(pip)
        elif state.remaining_seconds == 0:
            before_effect = asdict(pip.emotions) if self.recorder is not None else None
            result = current.execute(pip)
            if self.recorder is not None:
                observations = []
                if current.action.name.split(":", 1)[0] in ("move", "explore"):
                    observations = [
                        {"subject": f"resource:{resource}", "predicate": "located_at",
                         "value": room}
                        for resource, room in self.world.resources.items()
                        if room == pip.location
                    ]
                self.recorder.finish(
                    pip, before_effect=before_effect, result=result,
                    environmental_observations=observations,
                )
            intention = pip.intelligence.intention
            if (
                intention is not None
                and current.action.effects.get("completed_goal") == state.goal
                and intention.matches(state.goal, state.target, pip.age_seconds)
            ):
                pip.intelligence.finish_intention(
                    result.outcome if result is not None else "completed",
                    pip.age_seconds,
                )
            self.finish_step(pip)

        return step

    def ensure_plan(
        self,
        pip: "Creature",
        actions: dict[str, ExecutableAction],
        facts: Facts,
    ):
        state = pip.behaviour
        if state.goal is not None:
            resource = RESOURCE_GOALS.get(state.goal)
            target = self.world.resources.get(resource) if resource else state.target
            if state.goal == "observe":
                offer = pip.learning.offers.get(state.opportunity_id)
                target = offer.location if offer is not None else None
            if target is not None and self.try_plan(
                pip, actions, facts, state.goal, target, state.opportunity_id
            ):
                return

        self.clear_goal(pip)
        for option in score_goals(pip, self.world):
            if self.try_plan(
                pip, actions, facts, option.name, option.target, option.opportunity_id
            ):
                pip.intelligence.consume_suggestion(
                    option.name, option.target, option.opportunity_id, pip.age_seconds
                )
                return

        # The cottage domain always supplies an idle action in the current room.
        raise RuntimeError("No executable behaviour plan is available")

    def try_plan(
        self,
        pip: "Creature",
        actions: dict[str, ExecutableAction],
        facts: Facts,
        goal: str,
        target: str,
        opportunity_id: str | None = None,
    ) -> bool:
        state = pip.behaviour
        conditions = goal_facts(goal, target, opportunity_id)
        if (
            state.goal == goal
            and state.target == target
            and state.opportunity_id == opportunity_id
            and self.valid_plan(state.plan, actions, facts, conditions)
        ):
            return True

        try:
            plan = find_plan(
                facts, conditions, [spec.action for spec in actions.values()]
            )
        except PlanningLimitExceeded:
            return False

        if not plan:
            return False

        first = actions[plan[0].name]
        same_action = bool(state.plan) and state.plan[0] == first.action.name
        # Version-1 saves made before explicit plans stored only goal, target,
        # activity and remaining time. Identify their current action by activity.
        legacy_action = (
            not state.plan
            and state.goal == goal
            and state.target == target
            and state.opportunity_id == opportunity_id
            and pip.activity == first.description
        )
        if not (same_action or legacy_action):
            state.remaining_seconds = 0.0
        elif first.duration is not None:
            state.remaining_seconds = min(state.remaining_seconds, first.duration)
        else:
            state.remaining_seconds = 0.0

        state.goal = goal
        state.target = target
        state.opportunity_id = opportunity_id
        state.plan = [action.name for action in plan]
        return True

    @staticmethod
    def valid_plan(
        plan: list[str],
        actions: dict[str, ExecutableAction],
        facts: Facts,
        conditions: Facts,
    ) -> bool:
        if not plan:
            return False
        predicted = dict(facts)
        for name in plan:
            spec = actions.get(name)
            if spec is None or not spec.action.applicable(predicted):
                return False
            predicted = spec.action.apply(predicted)
        return matches(predicted, conditions)

    @staticmethod
    def finish_step(pip: "Creature"):
        state = pip.behaviour
        if state.plan:
            state.plan.pop(0)
        state.remaining_seconds = 0.0
        if not state.plan:
            BehaviourController.clear_goal(pip)

    @staticmethod
    def clear_goal(pip: "Creature"):
        state = pip.behaviour
        state.goal = None
        state.target = None
        state.remaining_seconds = 0.0
        state.plan.clear()
        state.opportunity_id = None
