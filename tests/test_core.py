from __future__ import annotations

from pathlib import Path

import pytest

from core.evaluator import evaluate_item
from core.mod_classifier import classify_mod
from core.parser import UI_HINT_BASIC, normalize_mod, parse_clipboard
from core.trend_engine import get_trending_mods
from data.database import Database
from data.meta_provider import MockMetaProvider

# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
FIXTURE_A = """Item Class: Boots
Rarity: Rare
Gale Stride
Sekhema Sandals
--------
Energy Shield: 84 (augmented)
--------
Requirements:
Level: 65
Int: 112
--------
Item Level: 82
--------
{ Prefix Modifier "Cheetah's" (Tier: 1) — Speed }
30% increased Movement Speed
{ Prefix Modifier "Resplendent" (Tier: 2) — Defences }
+42 to maximum Energy Shield
{ Suffix Modifier "of the Phoenix" (Tier: 1) — Elemental, Fire, Resistance }
+41% to Fire Resistance"""

FIXTURE_B = """Item Class: Boots
Rarity: Rare
Bramble Pace
Sekhema Sandals
--------
Item Level: 78
--------
25% increased Movement Speed
+35 to maximum Life
+28% to Cold Resistance"""

FIXTURE_CORRUPTED = FIXTURE_A + "\n--------\nCorrupted"

FIXTURE_MISSING_MS = """Item Class: Boots
Rarity: Rare
Bad Boots
Sekhema Sandals
--------
Item Level: 75
--------
{ Prefix Modifier "Resplendent" (Tier: 2) — Defences }
+42 to maximum Energy Shield
{ Suffix Modifier "of the Phoenix" (Tier: 1) — Elemental, Fire, Resistance }
+41% to Fire Resistance"""

FIXTURE_SELL_AS_IS = """Item Class: Boots
Rarity: Rare
Perfect Boots
Sekhema Sandals
--------
Item Level: 80
--------
{ Prefix Modifier "Cheetah's" (Tier: 1) — Speed }
30% increased Movement Speed
{ Prefix Modifier "Resplendent" (Tier: 2) — Defences }
+42 to maximum Energy Shield
{ Suffix Modifier "of the Phoenix" (Tier: 1) — Elemental, Fire, Resistance }
+41% to Fire Resistance
{ Suffix Modifier "of the Walrus" (Tier: 2) — Elemental, Cold, Resistance }
+30% to Cold Resistance"""

FIXTURE_WAND = """Item Class: Wands
Rarity: Rare
Doom Bane
Omen Wand
--------
Item Level: 82
--------
{ Prefix Modifier "Apprentice's" (Tier: 2) }
+1 to Level of all Spell Skill Gems
{ Prefix Modifier "Runed" (Tier: 1) }
80% increased Spell Damage
{ Suffix Modifier "of the Apt" (Tier: 1) }
25% increased Cast Speed
{ Suffix Modifier "of the Adept" (Tier: 2) }
+#% to Critical Hit Chance"""

FIXTURE_BOW = """Item Class: Bows
Rarity: Rare
Wind Ripper
Expert Dualstring Bow
--------
Item Level: 84
--------
{ Prefix Modifier "Merciless" (Tier: 1) }
Adds 15 to 30 Physical Damage
{ Prefix Modifier "Heavy" (Tier: 2) }
120% increased Physical Damage
{ Suffix Modifier "of the Wind" (Tier: 1) }
20% increased Attack Speed
{ Suffix Modifier "of the Hawk" (Tier: 2) }
+300 to Accuracy Rating"""

FIXTURE_ANTI_WEAPON = """Item Class: One Hand Swords
Rarity: Rare
Broken Sword
Base Sword
--------
Item Level: 82
--------
{ Prefix Modifier "Spell" (Tier: 1) }
50% increased Spell Damage
{ Prefix Modifier "Sharp" (Tier: 1) }
Adds 10 to 20 Physical Damage
{ Suffix Modifier "of the Wind" (Tier: 1) }
20% increased Attack Speed"""

FIXTURE_AMULET = """Item Class: Amulets
Rarity: Rare
Dragon Eye
Stellar Amulet
--------
Item Level: 80
--------
{ Prefix Modifier "Chosen" (Tier: 1) }
+30 to all Attributes
{ Suffix Modifier "of the Whale" (Tier: 1) }
+40 to maximum Life
{ Suffix Modifier "of the Phoenix" (Tier: 1) }
+45% to Fire Resistance
{ Suffix Modifier "of the Walrus" (Tier: 2) }
+30% to Cold Resistance"""

