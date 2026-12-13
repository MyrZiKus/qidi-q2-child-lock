"""Never contact a real service or a physical input device."""

import json
import runpy
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from qidi_child_lock import config, safety, stop, ui

ROOT = Path(__file__).parents[1]
SYNC = (0, 0, 0)
UP = [(3, 57, -1), (1, 330, 0), SYNC]


def press(x=60, y=220):
    return [(3, 57, 1), (3, 53, x), (3, 54, y), (1, 330, 1), SYNC]


def step(manager, events=()):
    manager.touch.read.return_value = events
    manager.step()


def wait(manager, clock, duration):
    end = clock() + duration
    while clock() < end:
        clock.return_value = min(end, clock() + 0.25)
        step(manager)


@pytest.fixture
def armed(manager, clock):
    manager.guard = safety.LocalLease(clock)
    manager.stop = stop.StopButton(Mock(return_value=False), clock)
    assert manager.lock()
    return manager


@pytest.mark.parametrize("cut", [2, 5, 8])
def test_contact_during_first_paint_cannot_stop_job(manager, clock, cut):
    manager.guard = safety.LocalLease(clock)
    manager.stop = stop.StopButton(Mock(return_value=True), clock)
    tap = press() + UP

    def during_paint(_):
        manager.touch.pending.side_effect = [True, False]
        manager.touch.read.side_effect = [tap[:cut], tap[cut:]]

    manager.overlay.show.side_effect = during_paint
    assert manager.lock()
    manager.step()
    manager.touch.read.side_effect = manager.touch.pending.side_effect = None
    wait(manager, clock, 2.25)
    manager.stop.send.assert_not_called()


@pytest.mark.parametrize("case", ["locked", "pin", "checking", "draining", "offline"])
def test_only_full_hold_sends_once(armed, clock, case):
    m = armed
    started, release = threading.Event(), threading.Event()

    def send():
        started.set()
        release.wait(2)
        return True

    m.stop.send = Mock(side_effect=send)
    if case == "pin":
        m.key("PIN")
        m.key("8")
    if case == "checking":
        m.checking = Mock(deadline=clock() + 4)
    if case == "draining":
        m.unlock()
        m.touch.clear.return_value = False
    if case == "offline":
        m.feed = Mock()
        m.feed.current.return_value = ui.Notice.UNAVAILABLE
    try:
        step(m, press())
        start = clock()
        wait(m, clock, 1)
        assert 0 < m.hold.progress < ui.STOP_STEPS
        wait(m, clock, 0.999)
        m.stop.send.assert_not_called()
        if case == "pin":
            assert m.pin == "8"
        clock.return_value = start + 2.0
        step(m)
        assert started.wait(1)
        assert not m.pin and m.checking is None
        assert m.state == ("draining" if case == "draining" else "locked")
        assert m.stop_state is ui.StopState.SENDING
        assert m.hold.progress == 0
    finally:
        release.set()
        if m.stop.worker:
            m.stop.worker.join(1)
    step(m)
    assert m.stop_state is ui.StopState.ACK
    wait(m, clock, 2.5)
    step(m, UP)
    m.stop.send.assert_called_once_with()


@pytest.mark.parametrize("case", ["off", "trial", "drag", "outside"])
def test_never_send_when_unavailable_or_outside(manager, clock, case):
    manager.guard = safety.LocalLease(clock)
    send = Mock(return_value=True)
    if case != "off":
        manager.stop = stop.StopButton(send)
    assert manager.lock(test=case == "trial")
    batch = press()
    if case == "drag":
        batch = press(40, 40) + [(3, 54, 220), SYNC]
    if case == "outside":
        batch = press(182, 220)
    step(manager, batch)
    wait(manager, clock, 2.5)
    step(manager, UP)
    send.assert_not_called()


@pytest.mark.parametrize(
    "cancel",
    [
        UP,
        [(3, 53, 182), SYNC, (3, 53, 60), SYNC],
        [(3, 47, 1), (3, 57, 2), (3, 53, 60), (3, 54, 220), SYNC, (3, 57, -1), SYNC],
        [(1, 330, 0), SYNC],
    ],
)
def test_release_exit_or_second_contact_cancels(armed, clock, cancel):
    step(armed, press())
    wait(armed, clock, 1.75)
    clock.return_value += 0.25
    step(armed, cancel)
    wait(armed, clock, 2.5)
    assert not armed.hold.progress
    armed.stop.send.assert_not_called()


def test_taps_never_accumulate_and_do_not_clear_pin(armed, clock):
    armed.key("PIN")
    armed.key("6")
    for _ in range(3):
        step(armed, press())
        wait(armed, clock, 1.5)
        step(armed, UP)
    assert armed.pin == "6"
    armed.stop.send.assert_not_called()


