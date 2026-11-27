# Prototype build spec

This is the build spec for the prototype engine. It turns the decisions in
`design-doc.md` into exact rules. Where the two disagree, `design-doc.md`
holds the decision and this file holds the exact mechanics. Values marked
**placeholder** are tunable config, not decisions.

Spec version: `0.1.0`

---

## 1. Goal

The question to answer is whether the game is fun, using measurements. The
prototype has to answer:

1. Does the choice between pushing deeper and banking feel tense, or does
   one strategy always win?
2. Do party roles (tank, healer, damage, catcher, stunner, bleeder) matter?
3. What do depth, chains, and wear add up to in practice?
4. How many random actions (each one needs a timestamp, so each one costs
   ledger fees) does a dive or session produce?

**In scope:** a few locations (A.4), single-player dives, battles, catching,
chains, banking, leveling, a text client you can play, and a simulation
harness.

**Out of scope (do not build):** co-op, PvP, cards, eggs, the ledger or any
blockchain code, skins and art, social rooms.

---

## 2. Engine contract

```
new_state = step(config, state, action, dice)
```

- `step` is a pure function. It never reads the clock, does no I/O, and never
  calls a random number generator. All randomness comes from `dice`.
- **No floats anywhere in the engine.** Integer arithmetic only, with
  explicit floor division (`//`). Never use true division (`/`), `float`,
  `round`, or `math` float functions in engine code.
- **Strict validation.** An action that isn't valid in the current state
  raises an error. A value outside its declared range raises an error. The
  engine never clamps, never coerces, and never guesses. The only clamps
  allowed are the ones written into a formula in this spec, such as "up to
  a cap".
- **Integer bounds.** Every stored value fits in `[0, 2^32)` unless declared
  otherwise. Every intermediate product fits in `[0, 2^63)`. Check this in
  the arithmetic helpers so a port to a fixed-width language behaves the
  same way.
- **Immutable data.** State, config, and actions are frozen data structures.
  `step` returns a new state and never mutates its inputs.
- **Engine only.** The engine knows IDs and numbers. It never contains
  names, flavor text, or display logic. Display names for the prototype live
  in a separate, non-canonical labels file that the CLI uses.

### 2.1 Canonical serialization and hashing

- **Canonical JSON:** UTF-8, object keys sorted, no insignificant
  whitespace, integers only, arrays in their defined order, no floats, and
  no nulls unless the schema allows them.
- **Hash:** SHA-256, written as lowercase hex.
- `ruleset_hash = SHA256(canonical({"spec_version": "0.1.0", "config": <config>}))`
- `state_hash = SHA256(canonical(state))`
- Each log entry is `{"index", "prev_hash", "action", "dice_round"}`, where
  `dice_round` is present only for random actions.
  `entry_hash = SHA256(canonical(entry))`. The genesis `prev_hash` is
  `SHA256(canonical({"ruleset_hash", "seed"}))`.
- `log_head` for a random action is the `entry_hash` of the entry that
  contains that action. This means the action is committed before its dice
  are read.

### 2.2 The dice

- A **dice source** maps a round number to a 32-byte value.
  - `MockDice`: `value(round) = SHA256(b"mock-dice" || u64_be(round))`.
  - Later, a drand source returns that round's randomness bytes. Leave the
    interface open for it, but don't build it now.
- **Assigning rounds in the prototype:** a random action gets
  `dice_round = entry index`. The real system will instead assign the first
  eligible round after the timestamp. Keep that assignment behind an
  interface.
- **Deriving a roll:** `roll(label, n)` returns a uniform integer in
  `[0, n)`.
  ```
  counter = 0
  loop:
    h = SHA256(seed || log_head || dice_value || utf8(label) || u32_be(counter))
    x = u64_be(h[0:8])
    limit = (2^64 // n) * n
    if x < limit: return x % n
    counter += 1
  ```
  This is rejection sampling, so the result has no modulo bias, and any
  language can reproduce it.
