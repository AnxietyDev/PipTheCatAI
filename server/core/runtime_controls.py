from dataclasses import dataclass, replace
from threading import Lock


@dataclass(frozen=True)
class RuntimeStatus:
    multiplier: float
    paused: bool = False
    last_checkpoint: float | None = None


class RuntimeControls:
    """Thread-safe requests consumed at simulation tick boundaries."""

    def __init__(self, multiplier):
        self._lock = Lock()
        self._status = RuntimeStatus(multiplier)
        self._save = False

    def request(self, *, paused=None, multiplier=None, checkpoint=False):
        with self._lock:
            self._status = replace(
                self._status,
                paused=self._status.paused if paused is None else paused,
                multiplier=self._status.multiplier if multiplier is None else multiplier,
            )
            self._save = self._save or checkpoint
            return self._status

    def take(self):
        with self._lock:
            result = self._status, self._save
            self._save = False
            return result

    def mark_checkpoint(self, world_seconds):
        with self._lock:
            self._status = replace(self._status, last_checkpoint=world_seconds)
            return self._status
