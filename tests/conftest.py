import copy
import json
from pathlib import Path

import pytest

from engine.config import parse_config

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "prototype.json"


def raw_config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


@pytest.fixture(scope="session")
def config():
    return parse_config(CONFIG_PATH.read_text())


@pytest.fixture
def raw():
    return copy.deepcopy(raw_config())
