from dataclasses import asdict
from math import isfinite

from server.cognition.emotions import Emotions
from server.core.creature import Creature
from server.learning.state import KnownFact, Practice, Preference
from server.learning.skills import learn_skill
from server.memory.recorder import emotional_valence
from server.memory.state import MemoryEvent
from server.memory.store import MemoryStore


# Survival remains governed by physiology; leisure preferences are learned.
NECESSARY_ACTIONS = {"eat", "drink", "sleep", "move", "idle", "observe"}
ACTIVITY_TRAITS = {
    "explore": ("curiosity", "openness"),
    "play": ("playfulness",),
    "puzzle": ("persistence", "patience"),
}
CONSOLIDATION_BATCH = 256


class LearningCursorError(RuntimeError):
    """The saved learning checkpoint cannot be matched to its memory database."""


def estimate_legacy_effect(event: MemoryEvent, pip: Creature) -> float | None:
    """Estimate action benefit by replaying passive physiology for older memories."""
    duration = event.age_seconds - event.started_age_seconds
    if not isfinite(duration) or not 0 <= duration <= 4 * 3600:
        return None
    baseline = Creature(
        energy=event.needs_before["energy"],
        hunger=event.needs_before["hunger"],
        thirst=event.needs_before["thirst"],
        emotions=Emotions(**event.emotions_before),
        personality=pip.personality,
    )
    baseline.update(duration)
    if baseline.sleeping:
        return None
    return emotional_valence(asdict(baseline.emotions), event.emotions_after)


def learn_experience(pip: Creature, event: MemoryEvent):
    for observation in event.observations:
        pip.learning.remember(
            observation["subject"], observation["predicate"], observation["value"],
            event.world_seconds,
        )
    duration = event.age_seconds - event.started_age_seconds
    if not isfinite(duration) or duration < 0:
        return

    if event.skill_evidence is not None:
        learn_skill(pip, event.skill_evidence, duration, event.outcome)

    if event.outcome not in ("completed", "failed") or event.action in NECESSARY_ACTIONS:
        return

    practice = pip.learning.practice.setdefault(event.action, Practice())
    practice.attempts += 1
    practice.completions += int(event.outcome == "completed")
    practice.simulated_seconds += duration

    effect = event.effect_valence
    weight = 1.0
    if effect is None:
        effect = estimate_legacy_effect(event, pip)
        weight = 0.5
    if effect is None or not isfinite(effect):
        return

    # Small measured emotional changes are meaningful in a short activity.
    reward = max(-1.0, min(1.0, effect * 20))
    preference = pip.learning.preferences.setdefault(event.action, Preference())
    preference.observe(reward, weight)
    context = pip.learning.contexts.setdefault(event.action, {})
    context.setdefault(event.location, Preference()).observe(reward, weight)

    # Allow gradual trait movement with repeated experiences, bounded per event.
    change = 0.0015 * reward * weight * min(duration / 600, 1.0)
    for trait in ACTIVITY_TRAITS.get(event.action, ()):
        pip.personality.change(trait, change)


def consolidate(pip: Creature, store: MemoryStore, limit: int = CONSOLIDATION_BATCH) -> int:
    """Learn committed experiences once, in SQLite insertion order."""
    state = pip.learning
    if state.last_episode_sequence:
        if store.episode_id_at(state.last_episode_sequence) != state.last_episode_id:
            raise LearningCursorError("Learning checkpoint does not match the memory database")

    processed = 0
    for sequence, event in store.events_after(state.last_episode_sequence, limit=limit):
        learn_experience(pip, event)
        state.last_episode_sequence = sequence
        state.last_episode_id = event.event_id
        state.processed_episodes += 1
        processed += 1
    return processed


def import_offers(pip: Creature, store: MemoryStore) -> int:
    """Import owner demonstrations as optional opportunities, once per offer."""
    state = pip.learning
    if state.last_offer_sequence:
        if store.offer_id_at(state.last_offer_sequence) != state.last_offer_id:
            raise LearningCursorError("Teaching checkpoint does not match the memory database")

    imported = 0
    for sequence, offer in store.offers_after(state.last_offer_sequence):
        state.offers[offer.offer_id] = offer
        state.last_offer_sequence = sequence
        state.last_offer_id = offer.offer_id
        imported += 1
    return imported


def refresh_semantic_recall(pip: Creature, store: MemoryStore) -> bool:
    """Project the latest committed semantic evidence, including older saves."""
    knowledge: dict[str, dict[str, KnownFact]] = {}
    for fact in store.facts():
        knowledge.setdefault(fact.subject, {}).setdefault(
            fact.predicate,
            KnownFact(fact.value, fact.observations, fact.last_seen),
        )
    if knowledge == pip.learning.knowledge:
        return False
    pip.learning.knowledge = knowledge
    return True
