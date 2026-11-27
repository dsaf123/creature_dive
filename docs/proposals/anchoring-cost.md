# Proposal: what timestamps cost, and how to make them cheaper

*Status: proposal, for the owner's decision (2026-11-27). Nothing here is
built. Options C and D change a rule marked decided, so they need the
owner's explicit approval.*

*Update (owner, 2026-11-27): **option C is chosen** for the hosted
prototype, because waiting for a block and then a dice round made play
feel slow (about 5.5 s per random action, measured). The relay signs a
receipt at once and posts its log head every hour, at start-up and at
shutdown. k is 1 for receipts from 2026-11-28 01:00 UTC (a receipt's time
is the second it was signed, so the round a second later can't be out
yet). Measured with live drand rounds: about 2 s per random action
(0.2 to 3.2 s). That's the floor while drand makes a round every 3 s.*

## The question

The design doc's time anchoring (decided) says every random action's
commitment "must be included on-chain" before its public dice round
resolves. Commitments are aggregated by a relay into "one Merkle root per
block". This proposal works out what that costs and sets out the options.

## How much timestamping a game needs

- In the owner's playtest save, **708 of 785 actions (90%) were random**.
  Every depth step, search, battle move and catch needs a timestamp.
- With the relay, the cost depends on **how often a root is posted**, not on
  how many people play. One root covers every commitment in its block.
- With no relay, where each player posts their own, the cost grows with
  every random action.

## The numbers

Fees here assume one small posting (a Merkle root, about one plain
transaction) on an Ethereum layer 2 such as Base, at **$0.002 to $0.02 each**.
Published figures disagree and fees move with demand. Treat these as
orders of magnitude, and measure on the test network before deciding
(see below).

| How roots are posted | Postings per hour of play | Per hour of play | Per month if someone is always playing |
|---|---|---|---|
| Every 2 s block (as decided) | 1,800 | $3.60 to $36 | $2,600 to $26,000 |
| Every 12 s (base-layer pace) | 300 | $0.60 to $6 | $430 to $4,300 |
| Every 5 min | 12 | $0.02 to $0.24 | $17 to $170 |
| Every hour | 1 | under $0.02 | $1.50 to $15 |
| No relay, each player posts | about 1 per random action | $0.70 to $13 per player | grows with players |

At large scale the decided design is cheap per player. 1,000 players at once
share the same $3.60 to $36 an hour. At hobby scale it's the most expensive
row, because the cost per block is paid whether one person plays or a
thousand.

The test network costs nothing in ledger fees, so the prototype can measure
all of this for free.

## Options

### A. Post at the base-layer pace (no rule change)

Post a root every 12 s instead of every 2 s. That's 6 times cheaper, but
every random action waits for the next posting plus `k`: about 6 to 15 s.
With 90% of actions random, a dive would feel slow. It's worth trying on
the test network before ruling it out.

### B. A cheaper ledger (no rule change)

The design doc already leaves "Which chain to use, or an L2 or app-chain?"
open. App-chains and chains that keep their data elsewhere can be 10 to 100
times cheaper per posting. This doesn't change the rules. The price is
weaker guarantees and younger tooling, and per-block posting still costs
something every block.

### C. Relay receipts, with a root posted every W minutes (changes a decided rule)

The relay keeps its own append-only, hash-chained log, the way public
certificate logs do. Each commitment gets a signed receipt **at once**.

- **What a receipt holds:** the commitment, the hash of the relay's previous
  entry, and the latest public dice round the relay has seen, `r`. The relay
  signs it.
- **The round is still assigned, never chosen:** the action resolves with
  round `r + k`, a round nobody has seen yet.
- **The ledger part:** every W minutes (*placeholder*, say 60) the relay
  posts its log head to the ledger. That fixes the log for good.
- **Play is instant again**, apart from the wait for the dice round (about
  3 s with drand's quicknet).
- **Cost:** with W = 60, it's $1.50 to $15 a month, whatever the number of
  players.

**What this gives up.** Between postings you trust the relay. It can't
change a roll, but a relay that colludes with one player could fork its log
and backdate that player's commitment to a round already published. That
lets the player pick a branch, which is the attack timestamps exist to stop.

**What limits it:**
- **The window:** a forged entry can't claim a round from before the last
  posted root, so backdating is limited to within W.
- **Proof of a fork:** forking means rewriting every later entry. Any player
  who holds a later receipt that's missing from the posted root has a
  signed proof that the relay cheated.
- **Weak when quiet:** with few players there may be no such receipt, so
  this protection is weakest exactly when the game is small.
- **Witnesses (optional):** a few independent, free-to-run witnesses can
  co-sign the relay's log head every few seconds. Then a fork needs the
  relay and every witness to collude. This is how public certificate
  transparency logs are checked today.
- **The decided fallback stays:** players can always post directly to the
  ledger.

**Rule change:** "Its commitment hash must be included on-chain" before the
action resolves would become "receipted by the relay before it resolves, and
included on-chain within W". Every other anchoring rule stays: the round is
assigned, there's one linear commitment chain per account, and the account
genesis is on-chain.

### D. Players pay their own ledger cost (changes the spirit of a decided rule)

Each player posts their own commitments, which is today's fallback made the
default. The cost is spread out, but every player pays $0.70 to $13 an hour
of play to the network. That works against "nothing to buy" and the design
doc's "no payments at all" stance, so it's listed for completeness, not
recommended.

## Recommendation

1. **Build the test-network prototype with the posting interval as config:**
   every block, every 12 s, and receipts plus W. It records the measured cost
   of each posting, random actions per hour of play, and how long each
   random action waits. It costs nothing in ledger fees.
2. **Play each mode** and decide with real numbers: whether 12 s waits are
   bearable (option A), and whether C's trust window is acceptable.
3. **If C is chosen**, add witnesses before any release, since the fork proof
   is weakest when there are few players.

## Decisions for the owner

1. Is option C acceptable in principle, a relay trusted for at most W
   minutes and caught if it cheats? If not, the choice is between A and B.
2. Should the test-network prototype support all three posting modes?
3. A starting value for W, if C stays in play.

## Sources for the fee range

Secondary sources, which disagree; measure before deciding:
- [Ethereum L2 Wars 2026 (COINCRAFT)](https://coincraft.io/en/blog/ethereum-l2-war-2026-base-arbitrum-op-comparison)
- [Layer 2 Rollup Fees in 2026 (aioapex)](https://aioapex.com/en/blog/layer-2-rollup-fees-collapsed-in-2026-what-it-means-for-on-chain-activity-mr4j4b0o)
- [Ethereum L2 Scorecard 2026 (spotedcrypto)](https://www.spotedcrypto.com/ethereum-l2-scorecard-2026-tvl-fees-security/)
- [Base Network Fees Explained (chaincost)](https://chaincost.app/guides/base-network-fees/)
