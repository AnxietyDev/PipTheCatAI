from collections import deque
from copy import deepcopy
from dataclasses import asdict
from threading import Lock
import sqlite3

from server.behaviour.domain import build_actions
from server.behaviour.utility import score_goals
from server.core import config
from server.core.runtime_controls import RuntimeStatus
from server.world.cottage import DEFAULT_COTTAGE


def capture_state(clock, pip, memory_stats, memory_error, learning_error, intelligence_status):
    """Capture only dashboard data on the simulation thread."""
    actions = build_actions(pip, DEFAULT_COTTAGE)
    return {
        "clock": {
            "day": clock.day,
            "year": clock.year,
            "season": clock.season,
            "time": clock.formatted_time,
            "period": clock.time_of_day,
            "total_seconds": clock.total_seconds,
            "multiplier": config.TIME_MULTIPLIER,
        },
        "creature": {
            "name": pip.name,
            "species": pip.species,
            "age_days": pip.age_days,
            "age_seconds": pip.age_seconds,
            "location": pip.location,
            "activity": pip.activity,
            "sleeping": pip.sleeping,
        },
        "needs": {"energy": pip.energy, "hunger": pip.hunger, "thirst": pip.thirst},
        "emotions": asdict(pip.emotions),
        "mood_description": pip.emotions.mood_description,
        "personality": asdict(pip.personality),
        "behaviour": {
            "goal": pip.behaviour.goal or ("sleep" if pip.sleeping else None),
            "target": pip.behaviour.target,
            "remaining_seconds": pip.behaviour.remaining_seconds,
            "plan": [
                {"id": name, "description": actions[name].description if name in actions else name}
                for name in pip.behaviour.plan
            ],
            "scores": [asdict(option) for option in score_goals(pip)] if not pip.sleeping else [],
        },
        "memory": {
            "stats": asdict(memory_stats) if memory_stats is not None else None,
            "pending": len(pip.memory.pending),
            "error": memory_error,
        },
        "learning": {
            "processed_episodes": pip.learning.processed_episodes,
            "preferences": {name: asdict(value) for name, value in pip.learning.preferences.items()},
            "contexts": {
                action: {room: asdict(value) for room, value in rooms.items()}
                for action, rooms in pip.learning.contexts.items()
            },
            "practice": {name: asdict(value) for name, value in pip.learning.practice.items()},
            "skills": {name: asdict(value) for name, value in pip.learning.skills.items()},
            "offers": [asdict(offer) for offer in pip.learning.offers.values()],
            "error": learning_error,
        },
        "intelligence": {
            "status": intelligence_status,
            "completed_reflections": pip.intelligence.completed_reflections,
            "reflections": [asdict(item) for item in pip.intelligence.reflections],
            "suggestion": asdict(pip.intelligence.suggestion) if pip.intelligence.suggestion else None,
            "intention": asdict(pip.intelligence.intention) if pip.intelligence.intention else None,
            "intention_history": [asdict(item) for item in pip.intelligence.intention_history],
        },
        "world": {
            "rooms": {room: list(neighbours) for room, neighbours in DEFAULT_COTTAGE.rooms.items()},
            "resources": dict(DEFAULT_COTTAGE.resources),
            "visits": dict(pip.behaviour.room_visits),
        },
    }


class StateHub:
    """Publish detached snapshots to any number of read-only clients."""

    def __init__(self, telemetry=None):
        self._lock = Lock()
        self._latest = None
        self._sequence = 0
        self._status = "starting"
        self._error = None
        self._history = deque(maxlen=180)
        self._activity_log = deque(maxlen=40)
        self._last_history_time = None
        self._last_activity = None
        self._telemetry = telemetry
        self._pending_samples = deque(maxlen=1000)
        self._last_sample = None
        self._telemetry_error = None

    def publish(self, clock, pip, memory_stats, memory_error, learning_error, intelligence_status, now,
                runtime=None, checkpointed=False):
        snapshot = capture_state(
            clock, pip, memory_stats, memory_error, learning_error, intelligence_status
        )
        runtime = runtime or RuntimeStatus(config.TIME_MULTIPLIER)
        snapshot["runtime"] = asdict(runtime)
        snapshot["clock"]["multiplier"] = runtime.multiplier
        sample = {"world_seconds": clock.total_seconds, **snapshot["needs"], "mood": pip.emotions.mood}
        if self._telemetry is not None:
            if self._last_sample is None or clock.total_seconds - self._last_sample >= 900:
                self._pending_samples.append(sample)
                self._last_sample = clock.total_seconds
            if checkpointed:
                try:
                    self._telemetry.record(self._pending_samples)
                    self._pending_samples.clear()
                    self._telemetry_error = None
                except (sqlite3.Error, OSError) as error:
                    self._telemetry_error = str(error)
        snapshot["telemetry_error"] = self._telemetry_error
        with self._lock:
            self._sequence += 1
            self._latest = snapshot
            self._status = "running"
            self._error = None
            if self._last_history_time is None or now - self._last_history_time >= 1:
                self._history.append({
                    "world_seconds": clock.total_seconds,
                    **snapshot["needs"],
                    "mood": pip.emotions.mood,
                })
                self._last_history_time = now

            activity = (pip.activity, pip.location, snapshot["behaviour"]["goal"])
            if activity != self._last_activity:
                self._activity_log.append({
                    "world_seconds": clock.total_seconds,
                    "activity": activity[0],
                    "location": activity[1],
                    "goal": activity[2],
                })
                self._last_activity = activity

    def set_status(self, status: str, error: str | None = None):
        with self._lock:
            self._status = status
            self._error = error

    def snapshot(self) -> dict:
        with self._lock:
            status = {"status": self._status, "error": self._error, "sequence": self._sequence}
            if self._latest is None:
                return {"type": "status", **status}
            return deepcopy({
                "type": "snapshot",
                **status,
                **self._latest,
                "history": list(self._history),
                "activity_log": list(reversed(self._activity_log)),
            })
