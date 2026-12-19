from time import perf_counter

from server.core import config
from server.core.persistence import load_state
from server.intelligence.ollama_client import OllamaClient
from server.intelligence.reflection import build_context, generate_reflection
from server.intelligence.settings import ReflectionSettings

# Manually invoked live integration check, separate from deterministic tests.
__test__ = False


def test_connection():
    settings = ReflectionSettings.from_environment()
    clock, pip = load_state()
    print(f"Connecting to {settings.model}...")
    started = perf_counter()
    result = generate_reflection(
        OllamaClient(settings),
        build_context(clock, pip),
        config.SAVE_FILE.with_suffix(".memory.sqlite3"),
    )
    print(f"Pip: {result.thought}")
    if result.suggestion is not None:
        print(f"Suggested interest: {result.suggestion.name} in {result.suggestion.target}")
    if result.intention is not None:
        print(f"Follow-up intention: {result.intention.name} in {result.intention.target}")
    print(f"Referenced memories: {len(result.memory_ids)}")
    print(f"Response time: {perf_counter() - started:.2f} seconds")


if __name__ == "__main__":
    test_connection()
