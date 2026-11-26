"""Strict readers for JSON objects, and conversion of frozen data to JSON.

`to_obj` turns a frozen dataclass into a JSON-like dict. Each field maps to
a key with the field's name, unless the field's metadata gives another
`key`. Fields marked `canonical=False` are caches and are skipped. A field
whose value is None is optional and is omitted, since canonical JSON has no
nulls.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass

from .errors import EngineError


def to_obj(x: object) -> object:
    if is_dataclass(x) and not isinstance(x, type):
        out = {}
        for f in fields(x):
            if not f.metadata.get("canonical", True):
                continue
            v = getattr(x, f.name)
            if v is None:
                continue
            out[f.metadata.get("key", f.name)] = to_obj(v)
        return out
    if type(x) is tuple or type(x) is list:
        return [to_obj(v) for v in x]
    if type(x) in (int, str, bool):
        return x
    raise EngineError(f"can't convert {type(x).__name__} to JSON")


class Reader:
    """Reads one JSON object strictly. Call done() to reject unknown keys."""

    def __init__(self, raw: object, path: str, error: type[EngineError]) -> None:
        if type(raw) is not dict:
            raise error(f"{path}: expected an object")
        self.raw = raw
        self.path = path
        self.error = error
        self.seen: set[str] = set()

    def has(self, key: str) -> bool:
        return key in self.raw

    def value(self, key: str) -> object:
        """The raw value at key, unchecked."""
        return self._get(key)

    def _get(self, key: str) -> object:
        if key not in self.raw:
            raise self.error(f"{self.path}: missing key {key!r}")
        self.seen.add(key)
        return self.raw[key]

    def int(self, key: str, lo: int, hi: int) -> int:
        v = self._get(key)
        if type(v) is not int:
            raise self.error(f"{self.path}.{key}: expected an integer")
        if not lo <= v <= hi:
            raise self.error(f"{self.path}.{key}: {v} is outside [{lo}, {hi}]")
        return v

    def bool(self, key: str) -> bool:
        v = self._get(key)
        if type(v) is not bool:
            raise self.error(f"{self.path}.{key}: expected true or false")
        return v

    def enum(self, key: str, choices: tuple[str, ...]) -> str:
        v = self._get(key)
        if type(v) is not str or v not in choices:
            raise self.error(f"{self.path}.{key}: expected one of {list(choices)}")
        return v

    def list(self, key: str, min_len: int, max_len: int) -> list:
        v = self._get(key)
        if type(v) is not list:
            raise self.error(f"{self.path}.{key}: expected a list")
        if not min_len <= len(v) <= max_len:
            raise self.error(
                f"{self.path}.{key}: length {len(v)} is outside [{min_len}, {max_len}]"
            )
        return v

    def ints(self, key: str, lo: int, hi: int, min_len: int, max_len: int) -> tuple[int, ...]:
        items = self.list(key, min_len, max_len)
        for i, v in enumerate(items):
            if type(v) is not int or not lo <= v <= hi:
                raise self.error(f"{self.path}.{key}[{i}]: expected an integer in [{lo}, {hi}]")
        return tuple(items)

    def obj(self, key: str) -> "Reader":
        return Reader(self._get(key), f"{self.path}.{key}", self.error)

    def objs(self, key: str, min_len: int, max_len: int) -> list["Reader"]:
        items = self.list(key, min_len, max_len)
        return [Reader(v, f"{self.path}.{key}[{i}]", self.error) for i, v in enumerate(items)]

    def done(self) -> None:
        unknown = sorted(set(self.raw) - self.seen)
        if unknown:
            raise self.error(f"{self.path}: unknown keys {unknown}")
