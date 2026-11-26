import json

import pytest

from engine import canonical
from engine.config import SPEC_VERSION, compute_ruleset_hash, load_config, parse_config
from engine.errors import ConfigError
from engine.schema import to_obj


def test_loads(config):
    assert len(config.species) == 37
    assert len(config.moves) == 22
    assert config.types == 6
    assert config.tiers == 5


def test_canonical_form_round_trips(config, raw):
    assert to_obj(config) == raw


def test_ruleset_hash(config, raw):
    expected = canonical.hash_obj({"spec_version": SPEC_VERSION, "config": raw})
    assert config.ruleset_hash == expected == compute_ruleset_hash(raw)


def test_type_chart_is_the_ring(config):
    chart = config.battle.type_chart_ppm
    for i in range(6):
        for j in range(6):
            k = (j - i) % 6
            want = 2_000_000 if k in (1, 2) else 500_000 if k == 3 else 1_000_000
            assert chart[i][j] == want


def test_placeholder_content_covers_roles(config):
    assert {s.type for s in config.species} == set(range(6))
    for loc in config.locations:  # the biome roster: one legendary and one catcher per location
        assert len(loc.tiers[4]) == 1
        assert sum(config.species_by_id[i].catcher for i in loc.species) == 1
    kinds = {m.kind for m in config.moves}
    assert kinds == {"damage", "status", "heal", "revive"}
    assert any(m.stun_chance_ppm for m in config.moves)
    assert any(m.bleed_chance_ppm for m in config.moves)
    for t in range(6):
        damage = [m for m in config.moves if m.kind == "damage" and m.type == t and not (m.stun_chance_ppm or m.bleed_chance_ppm)]
        assert len(damage) == 2
    for s in config.species:
        assert all(20 <= v <= 90 for v in (s.base.hp, s.base.atk, s.base.def_, s.base.spd))


def test_config_is_frozen(config):
    with pytest.raises(Exception):
        config.after_loss = "town"
    with pytest.raises(TypeError):
        config.species_by_id[99] = None


def test_parse_rejects_floats():
    text = json.dumps({"party": 1.5})
    with pytest.raises(ConfigError):
        parse_config(text)


def _expect_error(raw, match):
    with pytest.raises(ConfigError, match=match):
        load_config(raw)


def test_missing_key(raw):
    del raw["party"]["carry_slots"]
    _expect_error(raw, "missing key 'carry_slots'")


def test_unknown_key(raw):
    raw["battle"]["sneaky"] = 1
    _expect_error(raw, "unknown keys")


def test_out_of_range(raw):
    raw["locations"][0]["encounter_chance_ppm"] = 1_000_001
    _expect_error(raw, "outside")


def test_bool_is_not_int(raw):
    raw["party"]["fighter_slots"] = True
    _expect_error(raw, "expected an integer")


def test_unknown_learnset_move(raw):
    raw["species"][0]["learnset"].append({"level": 49, "move": 999})
    _expect_error(raw, "doesn't exist")


def _legendary_of_location_0(raw) -> int:
    rarity = {s["id"]: s["rarity"] for s in raw["species"]}
    return next(i for i in raw["locations"][0]["species"] if rarity[i] == 4)


def test_tier_with_weight_but_no_species(raw):
    legend = _legendary_of_location_0(raw)
    raw["locations"][0]["species"] = [s for s in raw["locations"][0]["species"] if s != legend]
    _expect_error(raw, "tier 4 has a weight but no species")


def test_tier_without_weight_may_be_empty(raw):
    legend = _legendary_of_location_0(raw)
    raw["locations"][0]["species"] = [s for s in raw["locations"][0]["species"] if s != legend]
    raw["locations"][0]["weights_shallow"][4] = 0
    raw["locations"][0]["weights_deep"][4] = 0
    load_config(raw)


def test_duplicate_ids(raw):
    raw["moves"][1]["id"] = raw["moves"][0]["id"]
    _expect_error(raw, "duplicate move id")


def test_basic_strike_id_collision(raw):
    raw["battle"]["basic_strike"]["id"] = 1
    _expect_error(raw, "basic strike id")


def test_bad_move_kind_fields(raw):
    raw["moves"][0]["heal_ppm"] = 5
    _expect_error(raw, "damage move")


def test_type_chart_must_be_square(raw):
    raw["battle"]["type_chart_ppm"][0].append(1_000_000)
    _expect_error(raw, "type chart row 0")


def test_unknown_starter(raw):
    raw["progression"]["starter_species"] = [99]
    _expect_error(raw, "starter species 99")


def test_bad_after_loss(raw):
    raw["after_loss"] = "nowhere"
    _expect_error(raw, "expected one of")


def test_revive_must_leave_hp(raw):
    raw["species"][0]["base"]["hp"] = 3
    _expect_error(raw, "revive would leave it at 0 HP")