- **Labels** are unique within an action and describe what the roll is
  for, for example `"encounter"`, `"rarity"`, `"species"`, `"shiny"`,
  `"t3/player/accuracy"`, `"t3/wild/crit"`, `"t3/wild/move"`,
  `"t3/player/spread"`, `"t3/catch"`. Never reuse a label within an action.
- `seed = SHA256(utf8("account:" + account_id))`. In the prototype,
  `account_id` is any string.

### 2.3 The save

- A save is `(ruleset_hash, seed, log)`. State is never stored. It is always
  rebuilt with `replay(config, seed, log, dice)`. Snapshots are allowed as a
  cache, but they must match a replay.
- **Random actions** are `search()`, `step_down()`, `step_up()` (each step
  includes a search), and every battle turn (`use_move`, `switch`,
  `catch`, and `use_item` in battle). Everything else is **non-random**,
  including the free forced switch and `use_item` outside battle: they use
  no dice and need no timestamp.

---

## 3. Game rules

### 3.1 Phases and actions

The state is always in exactly one phase. Each action is valid only in the
phases listed for it.

| Phase | Valid actions |
|---|---|
| `setup` (new save) | `choose_starter(species_id)` (non-random) |
| `town` (not in a location) | `set_party(creature_ids)`, `prepare_moves(creature_id, move_ids)`, `enter(location)` |
| `dive_idle` (in a location, not in battle) | `step_down()`, `step_up()`, `search()`, `prepare_moves(...)`, `bank()` (depth 0 only), `exit()` (depth 0 only), `use_item(item_id, fighter_slot)` (non-random, B.4) |
| `battle` | `use_move(move_id, target?)`, `switch(fighter_slot)`, `catch()` (wild battles only), `use_item(item_id, fighter_slot)` (B.4) |
| `battle_forced_switch` (active fighter fainted, others still able to fight) | `switch(fighter_slot)` (free, uses no turn) |

- `enter(location)` puts you in that location at depth 0 with chain 0. An
  unknown location id is an error. It's non-random.
- `step_down()` and `step_up()` change depth by exactly 1 (it can't go below
  0 or above `max_depth`), and then perform a search at the new depth.
  These are random actions.
- `search()` searches at the current depth without moving. It's a random
  action.
- `bank()` (depth 0 only, non-random): every creature in carry slots goes
  into the collection, all fighters return to full HP and are revived,
  every charge pool refills, and status effects clear. The chain is
  **not** reset by banking.
- `exit()` (depth 0 only, non-random): returns to `town`. It does **not**
  bank automatically, so call `bank()` first. Exiting with creatures still
  in carry slots is an error, which keeps the rule simple and strict.
  Exiting leaves the location and resets the chain.
- `prepare_moves` is allowed outside battle (in town and while diving).
  It's never allowed in battle.

### 3.2 Party

- `fighter_slots = 8`. The party is up to 8 banked creatures. Fighters are
  never at risk: a loss never removes them.
- `carry_slots = 8`. Creatures caught on the current dive go here. They
  can't fight, and they're lost on a loss.
- A fainted fighter stays fainted until `bank()` or a revive move.
- **Loss** happens when every fighter has fainted.

### 3.3 Creatures and stats

- Stats are HP, ATK, DEF, and SPD.
  `stat(level) = base + base * level // 50`. **placeholder**
- `level_cap = 50` **placeholder**. Experience: the active fighter gains
  `enemy_level * 10` XP when it wins. Reaching level L takes `L*L*10` total
  XP **placeholder**. On level-up, recompute stats. Current HP goes up by
  the same amount max HP went up. Moves the species learns at the new level
  are added to its known moves.
- Known moves: every move the creature has ever learned. Prepared moves:
  up to 4 of the known moves.
- **Charge pool:** `pool_max = species.base_pool + level // 5`
  **placeholder** (base pool around 30). One shared pool per creature per
  dive. Every move has a `cost`. You can only use a move you can afford.
  Swapping moves never adds charges.
- **Basic strike:** every creature always has a basic strike (power 15,
  cost 0, accuracy 1,000,000, typeless, so always 1×). It's usable only
  when none of the creature's prepared moves are affordable.
