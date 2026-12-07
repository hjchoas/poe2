from __future__ import annotations

import re
from typing import TYPE_CHECKING

from models.item import (
    MOD_KIND_ENCHANT,
    MOD_KIND_IMPLICIT,
    MOD_KIND_PREFIX,
    MOD_KIND_RUNE,
    MOD_KIND_SUFFIX,
    MOD_KIND_UNKNOWN,
    Modifier,
    ParsedItem,
)

if TYPE_CHECKING:
    from data.game_data import GameDataRegistry
    from data.trade_catalog import TradeCatalog

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
MAX_PREFIXES = 3
MAX_SUFFIXES = 3
UI_HINT_BASIC = "Use Ctrl+Alt+C for Tier & Open Affix analysis."

_REQUIRED_RARITY = "Rarity:"

#: Split on a line that is at least 3 dashes (PoE uses 8).
_SEPARATOR_RE = re.compile(r"^[-]{3,}\s*$", re.MULTILINE)

#: Split accidental multi-item clipboard text at item headers.
_MULTI_ITEM_SPLIT_RE = re.compile(r"(?=^(?:Item Class:|Rarity:))", re.MULTILINE)

#: Advanced-mode modifier header:
#:   { Prefix Modifier "Cheetah's" (Tier: 1) — Speed }
_HEADER_RE = re.compile(
    r"^\{\s*"
    r"(?P<kind>Prefix|Suffix|Implicit|Enchant|Rune|Desecrated)\s+Modifier"
    r'(?:\s+"(?P<name>[^"]*)")?'
    r"(?:\s*\(\s*Tier\s*:\s*(?P<tier>\d+)\s*\))?"
    r"(?:\s*[\u2014\u2013-]\s*(?P<tags>[^}]*?))?"
    r"\s*\}\s*$"
)

#: Lines beginning with one of these prefixes mark a metadata block.
_STAT_PREFIXES: tuple[str, ...] = (
    "Item Level:",
    "Requirements:",
    "Requires:",
    "Level:",
    "Str:",
    "Dex:",
    "Int:",
    "Quality:",
    "Quality (",
    "Energy Shield:",
    "Armour:",
    "Evasion:",
    "Evasion Rating:",
    "Ward:",
    "Runic Ward:",
    "Charm Slots:",
    "Talisman Slots:",
    "Stack Size:",
    "Sockets:",
    "Radius:",
    "Limited to:",
    "Physical Damage:",
    "Elemental Damage:",
    "Critical Hit Chance:",
    "Attacks per Second:",
    "Weapon Range:",
    "Reload Time:",
    "Grants Skill:",
    "Consumes ",
    "Currently has ",
    "Lasts ",
    "Recovers ",
    "Has ",
    "On Corruption,",
)

_STAT_EXACT: frozenset[str] = frozenset({
    "Corrupted",
    "Twice Corrupted",
    "Mirrored",
    "Unidentified",
    "Historic",
})

_IMPLICIT_MARKERS: dict[str, str] = {
    "(implicit)": MOD_KIND_IMPLICIT,
    "(enchant)": MOD_KIND_ENCHANT,
    "(rune)": MOD_KIND_RUNE,
}

_STRIP_MARKERS: tuple[str, ...] = (
    "(fractured)",
    "(augmented)",
    "(unmet)",
    "(crafted)",
    "(corrupted)",
    "(desecrated)",
    "bonded: ",
)

# --------------------------------------------------------------------------- #
# Mod normalizer
# --------------------------------------------------------------------------- #
_PAREN_RANGE_RE = re.compile(r"\(\s*[+-]?[\d.]+\s*[-–]\s*[+-]?[\d.]+\s*\)")
_RANGE_RE = re.compile(r"\bAdds\s+[\d.]+\s+to\s+[\d.]+\b")
_SIGNED_RE = re.compile(r"([+-])\s*[\d.]+")
_BARE_NUM_RE = re.compile(r"\b[\d.]+\b")


