# creature_dive

A creature-collecting game where every rule is an integer formula, every
random result comes from public dice, and every save is a log you can
replay and verify. Nothing can be bought, and nothing earned can be traded.

This repository holds the prototype engine, a text client for playing it,
and a simulator for tuning it.

- Design: [`docs/design-doc.md`](docs/design-doc.md)
- Build spec: [`docs/prototype-spec.md`](docs/prototype-spec.md)

## Commands

```
python -m pytest            # every test
python -m cli               # play a dive (saves to saves/<account>.json)
python -m web --open        # play in your browser, with tools beside the game (same saves)
python -m skin.make_assets  # regenerate the sprites and backgrounds
python -m sim --help        # the simulator; writes CSVs to sim_out/ (--locations all for every place)
python -m sim.playtest      # replay your saves and report on push/bank, party roles, chains and timestamps
python -m web --dice public # public dice: random actions timestamped on Base Sepolia first
python -m ledger costs      # what those timestamps cost, and would cost on Base's real network
python -m tests.make_vectors  # check the frozen golden vectors
```

Set up with `uv venv .venv && uv pip install --python .venv/bin/python pytest hypothesis`,
then activate `.venv` (or prefix commands with `.venv/bin/`).

- Rules: [`docs/prototype-spec.md`](docs/prototype-spec.md), including Appendix A (clarifications)
- Byte formats for ports: [`docs/engine-format.md`](docs/engine-format.md)
- Hosting it to play from a phone: [`deploy/README.md`](deploy/README.md)

## Public dice and test-network timestamps

`ledger/` plays the release's way on a free test network (Base Sepolia),
outside the engine. Before a random action resolves, a relay timestamps a
hash of its log entry on the ledger, and the action then takes the first
drand round at least `k` seconds later. The proofs are kept beside the save
in `<save>.stamps.json`, and `python -m ledger check SAVE` reads every posting
back from the network. Every posting goes into a cost record, priced as if
it had been made on Base's real network, and `/costs` shows it to anyone:
the total so far, per hour of play, per timestamp, and what the same play
would cost under other posting intervals and with more players. The relay
hands out signed receipts at once and posts its log's head hourly (the
owner's choice on 2026-11-27, so a random action takes about 2 s), or can
post every block or every few seconds instead; see `config/ledger.json`
and [`docs/proposals/anchoring-cost.md`](docs/proposals/anchoring-cost.md).
Saves with mock dice still need only the standard library.

**Account** (`/account.html`, linked from both game pages) shows everything
stored for your account. *Friendly* lists what you own, your record, every
timestamp with links to its posting and dice round, and where each piece of
data lives. *Raw* shows the exact bytes of each stored file (the save, its
timestamps and any archived saves) with their SHA-256, plus the state the
save replays to, and lets you copy or download them.

It's also where you change your **avatar**: a 16×16 figure in the trainers'
style (skin tone, hair, hat, jacket, trousers, a scarf or backpack) that leads
your party in town and on dives and stands behind your creature in battle.
It's presentation only: it lives in `<save>.profile.json` beside the save,
never in the action log, and changes nothing in the game
(`web/profile.py`, drawn by `web/static/avatar.js`).

**Party and collection.** In town, *Party* shows your 8 fighter slots: swap a
slot with anyone in your collection, move fighters up or down, make one the
leader, or take one out, with a summary of the party's levels, catchers and
types. Nothing is sent until you save, and saving plays one `set_party`
action. *Teams* keeps up to 8 named line-ups to load back in one go, and you
can star favourites. Teams and favourites live in the same profile file as
the avatar, not in the save. *Collection* and the party picker sort by level,
dex number, type, rarity, age or name, filter by type, rarity, favourites,
shiny or party, and can fold the collection into one row per species. The
sort is kept in your browser only.

