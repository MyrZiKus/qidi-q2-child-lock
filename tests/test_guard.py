from unittest.mock import Mock

import pytest

from qidi_child_lock import safety


@pytest.mark.parametrize(
    "section,field,value",
    [
        ("webhooks", "state", "shutdown"),
        ("idle_timeout", "state", "Printing"),
        ("idle_timeout", "state", "Ready"),
        ("print_stats", "state", "printing"),
        ("print_stats", "state", "paused"),
        ("print_stats", "state", "error"),
        ("pause_resume", "is_paused", True),
        ("virtual_sdcard", "is_active", True),
        ("virtual_sdcard", "is_active", 0),
        ("heaters", "available_heaters", ["extruder"]),
        (
            "heaters",
            "available_heaters",
            list(safety.HEATERS) + ["heater_generic spare"],
        ),
        ("heater_bed", "temperature", 40),
        ("extruder", "power", False),
        ("extruder", "temperature", float("nan")),
        ("extruder", "temperature", 0),
        ("extruder", "target", "0"),
    ]
    + [(name, key, 0.01) for name in safety.HEATERS for key in ("target", "power")],
)
def test_unsafe(manager, sample, section, field, value):
    sample["status"][section][field] = value
    assert not manager.lock()
    assert not manager.lock(test=True)
    manager.touch.grab.assert_not_called()


@pytest.mark.parametrize("value", [None, False, {}, {"eventtime": 0}, TimeoutError(), ValueError()])
def test_missing(manager, value):
    manager.guard.fetch = Mock(side_effect=[value])
    assert not manager.lock()
    manager.touch.grab.assert_not_called()


@pytest.mark.parametrize("age", [1, -1, False, float("nan")])
def test_stale(sample, clock, age):
    sample["eventtime"] = clock() - age if type(age) is not bool else age
    assert not safety.Guard(lambda: sample, clock).check()


def test_repeat(sample, clock):
    guard = safety.Guard(lambda: sample, clock)
    assert guard.check()
    assert not guard.check()


def test_get(monkeypatch):
    cls = Mock()
    monkeypatch.setattr(safety, "HTTPConnection", cls)
    conn = cls.return_value
    response = conn.getresponse.return_value
    response.status = 200
    response.read.return_value = b'{"result":42}'
    assert safety.snapshot() == 42
    cls.assert_called_once_with("127.0.0.1", 7125, timeout=0.25)
    conn.request.assert_called_once_with("GET", safety.QUERY)
    assert "heater_generic%20chamber" in safety.QUERY
    conn.close.assert_called_once()
