from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import httpx

from config import DATA_DIR

logger = logging.getLogger(__name__)

_GROUP_LABEL_TO_CLASS: dict[str, str] = {
    "armour": "Body Armours",
    "weapons": "Weapons",
    "jewels": "Jewels",
    "flasks": "Flasks",
    "maps": "Waystones",
    "sanctum": "Relics",
}


class TradeCatalog:
    """Fetches and caches official GGG Trade 2 static data with a 24h TTL."""

    def _infer_item_class_from_id(self, item_id: str) -> str:
        i = item_id.lower()
        
        # Jewellery & Accessories
        if "ring" in i or "loop" in i or "signet" in i: return "Rings"
        if "amulet" in i or "talisman" in i or "stellar" in i: return "Amulets"
        if "belt" in i or "sash" in i: return "Belts"
        if "jewel" in i or "diamond" in i or "emerald" in i: return "Jewels"
        
        # Armour
        if "boots" in i or "shoes" in i or "greaves" in i: return "Boots"
        if "body" in i or "chest" in i or "robe" in i or "vest" in i or "ward" in i: return "Body Armours"
        if "helmet" in i or "hood" in i or "helm" in i: return "Helmets"
        if "glove" in i or "gauntlet" in i: return "Gloves"
        if "shield" in i: return "Shields"
        
        # Weapons
        if "claw" in i: return "Claws"
        if "dagger" in i: return "Daggers"
        if "wand" in i: return "Wands"
        if "bow" in i: return "Bows"
        if "staff" in i: return "Staves"
        if "sword" in i: return "One Hand Swords" if "onehand" in i else "Two Hand Swords"
        if "axe" in i: return "One Hand Axes" if "onehand" in i else "Two Hand Axes"
        if "mace" in i: return "One Hand Maces" if "onehand" in i else "Two Hand Maces"
        if "sceptre" in i: return "Sceptres"
        if "spear" in i: return "Spears"
        if "quiver" in i: return "Quivers"
        
        return "Unknown"

    def __init__(self) -> None:
        self.cache_dir = DATA_DIR / "catalog"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.items_file = self.cache_dir / "items.json"
        self.stats_file = self.cache_dir / "stats.json"

        # Fast lookup indexes
        self._base_to_class: dict[str, str] = {}
        self._mod_to_stat_id: dict[str, str] = {}

        self._fetch_and_cache()
        self._build_indexes()

    def _fetch_and_cache(self) -> None:
        self._download_if_stale(
            "https://www.pathofexile.com/api/trade2/data/items",
            self.items_file,
        )
        self._download_if_stale(
            "https://www.pathofexile.com/api/trade2/data/stats",
            self.stats_file,
        )

    def _download_if_stale(self, url: str, path: Path) -> None:
        # 86400 seconds = 24 hours
        if path.exists() and (time.time() - path.stat().st_mtime) < 86400:
            return

        logger.info(f"Syncing GGG Trade API data: {url} ...")
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) poe2_evaluator/1.0"}

        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(url, headers=headers)
                resp.raise_for_status()
                path.write_text(resp.text, encoding="utf-8")
                logger.info(f"Successfully cached {path.name}")
        except Exception as e:
            logger.error(f"Failed to download {url}: {e}")
            if not path.exists():
                path.write_text('{"result": []}', encoding="utf-8")

    @staticmethod
    def _iter_entries(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        """Yields (group_label, entry_dict) for nested or flat Trade 2 JSONs."""
        rows: list[tuple[str, dict[str, Any]]] = []
        for group in data.get("result", []):
            if not isinstance(group, dict):
                continue
            group_label = str(group.get("label", "")).strip()
            entries = group.get("entries")
            if isinstance(entries, list):
                for item in entries:
                    if isinstance(item, dict):
                        rows.append((group_label, item))
            else:
                rows.append((group_label, group))
        return rows

    def _build_indexes(self) -> None:
        # 1. Map Base Type -> Item Class
        try:
            if self.items_file.exists():
                data = json.loads(self.items_file.read_text(encoding="utf-8"))
                for group_label, entry in self._iter_entries(data):
                    base_type = str(entry.get("type", "")).strip().lower()
                    if not base_type:
                        continue

                    item_class = str(entry.get("item_class", "")).strip()
                    if not item_class:
                        item_class = self._map_group_and_base(group_label, base_type)

                    if item_class and item_class != "Unknown":
                        self._base_to_class[base_type] = item_class
        except Exception as e:
            logger.error(f"Failed to parse items cache: {e}")

        # 2. Map Normalized Mod -> Official GGG Stat ID
        try:
            if self.stats_file.exists():
                data = json.loads(self.stats_file.read_text(encoding="utf-8"))
                for _, entry in self._iter_entries(data):
                    raw_text = str(entry.get("text", "")).strip().lower()
                    stat_id = str(entry.get("id", "")).strip()
                    if not raw_text or not stat_id:
                        continue

                    # Store exact text and first-line normalized variant
                    first_line = raw_text.splitlines()[0].strip()
                    self._mod_to_stat_id.setdefault(raw_text, stat_id)
                    self._mod_to_stat_id.setdefault(first_line, stat_id)
        except Exception as e:
            logger.error(f"Failed to parse stats cache: {e}")

    @staticmethod
    def _map_group_and_base(group_label: str, base_type: str) -> str:
        gl = group_label.lower()
        if gl == "accessories":
            if "ring" in base_type:
                return "Rings"
            if "amulet" in base_type:
                return "Amulets"
            if "belt" in base_type or "sash" in base_type:
                return "Belts"
            return "Accessories"
        if gl == "flasks":
            return "Charms" if "charm" in base_type else "Flasks"
        return _GROUP_LABEL_TO_CLASS.get(gl, "Unknown")

    def get_item_class_by_base(self, base_type: str) -> str | None:
        if not base_type:
            return None
        b = base_type.strip().lower()
        if b in self._base_to_class:
            return self._base_to_class[b]
        for k, v in self._base_to_class.items():
            if k and (k in b or b in k):
                return v
        return None

    def get_stat_id_by_mod(self, mod_text: str) -> str | None:
        if not mod_text:
            return None
        key = mod_text.strip().lower()
        if key in self._mod_to_stat_id:
            return self._mod_to_stat_id[key]
        # Fallback: strip leading '+ ' or '#' sign differences
        stripped = re.sub(r"^[+#]+\s*", "", key)
        for k, stat_id in self._mod_to_stat_id.items():
            if re.sub(r"^[+#]+\s*", "", k) == stripped:
                return stat_id
        return None