from __future__ import annotations

import json
import logging
from pathlib import Path

from config import JACKPOT_MIN_ILVL, META_BIS_COOCCURRENCE_THRESHOLD, resource_path
from core.mod_classifier import classify_mod
from core.trend_engine import get_trending_mods
from data.database import Database
from data.trade_catalog import TradeCatalog
from models.item import EvaluationResult, ParsedItem

logger = logging.getLogger(__name__)

_RULES_PATH = resource_path("data/baseline_rules.json")

def _load_rules() -> dict:
    try:
        with open(_RULES_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load baseline rules: {e}")
        return {"class_mapping": {}, "archetypes": {"DEFAULT": {}}}

RULES = _load_rules()

def evaluate_item(item: ParsedItem, db: Database, catalog: TradeCatalog | None = None) -> EvaluationResult:
    result = EvaluationResult(
        verdict="TRASH", verdict_emoji="🗑️", score=0.0,
        open_prefixes=item.open_prefixes, open_suffixes=item.open_suffixes
    )
    if item.ui_hint:
        result.reasoning.append(item.ui_hint)

    # ------------------------------------------------------------------ #
    # 0. UNIQUE ITEM BYPASS
    # ------------------------------------------------------------------ #
    if item.rarity == "Unique":
        result.verdict = "⭐ UNIQUE ITEM"
        result.verdict_emoji = "🌟"
        
        price_data = db.get_price(item.name)
        if price_data:
            price, currency = price_data
            result.score = 100.0
            result.reasoning.append(f"poe.ninja Base Price: {price:.1f} {currency}")
            result.badges.append("💵 PRICE CHECKED")
        else:
            result.score = 50.0
            result.reasoning.append("Price not found in poe.ninja cache.")
            
        result.reasoning.append("WARNING: poe.ninja shows average base price. High-roll variants (like specific implicits or high ES) are worth much more. Check Trade site.")
        return result

    # ------------------------------------------------------------------ #
    # 0.5. RARITY & ILVL SANITY CHECKS (With Leveling Exception)
    # ------------------------------------------------------------------ #
    is_low_level = item.item_level is not None and item.item_level < 65
    is_magic_normal = item.rarity in ("Normal", "Magic")

    if is_low_level or is_magic_normal:
        item_tags = set()
        for m in item.modifiers:
            item_tags.update(classify_mod(m.normalized_text))
            
        # High-value leveling mods that are valuable even at low levels
        valuable_leveling_tags = {"MOVEMENT_SPEED", "GEM_LEVEL_ALL", "MINION_STATS", "SPELL_DAMAGE", "ATTACK_SPEED"}
        
        if item_tags.intersection(valuable_leveling_tags):
            result.verdict = "🏃 LEVELING ITEM"
            result.verdict_emoji = "🏃"
            result.score = 40.0
            matched = ", ".join(item_tags.intersection(valuable_leveling_tags))
            result.reasoning.append(f"Low iLvl/Magic, but has high-value leveling mods ({matched}).")
            result.reasoning.append(f"Score: {result.score}/100")
            return result
        else:
            result.verdict = "TRASH"
            result.verdict_emoji = "🗑️"
            result.score = 0.0
            result.reasoning.append(f"{item.rarity} / iLvl {item.item_level} without leveling mods is vendor trash.")
            return result

    # ------------------------------------------------------------------ #
    # 1. Determine Item Class & Archetype
    # ------------------------------------------------------------------ #
    item_class = item.item_class
    if (not item_class or item_class == "Unknown") and catalog:
        inferred_class = catalog.get_item_class_by_base(item.base_type)
        if inferred_class:
            item_class = inferred_class
            item.item_class = inferred_class

    class_mapping = RULES.get("class_mapping", {})
    archetype_key = class_mapping.get(item_class, "DEFAULT")
    archetype = RULES.get("archetypes", {}).get(archetype_key, RULES["archetypes"]["DEFAULT"])

    # ------------------------------------------------------------------ #
    # 2. Extract Tags from Mods
    # ------------------------------------------------------------------ #
    item_tags: set[str] = set()
    explicit_mods = [m for m in item.modifiers if m.is_explicit]
    
    for mod in explicit_mods:
        tags = classify_mod(mod.normalized_text)
        item_tags.update(tags)

    # ------------------------------------------------------------------ #
    # 3. Check Anti-Synergies & Mandatory Tags
    # ------------------------------------------------------------------ #
    for pair in archetype.get("anti_synergies", []):
        if pair[0] in item_tags and pair[1] in item_tags:
            result.anti_synergies.append(f"{pair[0]} + {pair[1]}")
            result.reasoning.append(f"Anti-synergy detected: {pair[0]} + {pair[1]}")

    missing_mandatory = False
    for req_tag in archetype.get("mandatory_tags", []):
        if req_tag not in item_tags:
            missing_mandatory = True
            result.reasoning.append(f"Missing mandatory modifier: {req_tag}")

    # ------------------------------------------------------------------ #
    # 4. Score Synergies
    # ------------------------------------------------------------------ #
    synergy_groups = archetype.get("synergy_groups", [])
    valid_synergy_tags = set()
    for group in synergy_groups:
        valid_synergy_tags.update(group)

    synergistic_mods_count = 0
    high_tier_synergistic_count = 0

    for mod in explicit_mods:
        mod_tags = classify_mod(mod.normalized_text)
        if any(t in valid_synergy_tags for t in mod_tags):
            synergistic_mods_count += 1
            if mod.tier is not None and mod.tier <= 3:
                high_tier_synergistic_count += 1

    # ------------------------------------------------------------------ #
    # 5. Layer 2: Meta / Dynamic (SQLite)
    # ------------------------------------------------------------------ #
    snapshot_id = db.get_latest_snapshot_id()
    meta_matches: list[str] = []
    trending_mods: list[str] = []

    if snapshot_id and item_class:
        trending_mods = get_trending_mods(db, item_class)
        cooccs = db.get_cooccurrences(snapshot_id, item_class)
        normalized_texts = [m.normalized_text for m in explicit_mods]
        
        for c in cooccs:
            if c.cooccurrence_pct >= META_BIS_COOCCURRENCE_THRESHOLD:
                if c.mod_a in normalized_texts and c.mod_b in normalized_texts:
                    meta_matches.append(f"BiS Pair: {c.mod_a} + {c.mod_b}")

    if meta_matches:
        result.badges.append("🔥 META BiS MATCH")
    if any(t in trending_mods for t in [m.normalized_text for m in explicit_mods]):
        result.badges.append("🚀 TRENDING / HYPE")

    # ------------------------------------------------------------------ #
    # 6. Verdict Decision Matrix & Scoring
    # ------------------------------------------------------------------ #
    has_anti = len(result.anti_synergies) > 0
    is_trash = has_anti or missing_mandatory or synergistic_mods_count < 3

    min_ilvl = archetype.get("min_ilvl", JACKPOT_MIN_ILVL)
    is_jackpot_base = (item.item_level is not None and item.item_level >= min_ilvl)

    if is_trash:
        if is_jackpot_base and not has_anti:
            result.verdict = "JACKPOT BASE"
            result.verdict_emoji = "💎"
            result.score = 45.0
            result.reasoning.append(f"Score: {result.score}/100 | iLvl {item.item_level} endgame base.")
        else:
            result.verdict = "TRASH"
            result.verdict_emoji = "🗑️"
            result.score = 10.0
            if synergistic_mods_count < 3 and not has_anti and not missing_mandatory:
                result.reasoning.append("Fewer than 3 relevant synergistic mods.")
            result.reasoning.append(f"Score: {result.score}/100")

    else:
        base_score = 20.0
        base_score += (synergistic_mods_count * 15) # <--- INCREASED from 12 to 15
        base_score += (high_tier_synergistic_count * 5)
        
        if is_jackpot_base: base_score += 10
        if meta_matches: base_score += 5
        if any(t in trending_mods for t in [m.normalized_text for m in explicit_mods]): base_score += 5
        
        # ULTRA HIGH-VALUE MULTIPLIERS
        if "SUFFIX_EFFECT" in item_tags or "SOCKET_EFFECT" in item_tags: base_score += 25.0
        if "COOLDOWN_RECOVERY" in item_tags: base_score += 15.0
        if "CRIT_SPELL_DAMAGE" in item_tags and "SPELL_CRIT_CHANCE" in item_tags: base_score += 15.0
        
        # TWICE CORRUPTED BONUS
        is_twice_corrupted = "Twice Corrupted" in [m.raw_text for m in item.modifiers]
        if is_twice_corrupted:
            base_score += 20.0
            result.badges.append("🌪️ TWICE CORRUPTED")
            
        if item.is_mirrored: 
            base_score += 25
            result.badges.append("🪞 MIRRORED")

        base_score = max(0.0, min(100.0, base_score))
        result.score = round(base_score, 1)

        if synergistic_mods_count >= 4 or item.is_mirrored:
            result.verdict = "SELL AS-IS"
            result.verdict_emoji = "💰"
            result.reasoning.append(f"{synergistic_mods_count} synergistic mods detected.")

    if is_jackpot_base and result.verdict == "TRASH" and not has_anti:
        result.verdict = "JACKPOT BASE"
        result.verdict_emoji = "💎"
        result.score = max(result.score, 45.0)
        result.reasoning.append(f"Score: {result.score}/100 | iLvl {item.item_level} base.")

    return result