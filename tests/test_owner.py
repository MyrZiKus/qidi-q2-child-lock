"""Real Linux socket/child/timer tests with a file lock standing in for evdev."""

import fcntl
import signal
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from qidi_child_lock import config, owner, safety, ui


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    path = tmp_path / "input"
    path.touch()
    original = owner.subprocess.Popen

    def fake_device(argv, **kwargs):
        # Swap only the device constructor in the fresh interpreter. The
        # transport, alarm, process launch, and owner loop are production code.
        assert argv[2] == "-c"
        argv[3] = (
            "import runpy,sys; sys.path.insert(0,sys.argv[1]); "
            "runpy.run_path(sys.argv[2],run_name='__main__')"
        )
        return original(
            [*argv, str(Path(__file__).with_name("fake_device.py")), str(path)], **kwargs
        )

    monkeypatch.setattr(owner.subprocess, "Popen", fake_device)

    def held():
        with path.open() as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False

    device = owner.InputOwner()
    try:
        yield device, held
    finally:
        device.close()
        assert not held()


def test_normal_session(isolated):
    device, held = isolated
    assert device.read() == []
    device.grab(time.monotonic())
    assert held() and device.clear() and not device.pending()
    assert device.frames.xy == [[3, 5], [4, 6]]
    device.renew(time.monotonic())
    device.release()
    assert not held()
    device.grab(time.monotonic())
    assert held()


@pytest.mark.parametrize("reason", ["disconnect", "kill", "replay", "old", "future"])
def test_owner_faults_release(isolated, reason):
    device, held = isolated
    stamp = time.monotonic()
    device.grab(stamp)
    assert held()
    if reason == "disconnect":
        device.sock.close()
    elif reason == "kill":
        device.process.kill()
    else:
        with pytest.raises(OSError):
            device.renew(stamp + {"replay": 0, "old": -10, "future": 10}[reason])
    device.process.wait(timeout=1)
    assert not held()


def test_deadline_is_relative_to_sample(monkeypatch):
    timer = Mock()
    monkeypatch.setattr(owner.signal, "setitimer", timer)
    monkeypatch.setattr(owner.time, "monotonic", lambda: 100.5)
    owner._arm(100, None)
    timer.assert_called_once_with(signal.ITIMER_REAL, pytest.approx(0.15))
    with pytest.raises(TimeoutError):
        owner._arm(100.49, 99)


@pytest.mark.parametrize("stall", ["show", "remove", "render", "pin-poll"])
@pytest.mark.parametrize("continuous", [False, True])
def test_recovery_under_owner_independent_stall(
    isolated, manager, sample, stall, monkeypatch, continuous
):
    device, held = isolated
    manager.touch = device
    manager.clock = time.monotonic
    manager.activity = manager.clock() - 1

    def fresh():
        sample["eventtime"] = time.monotonic()
        return sample

    manager.guard = safety.LocalLease() if continuous else safety.Guard(fresh)
    observed = []

    def stalled(*args, **kwargs):
        assert held()
        # No return from the fake blocking call until the independent alarm
        # has already closed the only descriptor. The parent cannot help.
        assert device.process.wait(timeout=1.2) == -signal.SIGALRM
        elapsed = time.monotonic() - manager.guard.last
        assert not held()
        observed.append(elapsed)
        raise TimeoutError("Simulated stall")

    if stall == "show":
        manager.overlay.show.side_effect = stalled
    else:
        assert manager.lock()
        if stall == "remove":
            manager.unlock()
            manager.activity -= 1

            def remove():
                manager.overlay.close.side_effect = None
                stalled()

            manager.overlay.close.side_effect = remove
        elif stall == "render":
            manager.key("PIN")
            monkeypatch.setattr(ui, "render", stalled)
        elif stall == "pin-poll":
            manager.key("PIN")
            manager.pin = "123"
            manager.key("1")
            monkeypatch.setattr(manager, "poll_pin", stalled)

    with pytest.raises(OSError):
        if stall == "show":
            manager.lock()
        elif stall in ("remove", "pin-poll"):
            manager.step()
        else:
            manager.key("1")
    assert len(observed) == 1
    print(f"{stall}: descriptor released by {observed[0] * 1000:.0f} ms after sample")
    assert 0.60 <= observed[0] <= 1.0


@pytest.mark.parametrize("valid", [False, True])
def test_slow_verification_cannot_drop_grab(isolated, manager, monkeypatch, valid):
    device, held = isolated
    gate = threading.Event()

    def verify(*_):
        assert gate.wait(3)
        return valid

    monkeypatch.setattr(config, "verify", verify)
    manager.touch = device
    manager.clock = time.monotonic
    manager.guard = safety.LocalLease()
    manager.activity = manager.clock() - 1
    assert manager.lock()
    for key in ["PIN", *"1234"]:
        manager.key(key)
    deadline = manager.clock() + 0.9
    try:
        while manager.clock() < deadline:
            manager.step()
            assert held() and manager.state == "locked"
            time.sleep(0.025)
    finally:
        gate.set()
    manager.checking.worker.join(1)
    manager.step()
    assert held()
    assert manager.state == ("draining" if valid else "locked")
    assert manager.wrong == (not valid)
    manager.close()


def test_release_before_fault_cleanup(manager, sample, clock):
    assert manager.lock()
    sample["status"]["pause_resume"]["is_paused"] = True
    clock.return_value += 0.26

    def cleanup():
        manager.touch.release.assert_called_once()
        clock.return_value += 10

    manager.overlay.close.side_effect = cleanup
    manager.step()
    assert manager.state == "open"


@pytest.mark.parametrize("stage", ["render", "read", "check", "remove"])
def test_no_stale_continuation(manager, clock, monkeypatch, stage):
    def delay(*args, **kwargs):
        clock.return_value += 1
        return []

    if stage == "render":
        monkeypatch.setattr(ui, "render", delay)
        with pytest.raises(TimeoutError):
            manager.lock()
        manager.overlay.show.assert_not_called()
    else:
        assert manager.lock()
        if stage == "read":
            manager.touch.read.side_effect = delay
        if stage == "check":
            manager.overlay.check.side_effect = delay
        if stage == "remove":
            manager.unlock()
            clock.return_value += 0.26
            manager.overlay.close.side_effect = delay
        with pytest.raises(TimeoutError):
            manager.step()
    manager.touch.release.assert_called_once()