FIXTURE_JEWEL = """Item Class: Jewels
Rarity: Rare
Hypnotic Eye
Sapphire
--------
Item Level: 82
--------
{ Prefix Modifier "Slicing" (Tier: 2) }
15% increased Attack Speed
{ Prefix Modifier "Heavy" (Tier: 1) }
30% increased Physical Damage
{ Suffix Modifier "of the Miser" (Tier: 1) }
+20 to maximum Life
{ Suffix Modifier "of the Phoenix" (Tier: 1) }
+15% to Fire Resistance"""

# --------------------------------------------------------------------------- #
# Phase 1 Tests
# --------------------------------------------------------------------------- #
class TestNormalizer:
    def test_signed_percent(self) -> None:
        assert normalize_mod("+34% to Fire Resistance") == "+#% to Fire Resistance"
    def test_adds_range(self) -> None:
        assert normalize_mod("Adds 14 to 29 Physical Damage") == "Adds # to # Physical Damage"
    def test_decimal(self) -> None:
        assert normalize_mod("1.5% increased Critical Hit Chance") == "#% increased Critical Hit Chance"
    def test_negative(self) -> None:
        assert normalize_mod("-10% to Cold Resistance") == "-#% to Cold Resistance"

class TestValidation:
    def test_empty(self) -> None:
        assert parse_clipboard("") is None
    def test_not_item(self) -> None:
        assert parse_clipboard("Hello world") is None

class TestFixtureA:
    @pytest.fixture
    def item(self):
        return parse_clipboard(FIXTURE_A)
    def test_high_tier_count(self, item) -> None:
        assert item.high_tier_count == 3
    def test_open_affixes(self, item) -> None:
        assert item.open_prefixes == 1
        assert item.open_suffixes == 2

class TestFixtureB:
    @pytest.fixture
    def item(self):
        return parse_clipboard(FIXTURE_B)
    def test_basic_mode(self, item) -> None:
        assert item.detailed_mode is False
        assert item.ui_hint == UI_HINT_BASIC

class TestCorrupted:
    def test_corrupted_item(self) -> None:
        item = parse_clipboard(FIXTURE_CORRUPTED)
        assert item.is_corrupted is True

# --------------------------------------------------------------------------- #
# Phase 2 Tests
# --------------------------------------------------------------------------- #
@pytest.fixture
def temp_db(tmp_path: Path) -> Database:
    db_path = tmp_path / "test.sqlite3"
    return Database(db_path)

class TestTrendEngine:
    def test_hype_detection(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        trending = get_trending_mods(temp_db, "Boots")
        assert "+#% to Fire Resistance" in trending
        assert "#% increased Movement Speed" not in trending

class TestModClassifier:
    def test_classifier_tags(self) -> None:
        assert "MOVEMENT_SPEED" in classify_mod("#% increased Movement Speed")
        assert "PHYS_FLAT_LOCAL" in classify_mod("Adds # to # Physical Damage")
        assert "ATTACK_SPEED" in classify_mod("#% increased Attack Speed")
        assert "LIFE" in classify_mod("+# to maximum Life")

class TestEvaluator:
    def test_trash_missing_mandatory(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_MISSING_MS)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "TRASH"
        assert "Missing mandatory modifier: MOVEMENT_SPEED" in res.reasoning[0]

    def test_craft_potential(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_A)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "CRAFT / SLAM POTENTIAL"
        assert "🚀 TRENDING / HYPE" in res.badges

    def test_corrupted_cannot_craft(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_CORRUPTED)
        res = evaluate_item(item, temp_db)
        assert res.verdict != "CRAFT / SLAM POTENTIAL"

    def test_sell_as_is(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_SELL_AS_IS)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "SELL AS-IS"

    def test_jackpot_base_override(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_MISSING_MS)
        item.item_level = 85
        res = evaluate_item(item, temp_db)
        assert res.verdict == "JACKPOT BASE"
        assert res.verdict_emoji == "💎"

    def test_basic_mode_evaluation(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_B)
        res = evaluate_item(item, temp_db)
        assert res.verdict != "CRAFT / SLAM POTENTIAL"
        assert "Use Ctrl+Alt+C" in res.reasoning[0]

class TestArchetypes:
    def test_weapon_caster_wand(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_WAND)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "SELL AS-IS"

    def test_weapon_attack_bow(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_BOW)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "SELL AS-IS"

    def test_weapon_anti_synergy(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_ANTI_WEAPON)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "TRASH"
        assert len(res.anti_synergies) == 1

    def test_jewellery_amulet(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_AMULET)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "SELL AS-IS"

    def test_jewel(self, temp_db: Database) -> None:
        provider = MockMetaProvider()
        provider.seed_initial_history(temp_db)
        item = parse_clipboard(FIXTURE_JEWEL)
        res = evaluate_item(item, temp_db)
        assert res.verdict == "SELL AS-IS"