import logging
from unittest.mock import Mock

import pytest

from qidi_child_lock import runtime, touch, ui

SYNC = (0, 0, 0)


def tap(key):
    x, y, *_ = ui.OPEN_PIN if key == "PIN" else ui.KEYS[key]
    return [
        (3, 57, 1),
        (3, 53, x + 20),
        (3, 54, y + 20),
        (1, 330, 1),
        SYNC,
        (3, 57, -1),
        (1, 330, 0),
        SYNC,
    ]


@pytest.mark.parametrize("cut", [2, 5, 7, 8])
def test_held_contact_from_stock_screen_cannot_open_pin(manager, cut):
    action = tap("PIN")
    manager.touch.pending.side_effect = [True, False]
    manager.touch.read.side_effect = [action[:cut], action[cut:], action]
    assert manager.lock()
    manager.step()
    assert manager.keypad_until is None
    manager.step()
    assert manager.keypad_until


def test_transition_input_failure_releases_grab(manager):
    manager.touch.pending.return_value = True
    with pytest.raises(OSError, match="Unstable input"):
        manager.lock()
    manager.touch.release.assert_called_once()
    manager.overlay.close.assert_called_once()


def test_timeout(manager, clock):
    clock.return_value += 61
    manager.step()
    assert manager.state == "open"
    manager.cfg["auto"] = True
    manager.touch.read.return_value = [SYNC]
    manager.step()
    manager.touch.read.return_value = []
    clock.return_value += 59
    manager.step()
    assert manager.state == "open"
    clock.return_value += 1
    manager.step()
    assert manager.state == "locked"


def test_keypad(manager, clock, caplog, finish_pin):
    caplog.set_level(logging.INFO)
    assert runtime.request(manager, b"lock") == b"locked"
    assert runtime.request(manager, b"status") == b"locked"
    manager.touch.read.return_value = tap("PIN")
    manager.step()
    assert manager.keypad_until and not manager.pin
    for label in "1111":
        manager.touch.read.return_value = tap(label)
        manager.step()
    finish_pin(manager)
    assert manager.wrong and not manager.pin
    for label in "91<C0428":
        manager.touch.read.return_value = tap(label)
        manager.step()
    finish_pin(manager)
    assert not manager.pin and manager.state == "draining"
    assert "0428" not in caplog.text
    manager.touch.read.return_value = []
    clock.return_value += 0.26
    manager.step()
    assert manager.state == "open"
    manager.touch.release.assert_called_once()


def test_release_quiet(manager, clock):
    assert manager.lock()
    assert runtime.request(manager, b"unlock") == b"draining"
    manager.touch.read.return_value = tap("6")[:5]
    manager.step()
    manager.touch.clear.return_value = False
    manager.touch.read.return_value = []
    clock.return_value += 0.30
    manager.step()
    manager.touch.release.assert_not_called()
    manager.touch.read.return_value = tap("6")[5:]
    manager.touch.clear.return_value = True
    manager.step()
    assert not manager.pin
    manager.touch.read.return_value = []
    clock.return_value += 0.20
    manager.step()
    manager.touch.release.assert_not_called()
    manager.touch.pending.return_value = True
    clock.return_value += 0.10
    manager.step()
    manager.touch.release.assert_not_called()
    manager.touch.pending.return_value = False
    manager.step()
    manager.touch.release.assert_called_once()


@pytest.mark.parametrize("cause", ["print", "heat", "offline", "stall"])
def test_emergency_priority(manager, clock, sample, cause):
    assert manager.lock()
    manager.touch.clear.return_value = False
    if cause == "heat":
        sample["status"]["heater_generic chamber"]["target"] = 30
    if cause == "print":
        sample["status"]["print_stats"]["state"] = "printing"
    if cause == "offline":
        manager.guard.fetch = Mock(side_effect=TimeoutError)
    clock.return_value += 1 if cause == "stall" else 0.26
    manager.step()
    assert manager.state == "open"
    manager.touch.release.assert_called_once()


