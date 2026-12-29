"""Exercise the daemon manager with simulated hardware only."""

import http.client
import json
import threading
from unittest.mock import Mock

import pytest

from qidi_child_lock import config, safety, status, ui
from qidi_child_lock.manager import Manager


@pytest.fixture
def continuous(manager, cfg, clock, sample):
    feed = status.Feed(fetch=lambda **_: sample, clock=clock)
    instance = Manager(
        manager.touch,
        manager.overlay,
        safety.LocalLease(clock),
        dict(cfg, auto=True),
        manager.matrix,
        clock,
        feed=feed,
    )
    clock.return_value += 0.26
    return instance


@pytest.mark.parametrize("with_reader", [True, False])
def test_boot_lock_with_no_data_and_local_relock(manager, cfg, clock, with_reader):
    reader = status.Feed(clock=clock) if with_reader else None
    m = Manager(
        manager.touch,
        manager.overlay,
        safety.LocalLease(clock),
        dict(cfg, auto=True),
        manager.matrix,
        clock,
        feed=reader,
    )
    m.step()
    assert m.state == "open"
    clock.return_value += 0.26
    m.step()
    assert m.state == "locked"
    assert m.view is (ui.Notice.STARTING if with_reader else ui.Notice.UNAVAILABLE)
    assert m.lock_on_start is False
    m.unlock()
    clock.return_value += 0.26
    m.step()
    assert m.state == "open"
    clock.return_value += 59
    m.step()
    assert m.state == "open"
    clock.return_value += 1
    m.step()
    assert m.state == "locked"


def test_boot_busy_flash_keeps_standby_and_live_temperatures(clock, sample):
    # Q2 cold boot: the guard started at 18 s, standby at 52 s, busy at 59 s.
    clock.return_value = 18
    feed = status.Feed(fetch=lambda **_: dict(sample, eventtime=clock()), clock=clock)
    s = sample["status"]
    for second in range(52, 61):
        clock.return_value = second
        s["idle_timeout"]["state"] = "Printing" if second == 59 else "Ready"
        s["extruder"]["temperature"] = 26 if second >= 59 else 25
        feed.poll()
        assert feed.current() == ui.JobView("STANDBY", 0, s["extruder"]["temperature"], 25, 25)


def test_boot_busy_requires_a_second_distinct_sample(clock, sample):
    feed = status.Feed(fetch=lambda **_: sample, clock=clock)
    s = sample["status"]
    s["idle_timeout"]["state"] = "Ready"
    feed.poll()
    s["idle_timeout"]["state"] = "Printing"
    clock.return_value += 1
    sample["eventtime"] = clock()
    feed.poll()
    feed.poll()  # A duplicate cannot confirm activity.
    assert feed.current().state == "STANDBY"
    for _ in range(2):
        clock.return_value += 1
        sample["eventtime"] = clock()
        feed.poll()
        assert feed.current().state == "BUSY"


@pytest.mark.parametrize("boundary", ["deadline", "expired", "unknown", "cancelled"])
def test_busy_is_immediate_outside_boot_transition(clock, sample, boundary):
    feed = status.Feed(fetch=lambda **_: dict(sample, eventtime=clock()), clock=clock)
    s = sample["status"]
    if boundary == "deadline":
        clock.return_value = feed.startup_until - 1
    s["idle_timeout"]["state"] = "Ready"
    feed.poll()
    clock.return_value += status.DISPLAY_TTL if boundary == "expired" else 1
    s["idle_timeout"]["state"] = "unknown" if boundary == "unknown" else "Printing"
    if boundary == "cancelled":
        s["print_stats"]["state"] = "cancelled"
    feed.poll()
    assert feed.current().state == "BUSY"


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"print_stats": {"state": "printing"}}, "PRINTING"),
        ({"virtual_sdcard": {"is_active": True}}, "PRINTING"),
        ({"pause_resume": {"is_paused": True}}, "PAUSED"),
        ({"extruder": {"target": 200}}, "HEATING"),
        ({"heater_bed": {"temperature": 42}}, "COOLING"),
        ({"webhooks": {"state": "shutdown"}}, ui.Notice.FAULT),
        ({"print_stats": {"state": "unknown"}}, ui.Notice.UNAVAILABLE),
    ],
)
def test_boot_standby_never_delays_other_states(clock, sample, change, expected):
    feed = status.Feed(fetch=lambda **_: dict(sample, eventtime=clock()), clock=clock)
    s = sample["status"]
    s["idle_timeout"]["state"] = "Ready"
    feed.poll()
    clock.return_value += 1
    s["idle_timeout"]["state"] = "Printing"
    for key, fields in change.items():
        s[key].update(fields)
    feed.poll()
    display = feed.current()
    assert (display.state if isinstance(display, ui.JobView) else display) == expected


