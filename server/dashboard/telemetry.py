import sqlite3
from contextlib import closing


class TelemetryStore:
    """Checkpointed measurements, independent of Pip's cognitive memories."""

    def __init__(self, path):
        self.path = path

    def record(self, samples):
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS samples (
                world_seconds REAL PRIMARY KEY, energy REAL, hunger REAL,
                thirst REAL, mood REAL)""")
            connection.executemany(
                "INSERT OR IGNORE INTO samples VALUES (:world_seconds, :energy, :hunger, :thirst, :mood)",
                samples,
            )

    def history(self, end, days, limit=360):
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT * FROM samples WHERE world_seconds BETWEEN ? AND ? ORDER BY world_seconds",
                (end - days * 86400, end),
            ).fetchall()
        if len(rows) > limit:
            rows = [rows[round(i * (len(rows) - 1) / (limit - 1))] for i in range(limit)]
        return [dict(row) for row in rows]
