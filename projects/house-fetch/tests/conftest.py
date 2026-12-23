import os

os.environ.setdefault("MUJOCO_GL", "egl")

import pytest

from house_fetch import gates
from house_fetch.house import House


@pytest.fixture(scope="session")
def house() -> House:
    return House.load()


@pytest.fixture(scope="session")
def bench() -> gates.Bench:
    """One robot in one house per test process: building it takes a second."""
    return gates.bench()


@pytest.fixture
def kit(bench):
    """A fresh world (tuning seed 10000), robot at home."""
    bench.reset(10000)
    bench.commander.executor.use_stage(1)
    return bench.kit
