"""The test-network tools.

    python -m ledger keygen              make the relay's key; writes it to a file only you can read
    python -m ledger address             the relay's address (from $RELAY_KEY or the key file)
    python -m ledger balance             its test-coin balance on the network in config/ledger.json
    python -m ledger costs               the cost record as text
    python -m ledger check SAVE          check a public-dice save's timestamps, reading each
                                         posting back from the test network

The key file defaults to ~/.config/creature_dive/relay-key. The key is never
printed.
"""

import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = Path.home() / ".config" / "creature_dive" / "relay-key"


def _settings(path: Path) -> dict:
    return json.loads(path.read_text())


def _key(args) -> str:
    key = os.environ.get("RELAY_KEY")
    if key:
        return key
    if args.key_file.exists():
        return args.key_file.read_text().strip()
    raise SystemExit(f"No relay key: set $RELAY_KEY or run python -m ledger keygen ({args.key_file}).")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ledger", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("keygen", "address", "balance", "costs", "check"))
    ap.add_argument("save", nargs="?", type=Path, help="for check: the save file")
    ap.add_argument("--key-file", type=Path, default=KEY_FILE)
    ap.add_argument("--ledger-config", type=Path, default=ROOT / "config" / "ledger.json")
    ap.add_argument("--ledger-dir", type=Path, default=ROOT / "saves" / "ledger")
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "prototype.json")
    args = ap.parse_args(argv)

    from eth_account import Account

    from .chain import Chain

    if args.command == "keygen":
        if args.key_file.exists():
            raise SystemExit(f"{args.key_file} already exists; not replacing it.")
        args.key_file.parent.mkdir(parents=True, exist_ok=True)
        account = Account.create()
        fd = os.open(args.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(account.key.hex() + "\n")
        print(f"Wrote the relay key to {args.key_file} (readable only by you).")
        print(f"Relay address: {account.address}")
        return

    if args.command == "address":
        print(Account.from_key(_key(args)).address)
        return

    settings = _settings(args.ledger_config)
    chain = Chain(settings["network"])

    if args.command == "balance":
        address = Account.from_key(_key(args)).address
        wei = chain.balance(address)
        print(f"{address} on {chain.network}: {wei / 1e18:.6f} test ETH ({wei} wei)")
        print(f"{chain.explorer}/address/{address}")
        return

    if args.command == "costs":
        from .costs import CostRecord, report, usd

        r = report(CostRecord(args.ledger_dir / "costs.jsonl").rows(), settings["hosting_usd_micro_per_month"])
        if not r["postings"]:
            print("No postings yet.")
            return
        real = r["real"]
        print(f"{r['postings']} postings for {r['commitments']} timestamps over {r['play_seconds'] / 3600:.2f} h of play "
              f"(modes: {', '.join(r['modes'])})")
        print(f"Test network: {r['test_fee_wei'] / 1e18:.8f} test ETH (worth nothing); median gas {r['gas_per_posting']}")
        print(f"On Base's real network: {usd(real['total_usd_micro'])} in all, {usd(real['per_posting_usd_micro'])} a posting, "
              f"{usd(real['per_commitment_usd_micro'])} a timestamp, {usd(real['per_play_hour_usd_micro'])} an hour of play")
        print(f"Hosting: {usd(r['hosting_usd_micro_month'])} a month")
        print("\nThe same play, posted another way (per hour of play; per player-hour with 10 / 100 / 1000 playing):")
        for p in r["projections"]:
            shared = " / ".join(usd(s["per_player_hour_usd_micro"]) for s in p["shared"][1:])
            print(f"  {p['name']:<18} {usd(p['per_hour_usd_micro']):>11}   {shared}   "
                  f"always on: {usd(p['always_on_month_usd_micro'])} a month")
        return

    if args.command == "check":
        if args.save is None:
            raise SystemExit("check needs a save file")
        from engine import canonical
        from engine.config import parse_config
        from engine.log import genesis_hash, save_from_obj

        from . import stamps

        config = parse_config(args.config.read_text())
        save = save_from_obj(canonical.parse(args.save.read_text()))
        data = stamps.load(args.save)
        if not data:
            raise SystemExit(f"{args.save} has no timestamps (it plays with mock dice).")
        genesis = genesis_hash(save.ruleset_hash, bytes.fromhex(save.seed))
        relays = set(settings["relay_addresses"]) if settings.get("relay_addresses") else None
        problems = stamps.check(data, save.log, genesis, settings["k_schedule"], chain, relays)
        n = len(data["stamps"])
        if problems:
            print(f"{len(problems)} problem(s) in {n} timestamps:")
            for p in problems[:20]:
                print("  " + p)
            raise SystemExit(1)
        print(f"All {n} timestamps and the genesis check out against {chain.network}.")
        if config.ruleset_hash != save.ruleset_hash:
            print("(The save is from another ruleset; its moves weren't replayed here.)")


if __name__ == "__main__":
    main()
