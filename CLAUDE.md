# creature_dive

This is the prototype engine for a creature-collecting game whose rules can
be proven. Every outcome is an integer formula plus public dice, every save
is a replayable action log, and nothing can be bought or traded. This repo
is the **prototype**. Its job is to find out whether the core dive loop is
fun and to measure it. It also has to be built the way the release engine
will be.

## Read these first

- `docs/prototype-spec.md` is the exact rules and the engine contract. This
  is what you build.
- `docs/design-doc.md` is the full design and every decision behind it.
  Decisions marked "decided" are fixed. Values marked *placeholder* are
  tunable config.

If the two documents disagree, or if a rule is ambiguous, **stop and ask**.
Don't guess. Never change a decided rule on your own. Placeholder values
can be tuned in the config.

## Non-negotiable engine rules

1. `step(config, state, action, dice)` is pure. No clock, no I/O, no
   `random`, no global state.
2. **Integers only.** No floats, no `/` (true division), no `round()`.
   Odds and multipliers are in ppm (1,000,000 = 1×). Floor division
   happens in the documented order.
3. **Strict.** An invalid action or a value out of range raises an error.
   Never clamp silently, never coerce, never "fix up" state.
4. **Immutable data.** Every state, config, and action is frozen.
5. **Canonical JSON plus SHA-256** for config, state, and log hashing,
   exactly as the spec describes. Any language must be able to reproduce
   the hashes.
6. **The engine knows IDs and numbers, never names.** Display names live
   in `labels/`, which only the CLI reads.
7. **Config, not constants.** Every tunable number lives in
   `config/prototype.json`, so modders can change any value without
   touching code.
8. **Standard library only** in `engine/`. The dev dependencies are
   `pytest` and `hypothesis`; `ledger/` also uses `eth-account`.

## Scope

Build: the engine, mock dice, the save log and replay, the CLI you can
play, the simulator with its report, the tests, and the golden vectors.

Don't build: co-op, PvP, cards, eggs, social features. (Multiple
locations were added on 2026-11-25 with the owner's go-ahead; see spec A.4.
A procedural skin and web client exist outside `engine/` at the owner's
request. Chat rooms, one per place plus town, were added on 2026-11-27 at the
owner's request, outside `engine/`; see `web/chat.py`. Friends as a private
star on a chat name, seen only by the player who stars, were added on
2026-11-28 at the owner's request. Nothing else social.)

**Test-network timestamps (owner, 2026-11-27).** `ledger/` timestamps random
actions on a public **test network** (Base Sepolia) through a relay, with
drand's public dice, and records what every posting costs. It lives outside
`engine/`, which stays unchanged and standard library only; `ledger/` may use
`eth-account`. Test networks only: no real-network transactions, no contracts
holding value. See `docs/proposals/anchoring-cost.md`.

## Tone

The project is built by someone who loves math and systems. It isn't a
crypto project. In code, comments, docs, and CLI text, use: account (not
wallet), public dice (not beacon), timestamp (not anchor), card (not NFT),
and print a card (not mint). Don't mention prices, tokens, or speculation in
the game. The one exception is the cost record (`/costs`, `python -m ledger
costs`): it shows what running the game costs, in dollars, like a hosting
bill (owner, 2026-11-27).

## Working style

- Plan first, then build in small milestones. After each milestone, run
  the tests.
- Write tests alongside the code. Property tests check the invariants
  listed in the spec. A purity test guards `engine/`.
- After the engine is stable, generate the golden test vectors and freeze
  them. If a vector changes, a rule has changed: call it out explicitly.
- Keep the engine small and readable. It's meant to be formally verified
  later, so clarity matters more than cleverness.

## Commands (once they exist)

- `python -m pytest` runs every test.
- `python -m cli` plays a dive.
- `python -m sim --help` runs the simulator.
