# Proposal: trainer battles and items

Status: **built on 2026-11-26** with the owner's yes to the defaults in
section 7. The rules as built are spec Appendix B, and the values are in
`docs/tuning-log.md`. Differences from this draft:

- Trainer creatures don't take new ids. Each carries `next_id`, as a wild
  creature does, and the counter doesn't move.
- `tier_weights` covers every rarity tier, so a modder can allow rarer
  trainer creatures. This config gives rare and above weight 0.
- `level_offset` became `level_below_wild`, a non-negative number, so a
  team creature is never above the wild level.
- Trainers and items are optional config sections. A ruleset without them
  hashes and plays exactly as before, so no existing golden vector
  changed. A new `trainers` vector uses its own frozen ruleset.
- The later places start trainers deeper, with smaller teams, after a
  simulator check (tuning log).

The owner decided four things on 2026-11-26:

Owner decisions (2026-11-26):

1. **Items are in.** This reverses "No items, no money (decided)" in the
   design doc for items only. There is still no money, no currency and no
   store, and catching still uses no tools.
2. **Losing to a trainer is the same as losing to a wild creature.** You
   lose your carried creatures and your chain, exactly as `after_loss`
   says today.
3. **A trainer replaces some encounters past a depth.** Each location has
   a depth where trainers start and a share of encounters that become
   trainers from there on. The encounter roll and the number of searches
   don't change, so trainers add no extra wear.
4. **A trainer battle doesn't change the chain.** A win doesn't grow it.
   A loss breaks it, because every loss does.

Later, but kept in mind here: **stages**, fixed trainers at a set depth
that work like gym battles and give badges. Section 5 shows how they reuse
these rules.

---

## 1. When a trainer appears

`search()` today: roll `encounter`, then rarity, species, level and shiny.

New *proposed* order:

1. Roll `encounter` against `encounter_chance_ppm`, as now. No encounter
   means no battle, as now.
2. If `depth >= loc.trainers.min_depth`, roll `trainer` against
   `loc.trainers.share_ppm`. On a hit, the encounter is a trainer
   (section 2). Otherwise it's a wild creature, rolled exactly as now.
3. Above `min_depth` there's no `trainer` roll at all, so shallow searches
   use the same dice labels as today.

Starting values (*placeholder*):

| Location | `min_depth` | `share_ppm` | Team size weights (1 / 2 / 3) | `level_offset` |
|---|---|---|---|---|
| 0 Forest | 4 | 200000 | 900000 / 100000 / 0 | −2 |
| 1 Plains | 2 | 200000 | 700000 / 300000 / 0 | −1 |
| 2 Swamp | 2 | 220000 | 500000 / 500000 / 0 | −1 |
| 3 Rockies | 1 | 240000 | 300000 / 600000 / 100000 | 0 |
| 4 Desert | 1 | 240000 | 200000 / 600000 / 200000 | 0 |
| 5 Arctic | 1 | 250000 | 100000 / 600000 / 300000 | 0 |

So in the forest, about 1 in 5 encounters from depth 4 down is a trainer,
almost always with one creature, two levels below the wild level there.
Later places get bigger teams, at level, on top of their higher base
levels.

## 2. The trainer's team

*Proposed:*

- **Team size:** a weighted roll `trainer/size` over the location's team
  size weights.
- **Each creature:** a species from the location's common and uncommon
  tiers (tiers 0 and 1), weighted by `loc.trainers.tier_weights`
  (*placeholder* 700000 / 300000), labels `trainer/k/tier` and
  `trainer/k/species` for creature k.
- **Level:** `encounter_level(depth, chain) + level_offset`. It must come
  out at least 1. A config that could produce a lower level is rejected
  when it loads, never clamped.
- **Moves:** the 4 most recently learned at that level, as for wild
  creatures.
- **Never shiny.** No `shiny` roll is made, because these creatures can't
  be caught.
- **IDs:** each team creature takes the next creature ID when the battle
  starts, as a wild creature does. This keeps ID numbering in one rule.
- Creatures from rare tiers and above never appear in a trainer's team.
  Rarity stays something you find in the wild.

## 3. The battle

The battle reuses the wild battle turn for turn. The *proposed*
differences:

- **No catching.** `catch()` isn't a legal action in a trainer battle.
- **No fleeing**, as in every battle (decided).
- **The trainer's creatures come out in order.** When one faints, the next
  comes out at once. That uses no turn, the same as your forced switch.
  The trainer never switches by choice.
- **Opponent moves** are picked with the same uniform roll as a wild
  creature's.
- **Speed ties:** you act first, as against a wild creature. The design
  doc leaves the tie rule open only for PvP, where both sides are players,
  so this would be a new decided rule.
- **XP:** your active fighter gets XP for each opponent that faints, by
  the same formula as for a wild creature, times `trainer_xp_ppm`
  (*placeholder* 1500000, so 1.5×).
- **Winning:** you win when the last team creature faints. The chain stays
  as it was (owner decision 4). Then the item roll happens (section 4).
- **Losing** is the existing loss (owner decision 2).

New state:

- `Battle` gets `kind` (`"wild"` or `"trainer"`) and `bench`: the trainer's
  remaining creatures, in order.
- The phases stay the same: `battle` and `battle_forced_switch`.