@pytest.mark.parametrize("which", ["prepare", "grab", "show", "check", "read", "close"])
def test_cleanup(manager, which):
    obj = manager.touch if which in ("grab", "read") else manager.overlay
    with pytest.raises(OSError):
        if which in ("prepare", "grab", "show"):
            getattr(obj, which).side_effect = OSError
            manager.lock()
        else:
            assert manager.lock()
            getattr(obj, which).side_effect = OSError
            if which == "close":
                manager.close()
            else:
                manager.step()
    manager.touch.release.assert_called_once()
    manager.overlay.close.assert_called_once()


@pytest.mark.parametrize("event", [(0, 3, 0), (3, 47, -1), (3, 47, 2), (3, 57, -1), (1, 330, 2)])
def test_bad_stream(manager, event):
    manager.lock()
    manager.touch.read.return_value = [event]
    with pytest.raises(ValueError):
        manager.step()
    manager.touch.release.assert_called_once()


def test_multiple_contacts(manager):
    manager.lock()
    manager.key("PIN")
    manager.touch.read.return_value = (
        tap("5")[:5] + [(3, 47, 1), (3, 57, 2), SYNC, (3, 57, -1), (3, 47, 0)] + tap("5")[5:]
    )
    manager.step()
    assert not manager.pin


@pytest.mark.parametrize("route", ["manual", "auto", "poc", "display-test"])
def test_slow_stream_never_grabs_after_one_lucky_reply(manager, sample, clock, route):
    # The first GET happened to arrive just before a one-second firmware tick.
    # Replay rounded timing with synthetic cold-idle status.
    def fetch():
        clock.return_value += next(delays)
        sample["eventtime"] = clock() - 0.05
        return sample

    delays = iter([0.06, 1.0])
    manager.guard.fetch = fetch
    if route == "auto":
        manager.cfg["auto"] = True
        clock.return_value += 60
        manager.step()
    else:
        if route == "poc":
            manager.overlay = None
        assert not manager.lock(test=route != "manual")
    assert manager.state == "open"
    manager.touch.grab.assert_not_called()
    if manager.overlay:
        manager.overlay.prepare.assert_not_called()


@pytest.mark.parametrize("when", ["before", "after"])
def test_safety_changes_during_acquisition(manager, sample, when):
    previous = manager.guard.fetch

    def changed():
        sample["status"]["print_stats"]["state"] = "printing"
        return previous()

    calls = iter([previous] + ([previous] if when == "after" else []) + [changed])
    manager.guard.fetch = lambda: next(calls)()
    assert not manager.lock()
    if when == "before":
        manager.touch.grab.assert_not_called()
    else:
        manager.touch.grab.assert_called_once()
        manager.touch.release.assert_called_once()


def test_test_no_ui(manager):
    manager.overlay = None
    manager.cfg["digest"] = None
    assert not manager.lock()
    assert manager.lock(test=True)
    manager.touch.read.return_value = tap("1")
    manager.step()
    assert not manager.pin
    manager.close()


def test_contact_arrives_during_display_removal(manager, clock):
    manager.lock()
    manager.unlock()
    clock.return_value += 0.26
    manager.touch.pending.side_effect = [False, True, False]
    manager.step()
    assert manager.state == "draining"
    manager.touch.release.assert_not_called()
    clock.return_value += 0.26
    manager.step()
    assert manager.state == "open"
    manager.touch.release.assert_called_once()


def test_slow_prepare(manager, clock):
    def delayed():
        clock.return_value += 1

    manager.overlay.prepare.side_effect = delayed
    assert not manager.lock()
    manager.touch.grab.assert_not_called()
    manager.overlay.close.assert_called_once()


def test_batched_pin(manager, finish_pin):
    assert manager.lock()
    manager.key("PIN")
    manager.touch.read.return_value = sum((tap(key) for key in "0428"), [])
    manager.step()
    finish_pin(manager)
    assert manager.state == "draining"


def test_hidden_keys_and_opening_batch_cannot_enter_digits(manager):
    assert manager.lock()
    manager.overlay.show.assert_called_once_with(ui.render(keypad=False))
    manager.touch.read.return_value = tap("1") + tap("2")
    manager.step()
    manager.overlay.paint.assert_not_called()
    manager.touch.read.return_value = tap("PIN") + sum((tap(key) for key in "0428"), [])
    manager.step()
    assert manager.keypad_until and manager.state == "locked"
    assert not manager.pin and not manager.wrong


