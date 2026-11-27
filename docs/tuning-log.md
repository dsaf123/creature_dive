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


## 2026-11-26: make depth pay

**Why.** The first playtest of the biome roster found the player never went
deeper. In about 490 of the player's own actions across two saves there was
one step down, and it went straight back up. This held even after the depth
rail and the "↓N to fit" guide were on screen. The simulator agreed that
staying at depth 0 was the best strategy: farming depth 0 banked the most
rare-or-better creatures per 100 random actions, with no losses. Two
placeholders did it. The chain, which grows for free at depth 0 because
banking keeps it (decided), raised rare odds by 2% a step, far more than a
few steps of depth. And each step down and back up is a search (decided), so
a round trip to depth 8 meant about 11 battles without healing, losing
73–86% of dives.

**What changed** (placeholders only; every location):

| value | before | after |
| --- | --- | --- |
| `chain.rarity_boost_per_step_ppm` | 20,000 | 5,000 |
| `weights_shallow` | 700k / 220k / 70k / 10k / 0 | 800k / 170k / 30k / 0 / 0 |
| `encounter_chance_ppm` | 700k, 800k, 750k, 550k, 500k, 450k | 500k, 570k, 535k, 390k, 355k, 320k (about 5/7) |

`weights_deep`, useful depths, depth level divisors and base levels are
unchanged, so wild levels by depth and the deep rarity mix are the same as
before.

**Evidence.** A sweep of 17 variants, starting from both playtest parties
taken home to town, in the forest, 600 dives per cell. Rare-or-better
banked per 100 random actions (loss rate):

| strategy | player party, before | after | playtest party, before | after |
| --- | --- | --- | --- | --- |
| farm depth 0 | 1.52 (0%) | 0.46 (0%) | 2.21 (0%) | 0.66 (0%) |
| push to depth 4 | 1.19 (8%) | 0.61 (1%) | 1.73 (4%) | 1.00 (1%) |
| push to depth 6 | 0.49 (46%) | 0.56 (9%) | 1.09 (27%) | 0.98 (4%) |
| push to depth 8 | 0.10 (86%) | 0.30 (36%) | 0.29 (73%) | 0.64 (16%) |

Pushing to depth 4–6 now beats farming by about 1.3–1.5×, and depth 8 is a
gamble rather than a near-certain loss. Variants rejected: lowering the
chain boost or depth-0 rarity alone made farming worse without making depth
better; halving `useful_depth` would also have lowered every location's
wild level cap (the forest would top out at Lv 7 instead of 18); cutting
encounters to 4/7 made depth 8 almost safe.

**Costs.** Rare-or-better creatures are scarcer overall: the best strategy
now finds about half of what farming found before. The sweep covered only
the forest and two parties, each leaning on one strong fighter, played by
scripted strategies; the next playtest is the real check.

The ruleset hash changed (2563d92c to 7aac5882), so the saves made before it
are archived as `saves/*-ruleset-2563d92c.json`.

## 2026-11-26: trainers and items, first values

**Why.** The owner added trainer battles and items (spec Appendix B,
`docs/proposals/trainers-and-items.md`). Every number below is a new
placeholder. Ruleset 7aac5882 → **28e8c0ad**.

**Values.** The items are the same everywhere: `max_stack` 9. Mint Poultice
(id 1) heals 30% of max HP, Comfrey Salve (2) heals 70%, Smelling Salts (3)
revive at 25%, Spring Water (4) refills 50% of charges, and Willow Bark (5)
clears stun and bleed. Trainers use common and uncommon species only
(`tier_weights` 70/30/0/0/0) with `xp_ppm` 1.5×. Per location:

| location | min depth | share | team of 1 / 2 / 3 | levels below wild | item chance | item weights (ids 1–5) |
| --- | --- | --- | --- | --- | --- | --- |
| 0 Forest | 4 | 20% | 90 / 10 / 0 | 2 | 50% | 60 / 0 / 0 / 25 / 15 |
| 1 Plains | 3 | 20% | 80 / 20 / 0 | 2 | 55% | 55 / 5 / 0 / 25 / 15 |
| 2 Swamp | 3 | 22% | 70 / 30 / 0 | 2 | 60% | 45 / 15 / 5 / 20 / 15 |
| 3 Rockies | 2 | 24% | 60 / 38 / 2 | 2 | 65% | 35 / 25 / 10 / 20 / 10 |
| 4 Desert | 2 | 24% | 55 / 40 / 5 | 2 | 65% | 30 / 30 / 15 / 15 / 10 |
| 5 Arctic | 2 | 25% | 50 / 42 / 8 | 2 | 70% | 25 / 30 / 20 / 15 / 10 |

**Evidence.** The simulator ran with and without trainers on the same
seeds (100 sessions × 3 dives, teams catchers_1 and all_damage). The
"without" config is this one with `trainers` and `items` removed, and it
hashes to 7aac5882, the previous ruleset. The table shows loss rate when
pushing to depth 4, for catchers_1 and all_damage, without → with
trainers:

| location | without | first values | tuned (above) | trainer win rate |
| --- | --- | --- | --- | --- |
| 0 Forest | 0 / 0% | 0 / 0% | 0 / 0% | 100% |
| 1 Plains | 0 / 2% | 0 / 4% | 0 / 3% | 100% |
| 2 Swamp | 0 / 12% | 0 / 17% | 1 / 11% | 98–100% |
| 3 Rockies | 2 / 18% | 16 / 36% | 6 / 24% | 77–94% |
| 4 Desert | 12 / 15% | 34 / 32% | 20 / 25% | 75% |
| 5 Arctic | 6 / 42% | 32 / 57% | 19 / 51% | 34–72% |

Pushing to depth 8 in the forest got slightly safer with items: losses
fell from 11% to 9% for all_damage. The first values had teams of up to 3
at the full wild level, trainers from depth 1, and later places much
harder. The tuned values start trainers deeper, use smaller teams, and
keep every team 2 levels below the wild level.

**Costs and open points.** The last three places are still harder than
without trainers, partly because the simulator's fixed-level teams are
under-levelled there. Items given and used per dive are 0.06 / 0.03 at
forest depth 4 and about 0.5 / 0.3 at depth 8. Real play should decide the
next step.

**Saves.** `playtest.json` and `player.json` (ruleset 7aac5882) were
archived as `saves/<account>-ruleset-7aac5882.json`.