- Every species has a rarity tier (common, uncommon, rare, epic, or
  legendary), one type (T0 to T5), a learnset, a base pool, and an
  optional `catcher` trait.
- Shiny is a flag set when a creature is generated. It has no effect on
  stats in the prototype.
- Starter: the player chooses one species, which starts at level 5.
  Starters are non-random, so their stats are fully determined by species
  and level.

### 3.4 Encounters

These rules apply to every search, whether it's a `search()` or the search
that comes with a step. Every value below that isn't a chain value belongs
to the **current location** (A.4): its encounter chance, weights, useful
depth, max depth and bonus, species and base level.

1. Roll `encounter` from 1,000,000. An encounter happens if the roll is
   less than `encounter_chance` (700,000 in location 0, **placeholder**). If there's no
   encounter, the action ends.
2. **Rarity weights:** let `d = min(depth, useful_depth)`. For each tier,
   `w = w0 + (w1 - w0) * d // useful_depth`, where w0 is the weight at
   depth 0 and w1 the weight at useful depth. Then apply the chain boost: let
   `mult = 1_000_000 + min(chain * 20_000, 1_000_000)` (in ppm, so it runs
   from 1× up to 2×). The rare, epic, and legendary weights each become
   `w * mult // 1_000_000` **placeholder**. At `depth == max_depth`, the
   legendary weight is doubled **placeholder**. Pick the tier with a
   weighted roll over the summed weights (`rarity`). If the summed weight
   is 0, that's an error.
3. **Species:** pick uniformly among the location's species in that tier
   (`species`). An empty tier with a nonzero weight is a config error, and
   config validation must catch it at load time.
4. **Level:** `base_level + min(depth, useful_depth) // 2 + chain // 5`
   (`base_level` is 2 in location 0), capped at
   `level_cap` **placeholder**.
5. **Shiny:** roll from 1,000,000. The creature is shiny if the roll is
   less than `min(244 + 20 * chain, 2441)` **placeholder**.
6. **Wild prepared moves:** the 4 most recently learned moves at its level.
   Wild creatures have charge pools too.
7. Enter `battle`. The player's active fighter is the first fighter that
   hasn't fainted.

### 3.5 Battle turns

Each turn is one random action. The player submits one of the following:

- `use_move(move_id, target?)`: the move must be prepared and affordable,
  or be the basic strike when nothing is affordable.
- `switch(fighter_slot)`: switch to a fighter that hasn't fainted.
  **This uses the turn.**
- `catch()`: only allowed when at least one carry slot is free. **This uses
  the turn.**

The turn resolves in this order:

1. **Trainer actions first:** a switch or a catch resolves before any
   moves.
   - **Catch:**
     `p = base[rarity] + hp_bonus * (max_hp - hp) // max_hp + catcher_bonus`,
     capped at `catch_cap`. Roll `catch` from 1,000,000. Success means the
     creature goes into a carry slot, the chain goes up by 1, and the
     battle ends with no XP. On a failure, the wild creature still acts.
   - `catcher_bonus`: count the party fighters that have the `catcher`
     trait and haven't fainted, up to 3. The first adds 100,000, and each
     one after adds half of the previous amount (floor division).
     **placeholder**
2. **Moves:** the faster creature acts first. If speeds are tied, the
   trainer's creature acts first. The wild creature picks its move with a
   uniform roll over its affordable prepared moves (`wild/move`), falling
   back to the basic strike.
3. **Stun:** a stunned creature skips its action this turn, and then
   cannot be stunned during the next turn (no stun-locking).
4. **Using a move:** pay its cost, then roll accuracy. On a hit:
   - **Damage moves:** `raw = max(1, power * ATK // (ATK + DEF))`, then
     multiply by the type multiplier, then the crit multiplier (crit roll:
     62,500, 1.5×), then the spread (uniform in `[850_000, 1_000_000]`).
     Use `x * m // 1_000_000` at each step. The final damage is
     `max(1, result)`. HP can't drop below 0.
   - **Status chances:** each move can carry a stun chance and/or a bleed
     chance, rolled on a hit.
   - **Heal:** restores `max_hp * 250_000 // 1_000_000` to a target fighter
     that hasn't fainted, without going over max HP **placeholder**.
     Using it on a fainted target is an error.
   - **Revive:** brings back a fainted target with
     `max_hp * 250_000 // 1_000_000` HP **placeholder**. Using it on a
     target that hasn't fainted is an error.
   - Heals and revives can target any fighter in your party, not only the
     active one.
