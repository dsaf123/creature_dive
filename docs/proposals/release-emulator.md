# Proposal: the release emulator

*Status: proposal, for the owner's review (2026-11-27). Nothing here is built yet.*

**Goal.** A hosted server you can play from a phone. It works the way the
release will (accounts, signed logs, public dice and timestamps), with no
real chain and nothing of value. It also lets you play any archived ruleset
whenever you like, for testing. Everything lives outside `engine/`. The
engine stays as it is: `step()` is already written for a real dice source.

The design doc's release sections (Save model, Accounts, Rulesets and saves,
Time anchoring) are the spec. This proposal only emulates them. It decides
nothing new for the release.

## Scope change

CLAUDE.md says not to build "any blockchain or ledger code", and the design
doc lists "the ledger itself" as out of scope for the prototype. The owner
asked for this on 2026-11-27. If approved, both get a line saying a ledger
**stand-in** (a server-run emulation, not a blockchain) is in scope under
`emulator/`, and the engine rules are unchanged.

## 1. Rulesets you can pick

A ruleset is its config **and** the engine code it ran on, since rule
changes came with code. Each one is frozen as a git tag, `ruleset-<hash8>`.

| Ruleset | Commit | Archived saves |
|---|---|---|
| 8a59a50c | e8b8f16 to 52561bf (M0 to M3) | yes |
| 017e8eff | 80b096e | yes |
| 596b7561 | 0908248 | yes |
| 2563d92c | 9bf924c | yes |
| 7aac5882 | never committed | yes, but it can't be rebuilt |
| 28e8c0ad | b3acf72 (live) | the current saves |

The image builds every tag into `rulesets/<hash>/`. Each ruleset runs in its
own worker process, so two engine versions never share an import. The front
server routes `/r/<hash8>/` to that worker. The home page lists the rulesets
with their dates and tuning-log notes, and you can open your save in any of
them. From now on, a deploy that changes the ruleset tags it automatically.

## 2. Accounts (mirrors "Accounts", decided)

- **Passkey sign-in.** You register with Face ID or Touch ID. The phone
  keeps the key; the server keeps only the public key.
- **The account address isn't the key.** It's the hash of your registration
  record, so adding or replacing a passkey keeps the whole save, as the
  design doc requires. Each `(account, ruleset)` gets its own seed and log.
- **Session keys, so you aren't asked for Face ID on every step.** At
  sign-in the passkey signs a short-lived session key (P-256, made by the
  browser and never exportable). That key signs each log entry silently.
  This is how smart accounts handle games, too.
- **Every log entry is signed**, and the Proof tab checks the signatures as
  well as the hashes.

## 3. Public dice (mirrors "public dice", decided)

The server fetches real rounds from drand's quicknet (a new round every 3
seconds) and serves them as a `DiceSource`. That's the interface the engine
already uses, and a quicknet round is exactly 32 bytes. Rounds are cached,
so a replay never needs the network again.

## 4. The ledger stand-in (mirrors "Time anchoring", decided)

A server-run, append-only chain of blocks, one every 2 seconds
(*placeholder*). Each block holds the Merkle root of the commitments it
received and its own timestamp.

- **Account genesis** is a ledger entry. Your first usable round is the
  first round after that block.
- **A random action is committed first.** Its hash goes into the next
  block, and you get an inclusion receipt. Its round is then *assigned*:
  the first round at least `k` seconds after the block (*placeholder*, 3 s).
  You can't choose it, and waiting gains nothing.
- **Commitments form one chain per account.** Each one names the previous
  one, so a result can't be skipped by never revealing it.
- **Non-random actions settle at once**, as in the design doc.
- The ledger is public at `/ledger`: blocks, roots and receipts. A
  verifier can recheck any save against it.

**What it feels like:** a random action (every depth step, search, move
and catch) takes roughly 3 to 6 seconds, because that's how the release
behaves. Measuring that is one of the prototype's four questions.

## 5. Two dice modes per save

- **Release timing:** passkey, signed entries, drand, the ledger. This is
  the production emulator.
- **Instant:** mock dice, no waiting, for quick testing. It's labelled as a
  different save, since it's not the same game.

## Milestones

1. Ruleset tags, per-ruleset workers and the picker. Accounts by name with
   the current password, to start.
2. Passkeys, session keys and signed entries, with verification in the
   Proof tab.
3. drand dice.
4. The ledger stand-in: genesis, commitments, receipts, assigned rounds and
   the `/ledger` page.
5. A verifier script that rechecks a save against the ledger and drand.

The tests and golden vectors stay as they are. Each milestone adds its own
tests, and the engine's purity test still guards `engine/`.

## Decisions for the owner

1. **Approve the scope change** above.
2. **Signature checks: stdlib or a library?** P-256 verification can be
   written with integers in about 60 lines, so a verifier needs nothing
   installed, or the server can use the `cryptography` package. *Suggested:
   stdlib, checked against published test vectors.*
3. **drand signatures:** checking quicknet's BLS signatures in pure Python
   is slow. *Suggested:* store each round's signature now and check it in
   the verifier script later.
4. **Timing placeholders:** a block every 2 s, `k` = 3 s.
