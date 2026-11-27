# Hosting the game on Fly.io

The hosted server is the same `python -m web` you run locally, with a few
extra flags (see the `Dockerfile`):

- `--save /data/player.json` keeps the save on a Fly volume, so it survives
  restarts and deploys.
- `--archive-stale` handles a ruleset change. If the save was made with
  another ruleset, it's moved aside as `player-ruleset-<hash>.json`, the same
  way saves are archived locally, and a new save starts.
- `--dice public --ledger-dir /data/ledger` plays with drand's public dice
  and timestamps every random action on Base Sepolia, signed with the key in
  the `RELAY_KEY` secret. The cost record is public at `/costs`.
- `--password-env CD_PASSWORD` puts the game behind a sign-in page. Signing
  in sets a cookie for a year (HttpOnly, Secure over HTTPS), and changing the
  password signs everyone out. Scripts can use HTTP basic auth instead, with
  any user name. `/healthz` stays open for Fly's health check.

Every push to `main` runs the tests on GitHub and, if they pass, deploys
(`.github/workflows/deploy.yml`).

## One-time setup

```bash
fly auth login
```

```bash
fly apps create creature-dive
```

```bash
fly volumes create saves --region ord --size 1 --app creature-dive --yes
```

Pick your password and set it as a Fly secret. It's never stored in the repo:

```bash
fly secrets set CD_PASSWORD='choose-one' --app creature-dive --stage
```

Make the relay's key (it's written to `~/.config/creature_dive/relay-key`,
readable only by you, and never printed), give its address test coins from a
Base Sepolia faucet, and hand the key to Fly without printing it:

```bash
python -m ledger keygen
```

```bash
python -m ledger balance
```

```bash
printf 'RELAY_KEY=%s\n' "$(cat ~/.config/creature_dive/relay-key)" | fly secrets import --app creature-dive --stage
```

Let GitHub deploy for you. This pipes a deploy token straight into the
repository's secrets without printing it:

```bash
fly tokens create deploy --app creature-dive --expiry 8760h | gh secret set FLY_API_TOKEN --repo dsaf123/creature_dive
```

The first deploy:

```bash
fly deploy --app creature-dive
```

The game is then at https://creature-dive.fly.dev/ and the handheld at
https://creature-dive.fly.dev/handheld.html. On a phone, Share → Add to Home
Screen gives it an icon. The Home Screen app keeps its own cookies, so you
sign in once more there.

## Moving a save

To copy your local save up (with the server stopped, so nothing writes at
the same time):

```bash
fly ssh sftp shell --app creature-dive
```

Then `put saves/player.json /data/player.json` and restart with
`fly apps restart creature-dive`.

The machine stops when nobody is playing and starts again on the next visit,
which takes a few seconds while the save replays.