def test_boot_wait_is_bounded_even_if_reader_stalls(continuous, clock, sample):
    m = continuous
    m.feed.fetch = Mock(side_effect=ConnectionRefusedError)
    m.feed.poll()
    m.step()
    assert m.view is ui.Notice.STARTING
    for _ in range(4):
        clock.return_value += 0.25
        m.step()
    assert m.overlay.paint.called
    m.key("PIN")
    m.key("1")
    m.feed.fetch = lambda **_: sample
    sample["eventtime"] = clock()
    sample["status"]["webhooks"]["state"] = "startup"
    m.feed.poll()
    m.step()
    assert m.view is ui.Notice.STARTING and m.pin == "1"
    clock.return_value = m.feed.startup_until
    assert m.feed.current() is ui.Notice.UNAVAILABLE
    sample["eventtime"] = clock()
    sample["status"]["webhooks"]["state"] = "ready"
    m.feed.poll()
    assert m.feed.current().state == "IDLE"
    m.feed.fetch = Mock(side_effect=TimeoutError)
    m.feed.poll()
    assert m.feed.current() is ui.Notice.UNAVAILABLE


def test_startup_never_masks_a_known_fault_or_later_loss(continuous, sample):
    sample["status"]["webhooks"]["state"] = "shutdown"
    feed = continuous.feed
    feed.poll()
    assert feed.current() is ui.Notice.FAULT
    feed.fetch = Mock(side_effect=ConnectionError)
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE


@pytest.mark.parametrize("code", [500, 502, "truncated", "json"])
def test_transient_boot_response_keeps_original_deadline(clock, monkeypatch, code):
    factory = Mock()
    monkeypatch.setattr(safety, "HTTPConnection", factory)
    reply = factory.return_value.getresponse.return_value
    reply.status = code if isinstance(code, int) else 200
    reply.read.return_value = b'{"result":'
    if code == "truncated":
        reply.read.side_effect = http.client.IncompleteRead(b"part")
    feed = status.Feed(clock=clock)
    deadline = feed.startup_until
    for now in (clock(), deadline - 0.1):
        clock.return_value = now
        feed.poll()
        assert feed.current() is ui.Notice.STARTING
    clock.return_value = deadline
    assert feed.current() is ui.Notice.UNAVAILABLE
    reply.status = 200
    reply.read.side_effect = None
    reply.read.return_value = json.dumps(
        {"result": {"eventtime": clock(), "status": {"webhooks": {"state": "shutdown"}}}}
    ).encode()
    feed.poll()
    assert feed.current() is ui.Notice.FAULT
    reply.status = 502
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE


@pytest.mark.parametrize("state", ["standby", "printing", "complete", None])
def test_relock_after_pin_and_last_stock_touch(continuous, clock, sample, finish_pin, state):
    """A job transition or a lost feed must not restart the user's idle timer."""
    m = continuous
    m.step()
    assert m.state == "locked"
    m.key("PIN")
    for digit in "0428":
        m.key(digit)
    finish_pin(m)
    clock.return_value += 0.25
    m.step()
    assert m.state == "open"

    clock.return_value += 59
    m.touch.read.return_value = [(1, 330, 1), (0, 0, 0)]
    m.step()
    clock.return_value += 2
    m.touch.read.return_value = [(1, 330, 0), (0, 0, 0)]
    m.step()
    assert m.state == "open"
    m.touch.read.return_value = []
    clock.return_value += 59.75
    if state is None:
        m.feed.fetch = Mock(side_effect=TimeoutError)
    else:
        sample["eventtime"] = clock()
        sample["status"]["print_stats"]["state"] = state
        sample["status"]["virtual_sdcard"].update(is_active=state == "printing", progress=0.5)
    m.feed.poll()
    m.step()
    assert m.state == "open"
    clock.return_value += 0.25
    m.step()
    assert m.state == "locked"
    assert m.touch.grab.call_count == 2
    if state is None:
        assert m.view is ui.Notice.UNAVAILABLE
    else:
        labels = {"standby": "IDLE", "printing": "PRINTING", "complete": "FINISHED"}
        assert m.view.state == labels[state]


