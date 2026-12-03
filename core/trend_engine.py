from __future__ import annotations

import logging
from datetime import datetime, timedelta

from config import TREND_GROWTH_THRESHOLD, TREND_LOOKBACK_HOURS, TREND_MIN_USAGE_PCT
from data.database import Database

logger = logging.getLogger(__name__)

def get_trending_mods(db: Database, item_class: str) -> list[str]:
    """Return normalized mods exhibiting > 100% growth over the lookback window."""
    with db.get_connection() as conn:
        latest = conn.execute(
            "SELECT id, created_at FROM snapshots ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        
        if not latest:
            return []

        # Find closest snapshot >= N hours older
        cutoff_time = (datetime.fromisoformat(latest["created_at"]) - timedelta(hours=TREND_LOOKBACK_HOURS)).isoformat()
        
        past = conn.execute(
            "SELECT id FROM snapshots WHERE created_at <= ? ORDER BY created_at DESC LIMIT 1",
            (cutoff_time,),
        ).fetchone()
        
        if not past:
            return []

        rows = conn.execute(
            """
            SELECT 
                m1.normalized_mod, 
                m1.usage_pct as current_pct, 
                COALESCE(m2.usage_pct, 0.0) as past_pct
            FROM mod_stats m1
            LEFT JOIN mod_stats m2 
                ON m1.normalized_mod = m2.normalized_mod 
                AND m1.item_class = m2.item_class 
                AND m2.snapshot_id = ?
            WHERE m1.snapshot_id = ? AND m1.item_class = ? AND m1.usage_pct >= ?
            """,
            (past["id"], latest["id"], item_class, TREND_MIN_USAGE_PCT),
        ).fetchall()

    trending = []
    for row in rows:
        current = row["current_pct"]
        past_pct = row["past_pct"]
        
        relative_growth = (current - past_pct) / max(past_pct, 0.5)
        
        if relative_growth >= TREND_GROWTH_THRESHOLD:
            trending.append(row["normalized_mod"])
            logger.debug(f"Hype detected: {row['normalized_mod']} ({past_pct}% -> {current}%)")

    return trending