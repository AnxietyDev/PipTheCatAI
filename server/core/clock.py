from dataclasses import dataclass
from math import isfinite

from server.core import config


@dataclass
class WorldClock:

    total_seconds: float = config.STARTING_HOUR * 3600

    def update(self, delta_time: float, multiplier: float | None = None):
        if not isfinite(delta_time) or delta_time < 0:
            raise ValueError("Real elapsed time must be finite and non-negative")
        speed = config.TIME_MULTIPLIER if multiplier is None else multiplier
        if not isfinite(speed) or speed <= 0:
            raise ValueError("Time multiplier must be finite and positive")
        self.total_seconds += delta_time * speed

    @property
    def hour(self):
        return int(self.total_seconds // 3600) % 24

    @property
    def minute(self):
        return int(self.total_seconds // 60) % 60

    @property
    def second(self):
        return int(self.total_seconds) % 60

    @property
    def day(self):
        return int(self.total_seconds // 86400) + 1

    @property
    def season(self):
        index = (
            (self.day - 1) // config.DAYS_PER_SEASON
        ) % len(config.SEASONS)

        return config.SEASONS[index]

    @property
    def year(self):
        days_per_year = (
            config.DAYS_PER_SEASON * len(config.SEASONS)
        )

        return ((self.day - 1) // days_per_year) + 1

    @property
    def time_of_day(self):
        if 5 <= self.hour < 12:
            return "Morning"

        if 12 <= self.hour < 17:
            return "Afternoon"

        if 17 <= self.hour < 21:
            return "Evening"

        return "Night"

    @property
    def formatted_time(self):
        return (
            f"{self.hour:02d}:"
            f"{self.minute:02d}:"
            f"{self.second:02d}"
        )