**Chat.** Both game pages have a chat panel (collapsed under the handheld).
There is a room for town and one for each place, and the game moves you
between them like IRC channels: entering a place parts town and joins that
place's room, and diving deeper keeps you there. Pick a name with
`/nick YourName` (kept in your profile, unique across the server). `/me`,
`/who` and `/help` work too, and the owner can `/mute` and `/unmute`. Joins
and leaves are hidden unless you turn them on (`/joins`, or the box in the
player list); "N here" opens the list of who's in your room, with your friends
first. A friend is a private star (tap ☆, or `/friend NAME`): kept in your
profile, seen only by you. Rooms keep their last 50 lines in memory only, with
joins and leaves kept apart so they never push lines out, and a restart clears
them. A page
that's closed or hidden leaves after a minute. Chat is outside the engine and
the save (`web/chat.py`, `web/static/chat.js`).

## The web client and the skin

`python -m web` serves the game at http://127.0.0.1:8765/: the game screen in
the middle, your trainer stats, party and carried creatures on the left, and
tools on the right. Beside the screen, a depth rail shows every depth of the
place you're in, with its rarity mix and wild level, and marks your
**turnaround depth**: the deepest depth your party gets back from on a round
trip (bank, walk straight down, walk straight back up) at least 95% of the
time. You can pick another risk on the rail; the choice is saved in your
browser. The server works it out in the background by playing 200 practice
trips per depth through the engine, with your party restored and your
chain and items, using practice dice that say nothing about your real rolls
(`sim/turnaround.py`). Below depth 0 it also shows your odds of getting home
if you head straight up now. The depth box on the screen shows the same as
"↓3 to turn" or "2 past your turn". It's a reading aid, not a rule. The
rail also shows what's left: how many of the place's species you own, which
rarities you're still missing, and the chance an encounter is something new
to you, here and at your turnaround. If another place you're strong enough
for has much better odds of something new, it names it. The map's place
buttons show the same count. Click a row to walk there. Map shows every location as a cross-section: the wild
level and rarity mix at every depth, at your current chain (other places
show the fresh chain you'd start them with). Pick a place and a depth and the
game walks there one legal action at a time: steps, and if you're somewhere
else, climbing out, banking, exiting and entering. Every step can still find
a wild creature, and B stops the walk. Battle shows each move's damage range,
who moves first and the catch chance. Dex tracks what you've seen and caught. Types is the type chart.
Below a set depth in each place, some encounters are trainers instead of wild creatures. You
can't catch their creatures, a win keeps your chain and may give an item, and items (heals, a revive, charge refills, a cure)
are kept through a loss (spec Appendix B). Proof replays your save from the first action and checks the hashes. Save shows your save file's log entries as stored on disk, each one's
exact JSON and hash, and whether it links to the entry before it. Every
number comes from the engine, and none of it predicts a roll. The same game
on a retro handheld is at /handheld.html. Arrow keys
move, Z or Enter is A, X or Backspace is B, and Shift turns sound on or off.
The browser never runs a rule: it draws the view the server sends and sends
back the index of a legal action, which the server plays through the same
`Session` as the text client. Saves are interchangeable between the two.

`skin/` is a presentation layer, separate from the engine. Its pixel art is
generated: each creature is a side view drawn from its body plan in
`skin/bodies.json` (small quadruped, hoofed, serpent, wading bird and so on,
plus ears, tail, horns and markings from the real animal), coloured like
that animal (a gray squirrel, a tan deer, a black bear), with its type
colour as the accent. Each shiny turns the hue by its own amount. A species
without colours in `skin/bodies.json` takes its type's colour. Epic and
legendary species get a gold star. Edit the config or
`skin/bodies.json` and run `python -m skin.make_assets` to restyle everything.
Each location is painted as its real landscape (`skin/landscapes.py`): hardwood
forest, grass horizon, cypress swamp, peaks and scree, red rock, and snowfield.
The depth bands are the time of day, from morning at depth 0 to night past
depth 32, so going deeper always reads as going further out. A
test fails if the files on disk fall out of step with the generator.
