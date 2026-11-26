# Engine format

This is the byte-level contract a port must reproduce. The rules are in
`prototype-spec.md` (including Appendix A). The golden vectors in
`tests/vectors/` are the final word.

## Canonical JSON

- Values: objects, arrays, strings, integers, `true` and `false`. No floats
  and no nulls.
- Integers are written in decimal with no sign, and lie in `[0, 2^63)`.
- Strings, keys included, use only printable ASCII (0x20 to 0x7E) except
  `"` and `\`. So no escaping is ever needed.
- Object keys are sorted by byte value. There's no whitespace anywhere.
- An optional field that is absent is left out of its object.
- Hashes are SHA-256 of the canonical bytes, written as lowercase hex.

A parser accepts whitespace (so `config/prototype.json` can be
pretty-printed) and rejects floats, nulls, negative numbers, NaN and
duplicate keys. Hashes are always taken over the canonical re-encoding.

## Hashes and the log

```
ruleset_hash = SHA256(canonical({"spec_version": "0.1.0", "config": <config>}))
seed         = SHA256(utf8("account:" + account_id))          (32 raw bytes)
genesis      = SHA256(canonical({"ruleset_hash": <hex>, "seed": <hex>}))
entry        = {"index": i, "prev_hash": <hex>, "action": <action>, "dice_round": r}
entry_hash   = SHA256(canonical(entry))
state_hash   = SHA256(canonical(state))
```

- `dice_round` is present exactly when the action is random. In the
  prototype it equals the entry index.
- `prev_hash` of entry 0 is the genesis hash. Each later entry's
  `prev_hash` is the previous entry's hash.
- The log head of a save is the hash of its last entry, or the genesis hash
  for an empty log.

A save file is `{"ruleset_hash": <hex>, "seed": <hex>, "log": [<entry>...]}`.

## Dice and rolls

```
MockDice.value(round) = SHA256(b"mock-dice" || u64_be(round))

roll(label, n):                       # uniform in [0, n), 1 <= n < 2^64
  counter = 0
  loop:
    h = SHA256(seed || log_head || dice_value || utf8(label) || u32_be(counter))
    x = u64_be(h[0:8])
    if x < (2^64 // n) * n: return x % n
    counter += 1

chance(label, p) = roll(label, 1_000_000) < p
```

`seed`, `log_head` (the entry's own hash) and `dice_value` are raw 32-byte
values here. A label is never used twice within one action. Because each
roll depends only on its label, skipping a roll never changes another one.

| Label | Bound | When |
|---|---|---|
| `encounter` | 1,000,000 | every search (including the one in a step) |
| `rarity` | sum of weights | on an encounter |
| `species` | species in the tier | on an encounter |
| `shiny` | 1,000,000 | on an encounter |
| `t{n}/catch` | 1,000,000 | a catch attempt |
| `t{n}/wild/move` | usable wild moves | the wild acts and has a usable move |
| `t{n}/{side}/accuracy` | 1,000,000 | a creature uses a move |
| `t{n}/{side}/crit` | 1,000,000 | a damage move hits |
| `t{n}/{side}/spread` | max - min + 1 | a damage move hits |
| `t{n}/{side}/stun` | 1,000,000 | a hit with a stun chance, target still standing |
| `t{n}/{side}/bleed` | 1,000,000 | a hit with a bleed chance, target still standing |

`n` is the battle turn, counting from 1. A forced switch isn't a turn.
`side` is `player` or `wild`: the creature that acts.

## Actions

Every action is an object with a `"type"` and its fields:

| type | fields | random |
|---|---|---|
| `choose_starter` | `species_id` | no |
| `set_party` | `creature_ids` (list) | no |
| `prepare_moves` | `creature_id`, `move_ids` (list) | no |
| `enter` | `location` (a location id) | no |
| `bank`, `exit` | none | no |
| `step_down`, `step_up`, `search` | none | yes |
| `use_move` | `move_id`, optional `target` (a fighter slot) | yes |
| `switch` | `slot` | yes in `battle`, no in `battle_forced_switch` |
| `catch` | none | yes |

## State

```
State    = {"phase", "next_id", "bank": [Creature], "party": [id], "carry": [Creature],
            "depth", "chain", "location"?: id, "battle"?: Battle}
Battle   = {"wild": Creature, "active": slot, "turn": n}
Creature = {"id", "species", "level", "xp", "hp", "pool", "known": [move], "prepared": [move],
            "shiny", "stunned", "stun_guard", "bleed"}
```

- `phase` is one of `setup`, `town`, `dive_idle`, `battle` or
  `battle_forced_switch`. `battle` is present exactly in the last two.
- `location` is the id of the location you're diving in. It's present
  exactly in `dive_idle`, `battle` and `battle_forced_switch`.
- `bank` is the collection, sorted by id. `party` lists creature ids, and a
  fighter slot is an index into it.
- A creature has fainted when `hp == 0`. Stats aren't stored. They're
  derived from the species and level.
- `stunned` means it will skip its next action. `stun_guard` counts the turn
  ends left during which it can't be stunned. It's set to
  `stun_immune_turns + 1` when the creature skips an action. `bleed` is the
  number of bleed turns left.
- Every stored integer lies in `[0, 2^32)`.

The initial state is
`{"bank":[],"carry":[],"chain":0,"depth":0,"next_id":0,"party":[],"phase":"setup"}`.