def normalize_mod(text: str) -> str:
    """Replace numeric values and ranges with ``#`` while preserving signs."""
    text = _PAREN_RANGE_RE.sub("", text)
    text = _RANGE_RE.sub("Adds # to #", text)
    text = _SIGNED_RE.sub(r"\1#", text)
    text = _BARE_NUM_RE.sub("#", text)
    return re.sub(r"\s{2,}", " ", text).strip()


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #
def _extract_first_item_text(text: str) -> str:
    """Return the first complete item block if multiple items were pasted."""
    chunks = [c.strip() for c in _MULTI_ITEM_SPLIT_RE.split(text) if c.strip()]
    for chunk in chunks:
        if _REQUIRED_RARITY in chunk:
            return chunk
    return text


def _is_metadata_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if s in _STAT_EXACT:
        return True
    return any(s.startswith(p) for p in _STAT_PREFIXES)


_CLASS_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:ring|rings)\b"), "Rings"),
    (re.compile(r"\b(?:amulet|amulets)\b"), "Amulets"),
    (re.compile(r"\b(?:belt|belts|sash)\b"), "Belts"),
    (re.compile(r"\b(?:glove|gloves|mitt|mitts|gauntlet|gauntlets|cuff|cuffs|bracer|bracers|wrap|wraps)\b"), "Gloves"),
    (re.compile(r"\b(?:boot|boots|greave|greaves|shoe|shoes|sandal|sandals|legging|leggings)\b"), "Boots"),
    (re.compile(r"\b(?:helm|helms|helmet|helmets|crown|mask|circlet|cap|hood|tiara|visage)\b"), "Helmets"),
    (re.compile(r"\b(?:shield|shields|buckler|targe|crest)\b"), "Shields"),
    (re.compile(r"\b(?:quiver|quivers)\b"), "Quivers"),
    (re.compile(r"\b(?:focus|foci)\b"), "Foci"),
    (re.compile(r"\b(?:sceptre|sceptres)\b"), "Sceptres"),
    (re.compile(r"\b(?:wand|wands)\b"), "Wands"),
    (re.compile(r"\b(?:quarterstaff|quarterstaves)\b"), "Quarterstaves"),
    (re.compile(r"\b(?:warstaff|warstaves|staff|staves)\b"), "Staves"),
    (re.compile(r"\b(?:crossbow|crossbows)\b"), "Crossbows"),
    (re.compile(r"\b(?:bow|bows)\b"), "Bows"),
    (re.compile(r"\b(?:sword|swords|blade|rapier|greatsword)\b"), "One Hand Swords"),
    (re.compile(r"\b(?:axe|axes|hatchet|cleaver|greataxe)\b"), "One Hand Axes"),
    (re.compile(r"\b(?:mace|maces|maul|hammer|club)\b"), "One Hand Maces"),
    (re.compile(r"\b(?:dagger|daggers|kris|stiletto)\b"), "Daggers"),
    (re.compile(r"\b(?:claw|claws)\b"), "Claws"),
    (re.compile(r"\b(?:flail|flails)\b"), "Flails"),
    (re.compile(r"\b(?:spear|spears|lance|pike|javelin)\b"), "Spears"),
    (re.compile(r"\b(?:talisman|talismans)\b"), "Talismans"),
    (re.compile(r"\b(?:flask|flasks)\b"), "Flasks"),
    (re.compile(r"\b(?:charm|charms)\b"), "Charms"),
    (re.compile(r"\b\w*bows?\b"), "Bows"),
    (re.compile(r"\b(?:greathammer|greathammers)\b"), "Two Hand Maces"),
    (re.compile(r"\b(?:mace|maces|maul|hammer|club)\b"), "One Hand Maces"),
    (re.compile(r"\b(?:sapphire|ruby|emerald|diamond|time-lost|jewel|jewels)\b"), "Jewels"),
    (
        re.compile(
            r"\b(?:armour|armours|plate|robe|vestment|jacket|coat|tunic|brigandine|regalia|garb|cuirass)\b"
        ),
        "Body Armours",
    ),
]


