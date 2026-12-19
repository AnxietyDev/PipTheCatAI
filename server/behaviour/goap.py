from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
from math import isfinite
from typing import Mapping, Sequence


FactValue = str | bool | int | float | None
Facts = Mapping[str, FactValue]
StateKey = frozenset[tuple[str, FactValue]]


def matches(state: Facts, conditions: Facts) -> bool:
    return all(key in state and state[key] == value for key, value in conditions.items())


@dataclass(frozen=True)
class Action:
    name: str
    preconditions: Facts
    effects: Facts
    cost: float = 1.0

    def __post_init__(self):
        if not isfinite(self.cost) or self.cost < 0:
            raise ValueError("Action cost must be finite and non-negative")

    def applicable(self, state: Facts) -> bool:
        return matches(state, self.preconditions)

    def apply(self, state: Facts) -> dict[str, FactValue]:
        if not self.applicable(state):
            raise ValueError(f"Preconditions not satisfied for {self.name}")
        return {**state, **self.effects}


class PlanningLimitExceeded(RuntimeError):
    """The search exhausted its configured expansion budget."""


def find_plan(
    initial: Facts,
    goal: Facts,
    actions: Sequence[Action],
    *,
    max_expansions: int = 10000,
) -> list[Action] | None:
    """Find a least-cost action sequence using uniform-cost graph search.

    An empty list means the goal is already satisfied; None means it is
    unreachable. The search works exclusively on copies of symbolic facts.
    """
    if max_expansions <= 0:
        raise ValueError("Planning expansion budget must be positive")

    start = frozenset(initial.items())
    order = count()
    frontier = [(0.0, next(order), start)]
    best_cost = {start: 0.0}
    parents: dict[StateKey, tuple[StateKey, Action]] = {}
    expansions = 0

    while frontier:
        cost, _, key = heappop(frontier)
        if cost != best_cost[key]:
            continue

        state = dict(key)
        if matches(state, goal):
            plan = []
            while key != start:
                key, action = parents[key]
                plan.append(action)
            return list(reversed(plan))

        if expansions >= max_expansions:
            raise PlanningLimitExceeded("GOAP search expansion budget exhausted")
        expansions += 1

        for action in actions:
            if not action.applicable(state):
                continue
            successor = frozenset(action.apply(state).items())
            next_cost = cost + action.cost
            if next_cost >= best_cost.get(successor, float("inf")):
                continue
            best_cost[successor] = next_cost
            parents[successor] = (key, action)
            heappush(frontier, (next_cost, next(order), successor))

    return None
