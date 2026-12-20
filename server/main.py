import os
import sqlite3
import time
from dataclasses import fields, replace

from server.behaviour.controller import BehaviourController
from server.behaviour.domain import build_actions
from server.behaviour.utility import score_goals
from server.core import config
from server.core.persistence import load_state, save_state
from server.core.session_lock import simulation_lock
from server.core.runtime_controls import RuntimeControls
from server.intelligence.scheduler import ReflectionScheduler
from server.intelligence.settings import ReflectionSettings
from server.learning.engine import (
    LearningCursorError,
    consolidate,
    import_offers,
    refresh_semantic_recall,
)
from server.memory.recorder import MemoryRecorder
from server.memory.store import MemorySchemaError, MemoryStore, sync_pending
from server.world.cottage import DEFAULT_COTTAGE


def progress_bar(value, width=25):

    filled = int((value / 100) * width)

    return (
        "[" +
        "#" * filled +
        "-" * (width - filled) +
        "]"
    )


def display(
    clock, pip, memory_stats=None, memory_error=None, learning_error=None,
    intelligence_status=None,
):

    os.system("cls" if os.name == "nt" else "clear")

    print("=" * 55)
    print("              PIP THE CAT")
    print("            Artificial Life v0.1")
    print("=" * 55)

    print()
    print(f"Year:          {clock.year}")
    print(f"Season:        {clock.season}")
    print(f"Day:           {clock.day}")
    print(f"Time:          {clock.formatted_time}")
    print(f"Period:        {clock.time_of_day}")
    print(f"Time speed:    {config.TIME_MULTIPLIER}x")

    print()
    print("-" * 55)
    print("CREATURE")
    print("-" * 55)

    print(f"Name:          {pip.name}")
    print(f"Species:       {pip.species}")
    print(f"Age:           {pip.age_days} days")
    print(f"Location:      {pip.location}")
    print(f"Activity:      {pip.activity}")

    goal = pip.behaviour.goal or ("sleep" if pip.sleeping else "Choosing")
    print(f"Goal:          {goal.capitalize()}")
    if pip.behaviour.target is not None:
        print(f"Destination:   {pip.behaviour.target}")
    if pip.behaviour.remaining_seconds > 0:
        print(f"Action time:   {pip.behaviour.remaining_seconds:.0f} simulated seconds")
    if pip.behaviour.plan:
        actions = build_actions(pip, DEFAULT_COTTAGE)
        print("Plan:")
        for name in pip.behaviour.plan:
            spec = actions.get(name)
            print(f"  {spec.description if spec else name}")

    if not pip.sleeping:
        print()
        print("Available goal scores")
        for option in score_goals(pip):
            print(f"  {option.name.capitalize():<9} {option.score:5.1f}")

    print()
    print("-" * 55)
    print("BIOLOGICAL STATE")
    print("-" * 55)

    print(
        f"Energy  {progress_bar(pip.energy)} "
        f"{pip.energy:.2f}%"
    )

    print(
        f"Hunger  {progress_bar(pip.hunger)} "
        f"{pip.hunger:.2f}%"
    )

    print(
        f"Thirst  {progress_bar(pip.thirst)} "
        f"{pip.thirst:.2f}%"
    )

    print()
    print("-" * 55)
    print("EMOTIONAL STATE")
    print("-" * 55)

    emotions = pip.emotions

    print(
        f"Mood: {emotions.mood_description} "
        f"({emotions.mood:.1f}%)"
    )

    print()

    emotion_names = [
        "happiness",
        "curiosity",
        "excitement",
        "satisfaction",
        "affection",
        "frustration",
        "fear",
        "boredom",
        "stress",
        "loneliness",
        "confidence"
    ]

    for name in emotion_names:

        value = getattr(emotions, name)

        print(
            f"{name.capitalize():<13}"
            f"{progress_bar(value, 20)} "
            f"{value:5.1f}%"
        )

    print()
    print("-" * 55)
    print("PERSONALITY")
    print("-" * 55)

    for trait in fields(pip.personality):
        value = getattr(pip.personality, trait.name) * 100
        print(
            f"{trait.name.capitalize():<13}"
            f"{progress_bar(value, 20)} "
            f"{value:5.1f}%"
        )

    print()
    print("-" * 55)
    print("MEMORY")
    print("-" * 55)
    if memory_stats is not None:
        print(f"Episodes:      {memory_stats.episodes}")
        print(f"Learned facts: {memory_stats.facts}")
        print(f"Associations:  {memory_stats.associations}")
        if memory_stats.latest_summary:
            print(f"Latest:        {memory_stats.latest_summary}")
    print(f"Pending:       {len(pip.memory.pending)}")
    if memory_error:
        print(f"Memory storage unavailable: {memory_error}")

    print()
    print("-" * 55)
    print("LEARNING")
    print("-" * 55)
    print(f"Experiences processed: {pip.learning.processed_episodes}")
    for action, preference in sorted(pip.learning.preferences.items()):
        practice = pip.learning.practice[action]
        print(
            f"{action.capitalize():<13} {preference.value:+.2f} "
            f"({preference.observations} experiences, "
            f"{practice.simulated_seconds / 60:.0f} min practice)"
        )
    print()
    print("Skills")
    for name, skill in sorted(pip.learning.skills.items()):
        print(
            f"{name.replace('_', ' ').capitalize():<19} {skill.proficiency * 100:5.1f}% "
            f"({skill.successes}/{skill.attempts} successes, "
            f"{skill.demonstrations} demonstrations)"
        )
    if pip.learning.offers:
        print("Available demonstrations")
        for offer in pip.learning.offers.values():
            print(f"  {offer.activity.capitalize()} in {offer.location}")
    if learning_error:
        print(f"Learning unavailable: {learning_error}")

    print()
    print("-" * 55)
    print("REFLECTION")
    print("-" * 55)
    print(f"Ollama: {intelligence_status or 'Waiting'}")
    print(f"Reflections: {pip.intelligence.completed_reflections}")
    if pip.intelligence.reflections:
        latest = pip.intelligence.reflections[-1]
        seconds = int(latest.context_world_seconds)
        print(f"Context: Day {seconds // 86400 + 1}, {seconds // 3600 % 24:02d}:{seconds // 60 % 60:02d}")
        print(f"Pip: {latest.thought}")
    suggestion = pip.intelligence.suggestion
    if suggestion is not None and suggestion.expires_age_seconds >= pip.age_seconds:
        print(f"Suggested interest: {suggestion.name} in {suggestion.target}")
    intention = pip.intelligence.intention
    if intention is not None and intention.expires_age_seconds >= pip.age_seconds:
        print(f"Follow-up intention: {intention.name} in {intention.target}")
    if pip.intelligence.intention_history:
        outcome = pip.intelligence.intention_history[-1]
        print(f"Last intention: {outcome.name} in {outcome.target} ({outcome.outcome})")

    print()
    print("=" * 55)
    print("Press CTRL+C to save and exit.")


