import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from server.learning.skills import ACTIVITY_SKILLS
from server.learning.state import LessonOffer
from server.memory.state import MemoryEvent, MemoryState


SCHEMA_VERSION = 2


class MemorySchemaError(RuntimeError):
    pass


@dataclass(frozen=True)
class SemanticMemory:
    subject: str
    predicate: str
    value: str
    observations: int
    first_seen: float
    last_seen: float


@dataclass(frozen=True)
class EmotionalMemory:
    action: str
    location: str
    observations: int
    mean_valence: float
    last_seen: float


@dataclass(frozen=True)
class MemoryStats:
    episodes: int
    facts: int
    associations: int
    latest_summary: str | None


class MemoryStore:
    """SQLite storage for episodic, semantic and emotional memories."""

    def __init__(self, path: Path, *, read_only: bool = False):
        self.path = path
        self.read_only = read_only
        with closing(self.connect()) as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if read_only:
                if version not in (1, SCHEMA_VERSION):
                    raise MemorySchemaError(f"Unsupported memory database version: {version}")
                return
            existing_v1 = version == 1
            if version == 0:
                connection.executescript("""
                    BEGIN;
                    CREATE TABLE IF NOT EXISTS episodes (
                        event_id TEXT PRIMARY KEY,
                        world_seconds REAL NOT NULL,
                        action TEXT NOT NULL,
                        location TEXT NOT NULL,
                        outcome TEXT NOT NULL,
                        importance REAL NOT NULL CHECK (importance BETWEEN 0 AND 1),
                        payload TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS episodes_recent
                        ON episodes(world_seconds DESC);
                    CREATE INDEX IF NOT EXISTS episodes_action
                        ON episodes(action, world_seconds DESC);
                    CREATE TABLE IF NOT EXISTS semantic_facts (
                        subject TEXT NOT NULL,
                        predicate TEXT NOT NULL,
                        value TEXT NOT NULL,
                        observations INTEGER NOT NULL,
                        first_seen REAL NOT NULL,
                        last_seen REAL NOT NULL,
                        PRIMARY KEY (subject, predicate, value)
                    );
                    CREATE TABLE IF NOT EXISTS emotional_associations (
                        action TEXT NOT NULL,
                        location TEXT NOT NULL,
                        observations INTEGER NOT NULL,
                        valence_sum REAL NOT NULL,
                        last_seen REAL NOT NULL,
                        PRIMARY KEY (action, location)
                    );
                    PRAGMA user_version = 1;
                    COMMIT;
                """)
                version = 1
            if version == 1:
                if existing_v1:
                    backup_path = self.path.with_name(
                        f"{self.path.stem}.v1-backup-{uuid4().hex[:8]}{self.path.suffix}"
                    )
                    with closing(sqlite3.connect(backup_path)) as backup:
                        connection.backup(backup)
                connection.executescript("""
                    BEGIN;
                    CREATE TABLE IF NOT EXISTS learning_offers (
                        sequence INTEGER PRIMARY KEY,
                        offer_id TEXT NOT NULL UNIQUE,
                        activity TEXT NOT NULL,
                        location TEXT NOT NULL,
                        quality REAL NOT NULL CHECK (quality BETWEEN 0 AND 1)
                    );
                    PRAGMA user_version = 2;
                    COMMIT;
                """)
            elif version != SCHEMA_VERSION:
                raise MemorySchemaError(f"Unsupported memory database version: {version}")

    def connect(self) -> sqlite3.Connection:
        if self.read_only:
            return sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        return sqlite3.connect(self.path, timeout=5)

    def record(self, events: Iterable[MemoryEvent]) -> int:
        """Commit experiences and derived memories atomically, once per event ID."""
        inserted = 0
        with closing(self.connect()) as connection, connection:
            for event in events:
                cursor = connection.execute(
                    """
                    INSERT INTO episodes (
                        event_id, world_seconds, action, location, outcome, importance, payload
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_id) DO NOTHING
                    """,
                    (
                        event.event_id,
                        event.world_seconds,
                        event.action,
                        event.location,
                        event.outcome,
                        event.importance,
                        json.dumps(asdict(event), allow_nan=False),
                    ),
                )
                if cursor.rowcount == 0:
                    continue
                inserted += 1

                for observation in event.observations:
                    connection.execute(
                        """
                        INSERT INTO semantic_facts VALUES (?, ?, ?, 1, ?, ?)
                        ON CONFLICT(subject, predicate, value) DO UPDATE SET
                            observations = observations + 1,
                            first_seen = MIN(first_seen, excluded.first_seen),
                            last_seen = MAX(last_seen, excluded.last_seen)
                        """,
                        (
                            observation["subject"],
                            observation["predicate"],
                            observation["value"],
                            event.world_seconds,
                            event.world_seconds,
                        ),
                    )

                connection.execute(
                    """
                    INSERT INTO emotional_associations VALUES (?, ?, 1, ?, ?)
                    ON CONFLICT(action, location) DO UPDATE SET
                        observations = observations + 1,
                        valence_sum = valence_sum + excluded.valence_sum,
                        last_seen = MAX(last_seen, excluded.last_seen)
                    """,
                    (event.action, event.location, event.valence, event.world_seconds),
                )
        return inserted

    def episodes(
        self,
        *,
        limit: int = 10,
        action: str | None = None,
        location: str | None = None,
        outcome: str | None = None,
        min_importance: float = 0.0,
        most_important: bool = False,
        before_world_seconds: float | None = None,
        offset: int = 0,
    ) -> list[MemoryEvent]:
        if limit < 0 or offset < 0:
            raise ValueError("Memory limit and offset must be non-negative")
        conditions = ["importance >= ?"]
        parameters = [min_importance]
        for column, value in (
            ("action", action),
            ("location", location),
            ("outcome", outcome),
        ):
            if value is not None:
                conditions.append(f"{column} = ?")
                parameters.append(value)
        if before_world_seconds is not None:
            conditions.append("world_seconds <= ?")
            parameters.append(before_world_seconds)
        order = "importance DESC, " if most_important else ""
        query = (
            "SELECT payload FROM episodes WHERE " + " AND ".join(conditions)
            + f" ORDER BY {order}world_seconds DESC, rowid DESC LIMIT ? OFFSET ?"
        )
        with closing(self.connect()) as connection:
            rows = connection.execute(query, (*parameters, limit, offset)).fetchall()
        return [MemoryEvent(**json.loads(row[0])) for row in rows]

    def episode_id_at(self, sequence: int) -> str | None:
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT event_id FROM episodes WHERE rowid = ?", (sequence,)
            ).fetchone()
        return row[0] if row is not None else None

    def events_after(
        self, sequence: int, *, limit: int = 256
    ) -> list[tuple[int, MemoryEvent]]:
        if limit <= 0:
            raise ValueError("Learning batch size must be positive")
        with closing(self.connect()) as connection:
            rows = connection.execute(
                "SELECT rowid, payload FROM episodes WHERE rowid > ? ORDER BY rowid LIMIT ?",
                (sequence, limit),
            ).fetchall()
        return [(rowid, MemoryEvent(**json.loads(payload))) for rowid, payload in rows]

    def episode_by_id(self, event_id: str, *, before_world_seconds: float) -> MemoryEvent | None:
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT payload FROM episodes WHERE event_id = ? AND world_seconds <= ?",
                (event_id, before_world_seconds),
            ).fetchone()
        return MemoryEvent(**json.loads(row[0])) if row is not None else None

    def offer_lesson(self, activity: str, location: str, quality: float = 0.8) -> LessonOffer:
        if activity not in ACTIVITY_SKILLS or not location or not 0 <= quality <= 1:
            raise ValueError("Invalid lesson activity, location, or demonstration quality")
        offer = LessonOffer(uuid4().hex, activity, location, quality)
        with closing(self.connect()) as connection, connection:
            connection.execute(
                "INSERT INTO learning_offers (offer_id, activity, location, quality) VALUES (?, ?, ?, ?)",
                (offer.offer_id, offer.activity, offer.location, offer.quality),
            )
        return offer

    def offer_id_at(self, sequence: int) -> str | None:
        with closing(self.connect()) as connection:
            row = connection.execute(
                "SELECT offer_id FROM learning_offers WHERE sequence = ?", (sequence,)
            ).fetchone()
        return row[0] if row is not None else None

    def offers_after(self, sequence: int, limit: int = 256) -> list[tuple[int, LessonOffer]]:
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT sequence, offer_id, activity, location, quality
                FROM learning_offers WHERE sequence > ? ORDER BY sequence LIMIT ?
                """,
                (sequence, limit),
            ).fetchall()
        return [(row[0], LessonOffer(*row[1:])) for row in rows]

    def facts(self, subject: str | None = None) -> list[SemanticMemory]:
        query = "SELECT subject, predicate, value, observations, first_seen, last_seen FROM semantic_facts"
        parameters = ()
        if subject is not None:
            query += " WHERE subject = ?"
            parameters = (subject,)
        query += " ORDER BY last_seen DESC, rowid DESC"
        with closing(self.connect()) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [SemanticMemory(*row) for row in rows]

    def latest_fact(self, subject: str, predicate: str) -> SemanticMemory | None:
        with closing(self.connect()) as connection:
            row = connection.execute(
                """
                SELECT subject, predicate, value, observations, first_seen, last_seen
                FROM semantic_facts WHERE subject = ? AND predicate = ?
                ORDER BY last_seen DESC, rowid DESC LIMIT 1
                """,
                (subject, predicate),
            ).fetchone()
        return SemanticMemory(*row) if row is not None else None

    def associations(self, action: str | None = None) -> list[EmotionalMemory]:
        query = (
            "SELECT action, location, observations, valence_sum / observations, last_seen "
            "FROM emotional_associations"
        )
        parameters = ()
        if action is not None:
            query += " WHERE action = ?"
            parameters = (action,)
        query += " ORDER BY last_seen DESC, action, location"
        with closing(self.connect()) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [EmotionalMemory(*row) for row in rows]

    def stats(self) -> MemoryStats:
        with closing(self.connect()) as connection:
            counts = connection.execute("""
                SELECT (SELECT COUNT(*) FROM episodes),
                       (SELECT COUNT(*) FROM semantic_facts),
                       (SELECT COUNT(*) FROM emotional_associations)
            """).fetchone()
            row = connection.execute(
                "SELECT payload FROM episodes ORDER BY world_seconds DESC, rowid DESC LIMIT 1"
            ).fetchone()
        latest = json.loads(row[0])["summary"] if row is not None else None
        return MemoryStats(*counts, latest)


def sync_pending(state: MemoryState, path: Path) -> MemoryStats:
    """Replay an already-checkpointed outbox, preserving it until commit succeeds."""
    store = MemoryStore(path)
    store.record(state.pending)
    state.pending.clear()
    return store.stats()
