"""Never contact a real service or a physical input device."""

import json
import runpy
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from qidi_child_lock import config, stop, ui

ROOT = Path(__file__).parents[1]
SYNC = (0, 0, 0)
UP = [(3, 57, -1), (1, 330, 0), SYNC]


def press(x=60, y=220):
    return [(3, 57, 1), (3, 53, x), (3, 54, y), (1, 330, 1), SYNC]


@pytest.mark.parametrize("cut", [2, 5, 8])
def test_contact_during_first_paint_cannot_stop_job(manager, cut):
    send = Mock(return_value=True)
    manager.stop = stop.StopButton(send)
    tap = press() + UP

    def during_paint(_):
        manager.touch.pending.side_effect = [True, False]
        manager.touch.read.side_effect = [tap[:cut], tap[cut:], tap]

    manager.overlay.show.side_effect = during_paint
    assert manager.lock()
    manager.step()
    assert manager.stop.worker is None
    manager.step()
    manager.stop.worker.join(1)
    send.assert_called_once_with()


@pytest.mark.parametrize(
    "case", ["locked", "pin", "checking", "draining", "offline", "second finger"]
)
def test_first_complete_report_requests_stop(manager, case):
    started = threading.Event()
    release = threading.Event()

    def send():
        started.set()
        release.wait(2)
        return True

    manager.stop = stop.StopButton(send)
    assert manager.lock()
    if case == "pin":
        manager.key("PIN")
        manager.key("8")
    if case == "checking":
        manager.checking = Mock()
    if case == "draining":
        manager.unlock()
    if case == "offline":
        manager.feed = Mock()
        manager.feed.current.return_value = ui.Notice.UNAVAILABLE
    before = press(230, 40) + [(3, 47, 1)] if case == "second finger" else []
    manager.touch.read.return_value = before + press()
    try:
        manager.step()
        assert started.wait(1)
        assert not manager.pin and manager.checking is None
        assert manager.state == ("draining" if case == "draining" else "locked")
        assert manager.stop_state is ui.StopState.SENDING
        manager.touch.read.return_value = [SYNC]
        manager.step()
    finally:
        release.set()
        manager.stop.worker.join(1)
    manager.step()
    assert manager.stop_state is ui.StopState.ACK


@pytest.mark.parametrize("case", ["off", "trial", "drag", "outside"])
def test_never_send_when_unavailable_or_outside(manager, case):
    send = Mock(return_value=True)
    if case != "off":
        manager.stop = stop.StopButton(send)
    assert manager.lock(test=case == "trial")
    batch = press()
    if case == "drag":
        batch = press(40, 40) + [(3, 54, 220), SYNC]
    if case == "outside":
        batch = press(182, 220)
    manager.touch.read.return_value = batch + UP
    manager.step()
    if manager.stop:
        assert manager.stop.worker is None
    send.assert_not_called()


def test_calibrated_hold_does_not_repeat(manager):
    send = Mock(return_value=False)
    manager.stop = stop.StopButton(send)
    manager.matrix = [0, 1, 0, 1, 0, 0]
    assert manager.lock()
    manager.touch.read.return_value = press(220, 60)[:-1]
    manager.step()
    assert manager.stop.worker is None
    manager.touch.read.return_value = [SYNC]
    manager.step()
    manager.stop.worker.join(1)
    manager.touch.read.return_value = [(3, 53, 221), SYNC] + UP
    manager.step()
    send.assert_called_once_with()
    assert manager.stop_state is ui.StopState.FAILED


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


def test_demo_is_inert_and_target_is_fixed(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(stop, "HTTPConnection", factory)
    preview = runpy.run_path(str(ROOT / "demo/preview.pyw"))
    model = preview["Demo"](with_stop=True)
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
            dict(a, firmware="1.2", independent_stop_verified=True, stop_button=1), "1.2", "poc"
        )
