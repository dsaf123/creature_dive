"""Canonical JSON and SHA-256 hashing.

Canonical JSON is UTF-8 with object keys sorted, no insignificant
whitespace, and no floats or nulls. To keep escaping trivial for every
language, strings (keys included) may only use printable ASCII, excluding
the double quote and the backslash. Integers must lie in [0, 2^63).
"""

import hashlib
import json

from .errors import CanonicalError
from .intmath import I63


def _check_string(s: str) -> str:
    for ch in s:
        o = ord(ch)
        if o < 0x20 or o > 0x7E or ch == '"' or ch == "\\":
            raise CanonicalError(f"string has a disallowed character: {s!r}")
    return s


def _encode(x: object, out: list[str]) -> None:
    if x is True:
        out.append("true")
    elif x is False:
        out.append("false")
    elif type(x) is int:
        if not 0 <= x < I63:
            raise CanonicalError(f"integer out of range: {x}")
        out.append(str(x))
    elif type(x) is str:
        out.append('"' + _check_string(x) + '"')
    elif type(x) is list or type(x) is tuple:
        out.append("[")
        for i, item in enumerate(x):
            if i:
                out.append(",")
            _encode(item, out)
        out.append("]")
    elif type(x) is dict:
        out.append("{")
        keys = list(x.keys())
        for k in keys:
            if type(k) is not str:
                raise CanonicalError(f"object key is not a string: {k!r}")
            _check_string(k)
        for i, k in enumerate(sorted(keys)):
            if i:
                out.append(",")
            out.append('"' + k + '":')
            _encode(x[k], out)
        out.append("}")
    else:
        raise CanonicalError(f"value can't be canonical JSON: {type(x).__name__}")


def encode(x: object) -> bytes:
    """Encode a JSON-like value (dict, list, tuple, str, int, bool) canonically."""
    out: list[str] = []
    _encode(x, out)
    return "".join(out).encode("ascii")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_obj(x: object) -> str:
    """SHA-256 of the canonical encoding, as lowercase hex."""
    return sha256_hex(encode(x))


def _reject_float(s: str) -> None:
    raise CanonicalError(f"floats aren't allowed: {s}")


def _parse_int(s: str) -> int:
    if s.startswith("-"):
        raise CanonicalError(f"negative integers aren't allowed: {s}")
    return int(s)


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise CanonicalError(f"duplicate key: {k!r}")
        out[k] = v
    return out


def _check_tree(x: object) -> None:
    if x is None:
        raise CanonicalError("null isn't allowed")
    if type(x) is str:
        _check_string(x)
    elif type(x) is list:
        for item in x:
            _check_tree(item)
    elif type(x) is dict:
        for k, v in x.items():
            _check_string(k)
            _check_tree(v)
    elif type(x) is int and x >= I63:
        raise CanonicalError(f"integer out of range: {x}")


def parse(text: str) -> object:
    """Parse JSON strictly: no floats, nulls, negatives, NaN or duplicate keys.

    Whitespace is allowed, so a pretty-printed file parses. Hashes are always
    taken over the canonical re-encoding, never over the input text.
    """

    def _reject_constant(s: str) -> None:
        raise CanonicalError(f"constant isn't allowed: {s}")

    try:
        value = json.loads(
            text,
            parse_float=_reject_float,
            parse_int=_parse_int,
            parse_constant=_reject_constant,
            object_pairs_hook=_no_duplicates,
        )
    except json.JSONDecodeError as e:
        raise CanonicalError(f"invalid JSON: {e}") from None
    _check_tree(value)
    return value
