from __future__ import annotations

from dataclasses import dataclass, field

# Allowed ``Modifier.kind`` values.
MOD_KIND_PREFIX = "Prefix"
MOD_KIND_SUFFIX = "Suffix"
MOD_KIND_IMPLICIT = "Implicit"
MOD_KIND_ENCHANT = "Enchant"
MOD_KIND_RUNE = "Rune"
MOD_KIND_DESECRATED = "Desecrated"
MOD_KIND_UNKNOWN = "Unknown"  # Basic Ctrl+C copy: prefix/suffix not distinguishable

_NON_EXPLICIT_KINDS: frozenset[str] = frozenset(
    {MOD_KIND_IMPLICIT, MOD_KIND_ENCHANT, MOD_KIND_RUNE, MOD_KIND_DESECRATED}
)


@dataclass(slots=True)
class Modifier:
    """A single item modifier line, normalized for meta lookup."""

    raw_text: str
    normalized_text: str
    kind: str = MOD_KIND_UNKNOWN
    name: str = ""
    tier: int | None = None
    tags: list[str] = field(default_factory=list)

    @property
    def is_explicit(self) -> bool:
        return self.kind not in _NON_EXPLICIT_KINDS


@dataclass(slots=True)
class ParsedItem:
    """Parsed clipboard payload (result of Ctrl+C or Ctrl+Alt+C)."""

    item_class: str
    rarity: str
    name: str
    base_type: str
    item_level: int | None = None
    is_corrupted: bool = False
    is_mirrored: bool = False
    is_fractured: bool = False

    modifiers: list[Modifier] = field(default_factory=list)

    #: None when advanced info (Ctrl+Alt+C) is unavailable.
    open_prefixes: int | None = None
    open_suffixes: int | None = None

    detailed_mode: bool = False
    explicit_prefix_count: int = 0
    explicit_suffix_count: int = 0
    ui_hint: str | None = None

    # -------------------------------------------------------------- helpers #
    @property
    def explicit_mod_count(self) -> int:
        """Total explicit mods regardless of prefix/suffix knowledge."""
        return sum(1 for m in self.modifiers if m.is_explicit)

    @property
    def high_tier_count(self) -> int:
        from config import is_high_tier

        return sum(
            1
            for m in self.modifiers
            if m.kind in (MOD_KIND_PREFIX, MOD_KIND_SUFFIX) and is_high_tier(m.tier)
        )

    @property
    def good_tier_count(self) -> int:
        from config import is_good_tier

        return sum(
            1
            for m in self.modifiers
            if m.kind in (MOD_KIND_PREFIX, MOD_KIND_SUFFIX) and is_good_tier(m.tier)
        )


@dataclass(slots=True)
class ModStat:
    """Usage share of one normalized mod inside one item_class."""

    item_class: str
    normalized_mod: str
    usage_pct: float


@dataclass(slots=True)
class Cooccurrence:
    """Frequency with which mod_a & mod_b appear together."""

    item_class: str
    mod_a: str
    mod_b: str
    cooccurrence_pct: float


@dataclass(slots=True)
class MetaSnapshot:
    """One point-in-time view of the meta (from Mock / JSON provider)."""

    source: str
    created_at: str  # ISO-8601 UTC
    mod_stats: list[ModStat] = field(default_factory=list)
    cooccurrence: list[Cooccurrence] = field(default_factory=list)


@dataclass(slots=True)
class EvaluationResult:
    """Final verdict produced by ``core.evaluator`` (Phase 2)."""

    verdict: str
    verdict_emoji: str
    score: float
    badges: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    meta_matches: list[str] = field(default_factory=list)
    anti_synergies: list[str] = field(default_factory=list)
    open_prefixes: int | None = None
    open_suffixes: int | None = None