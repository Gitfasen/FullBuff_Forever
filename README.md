# FullBuff

FullBuff is a World of Warcraft: Forever addon that shows which consumable, world and class buffs you are missing and how much each is worth for your class and specialization. It compares your current stats with the theoretical maximum if every recommended buff were applied, ranks buffs by stat weight, and tells you where to get each one (vendors, crafting, quests, camps), with map and minimap pins for sources. The buff database is generated from WoW DB2 data by a Python build pipeline in `tools/`. The UI is available in English and Ukrainian.

## Requirements

- Python 3.12
- `pip install -r requirements-dev.txt`

## Build the database

    python tools/build.py --build 1.60.1.71427

This fetches the DB2 tables and site data into `tools/.cache`, regenerates `addon/FullBuff/Data`, and writes `tools/out/build_report.md`. Use `--offline` to build from the caches only, without any network access (the caches must have been filled by an earlier online run):

    python tools/build.py --build 1.60.1.71427 --offline

## Install

Link the addon into your game folder with a junction. The `-ExecutionPolicy Bypass` applies to this one process only and does not change your system settings:

    powershell -ExecutionPolicy Bypass -File tools/install_junction.ps1

## Tests

    python -m pytest

In-game checks that cannot be automated are listed in `docs/manual-test.md`.

## Usage

- `/fullbuff` toggles the popover
- `/fullbuff options` opens the settings window (right-clicking the launcher icon, the addon compartment entry or the button in the game Settings does the same)
- `/fullbuff lang en|uk` switches the interface language
- `/fullbuff debug` lists unknown auras and the stale state, the FullBuff users found in your group and the last send error
- `/fullbuff reset` resets the launcher position

## Buff sets

A set is a named list of buffs for one situation (for example a raid set and a solo set). Each conflict slot (Intellect, Stamina, flask, food and so on) holds at most one pick, and potions and trinkets are tracked by how many you carry. The popover shows only the active set, with buffs you already have first. Open the settings window, Sets, to create, copy, rename and delete sets, pick one option per slot (the raid star marks the recommended one, the green tick the one already on you) and choose which burst items to track. A set can be bound to a talent specialization, and then it activates automatically when you change talents or specialization; the set button in the popover header cycles through the sets by hand. The set maximum counts only the picks of the active set.

## Settings window

Settings live in their own movable window (about 720x520, Esc closes it, the position is remembered) with the sections Sets, Stat weights, General and Language. The game Settings panel only holds one "Open FullBuff settings" button.

## Group sets

The View dropdown in the popover switches between your own set and the sets of party or raid members who also run FullBuff 1.1 (members without it are greyed). Pick a tank, see which consumables their set needs and buy them. The member view is read-only and has no stat rows. Sets are pulled, not broadcast: a roster change sends a short HELLO, the set itself is sent only when someone asks for it, and the viewing side re-requests it every 60 seconds while the member is shown. If the member leaves, the view returns to your own set. Nothing is posted to chat automatically.

## Search and share

- Shift+click a consumable in the popover to search for it at the auction house. With the Auction House open the item name goes into the search box (a Sell tab switches to Buy, and Auctionator's shopping view is used when it is showing). With the Auction House closed and a chat edit box open, the item link is inserted instead; otherwise nothing happens. A plain click still opens the detail card.
- The share button at the bottom-left of the popover opens the Share consumables window: tick the consumables of the viewed set, then copy the generated text with Ctrl+C. The text is only copied by you; FullBuff never sends it to chat.

## How the maximum is counted

The maximum takes the best buff of every stacking group. Consumables follow a vanilla-style model: one flask, one temporary weapon enchant (oils, stones, imbues, including self-only class imbues such as Rockbiter Weapon), one Well Fed food, and one elixir and one scroll per dominant stat (e.g. one Agility elixir, one Spell damage elixir). Explicit groups in `tools/curated.yaml` (`excl_merge`) override this, e.g. the Rumsey Rum drinks (which stack with Well Fed), the scroll familiars and Spirit of Zanza.

## Known limitations

- The stacking model is an approximation: Forever-specific stacking rules that differ from it need a curated `excl_merge` entry.
- Mana and health regeneration (MP5, HP5) from gear are not reported by the client; only known active buffs count towards the current value.

## Data sources

- wago.tools DB2 tables (spells, items, effects)
- QuestieDB_Forever (vendor, quest and object locations)
- wowclassicforever.info (Forever-specific items and sources)
- `tools/curated.yaml` (hand-maintained overrides, classification and exclusions)

## License

GPL-3.0, see `LICENSE`.