5. **Faint checks:** check after every damage event. If the wild creature
   faints, the player wins: the active fighter gets XP, the chain goes up
   by 1, and the battle ends. If the player's active fighter faints and
   other fighters are still able to fight, the state moves to
   `battle_forced_switch`. If every fighter has fainted, it's a **loss**.
6. **Bleed:** at the end of the turn, a bleeding creature loses
   `max_hp * 62_500 // 1_000_000` HP (at least 1) and its bleed duration
   goes down by 1 (a bleed lasts 3 turns). Applying bleed again resets the
   duration instead of stacking. Bleed ticks are applied player side
   first, then wild side. Run the faint checks again afterwards.
7. When a battle ends, all status effects clear **placeholder**.

**Type chart:** the 6 types form a ring. A type deals 2× (2,000,000)
damage to the next two types in the ring (i+1 and i+2) and ½× (500,000) to
the type three steps away (i+3), all mod 6. Everything else is 1×. There are
no immunities.

### 3.6 Loss

- Every carried creature is lost and the chain resets to 0.
- **After a loss** (placeholder, still an open question): the player goes
  back to depth 0, all fighters are restored as if they had banked, and the
  state returns to `dive_idle`. Make this behavior a config flag so it can
  be compared with other options later.

---

## 4. Config

- The config is a single canonical JSON file: `config/prototype.json`. It
  holds every tunable number from `design-doc.md`, the placeholder species
  and moves, and each location's encounter tables. The ruleset hash comes
  from this file.
- Validate it at load time. Errors include: a weight tier that has a
  weight but no species, a move ID referenced in a learnset that doesn't
  exist, a value outside its declared range, and a missing key. Unknown
  keys are also errors.
- Write the placeholder content yourself, following these guidelines:
  - About 14 species covering every role (tank, damage, fast, healer,
    catcher, stunner, bleeder), with every type covered and 1 legendary.
  - About 18 moves: two damage moves per type (a reliable one, around power
    35, accuracy 950,000, cost 1; and a strong one, around power 60,
    accuracy 800,000, cost 3), plus stun, bleed, heal, and revive moves.
  - Base stats should range from about 20 to 90.
  - Keep display names in `labels/prototype-labels.json`, never in the
    config.
  - Since 2026-11-26 the content is the biome roster instead
    (`docs/proposals/biome-roster.md`): 37 species and 6 locations drawn
    from US biomes, one legendary per location, and 22 moves (the 18 above
    plus four stun and bleed moves of the same shape as moves 17 and 18).
    It is still placeholder content, tunable in the config.
- Modders should be able to change any value just by editing the config.
  Never hard-code a number in the engine that belongs in the config.

---

## 5. Verification

- **Golden test vectors:** `tests/vectors/*.json`, each containing
  `{ruleset_hash, seed, actions, expected_log_head, expected_state_hash}`.
  Generate them once, freeze them, and check them in tests. They're the
  contract any future port has to reproduce.
- **Property tests** (hypothesis), checking these invariants across random
  valid action sequences:
  - Replay is deterministic: the same inputs always give the same state
    hash.
  - HP stays in `[0, max_hp]`, depth stays in `[0, max_depth]`, and depth
    changes by at most 1 per action.
  - Carry slots never exceed 8, and fighters never exceed 8.
  - A fainted fighter stays fainted until a bank or a revive.
  - Banked creatures are never removed.
  - A loss always empties carry slots and resets the chain.
  - A charge pool is never negative.
  - Every invalid action raises an error and leaves the input state
    unchanged.
- **Purity checks:** a test that fails if the engine package imports
  `random`, `time`, `datetime`, or `os`, uses float literals, or uses true
  division.

---

## 6. Front ends

