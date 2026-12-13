"""Synthetic cooperative host, with no Linux device, socket or printer access."""

import threading

import pytest

from qidi_child_lock import config, panel, ui


@pytest.fixture
def gate(cfg, clock):
    return panel.ActionLock(dict(cfg, auto=True), clock)


def enter(gate, digits="0428"):
    for digit in digits:
        gate.key(digit)
    gate._attempt.worker.join(2)
    assert not gate._attempt.worker.is_alive()
    gate.tick(contacts=False)


def unlock(gate, clock):
    enter(gate)
    assert gate.locked
    clock.return_value += panel.QUIET
    gate.tick(contacts=False)
    assert not gate.locked


@pytest.mark.parametrize("name", ["Unload", "Move", "Cancel print"])
def test_locked_start_and_gesture_boundaries(gate, clock, name):
    blocked = gate.begin(name)
    assert blocked is None
    unlock(gate, clock)
    assert not gate.finish(name, blocked)
    t = gate.begin(name)
    assert not gate.finish("Different widget", t)
    assert not gate.finish(name, t)
    t = gate.begin(name)
    assert gate.finish(name, t)
    assert not gate.finish(name, t)
    t = gate.begin(name)
    gate.cancel()
    assert not gate.finish(name, t)
    t = gate.begin(name)
    gate.lock()
    unlock(gate, clock)
    assert not gate.finish(name, t)


def test_idle_including_timeout_crossed_mid_gesture(gate, clock):
    widget = object()
    unlock(gate, clock)
    clock.return_value += 59
    assert gate.finish(widget, gate.begin(widget))
    clock.return_value += 59
    pending = gate.begin(widget)
    clock.return_value += 1
    assert not gate.finish(widget, pending)
    assert gate.locked


def test_keystrokes_expire_and_wrong_pin_cannot_open(gate, clock):
    gate.key("0")
    clock.return_value += ui.PIN_TIMEOUT
    gate.key("4")
    assert gate.count == 1
    gate.key("<")
    assert gate.count == 0
    gate.key("6")
    gate.key("C")
    enter(gate, "0000")
    assert gate.wrong and gate.locked
    unlock(gate, clock)


@pytest.mark.parametrize("contact", [True, None, 0])
def test_no_unlock_until_quiet(gate, clock, contact):
    enter(gate)
    clock.return_value += 0.3
    gate.tick(contacts=contact)
    gate.tick(contacts=False)
    assert gate.locked
    clock.return_value += panel.QUIET
    gate.tick(contacts=False)
    assert not gate.locked


def test_abandoned_success_expires(gate, clock):
    enter(gate)
    gate.tick(contacts=True)
    clock.return_value += ui.PIN_TIMEOUT
    gate.tick(contacts=False)
    clock.return_value += panel.QUIET
    gate.tick(contacts=False)
    assert gate.locked and not gate.checking


@pytest.mark.parametrize("cancel", [True, False])
def test_ignore_cancelled_or_stalled_success(gate, clock, monkeypatch, cancel):
    resume = threading.Event()
    monkeypatch.setattr(config, "verify", lambda *_: resume.wait(2))
    try:
        for digit in "0428":
            gate.key(digit)
        if cancel:
            gate.lock()
        else:
            clock.return_value += panel.PIN_BUDGET
        gate.tick(contacts=False)
        assert gate.locked
        assert gate.begin("Unload") is None
    finally:
        resume.set()
    gate._attempt.worker.join(2)
    gate.tick(contacts=False)
    clock.return_value += 1
    gate.tick(contacts=False)
    assert gate.locked


def test_manual_only_and_unset_pin(cfg, clock):
    with pytest.raises(ValueError):
        panel.ActionLock(config.DEFAULT, clock)
    manual = panel.ActionLock(cfg, clock)
    clock.return_value += 500
    assert not manual.locked
    manual.lock()
    assert manual.locked
