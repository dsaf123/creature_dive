"""Play on the handheld: a local web page that looks like a retro console.

    python -m web                      # play as account "player" at http://127.0.0.1:8765
    python -m web --account alice      # another account (a separate seed)
    python -m web --port 9000 --open   # pick a port and open the browser
    python -m web --host 0.0.0.0 --password-env CD_PASSWORD --archive-stale
                                       # a hosted server (see deploy/README.md)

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
    path = args.save or ROOT / "saves" / f"{args.account}.json"
    if path.exists() and args.archive_stale:
        old = json.loads(path.read_text()).get("ruleset_hash")
        if old != config.ruleset_hash:
            moved = path.with_name(f"{path.stem}-ruleset-{str(old)[:8]}.json")
            if moved.exists():
                raise SystemExit(f"Can't archive {path}: {moved} already exists.")
            path.rename(moved)
            print(f"The save was made with ruleset {str(old)[:8]}; archived it as {moved}.")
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

    server = serve(App(session, labels), args.host, args.port, quiet=not args.verbose, password=password)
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


if __name__ == "__main__":
    main()
