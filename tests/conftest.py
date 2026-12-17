import json
from pathlib import Path

import pytest

from taskspec import load_ontology

ROOT = Path(__file__).resolve().parent.parent


def _load(p):
    return json.loads((ROOT / p).read_text())


@pytest.fixture(scope="session")
def ontology():
    return load_ontology()


@pytest.fixture(scope="session")
def registry():
    return _load("specs/registry.json")


@pytest.fixture(scope="session")
def presets():
    return _load("specs/presets.json")


@pytest.fixture(scope="session")
def sample():
    return _load("data/sample.json")


@pytest.fixture(scope="session")
def cases():
    return _load("conformance/cases.json")
