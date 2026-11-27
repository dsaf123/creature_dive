"""Actions: frozen values with a strict JSON form.

The JSON form of an action is its fields plus "type", for example
{"type": "use_move", "move_id": 3, "target": 1}. An optional field that is
absent is omitted.
"""

from dataclasses import dataclass, fields
from typing import ClassVar

from .errors import InvalidAction
from .intmath import u32
from .schema import Reader, to_obj

MAX_U32 = (1 << 32) - 1


class _Action:
    NAME: ClassVar[str] = ""

    def __post_init__(self) -> None:
        for f in fields(self):
            v = getattr(self, f.name)
            if v is None and f.default is None:
                continue
            if type(v) is tuple:
                for item in v:
                    _check_int(item, f.name)
            else:
                _check_int(v, f.name)


def _check_int(v: object, name: str) -> None:
    if type(v) is not int:
        raise InvalidAction(f"{name} must be an integer")
    try:
        u32(v)
    except Exception:
        raise InvalidAction(f"{name} is out of range: {v}") from None


@dataclass(frozen=True, slots=True)
class ChooseStarter(_Action):
    NAME: ClassVar[str] = "choose_starter"
    species_id: int


@dataclass(frozen=True, slots=True)
class SetParty(_Action):
    NAME: ClassVar[str] = "set_party"
    creature_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PrepareMoves(_Action):
    NAME: ClassVar[str] = "prepare_moves"
    creature_id: int
    move_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Enter(_Action):
    NAME: ClassVar[str] = "enter"
    location: int


@dataclass(frozen=True, slots=True)
class StepDown(_Action):
    NAME: ClassVar[str] = "step_down"


@dataclass(frozen=True, slots=True)
class StepUp(_Action):
    NAME: ClassVar[str] = "step_up"


@dataclass(frozen=True, slots=True)
class Search(_Action):
    NAME: ClassVar[str] = "search"


@dataclass(frozen=True, slots=True)
class Bank(_Action):
    NAME: ClassVar[str] = "bank"


@dataclass(frozen=True, slots=True)
class Exit(_Action):
    NAME: ClassVar[str] = "exit"


@dataclass(frozen=True, slots=True)
class UseMove(_Action):
    NAME: ClassVar[str] = "use_move"
    move_id: int
    target: int | None = None  # a fighter slot, for heals and revives


@dataclass(frozen=True, slots=True)
class Switch(_Action):
    NAME: ClassVar[str] = "switch"
    slot: int


@dataclass(frozen=True, slots=True)
class Catch(_Action):
    NAME: ClassVar[str] = "catch"


@dataclass(frozen=True, slots=True)
class UseItem(_Action):
    NAME: ClassVar[str] = "use_item"
    item_id: int
    slot: int  # the fighter slot it's used on


ACTION_TYPES = (
    ChooseStarter, SetParty, PrepareMoves, Enter, StepDown, StepUp,
    Search, Bank, Exit, UseMove, Switch, Catch, UseItem,
)
BY_NAME = {cls.NAME: cls for cls in ACTION_TYPES}

Action = (
    ChooseStarter | SetParty | PrepareMoves | Enter | StepDown | StepUp
    | Search | Bank | Exit | UseMove | Switch | Catch | UseItem
)


def action_obj(action: Action) -> dict:
    if type(action) not in ACTION_TYPES:
        raise InvalidAction(f"not an action: {action!r}")
    out = to_obj(action)
    out["type"] = action.NAME
    return out


def action_from_obj(raw: object) -> Action:
    if type(raw) is not dict or type(raw.get("type")) is not str or raw["type"] not in BY_NAME:
        raise InvalidAction(f"unknown action: {raw!r}")
    cls = BY_NAME[raw["type"]]
    r = Reader(raw, "action", InvalidAction)
    r.enum("type", (cls.NAME,))
    kwargs = {}
    for f in fields(cls):
        if f.default is None and not r.has(f.name):
            continue
        if f.type == tuple[int, ...]:
            kwargs[f.name] = r.ints(f.name, 0, MAX_U32, 0, 1 << 10)
        else:
            kwargs[f.name] = r.int(f.name, 0, MAX_U32)
    r.done()
    return cls(**kwargs)
