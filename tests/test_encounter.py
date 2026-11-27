from collections import Counter

import pytest

from engine.dice import Roller
from engine.encounter import encounter_level, rarity_weights, search, shiny_ppm
from engine.rules import step
from engine.actions import ChooseStarter, Enter
from engine.state import initial_state

from .helpers import ctx, tweaked


@pytest.fixture
def config(frozen):
    """Hand-worked numbers here use the golden vectors' frozen ruleset, so tuning doesn't move them."""
    return frozen


def test_weights_at_the_ends(config):
    assert rarity_weights(config, config.locations[0], 0, 0) == (700_000, 220_000, 70_000, 10_000, 0)
    assert rarity_weights(config, config.locations[0], 32, 0) == (400_000, 300_000, 200_000, 90_000, 10_000)
    assert rarity_weights(config, config.locations[0], 200, 0) == rarity_weights(config, config.locations[0], 32, 0)


def test_weights_interpolate_with_floor(config):
    # (w0*(U-d) + w1*d) // U
    w = rarity_weights(config, config.locations[0], 5, 0)
    assert w[0] == (700_000 * 27 + 400_000 * 5) // 32
    assert w[0] == 700_000 + (400_000 - 700_000) * 5 // 32  # same as Python floor form
    assert w[3] == (10_000 * 27 + 90_000 * 5) // 32


def test_chain_boost(config):
    w0 = rarity_weights(config, config.locations[0], 32, 0)
    w10 = rarity_weights(config, config.locations[0], 32, 10)
    assert w10[:2] == w0[:2]
    assert w10[2:] == tuple(x * 1_200_000 // 1_000_000 for x in w0[2:])
    w99 = rarity_weights(config, config.locations[0], 32, 99)
    assert w99[2:] == tuple(x * 2 for x in w0[2:])  # capped at 2x


def test_max_depth_bonus(config):
    assert rarity_weights(config, config.locations[0], 256, 0)[4] == 20_000
    assert rarity_weights(config, config.locations[0], 255, 0)[4] == 10_000


def test_level(config):
    assert encounter_level(config, config.locations[0], 0, 0) == 2
    assert encounter_level(config, config.locations[0], 9, 0) == 6
    assert encounter_level(config, config.locations[0], 100, 0) == 18
    assert encounter_level(config, config.locations[0], 100, 12) == 20
    assert encounter_level(config, config.locations[0], 100, 10_000) == 50


def test_shiny(config):
    assert shiny_ppm(config, 0) == 244
    assert shiny_ppm(config, 10) == 444
    assert shiny_ppm(config, 1000) == 2441


def _dive_state(config):
    s = step(config, initial_state(), ChooseStarter(1), None)
    return step(config, s, Enter(0), None)


def test_no_encounter_leaves_state():
    config = tweaked(frozen=True, **{"locations.0.encounter_chance_ppm": 0})
    s = _dive_state(config)
    assert search(config, s, Roller(ctx())) == s


def test_encounter_starts_battle():
    config = tweaked(frozen=True, **{"locations.0.encounter_chance_ppm": 1_000_000})
    s = _dive_state(config)
    t = search(config, s, Roller(ctx()))
    assert t.phase == "battle"
    assert t.battle.active == 0 and t.battle.turn == 0
    wild = t.battle.wild
    assert wild.id == s.next_id and wild.level == 2
    assert wild.hp > 0


def test_depth0_species_follow_weights():
    config = tweaked(frozen=True, **{"locations.0.encounter_chance_ppm": 1_000_000})
    s = _dive_state(config)
    tiers = Counter()
    for i in range(3000):
        wild = search(config, s, Roller(ctx(i))).battle.wild
        tiers[config.species_by_id[wild.species].rarity] += 1
    assert tiers[4] == 0  # no legendary at depth 0
    assert 1950 < tiers[0] < 2250  # 70%
    assert 550 < tiers[1] < 770  # 22%
