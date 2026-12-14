"""Never contact a real service or a physical input device."""

import json
import runpy
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from qidi_child_lock import config, safety, status, stop, ui

ROOT = Path(__file__).parents[1]
SYNC = (0, 0, 0)
UP = [(3, 57, -1), (1, 330, 0), SYNC]
PRINTING = ui.JobView("PRINTING", 99, 215, 60, 30)
NOT_PRINTING = [
    ui.Notice.STARTING,
    ui.Notice.FAULT,
    ui.Notice.UNAVAILABLE,
    *(
        ui.JobView(state, 0, 32, 27, 24)
        for state in ("IDLE", "STANDBY", "PAUSED", "HEATING", "COOLING", "BUSY", "FINISHED")
    ),
]


def press(x=60, y=220):
    return [(3, 57, 1), (3, 53, x), (3, 54, y), (1, 330, 1), SYNC]


def step(manager, events=()):
    manager.touch.read.return_value = events
    manager.step()


@pytest.fixture
def printing(manager):
    manager.feed = Mock()
    manager.feed.current.return_value = PRINTING
    return manager


def wait(manager, clock, duration):
    end = clock() + duration
    while clock() < end:
        clock.return_value = min(end, clock() + 0.25)
        step(manager)


@pytest.fixture
def armed(printing, clock):
    printing.guard = safety.LocalLease(clock)
    printing.stop = stop.StopButton(Mock(return_value=False), clock)
    assert printing.lock()
    return printing


@pytest.mark.parametrize("cut", [2, 5, 8])
def test_contact_during_first_paint_cannot_stop_job(printing, clock, cut):
    manager = printing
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


@pytest.mark.parametrize("case", ["locked", "pin", "checking", "draining"])
@pytest.mark.parametrize("language", ["ru", "en"])
def test_only_full_hold_sends_once(printing, clock, case, language):
    m = printing
    m.language = language
    m.guard = safety.LocalLease(clock)
    m.stop = stop.StopButton(Mock(return_value=False), clock)
    assert m.lock()
    m.overlay.show.assert_called_once_with(
        ui.render(job=PRINTING, keypad=False, stop=ui.StopState.READY, language=language)
    )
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


@pytest.mark.parametrize("case", ["off", "trial", "drag", "outside", "no-reader"])
def test_never_send_when_unavailable_or_outside(printing, clock, case):
    manager = printing
    if case == "no-reader":
        manager.feed = None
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


def test_correct_pin_during_stop_keeps_original_deadline(armed, clock):
    m = armed
    m.touch.clear.side_effect = lambda: not m.touch.frames.live
    m.key("PIN")
    attempt = Mock(valid=True, deadline=clock() + 4)
    m.checking = attempt
    attempt.worker.is_alive.return_value = True
    step(m, press())
    wait(m, clock, 0.5)
    attempt.worker.is_alive.return_value = False
    step(m)
    assert m.state == "draining"
    wait(m, clock, 1.25)
    m.stop.send.assert_not_called()
    wait(m, clock, 0.25)
    assert m.stop.worker is not None
    m.stop.worker.join(1)
    wait(m, clock, 2.25)
    m.stop.send.assert_called_once_with()
    m.touch.release.assert_not_called()
    step(m, UP)
    wait(m, clock, 0.25)
    assert m.state == "open"


@pytest.mark.parametrize("job", NOT_PRINTING)
@pytest.mark.parametrize("draining", [False, True])
def test_leaving_printing_cancels_before_dispatch(armed, clock, draining, job):
    if draining:
        armed.unlock()
        armed.touch.clear.return_value = False
    step(armed, press())
    wait(armed, clock, 1.75)
    armed.feed.current.return_value = job
    clock.return_value += 0.25
    step(armed)
    assert not armed.hold.progress
    assert armed.stop_state is None
    assert armed.overlay.paint.call_args.args[0] == ui.render(
        job=job, keypad=draining, draining=draining
    )
    step(armed, UP)
    step(armed, press())
    wait(armed, clock, 2.25)
    armed.stop.send.assert_not_called()


