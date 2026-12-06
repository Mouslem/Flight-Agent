"""SQLite storage: price history, scan cursor, alert state."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS fares (
    ts INTEGER, mission TEXT, depart_date TEXT, return_date TEXT,
    price REAL, currency TEXT, airlines TEXT, stops INTEGER,
    duration_min INTEGER, summary TEXT, link TEXT
);
CREATE INDEX IF NOT EXISTS fares_mission_ts ON fares(mission, ts);
CREATE TABLE IF NOT EXISTS state (mission TEXT, key TEXT, value TEXT, PRIMARY KEY (mission, key));
"""


class Store:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def add_fares(self, mission: str, fares) -> None:
        now = int(time.time())
        self.db.executemany(
            "INSERT INTO fares VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [
                (now, mission, f.depart_date, f.return_date, f.price, f.currency,
                 f.airlines, f.stops, f.duration_min, f.summary, f.link)
                for f in fares
            ],
        )
        self.db.commit()

    def get(self, mission: str, key: str, default=None):
        row = self.db.execute(
            "SELECT value FROM state WHERE mission=? AND key=?", (mission, key)
        ).fetchone()
        return row[0] if row else default

    def set(self, mission: str, key: str, value) -> None:
        self.db.execute(
            "INSERT INTO state VALUES (?,?,?) ON CONFLICT(mission,key) DO UPDATE SET value=excluded.value",
            (mission, key, str(value)),
        )
        self.db.commit()

    def best_since(self, mission: str, since_ts: int):
        return self.db.execute(
            "SELECT MIN(price), COUNT(*) FROM fares WHERE mission=? AND ts>=?", (mission, since_ts)
        ).fetchone()
