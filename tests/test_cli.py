"""The text client: scripted play, save and reload, and rendering."""

import io
import json
from pathlib import Path

from cli.__main__ import run
from cli.render import Labels, describe_action, describe_change, pct, render
from cli.savefile import Session
from engine.actions import action_from_obj
from engine.config import parse_config
from engine.legal import legal_actions
from engine.log import append, genesis_hash
from engine.state import initial_state, state_hash
from engine.dice import MockDice

ROOT = Path(__file__).resolve().parent.parent
LABELS = Labels.load(ROOT / "labels" / "prototype-labels.json")


def play(session, keys):
    out = io.StringIO()
    run(session, LABELS, io.StringIO("".join(k + "\n" for k in keys)), out)
    return out.getvalue()


def test_scripted_game_saves_and_replays(config, tmp_path):
    path = tmp_path / "save.json"
    s = Session.new(config, path, "cli-test")
    text = play(s, ["1", "1", "2", "1", "1", "1", "h", "s", "99", "q"])
    assert "Choose your starter" in text and "Pick a number" in text
    assert len(s.log) == 6
    again = Session.load(config, path)
    assert state_hash(again.state) == state_hash(s.state) and again.head == s.head
    # The file is canonical JSON with the ruleset hash and seed.
    saved = json.loads(path.read_text())
    assert saved["ruleset_hash"] == config.ruleset_hash and len(saved["log"]) == 6


def test_party_and_move_commands(config, tmp_path):
    s = Session.new(config, tmp_path / "s.json", "cli-party")
    play(s, ["1", "m", "1", "2", "p", "1", "q"])
    assert s.state.bank[0].prepared == (s.state.bank[0].known[1],)
    assert s.state.party == (0,)


def test_bad_input_is_refused(config, tmp_path):
    s = Session.new(config, tmp_path / "s.json", "cli-bad")
    out = play(s, ["1", "p", "7", "q"])
    assert "Not allowed" in out and len(s.log) == 1


def test_no_names_in_saves(config, tmp_path):
    s = Session.new(config, tmp_path / "s.json", "cli-names")
    play(s, ["1", "1", "1", "1", "q"])
    text = (tmp_path / "s.json").read_text()
    for name in LABELS.raw["species"].values():
        assert name not in text


def test_pct():
    assert pct(950_000) == "95.0%" and pct(244) == "0.0%" and pct(62_500) == "6.3%"


def test_render_every_state_of_the_long_vector():
    vectors = ROOT / "tests" / "vectors"
    config = parse_config((vectors / "ruleset.json").read_text())
    v = json.loads((vectors / "long_session.json").read_text())
    seed = bytes.fromhex(v["seed"])
    state, head = initial_state(), genesis_hash(config.ruleset_hash, seed)
    for i, raw in enumerate(v["actions"]):
        before = state
        p = append(config, seed, state, head, i, action_from_obj(raw), MockDice())
        state, head = p.state, p.head
        assert render(config, LABELS, state, i)
        describe_change(config, LABELS, before, state)
        for a in legal_actions(config, state):
            assert describe_action(config, LABELS, state, a)