def _infer_item_class(base_text: str) -> str:
    b = base_text.lower()
    for pattern, cls in _CLASS_RULES:
        if pattern.search(b):
            return cls
    return "Unknown"


def _resolve_base_and_class(
    current_class: str,
    base_type: str,
    name: str,
    rarity: str,
    catalog: TradeCatalog | None = None,
    registry: GameDataRegistry | None = None,
) -> tuple[str, str]:
    resolved_base = base_type
    resolved_class = current_class

    if registry is not None:
        if rarity.lower() == "unique" and name:
            unique_info = registry.lookup_unique(name)
            if unique_info:
                if not resolved_base:
                    resolved_base = unique_info.get("base_type") or unique_info.get("base_version") or ""
                if not resolved_class or resolved_class == "Unknown":
                    resolved_class = unique_info.get("item_class", resolved_class)

        if (not resolved_class or resolved_class == "Unknown") and resolved_base:
            base_info = registry.lookup_base(resolved_base)
            if base_info and base_info.get("item_class"):
                resolved_class = base_info["item_class"]

    if (not resolved_class or resolved_class == "Unknown") and catalog is not None:
        for candidate in (resolved_base, name):
            if candidate:
                mapped = catalog.get_item_class_by_base(candidate)
                if mapped and mapped != "Unknown":
                    resolved_class = mapped
                    break

    if not resolved_class or resolved_class == "Unknown":
        resolved_class = _infer_item_class(resolved_base or name)

    return resolved_base, resolved_class


def _clean_mod_body(text: str) -> str:
    cleaned = text
    for marker in _STRIP_MARKERS:
        cleaned = cleaned.replace(marker, "")
    return cleaned.strip()


def _classify_basic_mod(raw_line: str) -> Modifier | None:
    """Parse one modifier line from a Ctrl+C (basic) copy."""
    text = raw_line.strip()
    if not text:
        return None

    kind = MOD_KIND_UNKNOWN
    for marker, k in _IMPLICIT_MARKERS.items():
        if marker in text:
            kind = k
            text = text.replace(marker, "").strip()
            break

    text = _clean_mod_body(text)
    if not text:
        return None
    return Modifier(raw_text=text, normalized_text=normalize_mod(text), kind=kind)


def _finalize_advanced_mod(header: dict[str, str | None], body_lines: list[str]) -> Modifier | None:
    body = " ".join(body_lines).strip()
    if not body:
        return None
    body = _clean_mod_body(body)
    if not body:
        return None

    tags_str = header.get("tags") or ""
    tags = [t.strip() for t in tags_str.split(",") if t.strip()]
    tier_str = header.get("tier")
    kind = header.get("kind") or MOD_KIND_UNKNOWN

    return Modifier(
        raw_text=body,
        normalized_text=normalize_mod(body),
        kind=kind,
        name=header.get("name") or "",
        tier=int(tier_str) if tier_str else None,
        tags=tags,
    )


def _parse_advanced_block(lines: list[str]) -> list[Modifier]:
    """Parse a Ctrl+Alt+C block: header-line followed by one or more body lines."""
    mods: list[Modifier] = []
    current_header: dict[str, str | None] | None = None
    body_lines: list[str] = []

    for line in lines:
        m = _HEADER_RE.match(line.strip())
        if m:
            if current_header is not None:
                mod = _finalize_advanced_mod(current_header, body_lines)
                if mod:
                    mods.append(mod)
            current_header = m.groupdict()
            body_lines = []
        else:
            if current_header is not None and line.strip():
                body_lines.append(line.strip())

    if current_header is not None:
        mod = _finalize_advanced_mod(current_header, body_lines)
        if mod:
            mods.append(mod)
    return mods


