from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING
from models.item import MOD_KIND_UNKNOWN, EvaluationResult, ParsedItem
from config import JACKPOT_MIN_ILVL, META_BIS_COOCCURRENCE_THRESHOLD, resource_path
from core.mod_classifier import classify_mod
from core.trend_engine import get_trending_mods
from data.database import Database
from data.trade_catalog import TradeCatalog
from models.item import EvaluationResult, ParsedItem

if TYPE_CHECKING:
    from data.game_data import GameDataRegistry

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

def _detect_mod_source(mod) -> str:
    raw_lower = (mod.raw_text or "").lower()
    kind_lower = (mod.kind or "").lower()
    if "(fractured)" in raw_lower or "fractured" in kind_lower:
        return "fractured"
    if "(desecrated)" in raw_lower or "desecrated" in kind_lower:
        return "desecrated"
    if "(crafted)" in raw_lower or "crafted" in kind_lower:
        return "crafted"
    if kind_lower == "rune" or "(rune)" in raw_lower:
        return "rune"
    if kind_lower == "enchant" or "(enchant)" in raw_lower:
        return "enchant"
    if kind_lower == "implicit" or "(implicit)" in raw_lower:
        return "implicit"
    return "explicit"


def _compute_stacked_synergy_bonus(item: ParsedItem, valid_synergy_tags: set[str]) -> tuple[float, list[str]]:
    """Reward items where a synergy tag is reinforced across multiple distinct mod layers."""
    tag_sources: dict[str, set[str]] = {}
    for mod in item.modifiers:
        src = _detect_mod_source(mod)
        for tag in classify_mod(mod.normalized_text):
            if tag in valid_synergy_tags:
                tag_sources.setdefault(tag, set()).add(src)

    bonus = 0.0
    notes: list[str] = []
    for tag, sources in sorted(tag_sources.items()):
        if len(sources) >= 2:
            layer_bonus = min(20.0, (len(sources) - 1) * 7.5)
            bonus += layer_bonus
            notes.append(f"Stacked {tag} across {len(sources)} layers ({', '.join(sorted(sources))})")
    return bonus, notes

