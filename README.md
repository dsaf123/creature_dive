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
python -m tests.make_vectors  # check the frozen golden vectors
```

Set up with `uv venv .venv && uv pip install --python .venv/bin/python pytest hypothesis`,
then activate `.venv` (or prefix commands with `.venv/bin/`).

- Rules: [`docs/prototype-spec.md`](docs/prototype-spec.md), including Appendix A (clarifications)
- Byte formats for ports: [`docs/engine-format.md`](docs/engine-format.md)

## The web client and the skin

`python -m web` serves the game at http://127.0.0.1:8765/: the game screen in
the middle, your trainer stats, party and carried creatures on the left, and
tools on the right. Map shows every location as a cross-section: the wild
level and rarity mix at every depth, at your current chain (other places
show the fresh chain you'd start them with). Pick a place and a depth and the
game walks there one legal action at a time: steps, and if you're somewhere
else, climbing out, banking, exiting and entering. Every step can still find
a wild creature, and B stops the walk. Battle shows each move's damage range,
who moves first and the catch chance. Dex tracks what you've seen and caught. Types is the type chart.
Proof replays your save from the first action and checks the hashes. Every
number comes from the engine, and none of it predicts a roll. The same game
on a retro handheld is at /handheld.html. Arrow keys
move, Z or Enter is A, X or Backspace is B, and Shift turns sound on or off.
The browser never runs a rule: it draws the view the server sends and sends
back the index of a legal action, which the server plays through the same
`Session` as the text client. Saves are interchangeable between the two.

`skin/` is a presentation layer, separate from the engine. Its pixel art is
generated from each species' id, type, rarity and base stats, so editing
the config and running `python -m skin.make_assets` restyles everything.
Each location gets its own tint of the cave backgrounds. A
test fails if the files on disk fall out of step with the generator.
