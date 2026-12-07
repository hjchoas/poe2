from __future__ import annotations

import re


def classify_mod(normalized_mod: str) -> set[str]:
    tags: set[str] = set()
    m = re.sub(r"\s+", " ", normalized_mod.lower()).strip()

    if "notable passives in radius" in m:
        tags.add("RADIUS_JEWEL")
        m = (
            m.replace("notable passives in radius also grant", "")
            .replace("notable passives in radius", "")
            .strip()
        )

    # --- Ultra High-Value ---
    if "suffix modifier allowed" in m or "additional suffix" in m:
        tags.add("EXTRA_SUFFIX")
    if "prefix modifier allowed" in m or "additional prefix" in m:
        tags.add("EXTRA_PREFIX")
    if "remnants can be collected" in m or "remnant" in m:
        tags.add("REMNANTS")
    if "level of all projectile skills" in m or "projectile skill gems" in m:
        tags.add("PROJECTILE_SKILLS")
    if "effect of suffixes" in m:
        tags.add("SUFFIX_EFFECT")
        tags.add("SUPPORT_EFFECT")
    if "effect of socketed" in m:
        tags.add("SOCKET_EFFECT")
    if "additional skill slot" in m:
        tags.add("SKILL_SLOT")

    # --- Core Utility ---
    if "movement speed" in m:
        tags.add("MOVEMENT_SPEED")
    if "spirit" in m:
        tags.add("SPIRIT")
    if "level of all" in m or "level of" in m or "skill gems" in m:
        tags.add("GEM_LEVEL_ALL")
    if "rarity of items" in m or "item rarity" in m or "rarity" in m:
        tags.add("ITEM_RARITY")
    if "projectile speed" in m:
        tags.add("PROJECTILE_SPEED")
    if "projectile damage" in m:
        tags.add("PROJECTILE_DAMAGE")
    if "cooldown recovery" in m or "cooldown" in m:
        tags.add("COOLDOWN_RECOVERY")

    # --- Defences / Resources ---
    if "maximum life" in m or "life regen" in m or "life per" in m or ("life" in m and "leech" in m):
        tags.add("LIFE")
    if (
        "maximum mana" in m
        or "mana regen" in m
        or "total maximum mana" in m
        or ("recover" in m and "mana" in m)
    ):
        tags.add("MANA")
    if "mana cost efficiency" in m or "mana cost" in m or "mana efficiency" in m:
        tags.add("MANA_EFFICIENCY")
    if "mana regeneration" in m or "mana regen" in m:
        tags.add("MANA_REGEN")

    if "leech" in m:
        tags.add("LEECH")
        if "life" in m:
            tags.add("LIFE")
        if "mana" in m:
            tags.add("MANA")
            tags.add("MANA_LEECH")

    if "energy shield" in m:
        tags.add("ENERGY_SHIELD")
    if "armour" in m or "armor" in m:
        tags.add("ARMOUR")
    if "evasion" in m:
        tags.add("EVASION")
    if "resistance" in m:
        if "chaos" in m:
            tags.add("RESISTANCE_CHAOS")
        else:
            tags.add("RESISTANCE_ELE")
    if "block" in m:
        tags.add("BLOCK")

    # --- Offense (Attack) ---
    if "physical damage" in m and ("adds #" in m or "# to #" in m):
        tags.add("PHYS_FLAT_LOCAL")
    if "physical damage" in m and ("increased" in m or "more" in m):
        tags.add("PHYS_PCT_LOCAL")
    if "attack damage" in m and ("increased" in m or "more" in m):
        tags.add("PHYS_PCT_LOCAL")
    if any(el in m for el in ("fire", "cold", "lightning")) and ("adds #" in m or "# to #" in m) and "damage" in m:
        tags.add("ELE_FLAT_ATTACK")
    if "attack speed" in m:
        tags.add("ATTACK_SPEED")
    if "accuracy" in m:
        tags.add("ACCURACY")

    # --- Offense (Spell) ---
    if "spell damage" in m:
        tags.add("SPELL_DAMAGE")
    if "elemental damage" in m and ("increased" in m or "more" in m):
        tags.add("ELE_DAMAGE_PCT")
    if "cast speed" in m:
        tags.add("CAST_SPEED")
    if ("gain #" in m or "gain #% of" in m) and "as extra" in m:
        tags.add("GAIN_EXTRA_ELE")

    # --- Universal / Crit ---
    if "critical hit chance" in m or "crit chance" in m or "critical strike chance" in m:
        tags.add("CRIT_CHANCE")
    if "critical damage" in m or "crit damage" in m or "critical strike damage" in m or "critical bonus" in m:
        tags.add("CRIT_DAMAGE")
    if "critical hit chance for spells" in m or "critical spell chance" in m or "spell critical chance" in m:
        tags.add("SPELL_CRIT_CHANCE")
    if "critical spell damage" in m or "spell critical damage" in m:
        tags.add("CRIT_SPELL_DAMAGE")
    if "strength" in m:
        tags.add("ATTRIBUTE_STR")
    if "dexterity" in m:
        tags.add("ATTRIBUTE_DEX")
    if "intelligence" in m:
        tags.add("ATTRIBUTE_INT")
    if "all attributes" in m:
        tags.add("ALL_ATTRIBUTES")

    # --- Skill / Mechanic Specific ---
    if "grenade" in m:
        tags.add("GRENADE_SKILLS")
    if "cannot load or fire ammunition" in m:
        tags.add("CANT_USE_AMMO")
    if "level of all melee skills" in m or "melee skill gems" in m:
        tags.add("MELEE_GEM_LEVEL")
    if "level of all warcry skill gems" in m or "warcry skill gems" in m:
        tags.add("WARCRY_GEM_LEVEL")
    if "enemies to explode on critical kill" in m or "explode on kill" in m:
        tags.add("PHYS_EXPLODE")
    if "warcry" in m:
        tags.add("WARCRY_SKILLS")
    if "totem" in m:
        tags.add("TOTEM_SKILLS")

    return tags