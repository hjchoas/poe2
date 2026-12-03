from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

# اضافه کردن ریشه پروژه به مسیر ایمپورت
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.evaluator import evaluate_item
from core.mod_classifier import classify_mod
from core.parser import parse_clipboard
from data.database import Database

SAMPLE_FILE = ROOT / "tests" / "sample_items.txt"
SEPARATOR = "==="


def run_audit(file_path: Path) -> None:
    if not file_path.exists():
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            "# آیتم‌های کپی‌شده از بازی یا سایت را اینجا پیست کن و بین هر دو آیتم یک خط === بگذار\n",
            encoding="utf-8",
        )
        print(f"فایل نمونه ساخته شد: {file_path}")
        print("چند آیتم داخلش پیست کن (با خط جداکننده === بین آیتم‌ها) و دوباره اجرا کن.")
        return

    raw_text = file_path.read_text(encoding="utf-8")
    blocks = [
        b.strip()
        for b in raw_text.split(SEPARATOR)
        if b.strip() and not b.strip().startswith("#")
    ]

    if not blocks:
        print("هیچ آیتمی در فایل پیدا نشد.")
        return

    db = Database()
    unparsed: list[str] = []
    unknown_bases: Counter[str] = Counter()
    untagged_mods: Counter[str] = Counter()
    zero_score_rares: list[str] = []
    missing_uniques: list[str] = []

    print(f"\n=== Auditing {len(blocks)} items ===\n")

    for idx, block in enumerate(blocks, 1):
        parsed = parse_clipboard(block)
        if not parsed:
            first_line = block.splitlines()[0] if block.splitlines() else "<empty>"
            unparsed.append(f"#{idx}: {first_line}")
            continue

        res = evaluate_item(parsed, db)
        label = parsed.name or parsed.base_type or f"Item #{idx}"

        print(
            f"[{idx:02d}] {parsed.rarity:<6} | {label:<28} | "
            f"Class: {parsed.item_class:<12} | {res.verdict:<22} | Score: {res.score:.1f}"
        )

        # ۱. بیس‌های ناشناخته
        if parsed.item_class == "Unknown" and parsed.rarity != "Unique":
            unknown_bases[parsed.base_type or label] += 1

        # ۲. مودهای بدون تگ در mod_classifier
        explicit_mods = [m for m in parsed.modifiers if m.is_explicit or m.kind == "Desecrated"]
        for m in explicit_mods:
            tags = classify_mod(m.normalized_text)
            if not tags:
                untagged_mods[m.normalized_text] += 1

        # ۳. Rareهای مشکوک با امتیاز صفر
        if parsed.rarity == "Rare" and len(explicit_mods) >= 3 and res.score == 0.0:
            zero_score_rares.append(f"{label} ({parsed.base_type}) — {len(explicit_mods)} mods")

        # ۴. Uniqueهای نبوده در دیتابیس زنده
        if parsed.rarity == "Unique" and not db.get_unique_price(parsed.name):
            missing_uniques.append(parsed.name)

    # ---------------- گزارش نهایی ---------------- #
    print("\n" + "=" * 60)
    print("AUDIT SUMMARY")
    print("=" * 60)

    print(f"\n1) Unparsed blocks ({len(unparsed)}):")
    for u in unparsed:
        print(f"   - {u}")

    print(f"\n2) Unknown Base Types ({len(unknown_bases)}):")
    for base, count in unknown_bases.most_common():
        print(f"   - {base} (x{count})")

    print(f"\n3) Untagged Explicit/Desecrated Mods ({len(untagged_mods)}):")
    for mod, count in untagged_mods.most_common():
        print(f"   - {mod} (x{count})")

    print(f"\n4) Suspicious 0.0-Score Rares ({len(zero_score_rares)}):")
    for r in zero_score_rares:
        print(f"   - {r}")

    print(f"\n5) Uniques Missing from Live DB ({len(missing_uniques)}):")
    for u in sorted(set(missing_uniques)):
        print(f"   - {u}")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else SAMPLE_FILE
    run_audit(target)