## 4. Items

### 4.1 What items are

Items are numbered effects in config. They use only the effects the
engine already has: heal, revive, charges, and clearing a status.

| id | effect | amount (*placeholder*) |
|---|---|---|
| 1 | heal a fighter that hasn't fainted | 300000 ppm of max HP |
| 2 | heal a fighter that hasn't fainted | 700000 ppm of max HP |
| 3 | revive a fainted fighter | to 250000 ppm of max HP |
| 4 | refill a creature's charge pool | 500000 ppm of its maximum |
| 5 | clear stun and bleed | — |

Amounts round down like every ppm value (`ppm(max_hp, amount)`). Where an
amount must be at least 1, a config that could make it 0 is rejected when
it loads.

Display names live in `labels/`, like species and moves.

### 4.2 Getting items

*Proposed:* after a trainer win, roll `item` against
`loc.trainers.item_chance_ppm` (*placeholder* 500000 in the forest, rising
to 700000 in the arctic). On a hit, pick an item with a weighted roll
`item/pick` over `loc.trainers.item_weights`. Starting weights
(*placeholder*):

- Forest gives mostly item 1, some 4 and 5, and never 2 or 3.
- The weights shift toward 2 and 3 in later places.

**Stacks are capped:** at most `items.max_stack` of each item
(*placeholder* 9). A drop that would go over the cap is not given. That's
a stated rule, the same way a catch with full carry slots is refused, not
a silent clamp. The view says so ("stack full").

Wild creatures never drop items in this proposal. Trainers are the only
source.

### 4.3 Keeping items

*Proposed:*

- Items live in `State.items`: a sorted tuple of `(item_id, count)`
  pairs, with no zero counts.
- **Items aren't cargo.** You keep them through a loss, as you keep your
  fighters. The loss still costs your carry and chain.
- Items are soulbound like everything else earned (decided, under
  Ownership). There is no selling, buying or trading.

### 4.4 Using items

*Proposed:* new action `use_item(item_id, fighter_slot)`.

- **While diving and out of battle** (`dive_idle`), it's a non-random
  action. It needs no dice and no timestamp, like `prepare_moves`.
- **In battle** it's a trainer action, like `switch` and `catch`. It
  happens before moves, uses your turn, and the opponent still acts.
- **Not in town.** Banking already restores everything, so it would do
  nothing.
- It is **strict**: the action raises an error if you hold none of that
  item, if the target doesn't fit the effect (healing a fainted fighter,
  reviving one that hasn't fainted), or if it would do nothing (healing at
  full HP, clearing a creature with no status).

### 4.5 The balance risk

Heals weaken the wear clock, the thing that makes pushing deeper tense.
These levers keep it in check, all of them config:

- The drop chance and stack cap.
- Small heal amounts.
- Keeping revives out of early places.
- If needed, a per-dive limit `items.max_uses_per_dive`. It's not in the
  first cut, and the simulator would show whether it's needed.

The simulator will report items per 100 random actions and how far an
item-using strategy pushes versus one that saves its items.

## 5. Stages later (gym-like)

To check that this design leaves room for stages, without building them:

- A stage is a trainer with a **fixed team**: listed species, levels and
  moves in config, with no team rolls.
- It sits at a set depth in a location, for example its useful depth. It
  fights you the first time you search there, or when you choose a
  `challenge()` action.
- A win records a **badge** in state. Badges are already named in the
  design doc (Ownership; "Badge gates can come later").
- The battle code from section 3 runs it unchanged. Only how the team is
  chosen and what a win gives are new.

## 6. What changes in the engine contract

This is a rule change, so it gets called out:

- **Config:** add `trainers` to each location, add a top-level `items`
  section, and add `battle.trainer_xp_ppm`. The ruleset hash changes, so
  the current saves become unreplayable and get archived as before.
- **State:** add `items` and the `Battle` fields above. The canonical
  state form changes, so **every frozen golden vector's state hash
  changes**. The vectors will be regenerated and the change listed.
- **Actions:** add `use_item`. Legal actions per phase (spec §3.2) gain
  `use_item`, and lose `catch` in trainer battles.
- **Dice labels:** add `trainer`, `trainer/size`, `trainer/k/tier`,
  `trainer/k/species`, `item` and `item/pick`. Every existing label keeps
  its meaning.
- **Spec:** a new section for trainers and items, plus Appendix A entries.
  The design doc keeps the owner decisions above.
- **Clients:** the CLI and web show the trainer's team (how many are
  left), your items, and a Use item menu. The skin needs a trainer
  sprite and item icons.
- **Tests:** property tests that trainer battles never offer `catch`,
  that items never go negative or over the cap, and that a trainer win
  never changes the chain. Hand-worked tests cover each item effect.

## 7. Questions for the owner

1. Should items be kept through a loss (section 4.3, proposed: yes), or
   lost like cargo?
2. Should using an item in battle cost your turn (section 4.4, proposed:
   yes)?
3. Is the item list in 4.1 right for a first cut, or do you want other
   kinds? For example, a lure that raises rare odds for the next few
   encounters, or something that protects the chain.
4. Should wild creatures ever drop items, or only trainers (proposed: only
   trainers)?
5. You act first on speed ties against trainers (section 3): yes?
