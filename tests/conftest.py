import copy
import json
from pathlib import Path

import pytest

from engine.config import parse_config

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "prototype.json"
# The golden vectors' frozen copy of the config. Tests with hand-worked
# numbers use it, so tuning config/prototype.json never changes them.
FROZEN_PATH = ROOT / "tests" / "vectors" / "ruleset.json"


def raw_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


@pytest.fixture(scope="session")
def config():
    return parse_config(CONFIG_PATH.read_text())


@pytest.fixture
def raw():
    return copy.deepcopy(raw_config())


@pytest.fixture(scope="session")
def frozen():
    return parse_config(FROZEN_PATH.read_text())
