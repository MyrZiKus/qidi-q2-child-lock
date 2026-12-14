import threading
import time
from unittest.mock import Mock

import pytest

from qidi_child_lock import runtime, safety


def test_preflight_needs_two_fresh_samples(sample):
    count = 0
    second = threading.Event()
    release = threading.Event()

    def fetch(timeout):
        nonlocal count
        count += 1
        if count == 2:
            second.set()
            release.wait(2)
        return dict(sample, eventtime=time.monotonic())

    with safety.TrialGuard(fetch) as guard:
        assert not guard.acquire()
        assert second.wait(1)
        assert not guard.acquire()
        release.set()
        runtime.await_cold(guard, lambda: False)
        assert guard.acquire()
    assert not guard.renew()


def test_ready_requires_explicit_installer_trial(sample):
    sample["status"]["idle_timeout"]["state"] = "Ready"

    def fetch(timeout):
        return dict(sample, eventtime=time.monotonic())

    with safety.TrialGuard(fetch) as guard:
        assert guard.done.wait(1)
        assert not guard.acquire()


@pytest.mark.parametrize("ready", [True, False])
@pytest.mark.parametrize(
    "bad", ["paused", "heating", "offline", "stale", "repeat", "unknown", "printing", "busy"]
)
def test_fault_latches_and_revokes_trial(bad, sample, ready):
    n = 0
    first = None
    if ready:
        sample["status"]["idle_timeout"]["state"] = "Ready"

    def fetch(timeout):
        nonlocal n, first
        n += 1
        t = time.monotonic()
        if n <= 2:
            first = t
        elif bad == "paused":
            sample["status"]["pause_resume"]["is_paused"] = True
        elif bad == "printing":
            sample["status"]["print_stats"]["state"] = "printing"
        elif bad == "busy":
            sample["status"]["idle_timeout"]["state"] = "Printing"
        elif bad == "heating":
            sample["status"]["extruder"]["target"] = 200
        elif bad == "offline":
            raise TimeoutError
        elif bad == "stale":
            t -= 2
        elif bad == "repeat":
            t = first
        else:
            return {}
        return dict(sample, eventtime=t)

    with safety.TrialGuard(fetch, allow_ready=ready) as g:
        runtime.await_cold(g, lambda: False)
        assert g.acquire()
        assert g.done.wait(1)
        assert not g.permitted()
        assert not g.renew() and not g.acquire()
        assert n == 3


def test_local_ticks_independent_of_one_second_samples(clock):
    g = safety.TrialGuard(clock=clock)
    g.latest = (clock() - 0.21, 2)
    assert g.acquire()
    for i in range(1, 41):
        clock.return_value += 0.25
        if i % 4 == 0:
            g.latest = (clock() - 0.21, 2 + i // 4)
        assert g.renew()
        assert g.last == clock()
    clock.return_value += 0.66
    g.latest = (clock(), 14)
    assert not g.renew()


def test_missing_reader_deadline(clock):
    g = safety.TrialGuard(clock=clock)
    g.latest = (clock(), 2)
    assert g.acquire()
    for i in range(6):
        clock.return_value += 0.25
        assert g.renew()
    clock.return_value += 0.11
    assert not g.permitted() and not g.renew()


def test_trial_preflight_can_cancel_without_capture(manager):
    manager.guard = safety.TrialGuard()
    with pytest.raises(runtime.TrialCancelled):
        runtime.await_cold(manager.guard, lambda: True)
    manager.guard.PREFLIGHT = 0.01
    with pytest.raises(runtime.TrialTimeout):
        runtime.await_cold(manager.guard, lambda: False)
    manager.touch.grab.assert_not_called()


def test_live_veto_releases_before_next_renewal(manager, monkeypatch, clock):
    g = safety.TrialGuard(clock=clock)
    g.latest = (clock(), 2)
    g.ready.set()
    manager.guard = g
    monkeypatch.setattr(runtime.signal, "signal", Mock())
    monkeypatch.setattr(runtime.signal, "setitimer", Mock())

    def advance(dt):
        clock.return_value += dt
        if manager.state == "test":
            g.done.set()

    monkeypatch.setattr(runtime.time, "sleep", advance)
    with pytest.raises(RuntimeError, match="lost cold-idle"):
        runtime.trial(manager, lambda: False)
    manager.touch.release.assert_called_once()


@pytest.mark.parametrize("stage", ["poc", "display-test", "daemon", "local-test"])
def test_unqualified_profile_still_refused(stage, monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "platform_check", lambda: "1.2")
    monkeypatch.setattr(runtime.config, "ROOT", tmp_path)
    monkeypatch.setattr(
        runtime.config, "read", lambda _: dict(firmware="1.2", emergency_route_verified=False)
    )
    owner = Mock(side_effect=AssertionError)
    monkeypatch.setattr(runtime, "InputOwner", owner)
    with pytest.raises(ValueError, match="stock emergency"):
        runtime.run(stage)
    owner.assert_not_called()


def test_local_trial_never_contacts_moonraker(monkeypatch, tmp_path, clock, manager):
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
    for k in [k for k in p if k.endswith("_verified")]:
        with pytest.raises(ValueError):
            runtime.config.profile(dict(p, **{k: False}), "1.2", "local-test")
    with pytest.raises(ValueError):
        runtime.config.profile(dict(p, mode="cold-idle"), "1.2", "local-test")
    monkeypatch.setattr(runtime, "platform_check", lambda: "1.2")
    monkeypatch.setattr(runtime.config, "ROOT", tmp_path)
    monkeypatch.setattr(runtime.config, "read", lambda _: p)
    monkeypatch.setattr(runtime, "InputOwner", lambda: manager.touch)
    monkeypatch.setattr(runtime.display, "Overlay", lambda _: manager.overlay)
    forbidden = Mock(side_effect=AssertionError)
    for mod, field in [(safety, "HTTPConnection"), (runtime, "Feed"), (runtime, "Guard")]:
        monkeypatch.setattr(mod, field, forbidden)
    monkeypatch.setattr(runtime.signal, "signal", Mock())
    monkeypatch.setattr(runtime.signal, "setitimer", Mock())
    monkeypatch.setattr(runtime.time, "monotonic", clock)

    def advance(dt):
        clock.return_value += dt

    monkeypatch.setattr(runtime.time, "sleep", advance)
    from qidi_child_lock import cli
    from qidi_child_lock.manager import Manager

    monkeypatch.setattr(runtime, "Manager", lambda *a, **kw: Manager(*a, clock=clock, **kw))
    monkeypatch.setattr(runtime, "LocalLease", lambda: safety.LocalLease(clock))
    assert cli.execute(["local-test"]) == 0
    manager.touch.grab.assert_called_once()
    manager.touch.release.assert_called()
    assert manager.touch.renew.call_count > 30
    forbidden.assert_not_called()
