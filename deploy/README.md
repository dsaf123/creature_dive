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
- `--auth github` lets anyone sign in with GitHub, and each sign-in gets
  its own account and save under `/data/accounts` (the list is
  `accounts.json`). An account is linked to the GitHub user's numeric id, so
  a renamed GitHub account keeps its saves. Only the user name and display
  name are kept: no email, and no scopes are asked for. The sign-in cookie
  lasts a year (HttpOnly, Secure over HTTPS) and is signed with a key made
  once at `/data/accounts/session-secret`; deleting that file signs everyone
  out. `/healthz` and `/costs` stay open.
- `--auth github,google` offers Google sign-in too, with the `openid profile`
  scopes only (Google's stable user id and display name; no email). Someone
  signed in can link the other provider on the Account page, so either sign-in
  opens the same account. A sign-in that already has its own account isn't
  linked: accounts are never merged.
- `/about`, `/privacy` and `/terms` are public, like `/costs`, for Google's
  consent screen (home page, privacy policy, terms of service). `--contact
  EMAIL` is the address they give for questions and deletion requests.
  Players can also delete their own account from the Account page, which
  removes its files, sign-in links and chat name straight away. The owner's
  account can't be deleted that way.
- `--owner github:1638422` gives that GitHub account the existing
  `/data/player-public.json` save, and exempts it from the daily limit.
- Every other account can take `daily_timestamps_per_account` random actions
  a day (UTC), set in `config/ledger.json`, so open sign-up can't drain the
  relay's test coins.
- `--public-url` builds the sign-in callback address. It must match the
  GitHub OAuth app's callback exactly.

For a single shared password instead (the old setup), use
`--auth password --password-env CD_PASSWORD`.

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

Register a GitHub OAuth app at https://github.com/settings/applications/new:

- Application name: Creature Dive
- Homepage URL: https://creature-dive.fly.dev
- Authorization callback URL: https://creature-dive.fly.dev/auth/github/callback
- Leave "Enable Device Flow" off.

Then generate a client secret on the app's page. Save the client id and the
secret to two files, readable only by you, and hand both to Fly without
printing them:

```bash
mkdir -p ~/.config/creature_dive && touch ~/.config/creature_dive/github-client-id ~/.config/creature_dive/github-client-secret && chmod 600 ~/.config/creature_dive/github-client-*
```

```bash
printf 'GITHUB_CLIENT_ID=%s\nGITHUB_CLIENT_SECRET=%s\n' "$(cat ~/.config/creature_dive/github-client-id)" "$(cat ~/.config/creature_dive/github-client-secret)" | fly secrets import --app creature-dive --stage
```

To add Google sign-in, open https://console.cloud.google.com/:

1. Create a project (for example "Creature Dive").
2. Under *Google Auth Platform*, set up the consent screen. Choose
   *External*, enter the app name, and give a support email. Players see that
   address on Google's sign-in screen, so use one you're happy to show.
3. Under *Clients*, create an OAuth client of type *Web application* with
   the authorized redirect URI
   `https://creature-dive.fly.dev/auth/google/callback`.
4. Under *Audience*, publish the app to production. While it's in testing,
   only the test users you list there can sign in. With only these basic
   scopes Google usually doesn't need a review, but the console says for sure.

Save the client id and secret like GitHub's, hand them to Fly without
printing them, and switch the `Dockerfile`'s `--auth github` to
`--auth github,google`:

```bash
touch ~/.config/creature_dive/google-client-id ~/.config/creature_dive/google-client-secret && chmod 600 ~/.config/creature_dive/google-client-*
```

```bash
printf 'GOOGLE_CLIENT_ID=%s\nGOOGLE_CLIENT_SECRET=%s\n' "$(cat ~/.config/creature_dive/google-client-id)" "$(cat ~/.config/creature_dive/google-client-secret)" | fly secrets import --app creature-dive --stage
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
