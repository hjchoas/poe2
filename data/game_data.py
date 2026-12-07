from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from config import DATA_DIR

logger = logging.getLogger(__name__)


class GameDataRegistry:
    """Loads and indexes static PoE 2 game data (Uniques, Tags, Skill Tags, Socketables)."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir: Path = Path(data_dir) if data_dir is not None else Path(DATA_DIR)
        self.uniques_by_id: dict[str, dict[str, Any]] = {}
        self.uniques_by_name: dict[str, dict[str, Any]] = {}
        self.item_tags: set[str] = set()
        self.skill_tags: set[str] = set()
        self.socketables_by_id: dict[str, dict[str, Any]] = {}
        self.socketables_by_name: dict[str, dict[str, Any]] = {}
        self.base_types_by_name: dict[str, dict[str, Any]] = {}
        self.mod_pools: dict[str, Any] = {}
        self.currencies: dict[str, Any] = {}
        self._load_all()

    @staticmethod
    def _extract_json_blocks(raw_text: str) -> list[Any]:
        """Extract one or more top-level JSON values from raw text, tolerating trailing truncation."""
        decoder = json.JSONDecoder()
        blocks: list[Any] = []
        idx = 0
        length = len(raw_text)

        while idx < length:
            while idx < length and raw_text[idx].isspace():
                idx += 1
            if idx >= length:
                break
            try:
                obj, next_idx = decoder.raw_decode(raw_text, idx)
                blocks.append(obj)
                idx = next_idx
            except json.JSONDecodeError:
                logger.warning(f"Stopped parsing static data at char {idx} due to malformed/truncated JSON.")
                break

        return blocks

    def _index_blocks(self, blocks: list[Any]) -> None:
        """Index the four data blocks found in new 1.txt / poe2_static_data.json."""
        # If already normalized into a single dict payload
        if len(blocks) == 1 and isinstance(blocks[0], dict) and "uniques" in blocks[0]:
            payload = blocks[0]
            for uid, udata in (payload.get("uniques") or {}).items():
                if isinstance(udata, dict):
                    self._register_unique(str(uid), udata)
            for t in payload.get("item_tags") or []:
                if isinstance(t, str) and t.strip():
                    self.item_tags.add(t.strip())
            for t in payload.get("skill_tags") or []:
                if isinstance(t, str) and t.strip():
                    self.skill_tags.add(t.strip())
            for sid, sdata in (payload.get("socketables") or {}).items():
                if isinstance(sdata, dict):
                    self._register_socketable(str(sid), sdata)
            for bname, bdata in (payload.get("bases") or {}).items():
                if isinstance(bname, str) and isinstance(bdata, dict):
                    self.base_types_by_name[bname.strip().lower()] = bdata
            self.mod_pools = payload.get("mods") or {}
            self.currencies = payload.get("currencies") or {}
            return

        # Block 0: Unique Items Dictionary ({id_str: {...}})
        if len(blocks) >= 1 and isinstance(blocks[0], dict):
            for uid, udata in blocks[0].items():
                if isinstance(udata, dict):
                    self._register_unique(str(uid), udata)

        # Block 1: Item / World / Mod Tags List ([...])
        if len(blocks) >= 2 and isinstance(blocks[1], list):
            for tag in blocks[1]:
                if isinstance(tag, str) and tag.strip():
                    self.item_tags.add(tag.strip())

        # Block 2: Skill Tags List ([...])
        if len(blocks) >= 3 and isinstance(blocks[2], list):
            for tag in blocks[2]:
                if isinstance(tag, str) and tag.strip():
                    self.skill_tags.add(tag.strip())

        # Block 3: Socketables / Soul Cores / Runes / Idols Dictionary ({metadata_path: {...}})
        if len(blocks) >= 4 and isinstance(blocks[3], dict):
            for sid, sdata in blocks[3].items():
                if isinstance(sdata, dict):
                    self._register_socketable(str(sid), sdata)

    def _register_unique(self, uid: str, udata: dict[str, Any]) -> None:
        record = {"id": udata.get("id", uid), **udata}
        self.uniques_by_id[str(uid)] = record

        for field_name in ("name", "renamed_version"):
            val = udata.get(field_name)
            if isinstance(val, str) and val.strip():
                key = val.strip().lower()
                self.uniques_by_name.setdefault(key, record)

    def _register_socketable(self, sid: str, sdata: dict[str, Any]) -> None:
        # Skip clearly truncated entries missing core fields
        if "type_name" not in sdata and "categories" not in sdata:
            return
        record = {"metadata_id": sid, **sdata}
        self.socketables_by_id[sid] = record

        tname = sdata.get("type_name")
        if isinstance(tname, str) and tname.strip():
            self.socketables_by_name.setdefault(tname.strip().lower(), record)

    def _candidate_paths(self) -> list[Path]:
        repo_data_dir = Path(__file__).resolve().parent
        candidates: list[Path] = []
        for folder in (self.data_dir, repo_data_dir, Path("data")):
            for fname in ("new 1.txt", "poe2_static_data.json"):
                p = folder / fname
                if p not in candidates:
                    candidates.append(p)
        return candidates

    def _load_all(self) -> None:
        for path in self._candidate_paths():
            if path.exists() and path.is_file():
                try:
                    raw = path.read_text(encoding="utf-8")
                    blocks = self._extract_json_blocks(raw)
                    if blocks:
                        self._index_blocks(blocks)
                        logger.info(
                            f"Loaded static PoE 2 data from {path}: "
                            f"{len(self.uniques_by_id)} uniques, {len(self.item_tags)} item tags, "
                            f"{len(self.skill_tags)} skill tags, {len(self.socketables_by_id)} socketables."
                        )
                        return
                except Exception as e:
                    logger.error(f"Failed loading static data from {path}: {e}")

        logger.warning("No static PoE 2 game data file (new 1.txt or poe2_static_data.json) found.")

    def lookup_unique(self, item_name: str) -> dict[str, Any] | None:
        if not item_name:
            return None
        return self.uniques_by_name.get(item_name.strip().lower())

    def lookup_socketable(self, name_or_id: str) -> dict[str, Any] | None:
        if not name_or_id:
            return None
        key = name_or_id.strip()
        if key in self.socketables_by_id:
            return self.socketables_by_id[key]
        return self.socketables_by_name.get(key.lower())

    def lookup_base(self, base_type: str) -> dict[str, Any] | None:
        if not base_type:
            return None
        return self.base_types_by_name.get(base_type.strip().lower())

    def is_endgame_base(self, base_type: str, min_drop_level: int = 75) -> bool:
        base = self.lookup_base(base_type)
        if not base:
            return False
        return base.get("drop_level", 0) >= min_drop_level
    
    def has_item_tag(self, tag: str) -> bool:
        return bool(tag and tag.strip().lower() in {t.lower() for t in self.item_tags})

    def has_skill_tag(self, tag: str) -> bool:
        return bool(tag and tag.strip().lower() in {t.lower() for t in self.skill_tags})

    def find_skill_tags_in_text(self, text: str) -> list[str]:
        if not text or not self.skill_tags:
            return []
        lowered = text.lower()
        return sorted(t for t in self.skill_tags if len(t) > 2 and t.lower() in lowered)

    def find_socketable_for_item(self, name: str = "", base_type: str = "") -> dict[str, Any] | None:
        for candidate in (name, base_type):
            if candidate:
                found = self.lookup_socketable(candidate)
                if found:
                    return found
        return None