@pytest.mark.parametrize("cut", [0, 2, 5])
def test_stop_requires_a_new_press_after_becoming_visible(armed, clock, cut):
    m = armed
    frames = m.touch.frames
    m.touch.clear.side_effect = lambda: not (frames.live or frames.partial or frames.button)
    m.feed.current.return_value = ui.JobView("IDLE", 0, 25, 25, 25)
    step(m)
    m.key("PIN")
    m.key("2")
    m.feed.current.return_value = PRINTING
    m.touch.pending.return_value = cut == 0
    step(m, press()[:cut])
    m.touch.pending.return_value = False
    step(m, press()[cut:])
    wait(m, clock, 2.25)
    m.stop.send.assert_not_called()
    assert m.pin == "2"
    step(m, UP)
    step(m, press())
    wait(m, clock, 2.25)
    m.stop.worker.join(1)
    m.stop.send.assert_called_once_with()


@pytest.mark.parametrize("queued", [False, True])
def test_release_and_repress_in_one_read_after_resume(armed, clock, queued):
    m = armed
    frames = m.touch.frames
    m.touch.clear.side_effect = lambda: not (frames.live or frames.partial or frames.button)
    m.feed.current.return_value = ui.JobView("PAUSED", 60, 210, 60, 30)
    step(m, press(300, 110))
    m.feed.current.return_value = PRINTING
    m.touch.pending.return_value = queued
    step(m)
    m.touch.pending.return_value = False
    down = press()
    down[0] = (3, 57, 2)
    step(m, UP + down)
    wait(m, clock, 1.99)
    m.stop.send.assert_not_called()
    wait(m, clock, 0.26)
    if queued:
        # Both reports could predate the first visible frame.
        assert m.stop.worker is None
        step(m, UP + press())
        wait(m, clock, 2.25)
    assert m.stop.worker is not None
    m.stop.worker.join(1)
    m.stop.send.assert_called_once_with()


@pytest.mark.parametrize("expire", [True, False])
def test_recheck_at_dispatch_after_input_rpc(armed, clock, expire):
    m = armed
    m.feed = status.Feed(clock=clock)
    m.feed.latest = (clock() - 1.98, PRINTING)
    m.key("PIN")
    m.key("6")
    step(m, press())
    wait(m, clock, 1.98)

    def pending():
        clock.return_value += 0.05
        if not expire:
            m.feed.latest = (clock(), ui.JobView("PAUSED", 99, 215, 60, 30))
        return False

    m.touch.pending.side_effect = pending
    step(m)
    assert m.stop.worker is None
    assert m.stop_state is None and not m.hold.progress
    assert m.pin == "6" and m.view == m.feed.current()
    assert not ui.is_printing(m.view)


def test_worker_rechecks_printing_after_scheduling(armed, clock, monkeypatch):
    step(armed, press())
    with monkeypatch.context() as patch:
        patch.setattr(threading.Thread, "start", lambda self: None)
        wait(armed, clock, 2)
    armed.feed.current.return_value = ui.Notice.UNAVAILABLE
    armed.stop.worker.run()
    armed.stop.send.assert_not_called()
    assert armed.stop.poll() is ui.StopState.READY


@pytest.mark.parametrize("draining", [False, True])
@pytest.mark.parametrize("ack", [True, False])
def test_result_survives_shutdown_without_a_button(armed, clock, draining, ack):
    m = armed
    m.stop.send.return_value = ack
    if draining:
        m.unlock()
        m.touch.clear.return_value = False
    step(m, press())
    wait(m, clock, 2)
    m.stop.worker.join(1)
    m.feed.current.return_value = ui.Notice.FAULT
    step(m, UP)
    plain = ui.render(job=ui.Notice.FAULT, keypad=draining, draining=draining)
    result = ui.StopState.ACK if ack else ui.StopState.FAILED
    assert m.stop_state is None
    shown = m.overlay.paint.call_args.args[0]
    assert shown != plain
    assert shown == ui.render(
        job=ui.Notice.FAULT, keypad=draining, draining=draining, feedback=result
    )
    step(m, press())
    wait(m, clock, 3)
    assert m.overlay.paint.call_args.args[0] == shown
    m.stop.send.assert_called_once()
    wait(m, clock, 2.25)
    assert m.overlay.paint.call_args.args[0] == plain
    assert m.stop.poll() is ui.StopState.READY