- **CLI** (`cli/`): a text client you can play. It shows depth, chain,
  party HP and charges, carry slots, the current battle, and the actions
  available. It reads display names from the labels file. Saves are a
  JSON log on disk, and the CLI replays the log when it loads.
- **Simulator** (`sim/`): runs many seeds and dives under scripted
  strategies, using the same engine. Strategies:
  - `bank_after_n_catches(n)`
  - `push_to_depth(x)`
  - `bank_below_hp(pct)`
  - `bank_after_k_faints(k)`
  - `greedy` (always step down)

  Team compositions to compare: all damage, a tank plus 2 healers, and 0,
  1, 2, or 3 catchers. Each simulated session is multiple dives with
  leveling carried between them.
- **Simulator report:** for each strategy and team, report the loss rate,
  maximum depth reached (mean and percentiles), creatures banked per dive,
  the rarity mix of banked creatures, chain length distribution, turns per
  dive, **random actions per dive and per session (the timestamp count)**,
  and creatures banked per random action. Write the results to CSV and
  print a summary table. Include a view of how outcomes change with
  depth, so it's visible whether a sweet spot exists.

---

## 7. Suggested layout

```
engine/      pure rules: state, actions, step, replay, dice, hashing, config validation
cli/         text client (reads labels, saves a JSON log)
sim/         strategies, runner, report
config/      prototype.json (canonical ruleset config)
labels/      prototype-labels.json (display names, not canonical)
tests/       unit tests, property tests, purity checks, golden vectors
docs/        design-doc.md, prototype-spec.md
```

Use Python 3.12 or newer. The engine uses the standard library only. Dev
dependencies: `pytest` and `hypothesis`.

---

## Appendix A. Clarifications (resolved 2026-11-25)

These answers settle the questions raised before the build. They are part
of the spec. The byte-level formats are in `docs/engine-format.md`.

### A.1 Contradictions

1. **Revive exists.** A fainted fighter stays fainted until `bank()`, a
   revive move, a loss restore (§3.6) or `enter()` (A.2.11).
2. **The depth invariant doesn't apply to a loss.** A loss can move the
   player from any depth straight to depth 0.
3. **Rarity interpolation** is computed as
   `w = (w0 * (U - d) + w1 * d) // U` with `U = useful_depth`. This is
   identical to `w0 + (w1 - w0) * d // U` under floor division, but every
   intermediate value stays non-negative.
4. **Bleed faint checks** run after each tick: player side first, then wild
   side. If the player's last fighter faints from its tick, the battle is a
   loss before the wild side ticks.
5. **Starters are non-random** and never shiny.

### A.2 Rules

6. **Stun timing.** A stun applies to the target's next action, which can be
   later in the same turn. When a creature skips an action because it was
   stunned, it can't be stunned again for the rest of that turn and the
   whole of the next turn (`stun_immune_turns`, default 1).
7. **Statuses and switching.** Stun, stun immunity and bleed stay on the
   creature while it's benched and are frozen there: bleed ticks and the
   immunity countdown only advance for the two active creatures. Fainting
   clears that creature's statuses.
8. **Move kinds.** Each move has a `kind`: `damage`, `status`, `heal` or
   `revive`. Status moves deal no damage. Stun and bleed chances are rolled
   on a hit, and only if the target hasn't fainted from that hit.
9. **Usable moves.** A prepared move is usable if it's affordable and has a
   valid target. The basic strike is usable only when no prepared move is
   usable. The wild creature picks uniformly among its usable prepared
   moves: its heal targets itself, and its revive is never usable. Healing
   a fighter at full HP is allowed and has no effect.
10. **Basic strike** goes through the normal damage pipeline, crit and
    spread included, with a fixed 1× type multiplier and no same-type
    bonus. Its numbers are in the config.
11. **`enter()` starts every party fighter fresh:** full HP and charges,
    revived, statuses cleared.
12. **`after_loss`** is a config value: `"depth0_restored"` (the default,
    §3.6) or `"town"` (restored, back in town). XP earned on the dive is
    kept either way.