@pytest.mark.parametrize("partial", [True, False])
def test_release_pending_at_deadline(armed, clock, partial):
    step(armed, press())
    wait(armed, clock, 1.75)
    clock.return_value += 0.25
    armed.touch.pending.return_value = not partial
    step(armed, UP[:1] if partial else [])
    armed.touch.pending.return_value = False
    step(armed, UP[1:] if partial else UP)
    armed.stop.send.assert_not_called()


def test_finished_print_cancels_before_dispatch(armed, clock):
    armed.feed = Mock()
    armed.feed.current.return_value = ui.JobView("PRINTING", 99, 215, 60, 30)
    step(armed, press())
    wait(armed, clock, 1.75)
    armed.feed.current.return_value = ui.JobView("FINISHED", 100, 34, 28, 27)
    clock.return_value += 0.25
    step(armed)
    assert not armed.hold.progress
    armed.stop.send.assert_not_called()


def test_close_and_relock_forget_hold(armed, clock):
    step(armed, press())
    wait(armed, clock, 1.75)
    armed.close()
    clock.return_value += 1
    assert armed.lock()
    wait(armed, clock, 2.25)
    armed.stop.send.assert_not_called()


def test_calibrated_hold_does_not_repeat(armed, clock):
    armed.matrix = [0, 1, 0, 1, 0, 0]
    step(armed, press(220, 60)[:-1])
    wait(armed, clock, 0.5)
    assert not armed.hold.progress
    step(armed, [SYNC])
    wait(armed, clock, 1.5)
    step(armed, [(3, 53, 221), SYNC])
    armed.stop.send.assert_not_called()
    wait(armed, clock, 0.5)
    armed.stop.worker.join(1)
    wait(armed, clock, 2.5)
    step(armed, UP)
    armed.stop.send.assert_called_once_with()
    assert armed.stop_state is ui.StopState.FAILED


@pytest.mark.parametrize(
    "status,body,ok",
    [
        (200, b'{"result":"ok"}', True),
        (200, b"{}", False),
        (403, b"", False),
        (307, b"", False),
        (500, b"", False),
    ],
)
def test_stop_http(monkeypatch, status, body, ok):
    factory = Mock()
    monkeypatch.setattr(stop, "HTTPConnection", factory)
    conn = factory.return_value
    reply = conn.getresponse.return_value
    reply.status = status
    reply.read.return_value = body
    assert stop.request_stop() is ok
    factory.assert_called_once_with("127.0.0.1", 7125, timeout=1.0)
    conn.request.assert_called_once_with("POST", "/printer/emergency_stop", body=b"")
    conn.close.assert_called_once()


def test_worker_timeout_never_retries(clock):
    release = threading.Event()
    started = threading.Event()

    def slow():
        started.set()
        return release.wait(2)

    send = Mock(side_effect=slow)
    button = stop.StopButton(send, clock)
    button.press()
    assert started.wait(1)
    clock.return_value += 2.1
    assert button.poll() is ui.StopState.FAILED
    button.press()
    release.set()
    button.worker.join(1)
    assert button.poll() is ui.StopState.FAILED
    send.assert_called_once_with()


def test_demo_is_inert_and_target_is_fixed(monkeypatch, clock):
    factory = Mock()
    monkeypatch.setattr(stop, "HTTPConnection", factory)
    preview = runpy.run_path(str(ROOT / "demo/preview.pyw"))
    model = preview["Demo"](clock, with_stop=True)
    x, y, w, h = ui.STOP

    def region(pixels):
        return b"".join(
            pixels[(i * ui.W + x) * 4 : (i * ui.W + x + w) * 4] for i in range(y, y + h)
        )

    expected = region(model.frame())
    for name in preview["SCENES"]:
        model.choose(name)
        assert region(model.frame()) == expected
        model.press("PIN")
        assert region(model.frame()) == expected
        assert model.down((x, y)) is None
        assert model.stop is ui.StopState.READY
        clock.return_value += 1
        assert model.expire()
        assert region(model.frame()) != expected
        model.up(None, (x, y))
        clock.return_value += 1
        model.expire()
        assert model.stop is ui.StopState.READY
        model.down((x, y))
        clock.return_value += 2
        assert model.expire()
        assert model.stop is ui.StopState.DEMO and not model.pin
        assert region(model.frame()) == expected
    factory.assert_not_called()


def test_profiles_only_differ_by_stop():
    a, b = [
        json.loads((ROOT / "config" / p).read_text())
        for p in ["profile.example.json", "profile.stop.example.json"]
    ]
    assert a["stop_button"] is False
    assert dict(a, stop_button=True) == b
    for p in (a, b):
        with pytest.raises(ValueError):
            config.profile(p, "1.2", "daemon")
    with pytest.raises(ValueError):
        config.profile(
            dict(a, firmware="1.2", emergency_route_verified=True, stop_button=1), "1.2", "poc"
        )
