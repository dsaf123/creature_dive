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