13. **Leveling.** One win can raise several levels. The charge pool grows by
    the same amount its maximum grows, as HP does. XP keeps accumulating at
    the level cap but the level doesn't rise. Newly learned moves become
    known, not prepared.
14. **XP when the active fighter has fainted** (for example, the wild
    creature knocks it out and then dies from bleed): the chain still goes
    up by 1, and no one gets XP.
15. **A mid-turn faint** doesn't end the turn. The rest of the turn still
    resolves (bleed ticks included), then the state moves to
    `battle_forced_switch`.
16. **Creature IDs** come from a counter in the state, starting at 0 for the
    starter. A wild creature is given the next ID when the encounter starts,
    and the counter only advances if it's caught.
17. **Caught and wild creatures** have XP `L*L*xp_level_factor` for their
    level L, know every move learned up to L, and have the 4 most recently
    learned moves prepared. Moves learned at the same level keep their
    learnset order.
18. **Action constraints.** `prepare_moves` takes 1 to `prepared_moves`
    distinct known moves, in the given order. During a dive it only works on
    party fighters. `set_party` takes 1 to `fighter_slots` distinct banked
    creature IDs. `choose_starter` puts the starter in the party.
19. **Starters** are limited to the config's `starter_species` list.
20. **Same-type bonus** is in the config (`same_type_bonus_ppm`, 1,000,000 =
    off). It applies after the type multiplier and before the crit, when the
    move's type equals the attacker's species type. `switch_costs_turn` and
    `move_swap_in_battle` aren't config values: the spec fixes both.

### A.3 Readings made during the build

These follow the literal text of the spec. They're listed so they can be
checked.

- A bleed applied during a turn ticks at the end of that same turn, which
  counts as the first of its 3 turns.
- Every move rolls accuracy, including heals, revives and the basic strike
  (an accuracy of 1,000,000 always hits).
- A caught creature goes into its carry slot fully restored (full HP and
  charges, no statuses).
- The battle ends the moment the wild creature faints, a catch succeeds or
  the last fighter faints. Nothing later in that turn resolves.

### A.4 Locations (added 2026-11-25)

The prototype now has several locations. Decided with the project owner:

1. **Locations differ in everything a location holds:** base wild level
   (before depth), which species live in each rarity tier, useful depth,
   the max-depth bonus, the rarity weights and the encounter chance. Every
   one of those is per-location config; the numbers are placeholders.
2. **All locations are open from the start.** There are no unlocks.
3. **Travel goes through town:** `exit()` at depth 0, then
   `enter(location)`. Entering any location starts at depth 0 with chain 0,
   which is how "traveling ends the chain" (design doc) applies here.
4. The state stores `location` exactly while diving (`dive_idle` and the
   battle phases). A loss with `after_loss = "depth0_restored"` keeps you in
   the same location; `"town"` leaves it.
5. Every location has the same number of rarity tiers: one per entry of
   `catch.base_ppm`. Each location needs a nonzero total weight at depth 0
   and at its useful depth, and species for every tier it can roll.
6. Location 0 keeps the single location's original numbers.

## Appendix B. Trainers and items (added 2026-11-26)

