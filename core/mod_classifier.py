from __future__ import annotations

def classify_mod(normalized_mod: str) -> set[str]:
    tags = set()
    m = normalized_mod.lower()

    if "notable passives in radius" in m:
        tags.add("RADIUS_JEWEL")
        m = m.replace("notable passives in radius also grant", "").replace("notable passives in radius", "").strip()

    # --- Ultra High-Value ---
    if "suffix modifier allowed" in m: tags.add("EXTRA_SUFFIX")
    if "prefix modifier allowed" in m: tags.add("EXTRA_PREFIX")
    if "remnants can be collected" in m: tags.add("REMNANTS")
    if "level of all projectile skills" in m: tags.add("PROJECTILE_SKILLS")
    if "effect of suffixes" in m or "effect of socketed" in m: tags.add("SOCKET_EFFECT") 
    
    # --- Core Utility ---
    if "movement speed" in m: tags.add("MOVEMENT_SPEED") # Catches low life MS too
    if "spirit" in m: tags.add("SPIRIT")
    if "level of all" in m or "level of" in m: tags.add("GEM_LEVEL_ALL")
    if "rarity" in m: tags.add("ITEM_RARITY")
    if "projectile speed" in m: tags.add("PROJECTILE_SPEED")
    if "projectile damage" in m: tags.add("PROJECTILE_DAMAGE")
    if "cooldown recovery" in m: tags.add("COOLDOWN_RECOVERY") # <--- NEW

    # --- Defences / Resources ---
    if "maximum life" in m or "life regen" in m or "life leech" in m or "life per" in m: tags.add("LIFE")
    if "maximum mana" in m or "mana regen" in m or "mana leech" in m or "total maximum mana" in m or "recover" in m and "mana" in m: tags.add("MANA")
    if "mana cost efficiency" in m or "mana cost" in m: tags.add("MANA_EFFICIENCY")
    if "mana regeneration" in m: tags.add("MANA_REGEN")
    if "energy shield" in m: tags.add("ENERGY_SHIELD")
    if "armour" in m: tags.add("ARMOUR")
    if "evasion" in m: tags.add("EVASION")
    if "resistance" in m:
        if "chaos" in m: tags.add("RESISTANCE_CHAOS")
        else: tags.add("RESISTANCE_ELE")
    if "block" in m: tags.add("BLOCK")

    # --- Offense (Attack) ---
    if "adds # to # physical" in m: tags.add("PHYS_FLAT_LOCAL")
    if "increased physical damage" in m: tags.add("PHYS_PCT_LOCAL")
    if "adds # to # fire" in m or "adds # to # cold" in m or "adds # to # lightning" in m: tags.add("ELE_FLAT_ATTACK")
    if "attack speed" in m: tags.add("ATTACK_SPEED")
    if "accuracy" in m: tags.add("ACCURACY")

    # --- Offense (Spell) ---
    if "spell damage" in m: tags.add("SPELL_DAMAGE")
    if "elemental damage" in m: tags.add("ELE_DAMAGE_PCT")
    if "cast speed" in m: tags.add("CAST_SPEED")
    if "gain #% of" in m and "as extra" in m: tags.add("GAIN_EXTRA_ELE")

    # --- Universal / Crit ---
    if "critical hit chance" in m or "crit chance" in m: tags.add("CRIT_CHANCE")
    if "critical damage" in m or "crit damage" in m: tags.add("CRIT_DAMAGE")
    if "critical hit chance for spells" in m or "critical spell chance" in m: tags.add("SPELL_CRIT_CHANCE")
    if "critical spell damage" in m: tags.add("CRIT_SPELL_DAMAGE")
    if "strength" in m: tags.add("ATTRIBUTE_STR")
    if "dexterity" in m: tags.add("ATTRIBUTE_DEX")
    if "intelligence" in m: tags.add("ATTRIBUTE_INT")
    if "all attributes" in m: tags.add("ALL_ATTRIBUTES")

    return tags