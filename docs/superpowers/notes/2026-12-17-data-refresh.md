# FullBuff data refresh: client build 1.60.1.71427, world buff aliases (2026-12-17)

## The bug

In the live game, Rallying Cry of the Dragonslayer (Onyxia) and Warchief's Blessing (Thrall)
were active on the character, but FullBuff did not mark them. Saved sets use the buff ids
1304452 and 1304594. Forever keeps each world buff under several spell ids with the same name,
and the server applies one of the other ids. PlayerState's aura lookup only knew `buff.aura or id`
and the rank spells, so the aura never matched.

## What changed

1. `tools/extract.py` `_spell_fx`, aura 137 (MOD_TOTAL_STAT_PERCENTAGE). Build 71427 stores the
   stat as a bit mask in `EffectMiscValue_1` (1 STR, 2 AGI, 4 STA, 8 INT, 16 SPI, 31 all). It
   moved Sayge's Dark Fortunes from aura 80 (misc = stat) to aura 137 with misc 0 and the mask in
   misc B. Without this fix, all five fortunes would read as `STR_PCT`. A non-zero mask now wins
   over misc A. This matches retail semantics: Arcane Mind 0/8, Heart of the Wild 0/8,
   Vitality 2/5 = STR+STA, Mol'dar's Moxie 2/4. Commit `ea60bf2`.
2. Aliases (commit `3c61092`):
   - `Buff.aliases: list[int]` (tools/model.py).
   - `extract.world_aliases(buffs, t)` runs in build.py after categories are final. For each
     WORLD or CAMPING buff it collects the other SpellName ids that meet all of these:
     - exactly the same name;
     - duration >= 600 s;
     - at least one apply-aura effect (6/35/65) that is either a stat aura (the extractor's
       `_spell_fx`) or a dummy aura (4);
     - not a buff themselves. This rule keeps the two different "Boosted Stats" camps from
       aliasing each other.
   - It never aliases across different names.
   - Effect: Songflower 473477 (180 s, effect 50 summons an object) is excluded by duration and
     by having no aura.
   - `emit_lua` writes `aliases={...}` only when the list is non-empty.
   - `PlayerState.buildLookups` maps every alias to its buff. Tier and points disambiguation is
     unchanged.
   - Tests:
     - Python: `test_world_aliases_*`, `test_aliases_emitted_only_when_set`, and the build
       end-to-end fixture now carries a dummy-aura camping copy.
     - Lua: `test_world_buff_alias_aura_marks_buff_active` (22888 marks 1304452 ACTIVE, 355366
       marks 1304594 ACTIVE) and `test_world_buff_own_id_still_active`.
3. Defaults (commit `8f87dec`):
   - The README and the `--build` help now use 1.60.1.71427. `--build` stays required, so there
     is no other default.
   - `DEFAULT_QUESTIE` now points to the live client:
     `C:\Program Files (x86)\World of Warcraft\_forever_\Interface\AddOns\QuestieDB\QuestieDB_Forever.toc`.
     The file exists under that name.
   - `tools/tests/test_build.py` and `test_db2.py` keep 70338: it is only a fixture or URL
     label there, not a default.
4. Data rebuilt online (commit `6b0ad82`):
   - Ran `python tools/build.py --build 1.60.1.71427`.
   - Fresh wago.tools DB2 for 71427. The 70338 cache is kept.
   - wowclassicforever.info was re-downloaded: the old `tools/.cache/site` was moved out first.
   - Used the live `_forever_` QuestieDB.
   - Updated the curated.yaml comment about the vanilla copies.

## Aliases found per world buff (build 71427)

| Buff | id | aliases |
|---|---|---|
| Rallying Cry of the Dragonslayer | 1304452 | 22888 (dummy), 355363 (stats: SPELL_CRIT 10, AP/RAP 140, CRIT 5) |
| Warchief's Blessing | 1304594 | 16609 (dummy), 355366 (HP 300, MP5 10) |
| Might of Stormwind | 1304678 | 460939 (dummy), 460940 (HP 300, MP5 10) |
| Songflower Serenade | 1304690 | 15366 (dummy); 473477 excluded (180 s, summons an object) |
| Spirit of Zandalar | 24425 | 355365 (same STAT_PCT 15) |
| Slip'kik's Savvy | 1304751 | 22820 (dummy) |
| Mol'dar's Moxie | 1304753 | 22818 (dummy) |
| Fengus' Ferocity | 1304759 | 22817 (dummy) |
| Sayge's Dark Fortune of Armor | 1304771 | 23767 (dummy) |
| Sayge's Dark Fortune of Intelligence | 1304772 | 23766 |
| Sayge's Dark Fortune of Spirit | 1304775 | 23738 |
| Sayge's Dark Fortune of Stamina | 1304778 | 23737 |
| Sayge's Dark Fortune of Agility | 1304780 | 23736 |
| Sayge's Dark Fortune of Strength | 1304782 | 23735 |

