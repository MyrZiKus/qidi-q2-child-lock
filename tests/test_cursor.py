"""Synthetic universal-plane driver with an active primary and a free cursor."""

import ctypes

import pytest

from qidi_child_lock import display, ui


@pytest.fixture
def kms(monkeypatch):
    state = dict(kind=2, z=1, alpha=65535, fb=0, attached=0, commits=[], removed=[])

    def fake(fd, cmd, fmt, *args):
        if cmd == 0xA0:
            ctypes.c_uint32.from_address(args[1]).value = 80
            return (*args[:5], 1)
        if cmd == 0xA1:
            return (0, 0, 80, 87, 0, 0, 0, 1, b"\0" * 4 + b"\xe0\x01" + b"\0" * 8 + b"\x10\x01")
        if cmd == 0xB5:
            if not state.get("universal"):
                return args[0], 0
            (ctypes.c_uint32 * 2).from_address(args[0])[:] = [58, 69]
            return args[0], 2
        if cmd == 0xB6:
            ctypes.c_uint32.from_address(args[-1]).value = display.XR24
            if args[0] == 58:
                return (58, 80, 87, 1, 0, 1, 0)
            return (69, state["attached"], state["fb"], 1, 0, 1, 0)
        if cmd == 0xB2:
            return 0, 0, 0, 0, 22, 1920, 1920 * 272
        if cmd == 0xB3:
            return 22, 0, 0
        if cmd == 0xB8:
            return (101,)
        if cmd == 0xBC:
            assert fmt == "II6Q" and args[1] == 1 and args[-2:] == (0, 0)
            assert ctypes.c_uint32.from_address(args[2]).value == 69
            assert ctypes.c_uint32.from_address(args[3]).value == 10
            assert list((ctypes.c_uint64 * 10).from_address(args[5])) == [
                101,
                80,
                0,
                0,
                480,
                272,
                0,
                0,
                480 << 16,
                272 << 16,
            ]
            state["commits"].append(args[0])
            if state.get("reject"):
                raise OSError("TEST_ONLY denied")
            if args[0] == 0:
                state.update(fb=101, attached=80)
            return args
        if cmd == 0xAF:
            state["removed"].append(args[0])
            return args
        raise AssertionError(cmd)

    def props(fd, plane):
        if plane == 58:
            return {"type": (1, 1), "zpos": (2, 0)}
        names = "type zpos alpha FB_ID CRTC_ID CRTC_X CRTC_Y CRTC_W CRTC_H SRC_X SRC_Y SRC_W SRC_H".split()
        values = [state[k] for k in ("kind", "z", "alpha", "fb", "attached")] + [0] * 8
        return {key: (n + 1, val) for n, (key, val) in enumerate(zip(names, values))}

    def open_card():
        state["universal"] = False
        return "/dev/null"

    monkeypatch.setattr(display, "card", open_card)
    monkeypatch.setattr(display, "drm", fake)
    monkeypatch.setattr(display, "properties", props)
    monkeypatch.setattr(display, "atomic_client", lambda fd: state.update(universal=True))
    monkeypatch.setattr(display, "accessible_objects", lambda fd: {58, 69, 80})
    original = display.mmap.mmap
    monkeypatch.setattr(display.mmap, "mmap", lambda fd, size, offset: original(-1, size))
    return state


def test_probe_never_commits(kms):
    assert display.probe() == (80, [69], "cursor TEST_ONLY")
    assert kms["commits"] == [0x100]
    assert kms["removed"] == [101] and kms["fb"] == 0


@pytest.mark.parametrize(
    "changes",
    [
        dict(kind=1),
        dict(kind=0),
        dict(z=0),
        dict(alpha=0),
        dict(attached=80),
        dict(fb=90),
        dict(reject=True),
    ],
)
def test_bad_candidate_denied_before_capture(kms, manager, changes):
    kms.update(changes)
    manager.overlay = display.Overlay(69)
    with pytest.raises((ValueError, OSError)):
        manager.lock()
    manager.touch.grab.assert_not_called()
    assert 0 not in kms["commits"]
    assert manager.overlay.fd is None
    if changes.get("reject"):
        assert kms["removed"] == [101]


def test_cursor_becomes_busy_before_show(kms):
    layer = display.Overlay(69)
    try:
        layer.prepare()
        kms.update(fb=99)
        with pytest.raises(ValueError):
            layer.show(ui.render())
        assert kms["commits"] == [0x100]
    finally:
        layer.close()


def test_cursor_visible_on_simulated_output(kms):
    layer = display.Overlay(69)
    try:
        layer.prepare()
        layer.show(ui.render())
        assert kms["commits"] == [0x100, 0]
        layer.check()
    finally:
        layer.close()
    assert kms["removed"] == [101]
