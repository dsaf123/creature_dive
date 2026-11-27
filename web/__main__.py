"""Play on the handheld: a local web page that looks like a retro console.

    python -m web                      # play as account "player" at http://127.0.0.1:8765
    python -m web --account alice      # another account (a separate seed)
    python -m web --port 9000 --open   # pick a port and open the browser
    python -m web --host 0.0.0.0 --password-env CD_PASSWORD --archive-stale
                                       # a hosted server (see deploy/README.md)
    python -m web --dice public        # public dice: every random action is timestamped
                                       # on the test network first (config/ledger.json,
                                       # the relay key in $RELAY_KEY); costs at /costs

Controls: arrow keys move, Z or Enter is A, X or Backspace is B, and
Shift is Select (sound on or off). The save is the same action log as the
text client's, so `python -m cli` can pick up the same game.
"""

import argparse
import json
import os
import webbrowser
from pathlib import Path

from cli.render import Labels
from cli.savefile import Session
from engine.config import parse_config
from engine.errors import LogError

from .server import App, serve

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m web", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--account", default="player", help="account id; it sets the seed")
    ap.add_argument("--save", type=Path, help="save file (default saves/<account>.json)")
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    ap.add_argument("--labels", type=Path, default=ROOT / "labels" / "prototype-labels.json")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open the page in a browser")
    ap.add_argument("--verbose", action="store_true", help="log every request")
    ap.add_argument("--password-env", metavar="NAME", help="ask for the password held in this environment variable")
    ap.add_argument("--dice", choices=("mock", "public"), default="mock",
                    help="mock dice, or drand's public dice with test-network timestamps")
    ap.add_argument("--ledger-config", type=Path, default=ROOT / "config" / "ledger.json")
    ap.add_argument("--ledger-dir", type=Path, help="relay log, cost record and drand cache (default saves/ledger)")
    ap.add_argument("--relay-key-env", default="RELAY_KEY", metavar="NAME",
                    help="environment variable holding the relay account's key (public dice)")
    ap.add_argument(
        "--archive-stale", action="store_true",
        help="if the save was made with another ruleset, move it to <account>-ruleset-<hash>.json and start afresh",
    )
    args = ap.parse_args(argv)

    config = parse_config(args.config.read_text())
    labels = Labels.load(args.labels)
    password = None
    if args.password_env:
        password = os.environ.get(args.password_env)
        if not password:
            raise SystemExit(f"--password-env {args.password_env}: that environment variable is empty or unset.")
    public, costs = None, None
    if args.dice == "public":
        public, costs = _public_dice(args)
    suffix = "-public" if public else ""
    path = args.save or ROOT / "saves" / f"{args.account}{suffix}.json"
    if path.exists() and args.archive_stale:
        old = json.loads(path.read_text()).get("ruleset_hash")
        if old != config.ruleset_hash:
            moved = path.with_name(f"{path.stem}-ruleset-{str(old)[:8]}.json")
            if moved.exists():
                raise SystemExit(f"Can't archive {path}: {moved} already exists.")
            path.rename(moved)
            stamps = path.with_name(path.stem + ".stamps.json")
            if stamps.exists():
                stamps.rename(moved.with_name(moved.stem + ".stamps.json"))
            print(f"The save was made with ruleset {str(old)[:8]}; archived it as {moved}.")
    if path.exists():
        try:
            session = Session.load(config, path, public)
        except LogError as e:
            raise SystemExit(
                f"Can't load {path}: {e}.\nSaves are tied to the ruleset they were made with, and the config "
                "has changed since. Play another --account, or move that save aside."
            ) from None
        print(f"Loaded and replayed {len(session.log)} actions from {path}.")
    else:
        session = Session.new(config, path, args.account, public)
        print(f"New save for account {args.account!r} at {path}.")

    server = serve(App(session, labels, costs), args.host, args.port, quiet=not args.verbose, password=password)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"Playing at {url}  (Ctrl+C to stop; the game saves after every action)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


def _public_dice(args):
    """The relay, drand and cost record for --dice public."""
    try:
        from ledger import costs as cost_record
        from ledger.chain import Chain
        from ledger.drand import Drand
        from ledger.poster import Poster
        from ledger.prices import RealNetwork
        from ledger.relay import Relay
        from ledger.stamps import PublicDice
    except ImportError as e:
        raise SystemExit(f"--dice public needs eth-account (pip install eth-account): {e}") from None
    settings = json.loads(args.ledger_config.read_text())
    key = os.environ.get(args.relay_key_env)
    if not key:
        raise SystemExit(f"--dice public: set ${args.relay_key_env} to the relay's key (python -m ledger keygen).")
    folder = args.ledger_dir or ROOT / "saves" / "ledger"
    chain = Chain(settings["network"])
    chain.check_chain()
    record = cost_record.CostRecord(folder / "costs.jsonl")
    relay = Relay(
        Poster(chain, key), settings["mode"], settings["interval_seconds"], settings["receipt_window_seconds"],
        record, RealNetwork(), folder / "relay-log.jsonl",
    )
    dice = Drand(folder / "drand.jsonl")
    print(f"Public dice: relay {relay.poster.address} on {chain.network}, mode {relay.mode}; costs at /costs")

    def report() -> dict:
        out = cost_record.report(record.rows(), settings["hosting_usd_micro_per_month"], chain.explorer)
        out["relay"] = relay.status()
        out["relay"]["address_url"] = f"{chain.explorer}/address/{relay.poster.address}"
        return out

    return PublicDice(relay, dice, settings["k_seconds"]), report


if __name__ == "__main__":
    main()
