"""Play a dive in the terminal.

    python -m cli                      # play as account "player"
    python -m cli --account alice      # another account (a separate seed)
    python -m cli --save path.json     # choose the save file

Saves are the action log. Loading a save replays it from the start.
"""

import argparse
import sys
from pathlib import Path

from engine.actions import PrepareMoves, SetParty
from engine.config import parse_config
from engine.errors import LogError
from engine.errors import EngineError
from engine.legal import legal_actions
from engine.state import fighters

from .render import Labels, describe_action, describe_change, move_summary, render, stats_line
from .savefile import Session

ROOT = Path(__file__).resolve().parent.parent

HELP = """Commands:
  <number>   take that action
  s          show stats for the party
  p          set the party (town only)
  m          prepare moves (town, or while diving outside battle)
  q          quit (the game is saved after every action)"""


def ask(prompt: str, inp, out) -> str:
    out.write(prompt)
    out.flush()
    line = inp.readline()
    if not line:
        raise EOFError
    return line.strip()


def parse_numbers(text: str) -> list[int]:
    return [int(x) for x in text.replace(",", " ").split()]


def set_party(session: Session, labels: Labels, inp, out) -> None:
    config, state = session.config, session.state
    out.write("Your banked creatures:\n")
    for i, c in enumerate(state.bank):
        mark = "*" if c.id in state.party else " "
        out.write(f" {mark}{i + 1:3}. {stats_line(config, labels, c)}\n")
    text = ask(f"Party, up to {config.party.fighter_slots} numbers in order (blank to cancel): ", inp, out)
    if not text:
        return
    picks = parse_numbers(text)
    if any(not 1 <= n <= len(state.bank) for n in picks):
        raise EngineError("pick numbers from the list")
    session.play(SetParty(tuple(state.bank[n - 1].id for n in picks)))


def prepare_moves(session: Session, labels: Labels, inp, out) -> None:
    config, state = session.config, session.state
    pool = list(state.bank) if state.phase == "town" else list(fighters(state))
    for i, c in enumerate(pool):
        out.write(f" {i + 1:3}. {stats_line(config, labels, c)}\n")
    text = ask("Which creature? ", inp, out)
    if not text:
        return
    c = pool[parse_numbers(text)[0] - 1]
    for i, m in enumerate(c.known):
        mark = "*" if m in c.prepared else " "
        out.write(f" {mark}{i + 1:3}. {move_summary(config, labels, m)}\n")
    text = ask(f"Prepare up to {config.party.prepared_moves} moves, by number: ", inp, out)
    if not text:
        return
    session.play(PrepareMoves(c.id, tuple(c.known[n - 1] for n in parse_numbers(text))))


def run(session: Session, labels: Labels, inp=sys.stdin, out=sys.stdout) -> None:
    config = session.config
    out.write(f"Ruleset {config.ruleset_hash[:16]}  ·  save {session.path}\n")
    out.write("Type h for help.\n\n")
    while True:
        state = session.state
        out.write(render(config, labels, state, session.random_actions) + "\n")
        actions = legal_actions(config, state)
        for i, a in enumerate(actions):
            out.write(f"  {i + 1}. {describe_action(config, labels, state, a)}\n")
        try:
            cmd = ask("> ", inp, out).lower()
        except EOFError:
            out.write("\n")
            return
        before = state
        try:
            if cmd in ("q", "quit"):
                return
            if cmd in ("h", "help", "?"):
                out.write(HELP + "\n\n")
                continue
            if cmd == "s":
                for c in fighters(state):
                    out.write("  " + stats_line(config, labels, c) + "\n")
                out.write("\n")
                continue
            if cmd == "p":
                set_party(session, labels, inp, out)
            elif cmd == "m":
                prepare_moves(session, labels, inp, out)
            elif cmd.isdigit() and 1 <= int(cmd) <= len(actions):
                session.play(actions[int(cmd) - 1])
            else:
                out.write("Pick a number from the list, or h for help.\n\n")
                continue
        except (EngineError, ValueError, IndexError) as e:
            out.write(f"Not allowed: {e}\n\n")
            continue
        except EOFError:
            return
        for note in describe_change(config, labels, before, session.state):
            out.write("  " + note + "\n")
        out.write("\n")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cli", description="Play a creature_dive dive.")
    ap.add_argument("--account", default="player", help="account id; it sets the seed")
    ap.add_argument("--save", type=Path, help="save file (default saves/<account>.json)")
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    ap.add_argument("--labels", type=Path, default=ROOT / "labels" / "prototype-labels.json")
    args = ap.parse_args(argv)

    config = parse_config(args.config.read_text())
    labels = Labels.load(args.labels)
    path = args.save or ROOT / "saves" / f"{args.account}.json"
    if path.exists():
        try:
            session = Session.load(config, path)
        except LogError as e:
            raise SystemExit(
                f"Can't load {path}: {e}.\nSaves are tied to the ruleset they were made with, and the config "
                "has changed since. Play another --account, or move that save aside."
            ) from None
        print(f"Loaded and replayed {len(session.log)} actions from {path}.")
    else:
        session = Session.new(config, path, args.account)
        print(f"New save for account {args.account!r} at {path}.")
    run(session, labels)


if __name__ == "__main__":
    main()
