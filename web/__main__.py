"""Play on the handheld: a local web page that looks like a retro console.

    python -m web                      # play as account "player" at http://127.0.0.1:8765
    python -m web --account alice      # another account (a separate seed)
    python -m web --port 9000 --open   # pick a port and open the browser
    python -m web --host 0.0.0.0 --password-env CD_PASSWORD --archive-stale
                                       # a hosted server (see deploy/README.md)
    python -m web --dice public        # public dice: every random action is timestamped
                                       # on the test network first (config/ledger.json,
                                       # the relay key in $RELAY_KEY); costs at /costs
    python -m web --auth github --owner github:1638422
                                       # many accounts, signed in with GitHub
                                       # ($GITHUB_CLIENT_ID, $GITHUB_CLIENT_SECRET)
    python -m web --auth github,google # GitHub or Google ($GOOGLE_CLIENT_ID, $GOOGLE_CLIENT_SECRET);
                                       # the Account page links a second sign-in to your account

Controls: arrow keys move, Z or Enter is A, X or Backspace is B, and
Shift is Select (sound on or off). The save is the same action log as the
text client's, so `python -m cli` can pick up the same game.
"""

import argparse
import json
import os
import signal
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
    ap.add_argument("--auth", type=_auth,
                    help="who can play: none (anyone who reaches it, local), password, or sign-in providers, "
                         "comma-separated (github, google), each player with their own account "
                         "(default: password with --password-env, else none)")
    ap.add_argument("--accounts-dir", type=Path,
                    help="with --auth github: where each account's save, and the account list, live (default saves)")
    ap.add_argument("--public-url", help="the server's public address, for sign-in links (e.g. https://creature-dive.fly.dev)")
    ap.add_argument("--contact", metavar="EMAIL",
                    help="the address the public privacy and terms pages give for questions and requests")
    ap.add_argument("--owner", action="append", default=[], metavar="IDENTITY",
                    help="with --auth github: this sign-in (e.g. github:1638422) plays --account's existing save, "
                         "and has no daily limit")
    args = ap.parse_args(argv)

    config = parse_config(args.config.read_text())
    labels = Labels.load(args.labels)
    auth = args.auth or ("password" if args.password_env else "none")
    password = None
    if auth == "password":
        if not args.password_env:
            raise SystemExit("--auth password needs --password-env NAME.")
        password = os.environ.get(args.password_env)
        if not password:
            raise SystemExit(f"--password-env {args.password_env}: that environment variable is empty or unset.")
    public, costs, settings = None, None, {}
    if args.dice == "public":
        public, costs, settings = _public_dice(args)
    suffix = "-public" if public else ""

    def open_game(account_id: str, path: Path) -> App:
        return App(open_session(config, path, account_id, public, args.archive_stale), labels, costs)

    oauth = None
    if auth not in ("none", "password"):
        from . import profile
        from .accounts import AccountStore, load_secret
        from .chat import Hub
        from .oauth import OAuthError, from_env
        from .server import Games, OAuthSignIn

        providers = []
        for name in auth:
            try:
                providers.append(from_env(name))
            except OAuthError as e:
                env = name.upper()
                raise SystemExit(f"--auth {','.join(auth)}: {e}. Set ${env}_CLIENT_ID and ${env}_CLIENT_SECRET.") from None
        folder = args.accounts_dir or ROOT / "saves"
        store = AccountStore(folder / "accounts.json", claims={who: args.account for who in args.owner})
        secret = load_secret(folder / "session-secret")

        def save_path(account_id: str) -> Path:
            return args.save if (account_id == args.account and args.save) else folder / f"{account_id}{suffix}.json"

        def opener(account_id: str) -> App:
            return open_game(account_id, save_path(account_id))

        # Chat names are kept in each account's profile; the hub indexes them
        # all at start-up so a name can't be taken twice.
        names = {}
        for account_id in store.ids():
            kept = profile.path_for(save_path(account_id))
            if kept.exists():
                names[account_id] = json.loads(kept.read_text()).get("name")
        hub = Hub(names=names, owners=(args.account,), mutes_path=folder / "chat-mutes.json")
        limit = settings.get("daily_timestamps_per_account")
        games = Games(opener, costs=costs, store=store, daily_limit=limit, exempt=(args.account,), chat_hub=hub)
        oauth = OAuthSignIn(providers, store, secret, args.public_url)
        print(f"Sign in with {' or '.join(p.label for p in providers)}: {store.count()} accounts; saves in {folder}"
              + (f"; {limit} timestamps a day each" if limit and public else ""))
        target = games
    else:
        target = open_game(args.account, args.save or ROOT / "saves" / f"{args.account}{suffix}.json")

    if args.contact is not None and ("@" not in args.contact or any(c.isspace() for c in args.contact)):
        raise SystemExit("--contact: give an email address.")
    server = serve(target, args.host, args.port, quiet=not args.verbose, password=password, oauth=oauth,
                   contact=args.contact)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"Playing at {url}  (Ctrl+C to stop; the game saves after every action)")
    if args.open:
        webbrowser.open(url)
    def stop(signum, frame):  # Fly stops an idle machine with a signal
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
        if public is not None:
            try:
                public.relay.flush()  # receipts mode: post what's unposted before stopping
            except Exception as e:
                print(f"Couldn't post the relay's receipts before stopping: {e}")


def _auth(text: str):
    """--auth: "none", "password", or sign-in providers like "github,google" (a tuple)."""
    from .oauth import PROVIDERS

    if text in ("none", "password"):
        return text
    names = tuple(text.split(","))
    unknown = [n for n in names if n not in PROVIDERS]
    if not names or unknown or len(set(names)) != len(names):
        raise argparse.ArgumentTypeError(f"use none, password, or providers from {', '.join(PROVIDERS)}, comma-separated")
    return names


def open_session(config, path: Path, account_id: str, public=None, archive_stale: bool = False) -> Session:
    """Load the save at `path`, or start one. With archive_stale, a save made
    with another ruleset is moved to <stem>-ruleset-<hash>.json first."""
    if path.exists() and archive_stale:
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
        return session
    session = Session.new(config, path, account_id, public)
    print(f"New save for account {account_id!r} at {path}.")
    return session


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

    return PublicDice(relay, dice, settings["k_schedule"], settings.get("relay_addresses", ())), report, settings


if __name__ == "__main__":
    main()
