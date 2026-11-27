"""Merkle roots and inclusion proofs over 32-byte leaves, with SHA-256.

leaf = SHA256(0x00 || item), node = SHA256(0x01 || left || right), as in
RFC 6962, so a leaf can never pass for a node. A level with an odd count
carries its last node up unchanged.
"""

import hashlib


def _leaf(item: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + item).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def _levels(items: list[bytes]) -> list[list[bytes]]:
    if not items:
        raise ValueError("a Merkle tree needs at least one item")
    level = [_leaf(x) for x in items]
    levels = [level]
    while len(level) > 1:
        nxt = [_node(level[i], level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2:
            nxt.append(level[-1])
        level = nxt
        levels.append(level)
    return levels


def root(items: list[bytes]) -> bytes:
    return _levels(items)[-1][0]


def proof(items: list[bytes], index: int) -> list[str]:
    """Sibling hashes from leaf to root, each "L:<hex>" or "R:<hex>" for the
    side the sibling is on. A carried-up node has no sibling at that level."""
    out = []
    for level in _levels(items)[:-1]:
        sib = index ^ 1
        if sib < len(level):
            out.append(("L:" if sib < index else "R:") + level[sib].hex())
        index //= 2
    return out


def verify(item: bytes, path: list[str], expected_root: bytes) -> bool:
    h = _leaf(item)
    for step in path:
        side, _, sib = step.partition(":")
        s = bytes.fromhex(sib)
        h = _node(s, h) if side == "L" else _node(h, s)
    return h == expected_root