- No CAMPING buff has a same-name copy. The two "Boosted Stats" camps, 1230098 and 1230653, are
  both buffs, so neither is an alias of the other.
- In build 71427 the vanilla Sayge ids, 23735 to 23767, are dummy auras. In 70338 they had
  real stats.

## Counts: before (build 70338, committed data) and after (build 71427)

| Category | before | after |
|---|---|---|
| CAMPING | 9 | 9 |
| CLASS | 27 | 27 |
| ELIXIR | 63 | 65 |
| FLASK | 7 | 7 |
| FOOD | 78 | 72 |
| POTION | 21 | 21 |
| QUEST | 6 | 6 |
| SCROLL | 27 | 28 |
| TRINKET | 29 | 29 |
| WEAPON | 24 | 24 |
| WORLD | 14 | 14 |
| total | 305 | 302 |

Other counts:

| | before | after |
|---|---|---|
| Unclassified | 181 | 175 |
| Unobtainable | 24 | 25 (adds 1321504 Shen'dorei Spirit, item 284042) |
| Warnings | 0 | 0 |
| Slots | 53 | 55 (adds ELIXIR:CRIT and SCROLL:STA_PCT; others renumbered) |

## New buffs

These come from the new "Endless" items, group 2593 on wowclassicforever.info.

- 1327736 Elixir of Endless Intellect: ELIXIR, INT 2, item 289082.
- 1327753 Elixir of Endless Opportunity: ELIXIR, CRIT and SPELL_CRIT 4, item 289087.
- 1327754 Scroll of Endless Fortitude: SCROLL, STA_PCT 10, item 289088.

The other Endless items have no stat key, so they are new cross-check misses:

- 289083 Endless Power (damage %)
- 289084 Endless Healing (healing %)
- 289086 Endless Rapidity (haste)
- 289321 Endless Mana (regeneration %)
- 289330 Scroll of Endless Speed
- 289334 Endless Experience

## Removed buffs

- 1249502 Loch Frenzy Delight, 1249505 Fillet of Frenzy, 1249508 Bristle Whisker Catfish,
  1249511 Rockscale Cod, 1249514 Spinefin Halibut (Forever INT fish foods).
  - Their template 1249521 changed from aura 29 / misc 3 (INT) to aura 30 / misc 356, which is
    skill 356, Fishing.
  - The spell text in 71427 says the food grants "$s2 Fishing Skill".
  - They no longer grant a stat.
- 19708 Well Fed (SPI 6 / STA 6).
  - Goblin Deviled Clams (5527) now links to Forever food tier 1248386.
  - That tier is "Curiously Tasty Omelet", STA 5, level 15, and lists 5527.
  - 19708 stays only as an unclassified candidate.

## Changed values (genuine DB2 changes, raw rows checked in both builds)

- 3166 Lesser Intellect: INT 6 -> 3.
- 1293740 / 1293741 / 1293742 / 1293743 Flask of Natural Accuracy, Aggression and Precision:
  STA 60 -> 30.
- 1304759 Fengus' Ferocity: SPELL_DMG and HEAL 230 -> 115 (AP and RAP stay 200).
- 1315878 Flamebreak Talisman: second AGI effect 50 -> 33, so AGI 83 -> 66.
- 1287571 Monkey Business: lvl 0 -> 45 (from the live QuestieDB).
- Food tier names:
  - 1248377 is now "Kaldorei Spider Kabob"; it was "Murloc Fin Soup".
  - 1248381 is now "Murloc Fin Soup"; it was "Crispy Lizard Tail", and its lvl went 5 -> 1.
  - The new item lists changed which food is first.
- 1310077 spell renamed "Holy Power"; it was "Greater Firepower". It is still the ELIXIR with
  SPELL_DMG 40, item 21546.
- The Sayge fortunes keep their correct per-stat `_PCT` values thanks to the aura 137 mask fix.

## Curated ids

- The build reported 0 warnings.
- Every curated include, exclude, override and excl_merge id or name still resolves in 71427.
- World buff sources still resolve to QuestieDB coordinates:
  - Runthak, Saurfang, Mattingly and Stonebridge for Rallying Cry;
  - Thrall for Warchief's Blessing;
  - Molthor for Spirit of Zandalar;
  - the Songflower objects;
  - Sayge;
  - King Gordok, which is name-only.
- Levels are unchanged: Dire Maul tributes 55, Juju 55 or more, Crystal 47 or more. The
  real-data tests pass.
- No curated fixes were needed beyond updating the comment.

## Concerns

- Elixir of Endless Intellect is aura 29 (a flat stat) with base points 2. Its DB2 description
  and the site both say "Intellect by 2%", stacking 5 times. FullBuff reads it as INT +2.
  Stacking is not modeled for any Endless consumable.
- Sources.lua changed a lot because of the live QuestieDB: new drops, moved vendors, and Forever
  fish food sources removed. That is expected, not a pipeline change.

## Test output

`python -m pytest -q`: 386 passed (tools/tests and tests/lua), on the regenerated data.
