from unittest.mock import Mock

import pytest

from qidi_child_lock import config, touch
from qidi_child_lock.manager import Manager
from qidi_child_lock.safety import HEATERS, Guard


@pytest.fixture
def finish_pin():
    def wait(m):
        assert m.checking is not None
        m.checking.worker.join(2)
        m.poll_pin()
        assert m.checking is None

    return wait


@pytest.fixture
def clock():
    return Mock(return_value=100.0)


@pytest.fixture
def sample():
    return {
        "eventtime": 99.99,
        "status": {
            "webhooks": {"state": "ready"},
            "idle_timeout": {"state": "Idle"},
            "print_stats": {"state": "standby"},
            "pause_resume": {"is_paused": False},
            "virtual_sdcard": {"is_active": False},
            "heaters": {"available_heaters": list(HEATERS)},
            **{name: dict(temperature=25, target=0, power=0) for name in HEATERS},
        },
    }


@pytest.fixture(scope="session")
def cfg():
    return config.change_pin(config.DEFAULT, "0428")


@pytest.fixture
def manager(cfg, sample, clock):
    def fetch():
        sample["eventtime"] = clock() - 0.01
        clock.return_value += 0.001
        return sample

    t = Mock()
    t.read.return_value = []
    t.pending.return_value = False
    t.clear.return_value = True
    t.frames = touch.Frames(0, [0, 0], [0, 0])
    m = Manager(t, Mock(), Guard(fetch, clock), cfg.copy(), [1, 0, 0, 0, 1, 0], clock)
    clock.return_value += 1
    return m