def evaluate_item(
    item: ParsedItem,
    db: Database,
    catalog: TradeCatalog | None = None,
    registry: GameDataRegistry | None = None,
) -> EvaluationResult:
    result = EvaluationResult(
        verdict="TRASH",
        verdict_emoji="🗑️",
        score=0.0,
        open_prefixes=item.open_prefixes,
        open_suffixes=item.open_suffixes,
    )
    if item.ui_hint:
        result.reasoning.append(item.ui_hint)

    # 0. UNIQUE ITEM BYPASS
    if item.rarity == "Unique":
        result.verdict = "⭐ UNIQUE ITEM"
        result.verdict_emoji = "🌟"
        if registry is not None:
            unique_info = registry.lookup_unique(item.name)
            if unique_info:
                if unique_info.get("id") is not None:
                    result.badges.append(f"🆔 ID #{unique_info['id']}")
                if unique_info.get("renamed_version"):
                    result.reasoning.append(f"Renamed / Alternate Variant: {unique_info['renamed_version']}")
                if unique_info.get("base_version"):
                    result.reasoning.append(f"Base Variant: {unique_info['base_version']}")
        price_data = db.get_price(item.name)
        if price_data:
            price, currency = price_data
            result.score = 100.0
            result.reasoning.append(f"poe.ninja Base Price: {price:.1f} {currency}")
            result.badges.append("💵 PRICE CHECKED")
        else:
            result.score = 50.0
            result.reasoning.append("Price not found in poe.ninja cache.")
        result.reasoning.append(
            "WARNING: poe.ninja shows average base price. High-roll variants are worth much more."
        )
        return result

    # 0.25. SOCKETABLE / RUNE / SOUL CORE CHECK
    if registry is not None:
        socketable = registry.find_socketable_for_item(item.name, item.base_type)
        if socketable:
            result.verdict = "🔮 SOCKETABLE"
            result.verdict_emoji = "🔮"
            result.score = 60.0
            categories = socketable.get("categories") or []
            if categories:
                result.badges.append(f"🧩 {', '.join(str(c) for c in categories)}")
            bonded = socketable.get("bonded_stat_text")
            if bonded:
                result.reasoning.append(f"Bonded Effect: {bonded}")
            price_data = db.get_price(item.name or item.base_type)
            if price_data:
                price, currency = price_data
                result.score = 85.0
                result.reasoning.append(f"poe.ninja Price: {price:.1f} {currency}")
                result.badges.append("💵 PRICE CHECKED")
            else:
                result.reasoning.append("Static PoE 2 socketable entry matched; no live price in cache.")
            return result

    # 0.5. RARITY & ILVL SANITY CHECKS
    is_magic_normal = item.rarity in ("Normal", "Magic")
    # Ignore the low-level check for Jewels, as Time-Lost Jewels drop at lower levels
    is_low_level = item.item_level is not None and item.item_level < 65 and "Jewel" not in item.item_class

    if is_low_level or is_magic_normal:
        item_tags: set[str] = set()
        for m in item.modifiers:
            item_tags.update(classify_mod(m.normalized_text))

        valuable_leveling_tags = {
            "MOVEMENT_SPEED",
            "GEM_LEVEL_ALL",
            "MINION_STATS",
            "SPELL_DAMAGE",
            "ATTACK_SPEED",
        }
        matched_tags = item_tags.intersection(valuable_leveling_tags)

        if matched_tags:
            result.verdict = "🏃 LEVELING ITEM"
            result.verdict_emoji = "🏃"
            result.score = 40.0
            matched = ", ".join(sorted(matched_tags))
            result.reasoning.append(f"Low iLvl/Magic, but has high-value leveling mods ({matched}).")
            result.reasoning.append(f"Score: {result.score}/100")
        else:
            result.verdict = "TRASH"
            result.verdict_emoji = "🗑️"
            result.score = 0.0
            result.reasoning.append(f"{item.rarity} / iLvl {item.item_level} without leveling mods is vendor trash.")
        return result

    # 1. Determine Item Class & Archetype
    item_class = item.item_class
    class_mapping = RULES.get("class_mapping", {})
    default_archetype = RULES.get("archetypes", {}).get("DEFAULT", {})
    archetype_key = "DEFAULT"

    if item.name in class_mapping:
        archetype_key = class_mapping[item.name]
    elif item_class in class_mapping:
        archetype_key = class_mapping[item_class]
    elif item.base_type in class_mapping:
        archetype_key = class_mapping[item.base_type]
    elif catalog:
        inferred_class = catalog.get_item_class_by_base(item.base_type)
        if inferred_class and inferred_class in class_mapping:
            archetype_key = class_mapping[inferred_class]

    archetype = RULES.get("archetypes", {}).get(archetype_key, default_archetype)

    # 2. Extract Tags from ALL Mods (including implicit/desecrated/fractured)
    item_tags = set()
    detected_skill_tags: set[str] = set()
    explicit_mods = [m for m in item.modifiers if m.is_explicit or (not item.detailed_mode and m.kind == MOD_KIND_UNKNOWN)]

    for mod in item.modifiers:
        item_tags.update(classify_mod(mod.normalized_text))
        text_lower = mod.normalized_text.lower()
        if "grenade" in text_lower:
            item_tags.add("GRENADE_SKILLS")
        if "cannot load or fire ammunition" in text_lower:
            item_tags.add("CANT_USE_AMMO")
        if registry is not None:
            detected_skill_tags.update(registry.find_skill_tags_in_text(mod.normalized_text))

    if detected_skill_tags:
        result.badges.append(f"🏷️ {', '.join(sorted(detected_skill_tags)[:3])}")

    # 3. Check Anti-Synergies & Mandatory Tags
    for pair in archetype.get("anti_synergies", []):
        if len(pair) >= 2 and pair[0] in item_tags and pair[1] in item_tags:
            result.anti_synergies.append(f"{pair[0]} + {pair[1]}")
            result.reasoning.append(f"Anti-synergy detected: {pair[0]} + {pair[1]}")

    missing_mandatory = False
    for req_tag in archetype.get("mandatory_tags", []):
        if req_tag not in item_tags:
            missing_mandatory = True
            result.reasoning.append(f"Missing mandatory modifier: {req_tag}")

    # 4. Score Synergies
    synergy_groups = archetype.get("synergy_groups", [])
    valid_synergy_tags = {tag for group in synergy_groups for tag in group}

    synergistic_mods_count = 0
    high_tier_synergistic_count = 0

    for mod in explicit_mods:
        mod_tags = classify_mod(mod.normalized_text)
        if any(t in valid_synergy_tags for t in mod_tags):
            synergistic_mods_count += 1
            if mod.tier is not None and mod.tier <= 3:
                high_tier_synergistic_count += 1

    # 5. Layer 2: Meta / Dynamic (SQLite)
    snapshot_id = db.get_latest_snapshot_id()
    meta_matches: list[str] = []
    trending_mods: list[str] = []

    if snapshot_id and item_class and item_class != "Unknown":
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

    # 6. Verdict Decision Matrix & Scoring
    has_anti = len(result.anti_synergies) > 0

    is_grenade_stat_stick = (
        "GRENADE_SKILLS" in item_tags
        and any("cannot load or fire ammunition" in m.raw_text.lower() for m in item.modifiers)
    )
    if is_grenade_stat_stick:
        has_anti = False
        synergistic_mods_count += 2
        result.badges.append("💣 GRENADE STAT-STICK")
        result.reasoning.append("Grenade Stat-Stick detected: Ignoring Ammo restriction.")

    is_trash = has_anti or missing_mandatory or synergistic_mods_count < 3

    min_ilvl = archetype.get("min_ilvl", JACKPOT_MIN_ILVL)
    is_registry_endgame_base = registry.is_endgame_base(item.base_type) if registry else False
    is_jackpot_base = (
        (item.item_level is not None and item.item_level >= min_ilvl)
        or is_registry_endgame_base
    )

    if is_trash:
        if is_jackpot_base and not has_anti:
            result.verdict = "JACKPOT BASE"
            result.verdict_emoji = "💎"
            result.score = 45.0
            result.reasoning.append(f"Score: {result.score}/100 | Endgame base (iLvl {item.item_level}).")
        else:
            result.verdict = "TRASH"
            result.verdict_emoji = "🗑️"
            result.score = 10.0
            if synergistic_mods_count < 3 and not has_anti and not missing_mandatory:
                result.reasoning.append(f"Fewer than 3 relevant synergistic mods (Found {synergistic_mods_count}).")
            result.reasoning.append(f"Score: {result.score}/100")
    else:
        base_score = 20.0
        base_score += synergistic_mods_count * 15
        base_score += high_tier_synergistic_count * 5

        stack_bonus, stack_notes = _compute_stacked_synergy_bonus(item, valid_synergy_tags)
        if stack_bonus > 0:
            base_score += stack_bonus
            result.badges.append("🧱 LAYERED STACK")
            result.reasoning.extend(stack_notes)

        if is_jackpot_base:
            base_score += 10
        if meta_matches:
            base_score += 5
        if any(t in trending_mods for t in [m.normalized_text for m in explicit_mods]):
            base_score += 5

        if "SUFFIX_EFFECT" in item_tags or "SOCKET_EFFECT" in item_tags or "SUPPORT_EFFECT" in item_tags:
            base_score += 25.0
        if "COOLDOWN_RECOVERY" in item_tags:
            base_score += 15.0
        if "CRIT_SPELL_DAMAGE" in item_tags and "SPELL_CRIT_CHANCE" in item_tags:
            base_score += 15.0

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
        else:
            can_craft = (
                not item.is_corrupted
                and not item.is_mirrored
                and high_tier_synergistic_count >= 1
                and item.detailed_mode
                and (item.open_prefixes or 0) + (item.open_suffixes or 0) > 0
            )

            if can_craft:
                result.verdict = "CRAFT / SLAM POTENTIAL"
                result.verdict_emoji = "🛠️"
                result.reasoning.append(f"{high_tier_synergistic_count} High-Tier synergies.")
                result.reasoning.append(f"Open affixes: {item.open_prefixes}P / {item.open_suffixes}S.")
            else:
                result.verdict = "SELL AS-IS"
                result.verdict_emoji = "💰"
                result.reasoning.append(f"{synergistic_mods_count} synergistic mods.")

        result.reasoning.append(f"Score: {result.score}/100")

    if is_jackpot_base and result.verdict == "TRASH" and not has_anti:
        result.verdict = "JACKPOT BASE"
        result.verdict_emoji = "💎"
        result.score = max(result.score, 45.0)
        result.reasoning.append(f"Score: {result.score}/100 | Endgame base (iLvl {item.item_level}).")

    return result