def test_no_failed_result_on_next_print(armed, clock):
    step(armed, press())
    wait(armed, clock, 2)
    armed.stop.worker.join(1)
    step(armed, UP)
    assert armed.stop_state is ui.StopState.FAILED
    armed.feed.current.return_value = ui.Notice.FAULT
    step(armed)
    armed.feed.current.return_value = PRINTING
    step(armed)
    assert armed.stop_state is ui.StopState.READY


@pytest.mark.parametrize("boundary", ["duration", "filename"])
def test_result_cannot_cross_direct_print_change(armed, clock, sample, boundary):
    s = sample["status"]
    s["print_stats"].update(state="printing", filename="a.gcode", total_duration=120)
    s["virtual_sdcard"].update(is_active=True, progress=0.1)
    feed = status.Feed(
        fetch=lambda **_: dict(sample, eventtime=clock()), clock=clock, fetch_metadata=lambda _: {}
    )
    armed.feed = feed
    feed.poll()
    step(armed)
    step(armed, press())
    wait(armed, clock, 2)
    armed.stop.worker.join(1)
    step(armed, UP)
    assert armed.stop_state is ui.StopState.FAILED
    s["print_stats"].update(
        {"total_duration": 0} if boundary == "duration" else {"filename": "b.gcode"}
    )
    feed.poll()
    step(armed)
    assert armed.stop_state is ui.StopState.READY


@pytest.mark.parametrize("next_job", [True, False])
def test_late_ack_after_shutdown_is_scoped_to_the_request(armed, clock, next_job):
    started, release = threading.Event(), threading.Event()

    def send():
        started.set()
        return release.wait(2)

    armed.stop.send = Mock(side_effect=send)
    try:
        step(armed, press())
        wait(armed, clock, 2)
        assert started.wait(1)
        armed.feed.current.return_value = ui.Notice.FAULT
        step(armed, UP)
        assert armed.feedback is ui.StopState.SENDING and armed.stop_state is None
        if next_job:
            armed.feed.current.return_value = PRINTING
            step(armed)
    finally:
        release.set()
        armed.stop.worker.join(1)
    step(armed)
    if next_job:
        assert armed.feedback is None and armed.stop_state is ui.StopState.READY
    else:
        assert armed.feedback is ui.StopState.ACK and armed.stop_state is None


def test_stop_feedback_and_lift_prompt_are_both_visible():
    def region(frame, top, bottom):
        return frame[top * ui.W * 4 : bottom * ui.W * 4]

    frames = [
        ui.render(job=PRINTING, draining=True, stop=state)
        for state in (
            ui.StopState.READY,
            ui.StopState.SENDING,
            ui.StopState.ACK,
            ui.StopState.FAILED,
        )
    ]
    assert len({region(frame, 138, 164) for frame in frames}) == 4
    assert len({region(frame, 164, 190) for frame in frames}) == 1
    assert region(frames[0], 164, 190) != region(
        ui.render(job=PRINTING, stop=ui.StopState.READY), 164, 190
    )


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
    button.press(lambda: PRINTING)
    assert started.wait(1)
    clock.return_value += 2.1
    assert button.poll() is ui.StopState.FAILED
    button.press(lambda: PRINTING)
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
    for name, job in preview["SCENES"].items():
        model.hide()
        model.choose(name)
        if name != "Printing":
            assert model.frame() == ui.render(job=job, keypad=False)
            model.press("PIN")
            assert model.frame() == ui.render(job=job)
            model.down((x, y))
            clock.return_value += 2.5
            model.expire()
            assert model.stop is ui.StopState.READY and not model.hold.progress
            continue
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
