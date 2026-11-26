import pytest

from engine.actions import (
    ACTION_TYPES, Catch, ChooseStarter, PrepareMoves, SetParty, Switch, UseMove,
    action_from_obj, action_obj,
)
from engine.errors import InvalidAction


SAMPLES = [
    ChooseStarter(1), SetParty((0, 3)), PrepareMoves(0, (1, 11)), UseMove(3), UseMove(15, 2),
    Switch(1), Catch(),
] + [cls() for cls in ACTION_TYPES if not __import__("dataclasses").fields(cls)]


@pytest.mark.parametrize("a", SAMPLES, ids=lambda a: a.NAME)
def test_round_trip(a):
    assert action_from_obj(action_obj(a)) == a


def test_shapes():
    assert action_obj(UseMove(3)) == {"type": "use_move", "move_id": 3}
    assert action_obj(UseMove(15, 2)) == {"type": "use_move", "move_id": 15, "target": 2}
    assert action_obj(SetParty((0, 3))) == {"type": "set_party", "creature_ids": [0, 3]}


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "fly"},
        {"type": "use_move"},
        {"type": "use_move", "move_id": 1, "extra": 1},
        {"type": "use_move", "move_id": True},
        {"type": "switch", "slot": -1},
        {"type": "set_party", "creature_ids": 3},
        "search",
    ],
)
def test_rejects(raw):
    with pytest.raises(InvalidAction):
        action_from_obj(raw)


def test_constructor_checks():
    with pytest.raises(InvalidAction):
        Switch(-1)
    with pytest.raises(InvalidAction):
        UseMove("3")
