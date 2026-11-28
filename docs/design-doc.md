# Creature Game — Design Doc

Nov 25, 2026 · @Andrew Henningsen

## Concept

A Pokémon-style creature-collecting game set in one shared world, where every outcome can be checked by anyone, and the goal is to collect them all. The rules are open and run with no payments and no marketplace. Continuing with your wallet should always beat starting a new one.

**Design pillars**

- **Verifiable:** any action can be replayed and checked against public rules and public randomness.
- **No rerolling:** you can't preview a wallet's luck, so a fresh wallet is just a fresh start, not a shortcut.
- **Non-zero-sum:** no player, bot, or wallet with money behind it can take anything from someone else's game.
- **Hands-off author:** the developer publishes the rules, takes no payments, and runs no marketplace.

## Principles

1. **Math you can check.** Every rule is a published formula over integers. No floats, no hidden state, no server-side secrets. Anyone who replays the same save gets exactly the same result, down to the last bit.
2. **The save is the log.** Every outcome can be replayed from the log plus public randomness.
3. **Fair by construction.** Nothing can be bought. Nothing earned can be traded. No player can take anything from another.
4. **Small and strict.** Use the smallest rule set that's fun. Every rule has to justify itself, because every rule has to be proven. The engine never quietly clamps or corrects a bad value: an invalid state or action is an error.
5. **Frozen rules, open config.** A ruleset never changes once it's published. Its tunable values live in a config that is part of the ruleset's identity, so a mod can be as small as a new config with a new hash.
6. **Presentation is someone else's job.** The engine knows IDs and numbers, never names, art, or sound.
7. **Tech, not tokens.** The public ledger and the public randomness are plumbing. The docs explain them openly, but they're never the pitch. No prices, no speculation, no investment language, nothing to buy. The project should read as what it is: someone who loves math and systems building a game whose rules can be proven.
8. **Respect the player's time.** Progress is measured in turns, not hours. No timers, no energy meters.

**Vocabulary.** These terms set the tone. They don't hide anything, and the docs still say plainly that the ledger is a blockchain.

| Avoid | Use instead |
| --- | --- |
| blockchain, on-chain | public ledger, timestamped |
| wallet | account |
| NFT, token, mint | card, print a card |
| gas, fees | ledger cost (kept out of the UI) |
| beacon, drand round | public dice, dice round |
| anchor | timestamp |

## Randomness model

How randomness works:

- **One shared world. The wallet seed has no gameplay meaning.** Every player explores the same world with the same encounter tables. A per-wallet seed, `hash(account_address)`, exists only so that two players who take the same action in the same round still get different results.
- **Luck comes from randomness that doesn't exist yet.** Each meaningful action (an encounter, a throw, a hatch) is committed first. Its outcome is derived from `hash(wallet_seed, state, action, beacon[N+k])`, where the beacon is a public randomness source such as drand or a VRF. Never use block hashes, because validators can nudge them.
- **Starter (decided):** each player chooses their starter species when they register. Now that the world is shared, this is the first decision that gives a save its own identity. Anything random about the starter follows the usual beacon rules.

Because the inputs to future outcomes aren't known yet, no one can simulate a wallet ahead of time, and rerolling turns into simply playing the game again.

## Ownership

**Decided:** everything earned in play is soulbound to the wallet that earned it. That covers creatures, items, trainer level, badges, and the Pokédex. Nothing earned can be traded.

- A creature's ID is `hash(original_trainer, encounter_index, beacon_round)`, so it carries a record of where it came from that can't be forged.
- Level, evolution, and other state changes happen only through state transitions that can be checked.
- Botnets lose their purpose: whatever a farm earns stays stuck in the farm's own wallets.

## Save model

**Decided:** a wallet's save is the complete, ordered log of every decision the player has ever made. Game state isn't stored. It's recomputed by replaying that log from the wallet seed.

