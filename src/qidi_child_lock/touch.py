"""Linux evdev protocol B, no injection. Only the isolated input process grabs this fd."""

import array
import fcntl
import os
import struct
from pathlib import Path

EVENT = struct.Struct("@llHHi")
GRAB = 0x40044590
SLOT, X, Y, TRACK = 47, 53, 54, 57
BTN_TOUCH = 330


class ContactActive(Exception):
    """Retry after another complete idle interval."""


def discover(base=Path("/sys/class/input")):
    candidates = []
    for path in base.glob("event*"):
        name = (path / "device/name").read_text().lower()
        if "goodix" in name and "touch" in name:
            candidates.append(Path("/dev/input") / path.name)
    if len(candidates) != 1:
        raise ValueError("Expected one Goodix touchscreen")
    return candidates[0]


def query(fd, code, count, initial=0):
    buf = array.array("i", [initial] + [0] * (count - 1))
    fcntl.ioctl(fd, 0x80004500 | code | ((count * 4) << 16), buf, True)
    return buf


class Frames:
    def __init__(self, slot, xs, ys):
        self.slot = slot
        self.xy = [list(pair) for pair in zip(xs, ys)]
        self.live = {}
        self.started = set()
        self.pressed = ()
        self.invalid = False
        self.origin = None
        self.end = None
        self.partial = False
        self.button = False

    def feed(self, kind, code, value):
        self.pressed = ()
        self.partial = True
        if kind == 3:
            if code == SLOT:
                if not 0 <= value < len(self.xy):
                    raise ValueError("Bad slot")
                self.slot = value
            elif code in (X, Y):
                self.xy[self.slot][code - X] = value
            elif code == TRACK:
                if value == -1 and self.slot in self.live:
                    self.started.discard(self.slot)
                    del self.live[self.slot]
                    self.end = tuple(self.xy[self.slot])
                elif value >= 0 and self.slot not in self.live:
                    if self.live or self.end is not None:
                        self.invalid = True
                    self.live[self.slot] = value
                    self.started.add(self.slot)
                else:
                    raise ValueError("Bad tracking sequence")
        elif kind == 1 and code == BTN_TOUCH:
            if value not in (0, 1):
                raise ValueError("Bad touch state")
            self.button = bool(value)
        elif kind == 0:
            if code != 0:
                raise ValueError("Stream desynchronized")
            self.partial = False
            self.pressed = tuple(tuple(self.xy[slot]) for slot in self.started)
            self.started.clear()
            if self.live:
                if self.origin is None:
                    self.origin = tuple(self.xy[next(iter(self.live))])
            elif self.end is not None:
                tap = (
                    None
                    if self.invalid or self.button or self.origin is None
                    else (self.origin, self.end)
                )
                self.origin = self.end = None
                self.invalid = False
                return tap


class Touch:
    def __init__(self):
        self.path = discover()
        self.fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        self.held = False
        self.frames = None
        try:
            _, low, high, *_ = query(self.fd, 0x40 + SLOT, 6)
            if low != 0 or not 1 <= high < 32:
                raise ValueError("Expected protocol B slots")
            self.count = high + 1
            keys = query(self.fd, 0x21, 24).tobytes()
            if not keys[BTN_TOUCH // 8] & (1 << (BTN_TOUCH % 8)):
                raise ValueError("No BTN_TOUCH capability")
            for axis in (X, Y, TRACK):
                self.slots(axis)
        except BaseException:
            self.close()
            raise

    def slots(self, axis):
        return query(self.fd, 0x0A, self.count + 1, axis)[1:]

    def clear(self):
        keys = query(self.fd, 0x18, 24).tobytes()
        return (
            not keys[BTN_TOUCH // 8] & (1 << (BTN_TOUCH % 8))
            and all(v == -1 for v in self.slots(TRACK))
            and (
                not self.frames
                or not (self.frames.live or self.frames.partial or self.frames.button)
            )
        )

    def read(self):
        try:
            raw = os.read(self.fd, EVENT.size * 128)
        except BlockingIOError:
            return []
        if not raw or len(raw) % EVENT.size:
            raise OSError("Touch disconnected")
        return [e[2:] for e in EVENT.iter_unpack(raw)]

    def pending(self):
        import select

        return bool(select.select([self.fd], [], [], 0)[0])

    def grab(self):
        if self.read() or not self.clear():
            raise ContactActive()
        fcntl.ioctl(self.fd, GRAB, 1)
        self.held = True
        try:
            slot = query(self.fd, 0x40 + SLOT, 6)[0]
            self.frames = Frames(slot, self.slots(X), self.slots(Y))
            if not 0 <= slot < self.count:
                raise ValueError("Bad initial slot")
            if self.read() or not self.clear():
                raise ContactActive()
        except BaseException:
            self.release()
            raise

    def release(self):
        if self.held:
            try:
                fcntl.ioctl(self.fd, GRAB, 0)
            except OSError:
                self.close()
                raise
            finally:
                self.held = False
                self.frames = None

    def close(self):
        if self.fd is not None:
            fd, self.fd = self.fd, None
            self.held = False
            os.close(fd)
