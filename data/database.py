from __future__ import annotations

import logging
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from config import DB_PATH
from models.item import Cooccurrence, MetaSnapshot, ModStat

logger = logging.getLogger(__name__)

# Exact DDL from spec
_DDL = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mod_stats (
    snapshot_id INTEGER NOT NULL,
    item_class TEXT NOT NULL,
    normalized_mod TEXT NOT NULL,
    usage_pct REAL NOT NULL,
    FOREIGN KEY(snapshot_id) REFERENCES snapshots(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS mod_cooccurrence (
    snapshot_id INTEGER NOT NULL,
    item_class TEXT NOT NULL,
    mod_a TEXT NOT NULL,
    mod_b TEXT NOT NULL,
    cooccurrence_pct REAL NOT NULL,
    FOREIGN KEY(snapshot_id) REFERENCES snapshots(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS unique_prices (
    name TEXT PRIMARY KEY,
    base_type TEXT NOT NULL DEFAULT '',
    exalt_value REAL NOT NULL,
    divine_value REAL NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_prices (
    item_name TEXT PRIMARY KEY,
    price REAL NOT NULL,
    currency TEXT NOT NULL,
    last_updated TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mod_stats_lookup ON mod_stats(snapshot_id, item_class);
CREATE INDEX IF NOT EXISTS idx_coocc_lookup ON mod_cooccurrence(snapshot_id, item_class);
"""

class Database:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Short-lived connection strictly bound to the calling thread."""
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.execute("PRAGMA foreign_keys=ON;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.get_connection() as conn:
            conn.executescript(_DDL)
        logger.info(f"Database initialized at {self.db_path}")

    def insert_snapshot(self, snapshot: MetaSnapshot) -> int:
        with self.get_connection() as conn:
            cursor = conn.execute(
                "INSERT INTO snapshots (created_at, source) VALUES (?, ?)",
                (snapshot.created_at, snapshot.source),
            )
            snap_id = cursor.lastrowid
            assert snap_id is not None

            conn.executemany(
                "INSERT INTO mod_stats (snapshot_id, item_class, normalized_mod, usage_pct) VALUES (?, ?, ?, ?)",
                [(snap_id, m.item_class, m.normalized_mod, m.usage_pct) for m in snapshot.mod_stats],
            )
            conn.executemany(
                "INSERT INTO mod_cooccurrence (snapshot_id, item_class, mod_a, mod_b, cooccurrence_pct) VALUES (?, ?, ?, ?, ?)",
                [(snap_id, c.item_class, c.mod_a, c.mod_b, c.cooccurrence_pct) for c in snapshot.cooccurrence],
            )
            return snap_id

    def get_latest_snapshot_id(self) -> int | None:
        with self.get_connection() as conn:
            row = conn.execute("SELECT id FROM snapshots ORDER BY created_at DESC LIMIT 1").fetchone()
            return row["id"] if row else None

    def get_mod_stats(self, snapshot_id: int, item_class: str) -> list[ModStat]:
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT item_class, normalized_mod, usage_pct FROM mod_stats WHERE snapshot_id = ? AND item_class = ?",
                (snapshot_id, item_class),
            ).fetchall()
            return [ModStat(**dict(r)) for r in rows]

    def get_cooccurrences(self, snapshot_id: int, item_class: str) -> list[Cooccurrence]:
        with self.get_connection() as conn:
            rows = conn.execute(
                "SELECT item_class, mod_a, mod_b, cooccurrence_pct FROM mod_cooccurrence WHERE snapshot_id = ? AND item_class = ?",
                (snapshot_id, item_class),
            ).fetchall()
            return [Cooccurrence(**dict(r)) for r in rows]
        
    def upsert_unique_prices(self, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        with self.get_connection() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO unique_prices (name, base_type, exalt_value, divine_value, updated_at)
                VALUES (:name, :base_type, :exalt_value, :divine_value, :updated_at)
                """,
                items,
            )

    def get_unique_price(self, name: str) -> dict[str, Any] | None:
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT name, base_type, exalt_value, divine_value, updated_at FROM unique_prices WHERE LOWER(name) = LOWER(?)",
                (name.strip(),),
            ).fetchone()
            return dict(row) if row else None

    def has_unique_prices(self) -> bool:
        with self.get_connection() as conn:
            row = conn.execute("SELECT 1 FROM unique_prices LIMIT 1").fetchone()
            return row is not None

    def update_price(self, item_name: str, price: float, currency: str, timestamp: str) -> None:
        with self.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO item_prices (item_name, price, currency, last_updated)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(item_name) DO UPDATE SET
                    price=excluded.price,
                    currency=excluded.currency,
                    last_updated=excluded.last_updated
                """,
                (item_name, price, currency, timestamp),
            )

    def get_price(self, item_name: str) -> tuple[float, str] | None:
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT price, currency FROM item_prices WHERE item_name = ?", 
                (item_name,)
            ).fetchone()
            if row:
                return row["price"], row["currency"]
            return None