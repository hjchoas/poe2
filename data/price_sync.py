from __future__ import annotations

import logging
from datetime import datetime, timezone
import httpx

from data.database import Database

logger = logging.getLogger(__name__)

# We must identify ourselves to poe.ninja as per their API docs
HEADERS = {"User-Agent": "PoE2-Evaluator/1.0 (contact: local-user@example.com)"}

def sync_poe2_prices(db: Database) -> None:
    """Fetches current PoE 2 prices from poe.ninja and saves them to SQLite."""
    try:
        with httpx.Client(headers=HEADERS, timeout=15.0) as client:
            # 1. Get the current active League
            league_resp = client.get("https://poe.ninja/poe2/api/economy/leagues")
            league_resp.raise_for_status()
            leagues = league_resp.json()
            if not leagues:
                logger.warning("No active PoE 2 leagues found on poe.ninja.")
                return
            league_id = leagues[0]["id"]
            logger.info(f"Fetching poe.ninja prices for league: {league_id}")

            # 2. Get Currency Exchange Rates (to convert primary value to Divine/Exalt)
            # For PoE 2, primary reference is usually Exalted/Divine
            currency_resp = client.get(
                f"https://poe.ninja/poe2/api/economy/exchange/current/overview?league={league_id}&type=Currency"
            )
            currency_resp.raise_for_status()
            currency_data = currency_resp.json()
            
            # We need to figure out what "primary" means (e.g., Exalt, Divine)
            # For simplicity, we'll just use the primary value and label as the primary currency.
            primary_currency = currency_data.get("core", {}).get("primary", "Exalted Orb")

            # 3. Fetch Unique Items (Charms, Weapons, Armours, Accessories)
            unique_types = [
                "UniqueCharms", "UniqueWeapons", "UniqueArmours", 
                "UniqueAccessories", "UniqueFlasks", "UniqueJewels"
            ]
            
            now = datetime.now(timezone.utc).isoformat()
            
            for u_type in unique_types:
                url = f"https://poe.ninja/poe2/api/economy/stash/current/item/overview?league={league_id}&type={u_type}"
                resp = client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    for item in data.get("lines", []):
                        name = item.get("name")
                        price = item.get("primaryValue")
                        if name and price is not None:
                            db.update_price(name, price, primary_currency, now)
                else:
                    logger.debug(f"No data for {u_type} (HTTP {resp.status_code})")
                    
            logger.info("Successfully synced poe.ninja prices to database.")

    except Exception as e:
        logger.error(f"Failed to sync prices from poe.ninja: {e}")