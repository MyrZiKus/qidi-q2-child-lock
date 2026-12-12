import ctypes
import os
import signal
import struct
import subprocess
import sys
from unittest.mock import Mock

import pytest

from qidi_child_lock import cli, display, runtime, touch, ui


def test_discovery(tmp_path):
    for i in [3, 5]:
        p = tmp_path / f"event{i}" / "device"
        p.mkdir(parents=True)
        (p / "name").write_text("Goodix Capacitive TouchScreen")
        if i == 3:
            assert touch.discover(tmp_path).name == "event3"
    with pytest.raises(ValueError):
        touch.discover(tmp_path)


@pytest.mark.parametrize("busy", [True, False])
def test_real_grab_flow(monkeypatch, busy):
    dev = object.__new__(touch.Touch)
    dev.count = 2
    dev.fd, dev.held, dev.frames = 77, False, None
    dev.read = Mock(return_value=[])
    dev.clear = Mock(return_value=True)
    dev.slots = Mock(return_value=[0, 0])
    monkeypatch.setattr(touch, "query", lambda *_: [0])
    ioctl = Mock(side_effect=OSError if busy else None)
    monkeypatch.setattr(touch.fcntl, "ioctl", ioctl)
    if busy:
        with pytest.raises(OSError):
            dev.grab()
        assert not dev.held
        return
    dev.grab()
    ioctl.assert_called_once_with(77, 0x40044590, 1)
    ioctl.side_effect = OSError
    closer = Mock()
    monkeypatch.setattr(touch.os, "close", closer)
    with pytest.raises(OSError):
        dev.release()
    closer.assert_called_once_with(77)
    assert not dev.held and dev.fd is None


def test_crash_releases_fd():
    # A pipe verifies Linux descriptor lifetime only, not a physical EVIOCGRAB.
    read, write = os.pipe()
    with subprocess.Popen(
        [sys.executable, "-c", "import time;print('ready',flush=True);time.sleep(5)"],
        pass_fds=(write,),
        stdout=subprocess.PIPE,
    ) as proc:
        os.close(write)
        assert proc.stdout.readline() == b"ready\n"
        proc.kill()
        assert proc.wait(timeout=2) == -signal.SIGKILL
        os.set_blocking(read, False)
        assert os.read(read, 1) == b""
        os.close(read)


@pytest.mark.parametrize(
    "stop,held,expected",
    [
        (0, False, 130),
        (0.15, False, 130),
        (0.6, False, 130),
        (10.0, True, 130),
        (20, True, 124),
        (20, False, 0),
    ],
)
@pytest.mark.parametrize("cmd", ["poc", "display-test"])
def test_trial_outcome(manager, monkeypatch, clock, stop, held, expected, cmd):
    if cmd == "poc":
        manager.overlay = None
    manager.touch.clear.return_value = not held
    start = clock()
    monkeypatch.setattr(runtime.time, "monotonic", clock)

    def advance(t):
        clock.return_value += t

    monkeypatch.setattr(runtime.time, "sleep", advance)
    timer = Mock()
    monkeypatch.setattr(signal, "signal", Mock())
    monkeypatch.setattr(signal, "setitimer", timer)
    monkeypatch.setattr(
        runtime, "run", lambda _: runtime.trial(manager, lambda: clock() - start >= stop)
    )
    assert cli.execute([cmd]) == expected
    assert manager.state == "open"
    if stop < 0.3:
        manager.touch.grab.assert_not_called()
        timer.assert_not_called()
        return
    manager.touch.grab.assert_called_once()
    manager.touch.release.assert_called()
    if expected == 0:
        assert 10.0 <= clock() - start <= 10.21
    if expected == 124:
        assert 10.19 <= clock() - start <= 10.22
    assert clock() - start <= min(stop + 0.10, 10.31)
    assert timer.call_args_list[0].args == (signal.ITIMER_REAL, 10)
    timer.assert_called_with(signal.ITIMER_REAL, 0)


