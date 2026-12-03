from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from data.database import Database

logger = logging.getLogger(__name__)

_BASE_URL = "https://api.poe2scout.com"
_REALM = "poe2"
_HEADERS = {
    "User-Agent": "poe2_evaluator/1.0 (local-desktop-overlay)",
    "Accept": "application/json",
}


def _pick(d: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def _get_active_league(client: httpx.Client) -> tuple[str | None, float]:
    """لیگ فعال (IsCurrent=True) و نرخ Divine به Exalt را برمی‌گرداند."""
    try:
        resp = client.get(f"{_BASE_URL}/{_REALM}/Leagues")
        resp.raise_for_status()
        leagues = resp.json()
        if isinstance(leagues, list) and leagues:
            chosen = leagues[0]
            for lg in leagues:
                if isinstance(lg, dict) and _pick(lg, "IsCurrent", "isCurrent", default=False):
                    chosen = lg
                    break
            if isinstance(chosen, dict):
                name = str(_pick(chosen, "Value", "value", "Name", "name", default=""))
                div_price = float(_pick(chosen, "DivinePrice", "divinePrice", default=100.0))
                if name:
                    return name, max(div_price, 1.0)
    except Exception as e:
        logger.warning(f"Failed to fetch leagues from poe2scout: {e}")
    return None, 100.0


def _get_unique_categories(client: httpx.Client, league: str) -> list[str]:
    encoded_league = quote(league, safe="")
    try:
        resp = client.get(f"{_BASE_URL}/{_REALM}/Leagues/{encoded_league}/Items/Categories")
        resp.raise_for_status()
        data = resp.json()
        raw_list = _pick(data, "UniqueCategories", "unique_categories", "uniqueCategories") if isinstance(data, dict) else data
        cats: list[str] = []
        if isinstance(raw_list, list):
            for c in raw_list:
                if isinstance(c, dict):
                    api_id = _pick(c, "ApiId", "apiId", "Id", "id", "Name", "name")
                    if api_id:
                        cats.append(str(api_id))
                elif isinstance(c, str):
                    cats.append(c)
        if cats:
            return cats
    except Exception as e:
        logger.warning(f"Failed to fetch unique categories from poe2scout: {e}")
    return ["accessory", "armour", "weapon", "flask", "jewel", "charm"]


def seed_unique_prices(db: Database) -> None:
    refresh_unique_prices(db)


def refresh_unique_prices(db: Database, league_override: str | None = None) -> bool:
    """قیمت زنده تمام Uniqueها را از api.poe2scout.com می‌گیرد و در SQLite ذخیره می‌کند."""
    now = datetime.now(UTC).isoformat()
    collected: dict[str, dict[str, Any]] = {}

    try:
        with httpx.Client(timeout=15.0, headers=_HEADERS, follow_redirects=True) as client:
            league, div_rate = _get_active_league(client)
            if league_override:
                league = league_override
            if not league:
                logger.error("Could not determine active PoE 2 league from poe2scout.")
                return False

            logger.info(f"Syncing PoE 2 unique prices from poe2scout for league: {league} (1 Div ≈ {div_rate:.1f} Ex)")
            encoded_league = quote(league, safe="")
            categories = _get_unique_categories(client, league)

            for cat in categories:
                try:
                    resp = client.get(
                        f"{_BASE_URL}/{_REALM}/Leagues/{encoded_league}/Uniques/ByCategory",
                        params={"category": cat, "page": 1, "perPage": 250},
                    )
                    if resp.status_code != 200:
                        continue
                    payload = resp.json()
                    items = _pick(payload, "Items", "items") if isinstance(payload, dict) else payload
                    if not isinstance(items, list):
                        continue

                    for entry in items:
                        if not isinstance(entry, dict):
                            continue
                        name = str(_pick(entry, "Name", "name", default="")).strip()
                        if not name:
                            continue
                        price = float(_pick(entry, "CurrentPrice", "currentPrice", "Price", "price", default=0.0))
                        div_val = round(price / div_rate, 2) if div_rate > 0 else 0.0
                        key = name.lower()
                        if key not in collected or price > collected[key]["exalt_value"]:
                            collected[key] = {
                                "name": name,
                                "base_type": str(_pick(entry, "Type", "type", "BaseType", "baseType", default="")),
                                "exalt_value": price,
                                "divine_value": div_val,
                                "updated_at": now,
                            }
                except Exception as e:
                    logger.debug(f"Skipping poe2scout category {cat}: {e}")

        if collected:
            db.upsert_unique_prices(list(collected.values()))
            logger.info(f"Updated {len(collected)} live unique prices from poe2scout for '{league}'.")
            return True
        logger.warning(f"No unique items returned from poe2scout for '{league}'.")

    except Exception as e:
        logger.error(f"poe2scout unique sync failed: {e}")

    return False