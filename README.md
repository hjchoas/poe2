# 🌟 PoE 2 Smart Item Evaluator & Meta-Trend Overlay

A lightweight, lightning-fast, and ToS-compliant desktop overlay for **Path of Exile 2**. 

Unlike traditional price checkers that struggle with the millions of combinations of Rare items, this tool uses a **Universal Semantic Tag Engine** to evaluate items based on synergy, crafting potential, and live meta data. It also integrates directly with **poe.ninja** to give you exact prices for Uniques and Currency.

## ✨ Features

- **⚡ Zero OCR / Zero Memory Reading:** Strictly reads from your OS clipboard (`Ctrl+C`). 100% compliant with GGG's Terms of Service.
- **🧠 Universal Tag Engine:** Automatically understands *every* item class (Weapons, Armour, Jewels, etc.) without hardcoding thousands of mod strings.
- **💎 4-Tier Verdict System:** Classifies items as `💰 SELL AS-IS`, `🛠️ CRAFT / SLAM`, `🗑️ TRASH`, or `💎 JACKPOT BASE`.
- **📈 Live Economy Sync:** Automatically fetches up-to-date prices for Uniques, Charms, and Currency via the poe.ninja API.
- **🪟 Seamless Overlay:** 
  - **Passive Mode:** Click-through, auto-hides after 8 seconds, never steals focus from PoE 2.
  - **Interactive Mode:** Press `Ctrl+Shift+P` to pin the window, view open affixes, and manually force data refreshes.
- **🔄 Self-Updating:** Checks GitHub Releases on startup and automatically downloads/installs the latest version.

## 📸 Screenshots
*(Tip: Add your screenshots of the overlay in action here!)*
- *[Screenshot of a Rare item showing "SELL AS-IS" with a 95/100 score]*
- *[Screenshot of a Unique item showing "PRICE CHECKED" with poe.ninja data]*

---

## 🚀 Quick Start (For Players)

1. Go to the **[Releases](https://github.com/hjchoas/poe2/releases)** page.
2. Download the latest `PoE2-Evaluator.exe`.
3. **Right-click** the `.exe` and select **"Run as Administrator"**. *(This is required because Path of Exile 2 runs with anti-cheat, and Windows blocks normal apps from reading the clipboard while an Admin app is focused).*
4. You will see the app icon appear in your Windows System Tray (bottom right).

### 🎮 How to Use
- Hover over an item in PoE 2 and press **`Ctrl+C`** (Basic) or **`Ctrl+Alt+C`** (Advanced).
- The overlay will pop up next to your cursor with the item's evaluation.
- **Click anywhere on your screen** (outside the overlay) to instantly hide it.
- Press **`Ctrl+Shift+P`** to Pin/Unpin the overlay.
- Right-click the System Tray icon to quit the app.

---

## 🛠️ Architecture & Tech Stack

This project is built with modern Python standards and a modular architecture:

- **GUI:** `PySide6` (Qt6) with strict HWND flag handling to prevent focus-stealing.
- **Data Models:** Standard library `dataclasses` (no Pydantic).
- **Database:** SQLite with `WAL` mode for safe, concurrent thread reads/writes.
- **Concurrency:** `QThread` workers for background downloads and API fetching.
- **HTTP Client:** `httpx` (Synchronous, wrapped in QThreads).
- **Hotkeys:** `pynput` bridged to Qt via custom Signals.
- **Packaging:** PyInstaller (OneFile).

### 🧠 How the Evaluation Engine Works
The app doesn't use exact string matching. Instead, it uses a **Two-Layer Evaluation Engine**:
1. **Layer 1 (Baseline):** The `core/mod_classifier.py` uses regex to read any mod and classify it into semantic tags (e.g., `#% increased Attack Speed` becomes `ATTACK_SPEED`). The `baseline_rules.json` then scores the item based on how many of those tags belong to the item's Archetype.
2. **Layer 2 (Dynamic Meta):** The app checks your local SQLite database to see if the item's mods are currently trending (🚀 HYPE) or part of a Meta BiS combination (🔥).

---

## 💻 Developer Setup

If you want to run the project from source or contribute:

### 1. Requirements
- Python 3.11 or higher
- Git

### 2. Installation
```bash
git clone https://github.com/hjchoas/poe2.git
cd poe2
python -m venv .venv

# Windows Activation
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -e ".[dev]"
