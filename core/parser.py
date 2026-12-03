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
    from data.trade_catalog import TradeCatalog

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
MAX_PREFIXES = 3
MAX_SUFFIXES = 3
UI_HINT_BASIC = "Use Ctrl+Alt+C for Tier & Open Affix analysis."

_VALID_START = "Item Class:"
_REQUIRED_RARITY = "Rarity:"

#: Split on a line that is at least 3 dashes (PoE uses 8).
_SEPARATOR_RE = re.compile(r"^[-]{3,}\s*$", re.MULTILINE)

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
_RANGE_RE = re.compile(r"\bAdds\s+[\d.]+\s+to\s+[\d.]+\b")
_SIGNED_RE = re.compile(r"([+-])\s*[\d.]+")
_BARE_NUM_RE = re.compile(r"\b[\d.]+\b")


def normalize_mod(text: str) -> str:
    """Replace every numeric value with ``#`` while preserving signs/ranges."""
    text = _RANGE_RE.sub("Adds # to #", text)
    text = _SIGNED_RE.sub(r"\1#", text)
    text = _BARE_NUM_RE.sub("#", text)
    return text


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #
def _is_metadata_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    if s in _STAT_EXACT:
        return True
    return any(s.startswith(p) for p in _STAT_PREFIXES)


def _infer_item_class(base_text: str) -> str:
    b = base_text.lower()
    rules = [
        (("ring",), "Rings"),
        (("amulet",), "Amulets"),
        (("belt", "sash"), "Belts"),
        (("glove", "mitt", "gauntlet", "cuff", "bracer", "wrap"), "Gloves"),
        (("boot", "greave", "shoe", "sandal", "legging"), "Boots"),
        (("helm", "crown", "mask", "circlet", "cap", "hood", "tiara", "visage"), "Helmets"),
        (("shield", "buckler", "targe", "crest"), "Shields"),
        (("focus",), "Foci"),
        (("sceptre",), "Sceptres"),
        (("wand",), "Wands"),
        (("staff", "quarterstaff"), "Staves"),
        (("bow",), "Bows"),
        (("crossbow",), "Crossbows"),
        (("mace", "maul", "hammer", "club"), "Maces"),
        (("flask",), "Flasks"),
        (("charm",), "Charms"),
        (("sapphire", "ruby", "emerald", "diamond", "time-lost", "jewel"), "Jewels"),
        (
            (
                "armour",
                "plate",
                "robe",
                "vestment",
                "jacket",
                "coat",
                "tunic",
                "brigandine",
                "regalia",
                "garb",
            ),
            "Body Armours",
        ),
    ]
    for keywords, cls in rules:
        if any(k in b for k in keywords):
            return cls
    return "Unknown"


def _resolve_item_class(
    current_class: str,
    base_type: str,
    name: str,
    catalog: TradeCatalog | None = None,
) -> str:
    if current_class and current_class != "Unknown":
        return current_class

    if catalog is not None:
        for candidate in (base_type, name):
            if candidate:
                mapped = catalog.get_item_class_by_base(candidate)
                if mapped and mapped != "Unknown":
                    return mapped

    return _infer_item_class(base_type or name)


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
) -> ParsedItem | None:
    """Parse PoE 2 clipboard text; return ``None`` if it isn't an item."""
    if not text:
        return None

    # Clean invisible characters from browsers, PoB, or Notepad
    text = text.replace("\ufeff", "").replace("\u200b", "").replace("\xa0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()

    if _REQUIRED_RARITY not in text:
        return None

    blocks = [b.strip() for b in _SEPARATOR_RE.split(text) if b.strip()]
    if not blocks:
        return None

    item_class, rarity, name, base_type = _parse_header_block(blocks[0].splitlines())
    if not rarity:
        return None

    item_class = _resolve_item_class(item_class, base_type, name, catalog=catalog)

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