@pytest.mark.parametrize("failure", [None, "denied", "unsupported", "incomplete", "setplane"])
def test_kms_layout(monkeypatch, manager, failure):
    # Simulated kernel writes to the actual packed UAPI buffers.
    attached = False

    def ioctl(fd, request, buf, mutate):
        nonlocal attached
        nr = request & 255
        size = {
            0xC8: 16,
            0xA0: 64,
            0xA1: 104,
            0xB5: 16,
            0xB6: 32,
            0xB2: 32,
            0xB3: 16,
            0xB8: 104,
            0xB7: 48,
            0xAF: 4,
        }[nr]
        assert request == 0xC0006400 | nr | size << 16

        def put(offset, val):
            ctypes.c_uint32.from_address(struct.unpack_from("<Q", buf, offset)[0]).value = val

        if nr == 0xC8:
            if failure == "denied":
                raise PermissionError
            if failure == "unsupported":
                raise OSError("GET_LEASE unavailable")
            count, pad, ptr = struct.unpack("<IIQ", buf)
            assert count >= 2 and pad == 0
            objects = (ctypes.c_uint32 * 2).from_address(ptr)
            objects[:] = [21, 14]
            struct.pack_into("<I", buf, 0, 1 if failure == "incomplete" else 2)
        if nr == 0xA0:
            put(8, 21)
            struct.pack_into("<I", buf, 36, 1)
        if nr == 0xA1:
            struct.pack_into("<I", buf, 16, 12)
            struct.pack_into("<I", buf, 32, 1)
            struct.pack_into("<H8xH", buf, 40, 480, 272)
        if nr == 0xB5:
            put(0, 14)
            struct.pack_into("<I", buf, 8, 1)
        if nr == 0xB6:
            put(24, display.XR24)
            struct.pack_into("<5I", buf, 4, 21 if attached else 0, 33 if attached else 0, 1, 0, 1)
        if nr == 0xB2:
            struct.pack_into("<IIQ", buf, 16, 22, 2048, 2048 * 272)
        if nr == 0xB8:
            assert struct.unpack_from("<I", buf, 36)[0] == 2048
            struct.pack_into("<I", buf, 0, 33)
        if nr == 0xB7:
            if failure == "setplane":
                raise PermissionError
            assert struct.unpack("<12I", buf) == (
                14,
                21,
                33,
                0,
                0,
                0,
                480,
                272,
                0,
                0,
                272 << 16,
                480 << 16,
            )
            attached = True
        if nr == 0xAF:
            assert struct.unpack("<I", buf) == (33,)
            attached = False

    monkeypatch.setattr(display.fcntl, "ioctl", ioctl)
    monkeypatch.setattr(display, "card", lambda: "/dev/null")
    real = display.mmap.mmap
    monkeypatch.setattr(display.mmap, "mmap", lambda fd, size, offset: real(-1, size))
    layer = display.Overlay(14)
    if failure:
        manager.overlay = layer
        with pytest.raises((OSError, ValueError)):
            manager.lock()
        if failure == "setplane":
            manager.touch.grab.assert_called_once()
            manager.touch.release.assert_called_once()
        else:
            manager.touch.grab.assert_not_called()
        assert layer.fd is None and manager.state == "open"
        return
    layer.prepare()
    frame = ui.render()
    layer.show(frame)
    assert attached and layer.buffer[2048 : 2048 + 1920] == frame[1920:3840]
    layer.close()
    assert not attached


def test_trial_revocation_is_failure(manager, sample, clock, monkeypatch):
    manager.overlay = None
    monkeypatch.setattr(runtime.time, "monotonic", clock)
    monkeypatch.setattr(signal, "signal", Mock())
    monkeypatch.setattr(signal, "setitimer", Mock())

    def advance(duration):
        clock.return_value += duration
        if manager.state == "test":
            sample["status"]["extruder"]["target"] = 100

    monkeypatch.setattr(runtime.time, "sleep", advance)
    with pytest.raises(RuntimeError):
        runtime.trial(manager, lambda: False)
    assert manager.state == "open"