def test_discard_result_when_session_closes(manager, clock):
    assert manager.lock()
    for key in ["PIN", *"0428"]:
        manager.key(key)
    old = manager.checking
    manager.close()
    clock.return_value += 1
    assert manager.lock()
    old.worker.join(2)
    assert old.valid
    manager.step()
    assert manager.checking is None and manager.state == "locked"


@pytest.mark.parametrize("failure", ["timeout", "error", "overflow"])
def test_verification_fault_releases_input(manager, clock, failure):
    assert manager.lock()
    manager.checking = Mock(deadline=clock() + 4)
    if failure == "timeout":
        manager.checking.deadline = clock()
    elif failure == "error":
        manager.checking.worker.is_alive.return_value = False
        manager.checking.valid = None
    else:
        manager.touch.read.return_value = [SYNC] * 4097
    with pytest.raises((OSError, RuntimeError)):
        manager.step()
    manager.touch.release.assert_called_once()
    assert manager.checking is None and manager.state == "open"


@pytest.mark.parametrize("keys", ["042", "1111"])
def test_keypad_expires_without_releasing_input(manager, clock, keys, finish_pin):
    assert manager.lock()
    manager.key("PIN")
    for key in keys:
        manager.key(key)
    if manager.checking:
        finish_pin(manager)
    assert manager.pin or manager.wrong
    manager.keypad_until = clock()
    manager.touch.read.return_value = tap("3")
    manager.step()
    assert manager.keypad_until is None and not manager.pin and not manager.wrong
    assert manager.state == "locked"
    manager.overlay.paint.assert_called_with(ui.render(keypad=False))
    manager.touch.release.assert_not_called()


def test_new_lock_starts_with_hidden_keys(manager, clock):
    assert manager.lock()
    manager.key("PIN")
    manager.key("1")
    manager.close()
    clock.return_value += 1
    assert manager.lock()
    assert not manager.pin and manager.keypad_until is None


def test_no_skipped_wrong_digit(manager, finish_pin):
    assert manager.lock()
    manager.key("PIN")
    for keys in ("09", "4", "2", "8"):
        manager.touch.read.return_value = sum((tap(key) for key in keys), [])
        manager.step()
        if manager.checking:
            finish_pin(manager)
    assert manager.state == "locked"
    assert manager.pin == "8"


def test_contact_during_autolock(manager, clock):
    manager.cfg["auto"] = True
    clock.return_value += 60
    dev = object.__new__(touch.Touch)
    dev.read = Mock(return_value=[(0, 0, 0)])
    manager.touch.grab.side_effect = lambda stamp: dev.grab()
    manager.step()
    assert manager.state == "open"
    manager.touch.grab.side_effect = None
    clock.return_value += 10
    manager.step()
    assert manager.state == "open"
    clock.return_value += 51
    manager.step()
    assert manager.state == "locked"


def test_authorization_changes_while_preparing(manager, clock):
    manager.cfg["auto"] = True
    allowed = True

    def revoke():
        nonlocal allowed
        allowed = False

    manager.authorize = lambda cfg: allowed
    manager.overlay.prepare.side_effect = revoke
    clock.return_value += 60
    manager.step()
    assert manager.state == "open"
    manager.touch.grab.assert_not_called()
    manager.overlay.close.assert_called_once()


def test_remaining_taps_resume_after_safety_tick(manager, clock, finish_pin):
    assert manager.lock()
    manager.key("PIN")
    manager.touch.read.return_value = sum((tap(key) for key in "99990428"), [])
    manager.step()
    finish_pin(manager)
    assert manager.wrong and manager.state == "locked"
    manager.touch.read.return_value = []
    clock.return_value += 0.26
    manager.step()
    finish_pin(manager)
    assert manager.state == "draining"


def test_revoke_before_processing_buffered_taps(manager, clock, sample, finish_pin):
    assert manager.lock()
    manager.key("PIN")
    manager.touch.read.return_value = sum((tap(key) for key in "99990428"), [])
    manager.step()
    finish_pin(manager)
    assert manager.wrong and manager.state == "locked"
    sample["status"]["print_stats"]["state"] = "printing"
    clock.return_value += 0.26
    manager.step()
    assert manager.state == "open" and not manager.events
    manager.touch.release.assert_called_once()
