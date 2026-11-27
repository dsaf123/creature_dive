"""Timestamps on a public test network, public dice from drand, and a record
of what it all costs.

The engine never sees any of this. A random action's entry, minus its dice
round, is hashed into a commitment. The relay timestamps it on the ledger,
and the action then resolves with the first drand round at least `k`
seconds after that timestamp (design doc, "Time anchoring"). The round goes
into the log through the engine's RoundAssigner, and the proof of the
timestamp is kept beside the save.

    net.py      HTTPS JSON with a working certificate store
    drand.py    drand quicknet rounds: the public dice
    merkle.py   Merkle roots and inclusion proofs (SHA-256)
    chain.py    a small JSON-RPC client
    poster.py   signs and sends one posting and waits for it
    prices.py   what the same posting would cost on Base's real network
    relay.py    gathers commitments and posts them in one of three modes
    stamps.py   commitments, the stamped dice source, and save verification
    costs.py    the cost record and its report

Test networks only. The relay's key holds test coins, nothing of value.
"""