def _parse_header_block(lines: list[str]) -> tuple[str, str, str, str]:
    """Return (item_class, rarity, name, base_type) from the first block."""
    item_class = "Unknown"
    rarity = ""
    name = ""
    base_type = ""

    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("Item Class:"):
            item_class = s.split(":", 1)[1].strip()
        elif s.startswith("Rarity:"):
            rarity = s.split(":", 1)[1].strip()
            if i + 1 < len(lines):
                name = lines[i + 1].strip()
            if i + 2 < len(lines):
                base_type = lines[i + 2].strip()
    return item_class, rarity, name, base_type


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def parse_clipboard(
    text: str | None,
    catalog: TradeCatalog | None = None,
    registry: GameDataRegistry | None = None,
) -> ParsedItem | None:
    """Parse PoE 2 clipboard text; return ``None`` if it isn't an item."""
    if not text:
        return None

    # Clean invisible characters from browsers, PoB, or Notepad
    text = text.replace("\ufeff", "").replace("\u200b", "").replace("\xa0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()

    if _REQUIRED_RARITY not in text:
        return None

    text = _extract_first_item_text(text)

    blocks = [b.strip() for b in _SEPARATOR_RE.split(text) if b.strip()]
    if not blocks:
        return None

    item_class, rarity, name, base_type = _parse_header_block(blocks[0].splitlines())
    if not rarity:
        return None

    base_type, item_class = _resolve_base_and_class(
        item_class,
        base_type,
        name,
        rarity=rarity,
        catalog=catalog,
        registry=registry,
    )

    item_level: int | None = None
    is_corrupted = False
    is_mirrored = False
    is_fractured = False
    detailed_mode = False
    modifiers: list[Modifier] = []

    for block in blocks[1:]:
        lines = block.splitlines()

        # ----- flags & item_level (scan every line) ----- #
        for line in lines:
            s = line.strip()
            if s.startswith("Item Level:"):
                try:
                    item_level = int(s.split(":", 1)[1].strip())
                except ValueError:
                    pass
            if s in ("Corrupted", "Twice Corrupted"):
                is_corrupted = True
            if s == "Mirrored":
                is_mirrored = True
            if "(fractured)" in s:
                is_fractured = True

        # ----- block classification ----- #
        if any(_HEADER_RE.match(l.strip()) for l in lines):
            detailed_mode = True
            modifiers.extend(_parse_advanced_block(lines))
        elif not all(_is_metadata_line(l) for l in lines if l.strip()):
            for l in lines:
                if _is_metadata_line(l):
                    continue
                mod = _classify_basic_mod(l)
                if mod:
                    modifiers.append(mod)

    explicit_prefix_count = sum(1 for m in modifiers if m.kind == MOD_KIND_PREFIX)
    explicit_suffix_count = sum(1 for m in modifiers if m.kind == MOD_KIND_SUFFIX)

    if detailed_mode:
        open_prefixes: int | None = max(0, MAX_PREFIXES - explicit_prefix_count)
        open_suffixes: int | None = max(0, MAX_SUFFIXES - explicit_suffix_count)
        ui_hint: str | None = None
    else:
        open_prefixes = None
        open_suffixes = None
        ui_hint = UI_HINT_BASIC

    return ParsedItem(
        item_class=item_class,
        rarity=rarity,
        name=name,
        base_type=base_type,
        item_level=item_level,
        is_corrupted=is_corrupted,
        is_mirrored=is_mirrored,
        is_fractured=is_fractured,
        modifiers=modifiers,
        open_prefixes=open_prefixes,
        open_suffixes=open_suffixes,
        detailed_mode=detailed_mode,
        explicit_prefix_count=explicit_prefix_count,
        explicit_suffix_count=explicit_suffix_count,
        ui_hint=ui_hint,
    )