Decided with the project owner on 2026-11-26: items are in (reversing "no
items"; there is still no money or store), a trainer replaces some
encounters past a depth, a trainer loss is an ordinary loss, and a trainer
battle never changes the chain except that a loss breaks it. The rest of
this appendix is the rule as built; every number is a placeholder in
config. The draft and its reasoning are in
`docs/proposals/trainers-and-items.md`.

Both config sections are **optional**. A location without `trainers` has
no trainer roll at all, and a config without `items` has no items. A state
holding no items omits `items`, and a wild battle omits `bench`, so a
ruleset without either has exactly the canonical forms, rolls and hashes it
had before this appendix (the golden vectors are unchanged).

### B.1 Config

Per location, optional `trainers`:

| key | meaning |
|---|---|
| `min_depth` | trainers can appear at this depth and below |
| `share_ppm` | the chance an encounter there is a trainer |
| `team_size_weights` | entry i weights a team of i + 1 creatures |
| `tier_weights` | one weight per rarity tier, for each team creature |
| `level_below_wild` | team level = the wild encounter level there minus this |
| `xp_ppm` | XP multiplier for each team creature that faints |
| `item_chance_ppm` | the chance a trainer win gives an item |
| `item_weights` | one weight per item kind, in `items.kinds` order |

Top-level, optional `items`: `max_stack` (the most of one item you can
hold) and `kinds`, each `{id, effect, amount_ppm}` with `effect` one of
`heal`, `revive`, `charges`, `cure`.

Load-time checks (ConfigError): `min_depth <= max_depth`; nonzero total
team size and tier weights; a species for every tier with a weight;
`tier_weights` and `item_weights` have the right lengths; the shallowest
possible team level, `min(base_level + min(min_depth, useful_depth) //
depth_level_divisor, level_cap) - level_below_wild`, is at least 1;
`item_chance_ppm > 0` needs a nonzero item weight; item ids are unique; a
cure has `amount_ppm` 0 and every other effect at least 1; a revive item
brings every species back with at least 1 HP (as for revive moves).

### B.2 Encounters

`search()` rolls `encounter` as in §3.4. On an encounter, if the location
has `trainers` and `depth >= min_depth`, roll `trainer` against
`share_ppm`. On a hit the encounter is a trainer:

1. `trainer/size`: weighted roll over `team_size_weights`; size = index + 1.
2. For each creature k from 0: `trainer/{k}/tier` (weighted roll over
   `tier_weights`), then `trainer/{k}/species` (uniform over that tier's
   species in location order).
3. Every team creature has level `encounter_level(depth, chain) -
   level_below_wild` (§3.4), the newest moves prepared, full HP and
   charges, and is never shiny (no `shiny` roll). Each carries id
   `next_id`, as a wild creature does, and `next_id` doesn't move: team
   creatures can never be caught.
4. The battle starts with the first team creature out and the rest in
   `battle.bench`, in order. The active fighter is chosen as in §3.4.

On a `trainer` miss, the wild encounter is rolled exactly as in §3.4. Above
`min_depth` there is no `trainer` roll.

### B.3 Trainer battles

Turns resolve exactly as in §3.5, with the trainer's creature in the wild
creature's place (it picks moves the same way, and you win speed ties).
The differences:

1. `catch()` isn't valid.
2. When the foe faints and `bench` isn't empty, the active fighter (if it
   hasn't fainted) gets the foe's XP times `xp_ppm`, the next bench
   creature comes out, and **the turn ends there**, as it would have if
   the battle had ended. The turn counter still advances. The phase is
   `battle_forced_switch` if the active fighter has fainted, otherwise
   `battle`.
3. When the last foe faints, you win: the same XP, then the battle ends
   with **the chain unchanged**. Roll `t{n}/item` against
   `item_chance_ppm`. On a hit, `t{n}/item/pick` is a weighted roll over
   `item_weights` and you get one of that item, unless you already hold
   `max_stack` of it, in which case nothing is given.
4. A loss is the loss of §3.6. Items are kept.

### B.4 Items

`state.items` lists the items you hold as `{item, count}`, sorted by item
id, each count at least 1; it's omitted when you hold none. Items aren't
cargo: banking, losing, entering and exiting never change them.

`use_item(item_id, fighter_slot)` spends one item on one fighter. It's
valid only if you hold that item and it would do something:

| effect | valid target | result |
|---|---|---|
| `heal` | not fainted, below max HP | HP + max(1, ppm(max_hp, amount)), up to max HP |
| `revive` | fainted | HP = ppm(max_hp, amount) |
| `charges` | not fainted, below its full pool | pool + max(1, ppm(pool_max, amount)), up to full |
| `cure` | not fainted, stunned or bleeding | stun and bleed clear |

- In `dive_idle` it's non-random and takes no dice.
- In `battle` it's a trainer action like `switch`: it resolves first, uses
  your turn (your creature doesn't move), and the foe still acts. It's
  random because the turn is.
- It isn't valid in `town`, `setup` or `battle_forced_switch`.

`legal_actions` lists item uses after the phase's other actions: held
items in id order, and for each, fighter slots in order.