- Each action is appended to a hash-chained log (each entry includes the previous entry's hash) and signed by the wallet.
- `state = replay(seed, log, beacon values)`. Periodic snapshots cache state so clients don't have to replay from the very first move.
- Committed entries can't be rewritten. That prevents save-scumming, where you play ahead and then keep only the branch you like.
- Random outcomes use beacon rounds published after the action was committed.
- Bonus: any save can be replayed in full, as a verifier, a spectator, or a highlight reel.

## Turns and movement

**Decided:** movement is free and instant. Travel to any destination costs exactly one turn, no matter how far, Your location sets the encounter table and difficulty. The random draw itself comes only from the beacon.

- Choosing a location is a commitment made before the beacon value is known: you pick the odds and the difficulty, never the result. Nobody can check every reachable tile against a known beacon value.
- Randomness is used only by committed actions: an encounter check, a throw, a battle move. The outcome is `hash(seed, log_head, beacon[next round])`. The log head fixes everything, position included, before the beacon value is known.
- Actions with no randomness (travel, menus, party changes) are batched and settle immediately. Only random actions wait for the next beacon round, which are the moments that should feel tense anyway.
- Walking animation is cosmetic and can be skipped.
- Location trades risk for reward: harder areas have stronger encounters but rarer species and better odds, so where you go is a strategic choice.
- **Chaining (decided):** consecutive encounters in the same area build a chain that raises shiny and rare odds. The chain is part of the committed state in the log, so anyone can verify it. Traveling ends the chain, which gives the cost of moving real weight and makes hopping between areas a bad strategy.
- **Chains get harder (decided):** encounter difficulty rises with chain length. Longer chains bring better odds and tougher fights, so every extra encounter becomes a choice between pushing on and banking what you have.
- **Location and depth (decided):** your position is a location plus a depth. You always enter a location at depth 0, and each turn depth can change by exactly one, up or down. Difficulty and rarity scale with depth, so going deeper is a commitment and getting back out takes turns.

## Eggs

**Decided:** eggs hatch after a set number of turns, not after real time, compute, or distance walked.

- Hatching becomes an optimization decision rather than a wait: how many eggs to carry versus party slots for battling, and which actions to spend turns on.
- This is purely for pacing. It isn't an anti-bot measure, since soulbound ownership already takes care of that.
- **Eggs take up fighter slots (decided).** Every egg you bring uses one of your 8 fighter slots. Eggs can't fight, but like fighters they're never at risk, so hatching costs you fighting strength rather than putting the egg in danger.
- **Hatching mid-dive (decided):** a creature that hatches mid-dive is already in a fighter slot and came from your bank, so it can fight immediately.

## Game design: official ruleset

*These are Andrew's game design choices for the official ruleset. The core architecture doesn't require them, and a modded ruleset could choose differently. Eggs, chaining, location and depth, and the starter choice above are game-level decisions of the same kind.*

**Losing at depth (decided)**

- If you lose at depth, you lose every creature you haven't banked yet. Creatures caught on a dive stay unbanked until you climb back to depth 0.
- You have to get in and get out, so every step deeper is a step you'll have to climb back.
- Creatures you've already banked are never at risk.
- Losing at depth also resets your chain to zero.
- Changing depth never breaks a chain, so a chain can carry all the way down.
- **Banking keeps the chain (decided):** banking at depth 0 never breaks a chain. Fighting at depth 0 and banking after each catch or win, while the chain grows, is an intended core loop when you start in a new place: it's how a fresh party levels up and builds a chain before pushing deeper.
- **What counts as a loss (decided):** you lose when every fighter has fainted. Eggs aren't fighters and don't count.
- **Fainting is sticky (decided):** a fighter that faints stays fainted until you bank at depth 0.

**Depth limits (decided)**

- Depth is capped at 256 in every location.
- Each location has its own useful depth. An easy location might stop changing at depth 16: below that, there's no extra reward and no extra restriction.
- Depth mainly changes the monster rates, meaning which species appear and how rare they are.
- Reaching a location's maximum depth can grant a special bonus, such as better legendary odds.
- **Locations differ (decided):** each location has its own base wild level before depth, its own species in each rarity tier, its own useful depth and max-depth bonus, and its own encounter chance. The numbers are placeholders.
- **Every location is open from the start (decided)** in the prototype. Badge gates can come later.
- **Travel goes through town (decided):** you exit a location at depth 0 and enter the next one from town. Entering always starts at depth 0 with a fresh chain.
- **Every depth step is a search (decided).** Moving one level up or down always includes a search, so climbing back out has the same encounter risk as going down. There's no safe way back up, which is what makes getting in and out a real challenge. Because a search uses the dice, every depth step is a random action that needs a timestamp.

**Battles: classic dice rolls (decided)**

- Every turn has real randomness: accuracy, critical hits, and a spread of damage values. This was chosen over deterministic, telegraphed combat, because if fights could be fully calculated, playing without an assist client would make no sense. With dice rolls, an assist client can show you the odds but can't play for you.
- Each turn is one random action. The player commits a move, it gets anchored, and one beacon round resolves it. That single beacon value is expanded into every roll for the turn, for example `hash(seed, log_head, round, "accuracy")` and `hash(seed, log_head, round, "crit")`.
- Latency is a few seconds per turn (anchoring plus a quicknet round). Clients can hide this by playing the attack animation while the turn resolves.
- Cost: about one anchored action per turn, so a session costs several times more to anchor than it would with deterministic combat. This affects which chain or L2 to use.
- **Moves: all known, 4 prepared (decided).** A creature permanently keeps every move it has ever learned, and up to 4 of them are prepared for battle. You can swap prepared moves around without ever forgetting one, so there's no permanent cost to a bad loadout. Swapping is a non-random action, so it's instant and needs no anchoring.
- **Party: 8 fighters plus 8 carry slots (decided).** You bring up to 8 creatures that can fight. Separately, you have 8 non-fighting carry slots that hold creatures caught on the current dive. Carried creatures are unbanked and are lost if you lose at depth. Once all 8 carry slots are full, you can't catch anything else, so a full haul pushes you to head back up.
- **Fresh catches can't fight (decided).** A creature you catch on a dive stays as cargo in a carry slot until it's banked at depth 0. It can't join your fighting party mid-dive.
- **Fighters are never at risk (decided).** Your 8 fighters are banked creatures. Losing at depth costs only your carried creatures and your chain, never your team.
- **Stats (decided):** 4 integer stats: HP, attack, defense, speed.
- **Types (decided, prototype):** 6 types for now. Matchups use three multipliers: 2× super effective, 1× neutral, ½× resisted. No immunities.
- **Status effects (decided):** exactly two, stun and bleed.
- **Turn order (decided):** the higher speed acts first. In a speed tie against a wild creature, the trainer always goes first, so ties need no roll.
- **Catching (decided):** a catch attempt is a trainer action, separate from creatures' moves, and resolved by a beacon roll. The odds improve as the target's HP drops and depend on your party: some species are catchers, and having several catchers in your party improves your odds. Catchers take up fighter slots, so stacking them costs fighting strength. No tools are used and nothing is thrown.
- **HP carries over (decided):** fighters' HP carries from battle to battle during a dive and fully restores when you bank at depth 0. Wear and tear is the clock that limits how deep you can go.
- **Catcher stacking (decided):** each extra catcher adds less than the one before (diminishing returns), up to a hard cap, so a few catchers is a smart build and a full team of them is wasted.
- **No fleeing (decided):** once an encounter starts, it ends in a catch, a win, or a loss. Fleeing would add randomness that isn't fun and would undercut chaining.
- **Move charges (decided):** each creature has one shared pool of charges per dive (similar to PP under its own name). Every move costs some charges, and the pool refills when you bank. Heals and revives are separate moves: a heal only works on a fighter that hasn't fainted, and a revive brings back a fainted one.

**No money (decided); items reversed in (decided 2026-11-26)**

- The game has no currency and no store. Nothing can be bought or sold.
- **Items are in (owner decision, 2026-11-26).** This reverses the earlier "no items" rule. Beating a trainer can give an item. Items are soulbound like everything else earned. The item list and its rules are drafted in `docs/proposals/trainers-and-items.md`.
- **Trainer battles (owner decision, 2026-11-26):** past a set depth in each location, a share of encounters is a trainer instead of a wild creature. Losing to one is the same as any loss. A trainer battle never grows or breaks the chain, apart from a loss breaking it as usual. Stages, fixed trainers that give badges, come later.
- Strategy comes from team composition: which 8 fighters you bring, and their prepared moves. For example, a tanky creature that can absorb hits lets you go deeper and keep a chain going longer.
- Catching uses no tools and nothing is thrown, which keeps clear of Nintendo's capture patents.

## Prototype

**Goal:** find out whether the game is fun, and measure it. The prototype has to answer four questions. Does the choice between pushing deeper and banking feel tense, or does one strategy always win? Do party roles matter? What do depth, chains, and wear add up to in practice? How many random actions does a session produce, which determines ledger cost?

**In scope:** a few locations, single-player dives, battles, catching, chains, banking, leveling. **Out of scope for now:** co-op, PvP, cards, eggs, the ledger itself, skins, and social rooms. *(Owner, 2026-11-27: a test-network timestamp layer is now in scope, to measure the ledger cost of real play. See `docs/proposals/anchoring-cost.md`. No release-network ledger yet.)*

**Built like the release engine**

- A pure transition function, `new_state = step(config, state, action, dice)`. It never reads a clock and never calls a random number generator on its own.
- Integers only. Every value has a declared range (for example, it fits in an unsigned 32-bit integer), and going outside that range is an error, never a silent clamp.
- Canonical serialization plus SHA-256 for hashing states, log entries, and the config. `ruleset_hash = SHA-256(engine spec version + canonical config)`.
- The save is the action log, and state is always rebuilt by replaying it.
- A swappable dice source: a mock now, the real public dice later. Every roll is derived the release way: `SHA-256(seed, log_head, round, label)`, where label is a string such as "crit" or "accuracy".
- A language-neutral spec plus golden test vectors (a log goes in, a state hash comes out). Any later implementation, in Rust, compiled to WASM, or anything else, has to reproduce every vector exactly. The release language stays undecided until then.
- The reference implementation is in Python, written strictly: frozen data structures, explicit integer floor division, a documented order of operations.
- Two front ends share the one engine: a playable text version and a simulation harness that runs thousands of dives under scripted strategies.

## Prototype config (draft)

**Units:** all odds and multipliers are in ppm (parts per million), so 1,000,000 = 100% = 1×. Calculations use floor division, applied in the documented order. Values marked *placeholder* are starting guesses for the simulator to tune. Unmarked values are decisions already made above.

**Party and moves**

| Key | Value |
| --- | --- |
| fighter\_slots | 8 |
| carry\_slots | 8 |
| prepared\_moves | 4 |
| move\_swap\_in\_battle | false *(placeholder: swaps allowed anywhere outside battle)* |
| switch\_costs\_turn | true *(placeholder)* |

**Depth and location** (one prototype location)

| Key | Value |
| --- | --- |
| max\_depth | 256 |
| depth\_step | 1 per turn |
| bank\_only\_at\_depth | 0 |
| useful\_depth | 32 *(placeholder; deep enough to test the curve)* |
| enemy\_level | 2 + depth ÷ 2, using the depth capped at useful\_depth *(placeholder)* |
| max\_depth\_bonus | legendary weight ×2 at the location's deepest level *(placeholder)* |
| step\_includes\_search | true: every step up or down performs a search, so a round trip to depth D is at least 2 × D searches |

**Encounters and rarity**

| Key | Value |
| --- | --- |
| encounter\_chance per search | 700,000 *(placeholder)* |
| rarity weights at depth 0 | common 700k, uncommon 220k, rare 70k, epic 10k, legendary 0 *(placeholder)* |
| rarity weights at useful\_depth | common 400k, uncommon 300k, rare 200k, epic 90k, legendary 10k *(placeholder)* |
| between those depths | linear interpolation using integer math |
| search\_in\_place | allowed: you can search without moving, for example to build a chain at the current depth (placeholder) |

**Chain**

| Key | Value |
| --- | --- |
| chain\_increment | +1 for each encounter that ends in a catch or a win *(placeholder)* |
| chain\_rarity\_boost | rare, epic, and legendary weights ×(1 + 2% per chain step), up to ×2 *(placeholder)* |
| shiny\_odds | 244 (about 1 in 4,096) + 20 per chain step, up to 2,441 (about 1 in 410) *(placeholder)* |
| chain\_difficulty | enemy level + chain ÷ 5 *(placeholder)* |
| resets\_on | a loss, or leaving the location. Changing depth never resets it |

**Stats, leveling, damage**

| Key | Value |
| --- | --- |
| stats | HP, ATK, DEF, SPD |
| stat\_at\_level | base + base × level ÷ 50 *(placeholder)* |
| level\_cap | 50 *(placeholder)* |
| xp | the active fighter gains the enemy's level × 10. Level L needs L² × 10 total *(placeholder)* |
| damage | max(1, power × ATK ÷ (ATK + DEF)), then × type, × crit, × spread, flooring after each step *(placeholder)*. It can never divide by zero, and damage before multipliers never exceeds the move's power. |
| same\_type\_bonus | 1,000,000 (off) *(placeholder; an option for mods)* |

**Dice**

| Key | Value |
| --- | --- |
| accuracy | set per move (standard 950,000) |
| crit\_chance | 62,500 (1 in 16) |
| crit\_multiplier | 1,500,000 |
| damage\_spread | uniform, 850,000 to 1,000,000 |

**Types** (6, prototype)

| Key | Value |
| --- | --- |
| ids | T0 to T5 (names belong to the skin) |
| chart | the types form a ring. Type i deals 2× to types i+1 and i+2 and ½× to type i+3 (all mod 6), and 1× to everything else. Every type has 2 strong matchups, 1 resisted matchup, and 3 neutral ones, both on offense and on defense. No immunities. |

**Status effects**

| Key | Value |
| --- | --- |
| stun | the target loses its next action. Chance is set per move. A creature can't be stunned on two turns in a row (prevents stun-locking) *(placeholder)* |
| bleed | the target loses 62,500 of its max HP (1/16) at the end of each turn for 3 turns. Reapplying it refreshes the duration rather than stacking *(placeholder)* |
| status\_clears\_after\_battle | true *(placeholder)* |

**Turn order and trainer actions**

| Key | Value |
| --- | --- |
| order | higher SPD acts first. Against a wild creature, the trainer wins ties |
| trainer\_actions | switching and catching each use the trainer's turn, and the wild creature still acts. There is no fleeing: once an encounter starts, it ends in a catch, a win, or a loss |

**Catching**

| Key | Value |
| --- | --- |
| formula | base\[rarity\] + hp\_bonus × missing HP ÷ max HP + catcher\_bonus, up to catch\_cap |
| base | common 300k, uncommon 200k, rare 100k, epic 40k, legendary 10k *(placeholder)* |
| hp\_bonus | 400,000 at 0 HP *(placeholder)* |
| catcher\_bonus | the first catcher adds 100,000 and each additional catcher adds half as much as the one before. At most 3 count. Fainted catchers don't count *(placeholder)* |
| catch\_cap | 900,000 *(placeholder)* |
| carry\_full | you can't attempt a catch |

**Wear and healing**

| Key | Value |
| --- | --- |
| hp\_carries\_over | true |
| bank\_restores | full HP, revives everyone, refills every move charge |
| faint\_is\_sticky | true |
| heal\_moves | restore 25% of max HP to an ally that hasn't fainted. Can't target a fainted creature (placeholder amount) |
| revive\_moves | bring a fainted ally back with 25% of max HP. The only way to undo a faint before banking. Revives and heals are separate moves (placeholder amount) |

**Move charges** (decided: limited uses per dive, similar to Pokémon's PP under our own name)

| Key | Value |
| --- | --- |
| charge\_pool | each creature has one shared pool of charges per dive. Every move costs some charges, and swapping moves never adds charges |
| pool\_size | species base pool + level ÷ 5 *(placeholder; base around 30)* |
| move\_costs | reliable damage 1, strong damage 3, stun or bleed 2, heal 4, revive 10 *(placeholder)* |
| refill | the pool refills completely when you bank at depth 0 |
| out\_of\_charges | once a creature can't afford any of its prepared moves, it can only use a weak basic strike (power 15) that costs nothing *(placeholder; without it, the creature can't act at all)* |

**Placeholder content:** about 14 species covering every role (tank, damage, fast, healer, catcher, stunner, bleeder) and every type, with 1 legendary. About 18 moves: two damage moves per type (a reliable one and a strong but inaccurate one), plus stun, bleed, and heal moves. Since 2026-11-26 the placeholder content is the biome roster (`docs/proposals/biome-roster.md`): six locations drawn from US biomes, each with a home type, and 37 species, each a real animal with a fixed (animal, type, signature move theme). It uses only existing rules.

**Simulator strategies to compare:** bank after N catches, push to depth X, bank when the team's HP falls below a threshold, bank when 2 or more fighters have fainted, and "greedy", which always goes deeper.

## Social play

The game is identity-free, so any direct reward for inviting players would get farmed. Social features are positive-sum instead: a bot playing with itself only helps its operator, and the real value comes from playing with real people.

**Co-op dives (decided)**

- Groups of 2 to 64 players enter a location together and share its depth and chain.
- Each turn is a joint commit: every member's action is signed and committed before the beacon round that resolves it.
- Core rule: a wallet's expected reward never increases with group size. Grouping can be more fun and more social, but never more profitable per wallet, so filling a group with bot wallets gains nothing.
- Each creature caught belongs to the player who caught it and is soulbound to that player's wallet.
- Difficulty scales with group size, so a 64-player group faces content built for 64.
- The chain advances once per group turn, not once per member.
- Each member's catches come from their own actions and rolls, so a crowd can't win fights and pass the rewards to one player.
- What groups do get is unique content: raid-style encounters and creatures that appear only for large groups. These are shared experiences, not better loot.
- Turns use commit windows tied to beacon rounds. A member who hasn't committed when the window closes gets a default action (defend or pass), so one idle player never stalls the group. Large groups use longer windows.
- Going deeper or banking is decided by group vote, or by a leader the group can overrule.
- Each dive has its own shared log, and every member's save points to it. Signatures are aggregated with BLS, so a 64-member turn stays compact and quick to verify.

**Watching runs (decided)**

- Every save is a replayable log, so any run can be watched afterward, deep dives and long chains included.
- Players can share a link to a moment, for example "the 140-chain at depth 12."
- Live spectating of a friend's dive as it happens could come later.

**Friendly battles (decided)**

- PvP battles are off-chain and just for fun. They don't change either player's save.
- Each player proves control of their wallet with a signature. Both teams are frozen as of the same moment: an agreed drand round R, using each player's state from their log up to the last entry anchored before R. Each side checks the other's state by replaying it.
- Randomness comes from beacon rounds after the battle starts, and both players sign every move. Nothing is at stake, so nothing is anchored, but the signed transcript still lets anyone replay the battle and settle who won.

## Accounts

**Decided:** players use smart-account wallets that can be self-hosted, so playing never depends on the developer's infrastructure.

- The save, soulbound items and seed are tied to the **account address**, not to a signing key. Rotating or recovering a key keeps the whole save.
- Recovery options such as guardians or passkeys come with the smart account.
- **The seed is public.** Anything derived from an on-chain address can be computed by anyone. That's fine: the seed has no gameplay meaning and only keeps different wallets' outcomes distinct.
- **Selling wallets off-platform is accepted.** Transferring ownership of a smart account makes it easy, and that's okay.

## Clients and skins

**Decided:** the game is its save data plus the rules engine. Presentation is a separate layer, so anyone can build a client or reskin the whole game (a cyberpunk version, a pixel-art version, a text-only version) and still play in the same world with everyone else.

- **The rules engine is canonical.** Species, stats, moves, type matchups, encounter tables, and every formula live in the engine and are identified by stable IDs. Names, art, sound, and UI belong to the skin. A skin can change how a creature looks, never how it plays.
- **One engine, embedded everywhere.** Clients don't reimplement the rules. They embed the same reference engine (for example a WASM module whose hash is published on-chain), so every client computes identical results from the same log.
- **Skins don't affect interoperability.** Co-op partners can use different skins, a replay renders in the viewer's own skin, and a card is data that each client draws its own way.
- **Clients can show anything public.** Odds, encounter tables, and chain math are all derivable, so assist overlays are fair game. They can't predict outcomes, because the beacon is still in the future.
- **Any presentation, including 3D and VR.** The engine only knows location, depth, and turns. A 3D client can show depth as walking down into a cave, and VR avatars can wander freely. Movement in the engine is still instant, so walking around is purely visual.

## Rulesets and saves

**Decided:** a ruleset is published in full and never changes. No patches, no balance updates, no admin powers.

- **New content means a new ruleset.** A new region with different collectables and rules is its own ruleset, identified by its hash. Each ruleset is a separate save in the same account: `(account, ruleset_hash)` gets its own seed, its own log, and its own anchored commitment chain.
- **Anyone can publish a modded ruleset.** Playing it starts a new save in the player's wallet. Mods never touch existing saves, and they're told apart by ruleset hash.
- **Reskins aren't rulesets.** They change only presentation, so they keep using the same save.
- **The catch:** bugs and balance problems can't be patched. The only fix is a new ruleset, so every ruleset has to be right before it's frozen.
- **Simple, formally verifiable logic (decided).** The engine is kept small enough that its correctness can be proven, not just tested. Proofs cover properties such as determinism, no overflows or unreachable states, and invariants (a creature is caught once, depth changes by one per turn, and so on). Balance and fun can't be proven, so those still need simulation and a test ruleset.

## Locations as social spaces

**Direction (not final):** each location doubles as an open room. Anyone can drop in, see who's around, chat, and move between rooms freely.

*Prototype (owner, 2026-11-27):* chat rooms are built into the prototype's web server (`web/chat.py`), outside the engine and the save. There is one room for town and one per location; diving deeper keeps you in the same room. Moving between them joins and parts, like IRC channels. Players speak under a display name they choose (`/nick`), kept in their profile and unique across the server. Rooms keep their last 50 lines in memory only, with a per-player rate limit, and the owner can mute an account. *Owner, 2026-11-28:* joins and parts are hidden by default (each player can show them) and kept apart from what people say, so a busy room's comings and goings never push lines out; each room shows a list of who's there instead, with the player's friends first. A friend is a private, one-way star on a player, kept in the profile by account id and seen only by the player who starred them: no requests, no notifications. This measures whether chat adds to play. It doesn't settle the open protocol question below.

- **A separate social layer, off-chain.** Presence and chat don't belong to the save and need no anchoring. Each location (or location plus depth, such as "Mossy Cave · depth 5") maps to a room on an existing open protocol such as AT Protocol, Matrix, or Nostr, and clients choose which to connect to.
- **Rooms are where groups form.** Players who are already at the same depth find each other and start co-op dives naturally.
- **Two kinds of rules.** Game rules are enforced by the engine and can't be broken. Social rules (behavior, spam) are enforced by moderation and community norms, the way they are on any open network.
- **Soulbound progress as a trust signal.** Rooms can limit posting to wallets with some earned progress (badges, wallet age). That makes spam bots pay with real play time, and it can't be bought.

## Bots and fairness

**Decided:** the game is identity-free, with no proof of personhood. Assume a good AI agent can't be told apart from a human player.

The approach is not to detect bots but to make sure they can't take anything from anyone:

- **No global scarcity in gameplay.** Legendaries are hard, rare challenges for each wallet, not a world pool of only N. One player's catch never uses up anyone else's chance.
- **No global "firsts" in the protocol.** Races reward whoever runs the most wallets.
- With soulbound play and no zero-sum mechanics, a bot is just another save file nobody else ever sees.

## Cards

Cards are the only tradeable objects. A card is a frozen, verified snapshot of one soulbound creature at a moment the owner chooses.

**Decided rules**

- **One card per creature, ever.** The card ID is `hash(creature_id)`, and the contract keeps a minted flag, so a second mint fails by construction. When to snapshot is a real choice: a fresh catch at 0 XP, max level, the moment a run is completed, and so on.
- **Timestamp = beacon round number.** It can't be forged.
- **Proven contents.** The mint includes a proof that the creature had that exact state at that checkpoint: species, level, XP, moves, original trainer.
- **Trainer context is included.** The snapshot carries a small, fixed set of the trainer's milestones at that moment, such as badge count, Pokédex completion, and whether the creature was on the team that finished the game.
- **No team cards.** A card covers exactly one creature.
- **Released creatures:** the card outlives the creature.
- **Evolution:** the card keeps the species at snapshot time, so pre-evolution cards are their own collectible.
- **No gameplay effect.** Cards are pure collectibles, so bots have no gameplay reason to farm them.
- **The creature keeps playing** after it's carded and shows a "carded" mark.

**Economy:** a standard token contract (for example ERC-721) with attributes stored entirely on-chain. Cards can trade on any existing marketplace or peer to peer. The developer runs no marketplace, takes no royalties, and charges nothing for mints. Value is set by the community, mostly through provenance and the trainer's reputation. Anonymous bot cards are expected to be worth close to nothing.

**Minting per ruleset (decided):** every card records its ruleset hash. The developer runs card minting only for the official rulesets. A modded ruleset's author deploys and runs their own open card contract, with a verifier for their own rules.

## Validation

- **Deterministic engine:** integer math only, versioned rules, open source. Any client can replay any history.
- **Everyday play happens off-chain.** The client periodically posts checkpoints (a state root plus a hash of the action log).
- **Two ways to check:** optimistic replay, where anyone can challenge a bad checkpoint, or ZK proofs of state transitions using a zkVM such as RISC Zero or SP1.
- **The chain is** for time anchoring, checkpoints, and card ownership. Signed logs plus drand alone are not enough, because nothing would stop a player from backdating.

**Time anchoring (prevents backdating)**

The attack: a player creates a wallet today but claims the save started at round 1. Every past beacon value is already public, so they could replay history offline and only ever choose winning actions. Signatures and hashes can't stop this, because they show the order of events but not the time they happened. Something external has to prove a commitment existed *before* a given round.

- **Wallet genesis is registered on-chain.** A wallet's first usable beacon round is the first round after the block that registered it. Earlier rounds are invalid in that wallet's log.
- **Every random action is anchored before it resolves.** Its commitment hash must be included on-chain, and it resolves with the first beacon round safely after that block: `round ≥ round_at(block_time) + k`, where the margin `k` absorbs block timestamp drift. drand rounds map deterministically to wall-clock time (genesis + period × round), so this check is purely mechanical.
- **Commitments are aggregated.** A relay or sequencer gathers commitments from all players and posts one Merkle root per block, and each player gets an inclusion receipt. The sequencer can delay or censor a commitment but can't affect any outcome, since a delay only pushes the action to a later, still-unknown round. Players can always fall back to posting directly on-chain.
- **Changed by the owner (2026-11-27): relay receipts.** Waiting for a block and then a round felt too slow in play (about 5.5 s per random action). The relay now signs a receipt for each commitment at once and appends it to its own hash-chained log, and posts that log's head on-chain every hour (*placeholder*), at start-up and at shutdown. A receipt's time stands in for the block time, with `k = 1` s (*placeholder*; block timestamps keep `k ≥ 2`). The relay is trusted for time until its next posting. See `docs/proposals/anchoring-cost.md`, option C.
- Non-random actions (travel, menus) need no anchoring and settle immediately, as before.
- **The resolving round is assigned, never chosen.** It's exactly the first eligible round after the anchor block, not any later round. Idle time therefore gains nothing: a wallet that waits a year still resolves its next action against a round that hasn't happened yet. Past rounds are never available to anyone.
- **Anchored commitments form a single linear chain per wallet.** Each one must reference the wallet's previous anchored commitment. A player can't anchor an alternative branch, and can't skip a bad result by never revealing it, because the wallet can't move past an unrevealed commitment. Abandoning a commitment means abandoning the wallet.

## Considered and rejected

- **Tradeable earned creatures:** a botnet would always be the rational move, since it could farm in parallel and send everything to one main wallet.
- **Paid mints:** paying for a random, resellable outcome is too close to gambling or loot boxes, and the developer wants no payments at all.
- **Compute-cost mints (VDF or proof of work):** total output still grows with money spent on more wallets, and watching a progress bar isn't fun.
- **Proof of personhood:** goes against identity-free, adds a dependency on a centralized identity provider, and hurts privacy.
- **Running a marketplace or taking royalties:** the developer stays out of the economy.
- **World-limited legendaries and global firsts:** zero-sum races favor botnets.
- **Team cards:** one card covers one creature.
- **Detecting bots by behavior:** modern agents can play like humans.
- **Visiting other players' seed-generated regions:** not wanted.
- **Gift eggs:** not wanted.
- **Different home regions per wallet:** dropped. Everyone shares one world. This also removes the incentive to grind keys for a better region.
- **Rule upgrades or patches:** rejected. Rulesets are immutable, and changes ship as new rulesets.
- **Store and currency:** dropped. Team composition is the strategy. (Items were dropped here too, then brought back by the owner on 2026-11-26; see "No money" above.)

## Open questions

- Which chain to use, or an L2 or app-chain?
- Validation tier: optimistic replay or ZK proofs, or a mix?
- The exact fixed set of trainer milestones recorded on cards.
- A per-wallet rate limit for card mints, if any.
- Offline play: allow non-random actions offline and settle random ones once back online?
- Turns per egg tier, and which actions count toward hatching. If travel counts, players can grind hatches by hopping between places. Should only encounters and battles count?
- Which locations require badges to enter, once badges exist. (How locations differ is decided; see "Locations differ" above.)
- Chaining details: is a chain per area or per species? What else breaks it (fleeing, losing a battle, catching something else)? Do odds cap, and how steeply does difficulty rise with chain length?
- Depth details: after a loss, are you sent back out of the location or kept at your current depth? What is each location's useful depth, and what bonus does reaching max depth give?
- Co-op details: how steeply difficulty scales with group size, what happens if one member loses or leaves partway through a dive, how long commit windows are for each group size, and which decisions need a vote versus a leader's call.
- Anchoring layer: which chain or L2 is cheap and fast enough to anchor every random action? Run one sequencer, several competing ones, or let players post directly?
- Battle details: the 6-type matchup table; move pool size per species; when prepared moves can be swapped (anywhere outside battle, or mid-battle for a turn); whether switching your active fighter costs a turn; the damage formula; exactly what stun and bleed do; the speed-tie rule in PvP, where both sides are trainers.
- What "collect them all" means: total species count.
- The default skin: what the official client looks like. It needs to be original art and names.
- Social layer: which protocol rooms run on (AT Protocol, Matrix, Nostr, or a choice per client), room granularity (per location or per depth), whether presence is opt-in, and who moderates. *(The prototype uses per-location rooms on its own server, with owner mutes; see "Locations as social spaces".)*
- Testing before freezing: a public test ruleset that is explicitly temporary, so balance can be tuned before the real one is locked.
- Losing in co-op: only your own unbanked creatures (individual), the group wipes only when every member is down (shared fate, with revives), or one pooled haul (shared haul)? This depends on the battle system: do members fight separate battles or one shared battle?
- Catching details: the exact diminishing-returns curve and where the hard cap sits; whether a fainted catcher still counts; whether a catch attempt uses your turn and gives the target a free hit; what else changes the odds (stun, bleed, chain length, depth, rarity).
