from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import UTC, datetime, timedelta

import httpx

from config import META_ENDPOINT_URL
from data.database import Database
from models.item import Cooccurrence, MetaSnapshot, ModStat

logger = logging.getLogger(__name__)

class MetaProvider(ABC):
    @abstractmethod
    def fetch_snapshot(self) -> MetaSnapshot:
        pass

    def seed_initial_history(self, db: Database) -> None:
        pass


class MockMetaProvider(MetaProvider):
    def fetch_snapshot(self) -> MetaSnapshot:
        now = datetime.now(UTC).isoformat()
        return MetaSnapshot(
            source="MockMetaProvider",
            created_at=now,
            mod_stats=[
                # Boots (existing)
                ModStat("Boots", "#% increased Movement Speed", 94.5),
                ModStat("Boots", "+# to maximum Life", 88.0),
                ModStat("Boots", "+#% to Fire Resistance", 25.0),
                ModStat("Boots", "+#% to Cold Resistance", 45.0),
                ModStat("Boots", "+# to maximum Energy Shield", 15.0),
                # Jewels
                ModStat("Jewels", "#% increased maximum Energy Shield", 62.0),
                ModStat("Jewels", "#% increased Critical Hit Chance for Spells", 48.0),
                ModStat("Jewels", "#% increased Critical Spell Damage Bonus", 46.0),
                ModStat("Jewels", "#% increased Spell Damage", 42.0),
                ModStat("Jewels", "#% increased Critical Hit Chance", 38.0),
                ModStat("Jewels", "#% increased Critical Damage Bonus", 35.0),
                ModStat("Jewels", "#% increased Effect of Suffixes", 50.0),
                ModStat("Jewels", "#% of Damage is taken from Mana before Life", 22.0),
                # Belts
                ModStat("Belts", "+# to maximum Life", 85.0),
                ModStat("Belts", "+# to maximum Mana", 45.0),
                ModStat("Belts", "+#% to Fire Resistance", 52.0),
                ModStat("Belts", "+#% to Cold Resistance", 50.0),
                ModStat("Belts", "+#% to Lightning Resistance", 50.0),
                ModStat("Belts", "+# to Strength", 35.0),
                # Rings
                ModStat("Rings", "+# to maximum Life", 82.0),
                ModStat("Rings", "+# to maximum Mana", 55.0),
                ModStat("Rings", "+#% to Chaos Resistance", 48.0),
                ModStat("Rings", "+#% to all Elemental Resistances", 45.0),
                ModStat("Rings", "#% increased Rarity of Items found", 42.0),
                ModStat("Rings", "Adds # to # Physical Damage to Attacks", 38.0),
                ModStat("Rings", "#% increased Cast Speed", 32.0),
                # Amulets
                ModStat("Amulets", "+# to Level of all Spell Skills", 52.0),
                ModStat("Amulets", "+# to Level of all Projectile Skills", 48.0),
                ModStat("Amulets", "+# to Spirit", 60.0),
                ModStat("Amulets", "+# to maximum Life", 72.0),
                ModStat("Amulets", "+# to maximum Energy Shield", 55.0),
                ModStat("Amulets", "#% increased Rarity of Items found", 44.0),
                # Wands
                ModStat("Wands", "+# to Level of all Spell Skills", 68.0),
                ModStat("Wands", "#% increased Spell Damage", 75.0),
                ModStat("Wands", "#% increased Cast Speed", 62.0),
                ModStat("Wands", "#% increased Critical Hit Chance for Spells", 46.0),
                ModStat("Wands", "Gain #% of Damage as Extra Lightning Damage", 42.0),
                # Bows
                ModStat("Bows", "#% increased Physical Damage", 78.0),
                ModStat("Bows", "Adds # to # Physical Damage", 72.0),
                ModStat("Bows", "#% increased Attack Speed", 65.0),
                ModStat("Bows", "+# to Level of all Projectile Skills", 50.0),
                ModStat("Bows", "+#% to Critical Hit Chance", 44.0),
                # Body Armours
                ModStat("Body Armours", "+# to maximum Life", 84.0),
                ModStat("Body Armours", "+# to maximum Energy Shield", 58.0),
                ModStat("Body Armours", "+# to Spirit", 52.0),
                ModStat("Body Armours", "+#% to Chaos Resistance", 45.0),
                ModStat("Body Armours", "+#% to Fire Resistance", 42.0),
                # Helmets
                ModStat("Helmets", "+# to maximum Life", 80.0),
                ModStat("Helmets", "+# to maximum Energy Shield", 55.0),
                ModStat("Helmets", "#% increased Rarity of Items found", 48.0),
                ModStat("Helmets", "+#% to Chaos Resistance", 42.0),
                ModStat("Helmets", "+# to Level of all Minion Skills", 35.0),
                # Gloves
                ModStat("Gloves", "+# to maximum Life", 82.0),
                ModStat("Gloves", "#% increased Attack Speed", 54.0),
                ModStat("Gloves", "Adds # to # Physical Damage to Attacks", 46.0),
                ModStat("Gloves", "+#% to Chaos Resistance", 44.0),
                ModStat("Gloves", "#% increased Rarity of Items found", 38.0),
            ],
            cooccurrence=[
                # Boots (existing)
                Cooccurrence("Boots", "#% increased Movement Speed", "+# to maximum Life", 82.0),
                Cooccurrence("Boots", "#% increased Movement Speed", "+#% to Fire Resistance", 40.0),
                Cooccurrence("Boots", "+#% to Fire Resistance", "+#% to Cold Resistance", 30.0),
                # Jewels
                Cooccurrence("Jewels", "#% increased Critical Hit Chance for Spells", "#% increased Critical Spell Damage Bonus", 58.0),
                Cooccurrence("Jewels", "#% increased Spell Damage", "#% increased Critical Hit Chance for Spells", 44.0),
                Cooccurrence("Jewels", "#% increased maximum Energy Shield", "#% increased Critical Hit Chance for Spells", 36.0),
                # Belts
                Cooccurrence("Belts", "+# to maximum Life", "+# to maximum Mana", 48.0),
                Cooccurrence("Belts", "+#% to Cold Resistance", "+#% to Lightning Resistance", 42.0),
                # Rings
                Cooccurrence("Rings", "+# to maximum Life", "+#% to Chaos Resistance", 46.0),
                Cooccurrence("Rings", "+# to maximum Mana", "#% increased Cast Speed", 34.0),
                # Amulets
                Cooccurrence("Amulets", "+# to Level of all Spell Skills", "+# to Spirit", 52.0),
                Cooccurrence("Amulets", "+# to Spirit", "+# to maximum Energy Shield", 44.0),
                # Wands
                Cooccurrence("Wands", "+# to Level of all Spell Skills", "#% increased Spell Damage", 64.0),
                Cooccurrence("Wands", "#% increased Spell Damage", "#% increased Cast Speed", 55.0),
                # Bows
                Cooccurrence("Bows", "#% increased Physical Damage", "Adds # to # Physical Damage", 70.0),
                Cooccurrence("Bows", "#% increased Physical Damage", "#% increased Attack Speed", 58.0),
                # Body Armours
                Cooccurrence("Body Armours", "+# to maximum Life", "+# to Spirit", 48.0),
                Cooccurrence("Body Armours", "+# to maximum Energy Shield", "+# to Spirit", 46.0),
                # Helmets
                Cooccurrence("Helmets", "+# to maximum Life", "#% increased Rarity of Items found", 42.0),
                # Gloves
                Cooccurrence("Gloves", "+# to maximum Life", "#% increased Attack Speed", 50.0),
            ],
        )

    def seed_initial_history(self, db: Database) -> None:
        if db.get_latest_snapshot_id() is not None:
            return

        past_time = (datetime.now(UTC) - timedelta(hours=7)).isoformat()
        
        past_snap = MetaSnapshot(
            source="MockMetaProvider_Historical",
            created_at=past_time,
            mod_stats=[
                ModStat("Boots", "#% increased Movement Speed", 90.0),
                ModStat("Boots", "+# to maximum Life", 85.0),
                ModStat("Boots", "+#% to Fire Resistance", 10.0), # Hype triggers here
                ModStat("Boots", "+#% to Cold Resistance", 44.0),
                ModStat("Boots", "+# to maximum Energy Shield", 15.0),
            ],
            cooccurrence=[
                Cooccurrence("Boots", "#% increased Movement Speed", "+# to maximum Life", 75.0),
            ],
        )
        db.insert_snapshot(past_snap)
        db.insert_snapshot(self.fetch_snapshot())
        logger.info("Seeded initial mock history.")


class JsonEndpointMetaProvider(MetaProvider):
    def __init__(self, endpoint_url: str | None = META_ENDPOINT_URL) -> None:
        if not endpoint_url:
            raise ValueError("No endpoint_url provided for JsonEndpointMetaProvider.")
        self.endpoint_url = endpoint_url

    def fetch_snapshot(self) -> MetaSnapshot:
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(self.endpoint_url)
                resp.raise_for_status()
                data = resp.json()

            return MetaSnapshot(
                source=data.get("source", "JsonEndpoint"),
                created_at=datetime.now(UTC).isoformat(),
                mod_stats=[ModStat(**m) for m in data.get("mod_stats", [])],
                cooccurrence=[Cooccurrence(**c) for c in data.get("mod_cooccurrence", [])],
            )
        except Exception as e:
            logger.warning(f"Live meta fetch failed ({e}); falling back to MockMetaProvider.")
            return MockMetaProvider().fetch_snapshot()


def get_meta_provider() -> MetaProvider:
    if META_ENDPOINT_URL:
        return JsonEndpointMetaProvider()
    return MockMetaProvider()