def refresh_memory(pip):
    try:
        path = config.SAVE_FILE.with_suffix(".memory.sqlite3")
        return sync_pending(pip.memory, path), None
    except (sqlite3.Error, MemorySchemaError, OSError) as error:
        # Pending experiences remain in the durable snapshot for retry.
        return None, str(error)


def refresh_learning(pip):
    try:
        path = config.SAVE_FILE.with_suffix(".memory.sqlite3")
        store = MemoryStore(path)
        # Validate and import the teaching queue before consuming experiences.
        imported = import_offers(pip, store)
        processed = consolidate(pip, store)
        refreshed = refresh_semantic_recall(pip, store)
        return imported + processed + int(refreshed), None
    except (sqlite3.Error, MemorySchemaError, LearningCursorError, OSError) as error:
        return 0, str(error)


def checkpoint(clock, pip):
    # The outbox must be durable before SQLite sees new episodes. Persist any
    # resulting learning changes and their cursor together after consolidation.
    save_state(clock, pip)
    memory_stats, memory_error = refresh_memory(pip)
    learning_error = None
    if memory_error is None:
        processed, learning_error = refresh_learning(pip)
        if processed:
            save_state(clock, pip)
    return memory_stats, memory_error, learning_error


def main(observer=None, stop_event=None, terminal=True, controls=None):
    with simulation_lock(config.SAVE_FILE):
        run_simulation(observer, stop_event, terminal, controls)


def run_simulation(observer=None, stop_event=None, terminal=True, controls=None):
    controls = controls if controls is not None else RuntimeControls(config.TIME_MULTIPLIER)
    runtime, _ = controls.take()

    clock, pip = load_state()
    recorder = MemoryRecorder(clock.total_seconds - pip.age_seconds)
    behaviour = BehaviourController(recorder=recorder)
    memory_stats, memory_error = refresh_memory(pip)
    learning_error = None
    if memory_error is None:
        _, learning_error = refresh_learning(pip)
    settings_error = None
    try:
        settings = ReflectionSettings.from_environment()
    except ValueError as error:
        settings = ReflectionSettings(enabled=False)
        settings_error = str(error)
    reflections = ReflectionScheduler(
        settings, config.SAVE_FILE.with_suffix(".memory.sqlite3"), pip
    )
    if settings_error:
        reflections.status = f"Disabled: {settings_error}"

    previous_time = time.monotonic()
    last_save = previous_time
    last_display = previous_time - 1
    if observer is not None:
        observer(clock, pip, memory_stats, memory_error, learning_error, reflections.status, previous_time, runtime)

    try:
        try:
            while stop_event is None or not stop_event.is_set():

                current_time = time.monotonic()

                delta_time = current_time - previous_time
                previous_time = current_time

                runtime, save_requested = controls.take()
                if not runtime.paused:
                    simulated_seconds = delta_time * runtime.multiplier
                    clock.update(delta_time, runtime.multiplier)
                    behaviour.advance(pip, simulated_seconds)
                    reflections.tick(clock, pip, current_time)

                if terminal and current_time - last_display >= 1:

                    display(
                        clock, pip, memory_stats, memory_error, learning_error,
                        reflections.status,
                    )
                    last_display = current_time

                saved = save_requested or current_time - last_save >= config.AUTOSAVE_INTERVAL
                if saved:

                    memory_stats, memory_error, learning_error = checkpoint(clock, pip)
                    last_save = current_time
                    controls.mark_checkpoint(clock.total_seconds)
                    runtime = replace(runtime, last_checkpoint=clock.total_seconds)

                if observer is not None:
                    observer(clock, pip, memory_stats, memory_error, learning_error, reflections.status, current_time, runtime, saved)

                if stop_event is None:
                    time.sleep(1 / config.TICKS_PER_SECOND)
                else:
                    stop_event.wait(1 / config.TICKS_PER_SECOND)

        except KeyboardInterrupt:
            pass

        print("\nStopping simulation...")
        memory_stats, memory_error, learning_error = checkpoint(clock, pip)
        runtime = controls.mark_checkpoint(clock.total_seconds)
        if observer is not None:
            observer(clock, pip, memory_stats, memory_error, learning_error, reflections.status, time.monotonic(), runtime, True)
        if memory_error:
            print(f"Memory storage unavailable; pending experiences saved: {memory_error}")
        if learning_error:
            print(f"Learning unavailable: {learning_error}")
        print("Pip's state has been saved.")
    finally:
        reflections.close()


if __name__ == "__main__":
    main()