@pytest.mark.parametrize("state", ["printing", "paused", "complete", "standby"])
def test_lock_during_each_state(continuous, sample, state):
    sample["status"]["print_stats"]["state"] = state
    sample["status"]["virtual_sdcard"]["progress"] = 0.7
    sample["status"]["idle_timeout"]["state"] = "Ready"
    continuous.feed.poll()
    assert continuous.lock()
    expected = {"complete": "FINISHED", "standby": "STANDBY"}.get(state, state.upper())
    assert continuous.view.state == expected
    assert continuous.state == "locked"


def test_whole_job_with_interrupted_telemetry(continuous, clock, sample, finish_pin):
    m = continuous
    s = sample["status"]
    s["virtual_sdcard"]["progress"] = 0.625

    def change(state, label, active=False, pause=False, target=0, temp=25):
        s["print_stats"]["state"] = state
        s["virtual_sdcard"]["is_active"] = active
        s["pause_resume"]["is_paused"] = pause
        s["extruder"].update(target=target, temperature=temp)
        for _ in range(4):
            clock.return_value += 0.25
            m.step()
        sample["eventtime"] = clock()
        m.feed.poll()
        m.step()
        assert m.view.state == label and m.state == "locked"
        m.touch.release.assert_not_called()

    m.step()
    change("standby", "IDLE")
    change("standby", "HEATING", target=240)
    m.key("PIN")
    m.key("0")
    change("printing", "PRINTING", active=True, target=240, temp=240)
    assert m.view.nozzle == 240
    change("paused", "PAUSED", pause=True, temp=230)
    m.feed.fetch = Mock(side_effect=TimeoutError)
    m.feed.poll()
    m.step()
    assert m.view is ui.Notice.UNAVAILABLE and m.pin == "0"
    m.key("4")
    m.feed.fetch = lambda **_: sample
    change("printing", "PRINTING", active=True)
    change("complete", "COOLING", temp=99)
    change("complete", "FINISHED")
    assert m.pin == "04" and m.view.percent == 100
    m.key("2")
    m.key("8")
    finish_pin(m)
    assert m.state == "draining"
    clock.return_value += 0.26
    m.step()
    assert m.state == "open"
    m.touch.release.assert_called_once()


def test_stuck_reader_never_blocks_pin_or_renews_input(continuous, clock, finish_pin):
    started, resume = threading.Event(), threading.Event()

    def blocked(**_):
        started.set()
        resume.wait(3)
        raise TimeoutError

    m = continuous
    m.feed.fetch = blocked
    try:
        with m.feed:
            assert started.wait(1)
            assert m.lock()
            for _ in range(30):
                clock.return_value += 0.25
                m.step()
            for key in ["PIN", *"1234"]:
                m.key(key)
            finish_pin(m)
            assert m.wrong and m.state == "locked" and m.feed.thread.is_alive()
            for key in "0428":
                m.key(key)
            finish_pin(m)
            assert m.state == "draining"
            clock.return_value += 0.26
            m.step()
            assert m.state == "open"
            assert m.touch.renew.call_count >= 30
    finally:
        resume.set()
        m.feed.thread.join(1)
    assert not m.feed.thread.is_alive()


def test_fresh_display_cannot_resurrect_stalled_owner(continuous, clock, sample):
    m = continuous
    assert m.lock()
    clock.return_value += safety.MAX_AGE + 0.01
    sample["eventtime"] = clock()
    m.feed.poll()
    assert m.feed.current().state == "IDLE"
    m.step()
    assert m.state == "open"
    m.touch.release.assert_called_once()


def test_display_uses_klipper_clock_for_freshness(monkeypatch, sample):
    # Q2 during a print: Klipper's sample led CLOCK_MONOTONIC by 8.5 ms
    # but was already 54 ms old on CLOCK_MONOTONIC_RAW.
    clocks = Mock()
    clocks.monotonic.return_value = 959.69577
    clocks.clock_gettime.return_value = 959.75868
    monkeypatch.setattr(status, "time", clocks)
    sample["eventtime"] = 959.70428
    sample["status"]["print_stats"]["state"] = "printing"
    feed = status.Feed(fetch=lambda **_: sample)
    feed.poll()
    assert ui.is_printing(feed.current())
    clocks.clock_gettime.assert_called_with(clocks.CLOCK_MONOTONIC_RAW)

    # A replay cannot extend the lifetime past four seconds from the sample.
    clocks.clock_gettime.return_value = sample["eventtime"] + status.DISPLAY_TTL
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE


