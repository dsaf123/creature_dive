# Tuning log

Every change to a placeholder value in `config/prototype.json`, with the
reason and the measurement behind it. Decided rules are never tuned here.
The golden vectors use their own frozen copy of the config
(`tests/vectors/ruleset.json`), so tuning never moves them.

## 2026-11-25: let the starter level

**Problem.** A lone starter lost about a third of its first fights at
depth 0, and levels barely changed that. With `stat_level_divisor = 50`, a
level-15 creature has only 1.3x its base stats against a level-2 wild
creature's 1.04x. Damage uses ATK / (ATK + DEF), so a level edge of stat
ratio k changes the fight by about k squared: about 1.2x between levels 10
and 5. Zephyrlet, the Gale starter, was also frail (HP 40, DEF 30) and takes
2x damage from two of the five common depth-0 types.

**Changes** (all placeholders):

| Value | Before | After |
| --- | --- | --- |
| `progression.stat_level_divisor` | 50 | 10 |
| species 1 (Cinderpup) base HP / DEF / SPD | 45 / 35 / 50 | 52 / 40 / 55 |
| species 3 (Zephyrlet) base HP / DEF / SPD | 40 / 30 / 85 | 60 / 42 / 85 |

Ruleset hash: `8a59a50c98044b47…` becomes `017e8effcb100aac…`. XP values
(`xp_per_enemy_level = 10`, `xp_level_factor = 10`) are unchanged: 15 per
enemy level took a starter to nearly the level cap in 200 battles, far past
the strongest wild creatures.

**Measurement** (`python -m sim.progression`, 24 sessions x 200 battles per
starter; solo, never catching, banking below half HP, at depth 0):

| Starter | Battles to L10 | Loss, first 25 battles | Loss, all | Level after 100 / 200 |
| --- | --- | --- | --- | --- |
| 1 Cinderpup | 53 → 36 | 35% → 16% | 25% → 5% | 13 / 19 → 18 / 32 |
| 2 Barkhide | 43 → 30 | 24% → 9% | 11% → 3% | 15 / 24 → 21 / 34 |
| 3 Zephyrlet | 61 → 34 | 38% → 14% | 37% → 4% | 12 / 17 → 21 / 36 |

Diving to where wild creatures are one level below you ("matched" plan)
stays riskier: about 27% losses in the first 25 battles, 15% overall.

**Side effects** (`python -m sim`, level-10 built teams):

- Shallow dives become nearly safe: `push_to_depth:4` losses fall from
  6–30% to about 0.5%.
- Depth 6–8 becomes a real choice: `catchers_1` at depth 8 goes from 77% to
  25% losses and from 1.8 to 6.0 banked per dive. Depth 12 and below are
  still nearly always fatal.
- Banked creatures per 100 random actions improve almost everywhere.
- Deeper battles run longer, because HP now grows faster with level: at
  depth 8, turns per dive rise by about 40% (35 → 50 for `catchers_1`).
  Battle turns are timestamps, so watch this as levels rise.
- `farm_depth0` is still as efficient as the best diving strategy. This is
  intended: banking at depth 0 keeps the chain, and farming depth 0 is the
  core loop when starting in a new place (decided 2026-11-25, recorded in
  the design doc). Future tuning should keep it viable.

**Simulator note.** `python -m sim`'s `starter` team still barely levels,
because its shared battle policy tries a catch whenever the odds are at
least 40%, and a catch gives no XP. `sim.progression` measures leveling
without that.

## 2026-11-25: three locations (placeholders)

The single location became `locations` (spec A.4). Location 0 keeps the old
numbers. Two placeholder locations were added; every value is tunable:

| id | label | base level | useful depth | encounter | species | bottom bonus |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | Hollow Cave | 2 | 32 | 70% | all 14 | legendary ×2 |
| 1 | Cinder Rift | 10 | 48 | 60% | 1 3 5 6 7 10 12 14 (no epic tier) | legendary ×2 |
| 2 | Tidal Deep | 18 | 64 | 80% | 2 4 5 8 9 11 13 (no legendary tier) | epic ×2 |

A first look with level-10 teams (`python -m sim --locations all --sessions 10
--dives 3 --no-sweep`, three strategies, two teams) reads as a ladder:
push_to_depth:4 loses 0% of dives in location 0, 7–10% in location 1 and
57–87% in location 2, while rare-or-better catches per dive rise from about
0.4 to 1.2 (location 1) and 1.8–2.0 (location 2) when farming depth 0. The
banking-at-depth-0 loop stays safe in every location.

## 2026-11-26: the biome roster replaces the placeholder content

The owner adopted `docs/proposals/biome-roster.md`. Every value below is a
placeholder and untuned. No decided rule changed: still 6 types, 4 stats,
stun and bleed, and the location fields of spec A.4.

- **Species:** the 14 placeholder species became the proposal's 37 (ids
  1–37), with stats, pools, rarity and catcher flags taken from
  `docs/proposals/data/biome-roster.csv`.
- **Learnsets** (the proposal left these to the config change): the
  reliable move of the species' own type at level 1; its signature moves
  at levels 5, 12 and 22, in the proposal's order, skipping a move it
  already knows; the strong move of its own type at 16 (14 for epics and
  legendaries). A species whose only listed signature was its own basic
  move learns the basic move of its theme type at 5 instead (Duneskip,
  Tundrabit).
- **Moves:** four new moves shaped like 17 and 18 (damage, power 25, cost
  2, accuracy 900,000): 19 Fang (Ember, bleed 400,000), 20 Roll (Brine,
  bleed 400,000), 21 Headbutt (Quartz, stun 300,000; the proposal called it
  "Butt") and 22 Whistle (Gale, stun 300,000).
- **Locations:** six, from the proposal's section 8.1:

  | id | label | base level | useful depth | encounter | species |
  | --- | --- | --- | --- | --- | --- |
  | 0 | Eastern Hardwood Forest | 2 | 32 | 70% | 1–7 |
  | 1 | Great Plains | 6 | 32 | 80% | 8–13 |
  | 2 | Southern Swamp | 10 | 40 | 75% | 14–19 |
  | 3 | High Rockies | 14 | 48 | 55% | 20–25 |
  | 4 | Desert Southwest | 18 | 56 | 50% | 26–31 |
  | 5 | Arctic Tundra | 22 | 64 | 45% | 32–37 |

  Every location uses location 0's rarity weights, max depth 256 and a
  legendary ×2 bottom bonus.
- **Starters:** Leafdart (Moss), Slipwhisker (Brine) and Crackleear
  (Spark), a one-way type cycle.
- **Simulator teams** (`sim/teams.py`) were rebuilt from the new roster
  with the same roles.
- **Skin:** each location's backgrounds are tinted with its home type's
  hue, including location 0. Sprites still take their shape from type;
  per-species body plans are a follow-up.

Tests with hand-worked numbers now use the frozen ruleset, as the golden
vectors do. The live ruleset hash changed, so the saves made before it are
archived as `saves/*-ruleset-596b7561.json`.

**First look** (`python -m sim --locations all --sessions 10 --dives 3
--no-sweep`, level-10 `catchers_1` and `all_damage` teams): pushing to
depth 4 loses 0% of dives in the forest, 0–13% on the plains, 3–57% in the
swamp and the Rockies, 40–47% in the desert and 33–57% in the arctic.
Farming depth 0 stays safe almost everywhere, except `all_damage` in the
arctic (37% losses).

