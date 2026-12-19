import os
from dataclasses import dataclass
from math import isfinite
from urllib.parse import urlparse


@dataclass(frozen=True)
class ReflectionSettings:
    enabled: bool = True
    model: str = "qwen3:4b-instruct-2507-q4_K_M"
    base_url: str = "http://127.0.0.1:11434"
    interval_seconds: float = 7200.0
    minimum_real_interval: float = 60.0
    timeout: float = 45.0
    suggestion_lifetime: float = 14400.0
    intention_lifetime: float = 86400.0

    def __post_init__(self):
        for value in (
            self.interval_seconds,
            self.minimum_real_interval,
            self.timeout,
            self.suggestion_lifetime,
            self.intention_lifetime,
        ):
            if not isfinite(value) or value <= 0:
                raise ValueError("Reflection timing values must be positive and finite")
        address = urlparse(self.base_url)
        if address.scheme not in ("http", "https") or not address.hostname:
            raise ValueError("PIP_OLLAMA_URL must be an HTTP or HTTPS address")
        if not self.model.strip():
            raise ValueError("PIP_OLLAMA_MODEL must not be empty")

    @classmethod
    def from_environment(cls):
        enabled = os.environ.get("PIP_LLM_ENABLED", "1").lower().strip()
        if enabled not in ("1", "0", "true", "false", "yes", "no", "on", "off"):
            raise ValueError("PIP_LLM_ENABLED must be a boolean value")
        return cls(
            enabled=enabled in ("1", "true", "yes", "on"),
            model=os.environ.get("PIP_OLLAMA_MODEL", cls.model),
            base_url=os.environ.get("PIP_OLLAMA_URL", cls.base_url),
            interval_seconds=float(os.environ.get("PIP_REFLECTION_INTERVAL", cls.interval_seconds)),
            minimum_real_interval=float(os.environ.get("PIP_LLM_MIN_REAL_INTERVAL", cls.minimum_real_interval)),
            timeout=float(os.environ.get("PIP_OLLAMA_TIMEOUT", cls.timeout)),
            suggestion_lifetime=cls.suggestion_lifetime,
            intention_lifetime=float(os.environ.get("PIP_INTENTION_LIFETIME", cls.intention_lifetime)),
        )
