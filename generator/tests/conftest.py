"""Shared fixtures. Run from the generator folder: TMPDIR=/dev/shm/di-tmp python -I -m pytest tests (see README)."""
import copy
import glob
import json
import os
import sys

import pytest

GEN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(GEN)
EX = os.path.join(ROOT, "examples", "insurer-operating-model")
if GEN not in sys.path:
    sys.path.insert(0, GEN)

from rjl_di import ws_adapter  # noqa: E402


def load_exports():
    return ws_adapter.load_exports(sorted(glob.glob(os.path.join(EX, "ws-export", "run-*.json"))))


def load_overlay():
    with open(os.path.join(EX, "engagement-overlay.json"), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def example_spec():
    spec, _ = ws_adapter.adapt(load_exports(), load_overlay(), EX, allow_unsigned=True)
    return spec


@pytest.fixture
def spec(example_spec):
    return copy.deepcopy(example_spec)


@pytest.fixture
def exports():
    return load_exports()


@pytest.fixture
def overlay():
    return load_overlay()


def claim(spec, cid):
    return next(c for c in spec["claims"] if c["id"] == cid)
