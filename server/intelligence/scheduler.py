from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import TYPE_CHECKING

from server.behaviour.utility import intention_available, score_goals
from server.intelligence.ollama_client import OllamaClient
from server.intelligence.reflection import (
    ReflectionContext,
    ReflectionResult,
    build_context,
    generate_reflection,
)
from server.intelligence.settings import ReflectionSettings
from server.intelligence.state import GoalSuggestion, Intention, Reflection
from server.world.cottage import Cottage, DEFAULT_COTTAGE

if TYPE_CHECKING:
    from server.core.clock import WorldClock
    from server.core.creature import Creature


@dataclass(frozen=True)
class Completion:
    result: ReflectionResult | None = None
    error: str | None = None


class ReflectionScheduler:
    """Single-flight reflection worker with simulation and real-time throttles."""

    def __init__(
        self,
        settings: ReflectionSettings,
        memory_path: Path,
        pip: "Creature",
        client: OllamaClient | None = None,
        world: Cottage = DEFAULT_COTTAGE,
    ):
        self.settings = settings
        self.memory_path = memory_path
        self.client = client or OllamaClient(settings)
        self.world = world
        last_request = pip.intelligence.last_requested_age_seconds
        self.next_age = (
            pip.age_seconds if last_request is None else last_request
        ) + settings.interval_seconds
        self.next_real = 0.0
        self.failures = 0
        self.in_flight = False
        self.closed = False
        self.results: Queue[Completion] = Queue(maxsize=1)
        self.status = "Waiting for reflection interval" if settings.enabled else "Disabled"
        if not settings.enabled:
            pip.intelligence.suggestion = None
            pip.intelligence.finish_intention("disabled", pip.age_seconds)

    def tick(self, clock: "WorldClock", pip: "Creature", now: float):
        if self.closed or not self.settings.enabled:
            return

        suggestion = pip.intelligence.suggestion
        if suggestion is not None and pip.age_seconds > suggestion.expires_age_seconds:
            pip.intelligence.suggestion = None
        intention = pip.intelligence.intention
        if intention is not None:
            if pip.age_seconds > intention.expires_age_seconds:
                pip.intelligence.finish_intention("expired", pip.age_seconds)
            elif not intention_available(pip, self.world, intention.name, intention.target):
                pip.intelligence.finish_intention("unavailable", pip.age_seconds)

        try:
            completion = self.results.get_nowait()
        except Empty:
            completion = None
        if completion is not None:
            self.in_flight = False
            self.accept_completion(pip, completion, now)

        if (
            self.in_flight
            or pip.sleeping
            or pip.age_seconds < self.next_age
            or now < self.next_real
        ):
            return

        context = build_context(clock, pip, self.world)
        pip.intelligence.last_requested_age_seconds = pip.age_seconds
        self.next_age = pip.age_seconds + self.settings.interval_seconds
        self.next_real = now + self.settings.minimum_real_interval
        self.in_flight = True
        self.status = "Reflecting..."
        # A daemon worker cannot delay saving or shutting down the simulation.
        try:
            Thread(target=self.request, args=(context,), daemon=True, name="pip-reflection").start()
        except RuntimeError as error:
            self.in_flight = False
            self.accept_completion(pip, Completion(error=str(error)), now)

    def request(self, context: ReflectionContext):
        try:
            result = generate_reflection(self.client, context, self.memory_path)
            completion = Completion(result=result)
        except Exception as error:
            message = "".join(character for character in str(error) if character.isprintable())
            completion = Completion(error=message[:180] or type(error).__name__)
        self.results.put_nowait(completion)

    def accept_completion(self, pip: "Creature", completion: Completion, now: float):
        self.next_real = max(self.next_real, now + self.settings.minimum_real_interval)
        if completion.error is not None:
            self.failures += 1
            delay = min(600, 30 * 2 ** min(self.failures - 1, 5))
            self.next_real = max(self.next_real, now + delay)
            self.status = f"Unavailable: {completion.error}"
            return

        result = completion.result
        if result is None:
            return
        state = pip.intelligence
        state.reflections.append(Reflection(
            result.thought,
            result.context_age_seconds,
            result.context_world_seconds,
            pip.age_seconds,
            result.memory_ids,
        ))
        del state.reflections[:-10]
        state.completed_reflections += 1
        state.suggestion = None
        self.failures = 0
        self.status = "Reflection available"

        expires = result.context_age_seconds + self.settings.suggestion_lifetime
        candidate = result.suggestion
        if candidate is not None and not pip.sleeping and pip.age_seconds <= expires:
            # Context may have changed while the model was generating.
            if any(
                option.name == candidate.name
                and option.target == candidate.target
                and option.opportunity_id == candidate.opportunity_id
                for option in score_goals(pip, self.world)
            ):
                state.suggestion = GoalSuggestion(
                    candidate.name, candidate.target, candidate.opportunity_id, expires
                )

        future = result.intention
        intention_expires = result.context_age_seconds + self.settings.intention_lifetime
        if (
            state.intention is None
            and future is not None
            and pip.age_seconds <= intention_expires
            and intention_available(pip, self.world, future.name, future.target)
        ):
            state.intention = Intention(
                future.name, future.target, pip.age_seconds, intention_expires,
                result.memory_ids,
            )

    def close(self):
        self.closed = True