def test_future_display_sample_immediately_hides_print(clock, sample):
    sample["status"]["print_stats"]["state"] = "printing"
    feed = status.Feed(fetch=lambda **_: sample, clock=clock)
    feed.poll()
    assert ui.is_printing(feed.current())
    sample["eventtime"] = clock() + 0.001
    feed.poll()
    assert feed.current() is ui.Notice.UNAVAILABLE


def test_missing_or_duplicate_status_expires_without_unlock(continuous, clock, sample):
    m = continuous
    m.feed.poll()
    assert m.lock() and m.view.state == "IDLE"
    for _ in range(18):
        clock.return_value += 0.25
        m.feed.poll()
        m.step()
    assert m.state == "locked"
    assert m.view is ui.Notice.UNAVAILABLE
    m.overlay.paint.assert_called_once_with(ui.render(keypad=False, job=ui.Notice.UNAVAILABLE))


@pytest.mark.parametrize("bad", [None, False, {}, float("nan"), "100", -1, 1.01])
def test_bad_progress_cannot_affect_capture(continuous, sample, bad):
    s = sample["status"]
    s["print_stats"]["state"] = "printing"
    s["virtual_sdcard"]["progress"] = bad
    continuous.feed.poll()
    assert continuous.lock()
    assert ui.is_printing(continuous.view)
    assert continuous.view.percent is None and continuous.view.remaining is None
    assert continuous.view.nozzle == 25


def test_visible_drain_tracks_temperatures_faults_and_staleness(continuous, sample, clock):
    m = continuous
    m.feed.poll()
    assert m.lock()
    m.unlock()
    m.touch.clear.return_value = False
    for state, expected in [
        ("ready", ui.JobView("COOLING", 0, 80, 25, 25)),
        ("shutdown", ui.Notice.FAULT),
    ]:
        clock.return_value += 0.25
        sample["eventtime"] = clock()
        sample["status"]["extruder"]["temperature"] = 80
        sample["status"]["webhooks"]["state"] = state
        m.feed.poll()
        m.step()
        assert m.view == expected
        assert m.overlay.paint.call_args.args[0] == ui.render(draining=True, job=expected)
    for _ in range(16):
        clock.return_value += 0.25
        m.step()
    assert m.view is ui.Notice.UNAVAILABLE
    assert m.state == "draining"
    m.touch.release.assert_not_called()


def test_drain_stops_painting_after_overlay_removal(continuous, sample, clock):
    m = continuous
    assert m.lock()
    m.unlock()
    m.touch.pending.side_effect = [False, True, False]
    clock.return_value += 0.26
    m.step()
    assert m.state == "draining" and not m.visible
    m.overlay.paint.reset_mock()
    sample["eventtime"] = clock()
    m.feed.poll()
    clock.return_value += 0.26
    m.step()
    m.overlay.paint.assert_not_called()
    assert m.state == "open"


def test_machine_fault_stays_visible_during_pin(continuous, sample):
    sample["status"]["webhooks"]["state"] = "shutdown"
    continuous.feed.poll()
    assert continuous.lock()
    assert continuous.view is ui.Notice.FAULT
    continuous.key("PIN")
    continuous.overlay.paint.assert_called_once_with(ui.render(job=ui.Notice.FAULT))


def test_qualification_is_separate_and_trials_never_use_continuous():
    p = dict(
        firmware="1.2",
        mode="continuous",
        plane=13,
        matrix=[1, 0, 0, 0, 1, 0],
        input_verified=True,
        overlay_verified=True,
        active_states_verified=True,
        emergency_route_verified=True,
    )
    assert config.profile(p, "1.2", "daemon")
    for key in [k for k in p if k.endswith("_verified")]:
        for value in (False, None, 1, "true"):
            with pytest.raises(ValueError):
                config.profile(dict(p, **{key: value}), "1.2", "daemon")
    for stage in ("poc", "display-test"):
        with pytest.raises(ValueError):
            config.profile(p, "1.2", stage)
    with pytest.raises(ValueError):
        config.profile(dict(p, mode="unknown"), "1.2", "daemon")
