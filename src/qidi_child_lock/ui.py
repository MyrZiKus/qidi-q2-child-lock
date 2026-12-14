"""Fixed-size XR24 panel. The renderer never receives the PIN."""

import base64
import struct
import zlib
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from typing import Optional

from . import art

W, H = 480, 272
PIN_TIMEOUT = 15
OPEN_PIN = (20, 16, 48, 48)
STOP = (26, 201, 156, 48)
STOP_SECONDS = 2.0
STOP_STEPS = 32
KEYS = {
    label: (208 + 88 * (i % 3), 12 + 64 * (i // 3), 80, 56)
    for i, label in enumerate("123456789C0<")
}


class StopState(Enum):
    READY = ""
    SENDING = "SENDING"
    ACK = "ACCEPTED"
    FAILED = "NO ACK"
    DEMO = "SIMULATED"


class Notice(Enum):
    STARTING = "STARTING"
    UNAVAILABLE = "NO DATA"
    FAULT = "FAULT"


@dataclass(frozen=True)
class Fault:
    message: str


@dataclass(frozen=True)
class JobView:
    """Display-only values. Deliberately separate from safety authorization."""

    state: str
    percent: Optional[int]
    nozzle: int
    bed: int
    chamber: int
    targets: tuple = (0, 0, 0)
    filename: str = ""
    layer: Optional[int] = None
    layers: Optional[int] = None
    remaining: Optional[int] = None  # Whole minutes, rounded up
    finish: str = ""
    message: str = ""
    job_id: int = 0

    def __post_init__(self):
        if self.state not in (
            "PRINTING",
            "PAUSED",
            "HEATING",
            "COOLING",
            "FINISHED",
            "IDLE",
            "STANDBY",
            "BUSY",
        ):
            raise ValueError("Invalid job state")
        unknown = self.percent is None and self.state in ("PRINTING", "PAUSED")
        if not unknown and (type(self.percent) is not int or not 0 <= self.percent <= 100):
            raise ValueError("Invalid progress")
        if len(self.targets) != 3 or not all(
            type(v) is int and 0 <= v <= 999
            for v in (self.nozzle, self.bed, self.chamber, *self.targets)
        ):
            raise ValueError("Invalid temperature")


def is_printing(job):
    return isinstance(job, JobView) and job.state == "PRINTING"


def edit_pin(pin, key):
    if key == "C":
        return ""
    if key == "<":
        return pin[:-1]
    if key in "0123456789" and len(key) == 1 and len(pin) < 4:
        return pin + key
    return pin


def contains(bounds, point):
    left, top, w, h = bounds
    x, y = point
    return left <= x < left + w and top <= y < top + h


class StopHold:
    """Shared by the preview and the optional overlay, independent of transport."""

    def __init__(self):
        self.cancel()

    def cancel(self):
        self.started = None
        self.progress = 0

    def begin(self, point, now):
        self.cancel()
        if contains(STOP, point):
            self.started = now
            self.progress = 1

    def move(self, point):
        if not contains(STOP, point):
            self.cancel()

    def advance(self, now):
        if self.started is None:
            return False
        elapsed = now - self.started
        if elapsed >= STOP_SECONDS:
            self.cancel()
            return True
        self.progress = 1 + int((STOP_STEPS - 1) * max(0, elapsed) / STOP_SECONDS)
        return False


def screen_point(point, matrix):
    a, b, c, d, e, f = matrix
    x, y = point
    return a * x + b * y + c, d * x + e * y + f


def hit(tap, matrix, *, keypad=True):

    def key(point):
        u, v = screen_point(point, matrix)
        if not keypad:
            return "PIN" if contains(OPEN_PIN, (u, v)) else None
        for label, bounds in KEYS.items():
            if contains(bounds, (u, v)):
                return label

    first, last = map(key, tap)
    return first if first == last else None


BG = 0x10151E
INDEX = zlib.decompress(base64.b64decode(art.INDEX))
PALETTE = zlib.decompress(base64.b64decode(art.PALETTE))
PROGRESS = {"PRINTING", "PAUSED", "FINISHED"}


def duration(minutes, language="ru", *, compact=False):
    if minutes is None:
        return "—"
    hours, minutes = divmod(minutes, 60)
    hour, minute = ("h", "min") if language == "en" else ("ч", "мин")
    if not hours:
        return f"{minutes} {minute}"
    # Three-digit hours need tighter spacing in the 84 px keypad column.
    gap = "" if compact and hours >= 100 else " "
    return f"{hours}{gap}{hour} {minutes:02}{gap}{minute}"


def temperature(job, i, value):
    target = job.targets[i]
    return f"{value} / {target}°C" if target else f"{value}°C"


@lru_cache(maxsize=96)
def bitmap(name):
    """Expand just the requested tiles to the display's little-endian XR24 layout."""
    w, h, start = art.TILES[name]
    mask = INDEX[start : start + w * h]
    pixels = bytearray(w * h * 4)
    for channel in range(3):
        pixels[channel::4] = mask.translate(PALETTE[2 - channel :: 3])
    return bytes(pixels)


class Frame:
    def __init__(self, language="ru"):
        self.language = "en" if language == "en" else "ru"
        self.pixels = bytearray(struct.pack("<I", BG) * (W * H))

    def tile(self, name, x, cy, *, center=False):
        if self.language == "en" and "en-" + name in art.TILES:
            name = "en-" + name
        width, height, _ = art.TILES[name]
        if center:
            x -= width // 2
        y = cy - height // 2
        if not (0 <= x <= W - width and 0 <= y <= H - height):
            raise ValueError(f"Outside panel: {name}")
        src = bitmap(name)
        stride = width * 4
        dest = (y * W + x) * 4
        for offset in range(0, len(src), stride):
            self.pixels[dest : dest + stride] = src[offset : offset + stride]
            dest += 4 * W

    def bar(self, x, y, w, h, color):
        line = struct.pack("<I", color) * w
        for row in range(y, y + h):
            offset = (row * W + x) * 4
            self.pixels[offset : offset + len(line)] = line

    def text(self, value, x, cy, width, face="detail", align="left"):
        names = []
        used = 0
        for c in value:
            name = face + str(ord(c))
            if name not in art.TILES:
                name = face + str(ord("?" if face == "detail" else "—"))
            w = art.TILES[name][0]
            if used + w > width:
                ellipsis = face + str(ord("…" if face == "detail" else "—"))
                while names and used + art.TILES[ellipsis][0] > width:
                    used -= art.TILES[names.pop()][0]
                names.append(ellipsis)
                used += art.TILES[ellipsis][0]
                break
            names.append(name)
            used += w
        if align == "center":
            x += (width - used) // 2
        elif align == "right":
            x += width - used
        for name in names:
            self.tile(name, x, cy)
            x += art.TILES[name][0]

    def temperatures(self, job, cy):
        for i, value in enumerate((job.nozzle, job.bed, job.chamber)):
            x = 26 + 146 * i
            self.tile("card" + str(i), x, cy)
            self.text(temperature(job, i, value), x + 4, cy + 11, 128, "heat", "center")

    def printing(self, job, stop):
        self.tile("title-" + job.state, 20, 39)
        self.text(job.filename or "—", 76, 54, 272)
        self.number(job.percent, "large", 453, 39)
        self.progress(job, 26, 72, 428, 5)
        layer = f"{job.layer or '—'} / {job.layers or '—'}"
        for x, name, value in (
            (26, "left", duration(job.remaining, self.language)),
            (178, "end", job.finish or "—"),
            (330, "layer", layer),
        ):
            self.tile("metric-" + name, x, 93)
            self.text(value, x, 115, 137, "left" if name == "left" else "metric")
        self.temperatures(job, 162)
        if not stop:
            if job.message:
                self.text(job.message, 26, 225, 428, align="center")
            else:
                self.tile("hint", 240, 225, center=True)

    def number(self, value, face, right, cy, center=False):
        if value is None:
            self.text("—", right - 40, cy, 40, "small" if face == "tiny" else "metric", "right")
            return
        names = [face + c for c in str(value)]
        names.append(face + ("°C" if face in ("temp", "mini") else "%"))
        if center:
            right += sum(art.TILES[name][0] for name in names) // 2
        for name in reversed(names):
            right -= art.TILES[name][0]
            self.tile(name, right, cy)

    def progress(self, job, x, y, w, h):
        self.bar(x, y, w, h, 0x344256)
        fill = round(w * (job.percent or 0) / 100)
        color = {"PAUSED": 0xFFBA76, "FINISHED": 0x61DFBD}.get(job.state, 0x65B6FF)
        self.bar(x, y, fill, h, color)

    def status(self, job, stop, unlocked, phase):
        if unlocked:
            self.tile("open", 240, 123, center=True)
            return
        if isinstance(job, JobView) and job.state in ("PRINTING", "PAUSED"):
            self.printing(job, stop)
            return
        self.tile("header", 20, 39)
        self.bar(26, 65, 428, 1, 0x293443)
        if isinstance(job, Fault):
            self.tile("empty-FAULT", 240, 126, center=True)
            self.text(job.message, 26, 175, 428, align="center")
            return
        if not isinstance(job, JobView):
            state = job.name if job else "IDLE"
            self.tile("empty-" + state, 240, 143 if job is Notice.STARTING else 155, center=True)
            if job is Notice.STARTING:
                for i in range(3):
                    self.bar(203 + 26 * i, 183, 22, 4, 0x75BCFF if i == phase else 0x344256)
            return
        y = 90 if stop else 106
        self.tile("status-" + job.state, 26, y)
        if job.state in PROGRESS:
            self.number(job.percent, "large", 453, y)
            self.progress(job, 26, 114 if stop else 139, 428, 6)
        self.temperatures(job, 201)

    def keypad(self, job, stop, count, prompt, feedback=None):
        self.tile("short-panel" if stop else "panel", 12, 102 if stop else 136)
        if feedback and feedback.value:
            # Keep the compact spacing and use the free area below the prompt.
            self.tile("pin-" + feedback.name, 104, 221, center=True)
            stop = StopState.READY
        if isinstance(job, JobView):
            top = 29 if stop else 42
            self.tile("compact-" + job.state, 104, top, center=True)
            if job.state in PROGRESS:
                self.progress(job, 28, top + 17, 98, 5)
                self.number(job.percent, "tiny", 182, top + 19)
            else:
                self.bar(29, top + 23, 150, 1, 0x344256)
            if job.state in ("PRINTING", "PAUSED"):
                self.tile("compact-left", 26, top + 39)
                remaining = duration(job.remaining, self.language, compact=True)
                self.text(remaining, 98, top + 39, 84, "small", "right")
            for i, value in enumerate((job.nozzle, job.bed, job.chamber)):
                cy = top + (59 + 20 * i if stop else 66 + 24 * i)
                self.tile("sensor-" + str(i), 26, cy)
                self.text(temperature(job, i, value), 92, cy, 90, "small", "right")
        else:
            self.tile("lock", 104, 58 if stop else 84, center=True)
            self.tile(
                "compact-" + ("FAULT" if isinstance(job, Fault) else job.name if job else "IDLE"),
                104,
                110 if stop else 136,
                center=True,
            )
        if prompt == "LIFT" and stop and stop.value:
            # The PIN is cleared. Use its row for STOP feedback, leaving
            # the lift instruction visible until the last finger is up.
            self.tile("pin-" + stop.name, 104, 151, center=True)
        else:
            self.tile("dots" + str(count), 104, 152 if stop else 192, center=True)
        self.tile("pin-" + prompt, 104, 177 if stop else 226, center=True)
        for key, (x, y, _, h) in KEYS.items():
            self.tile("key" + key, x, y + h // 2)

    def stop_control(self, stop, hold, keypad):
        x, y, _, h = STOP
        self.tile("stop", x, y + h // 2)
        self.tile("ring" + str(hold), x + 8, y + h // 2)
        if not keypad:
            label = "feedback-" + stop.name if stop.value else "hint"
            self.tile(label, 325, y + h // 2, center=True)


def render(
    count=0,
    wrong=False,
    draining=False,
    *,
    job=None,
    keypad=True,
    checking=False,
    unlocked=False,
    stop=None,
    feedback=None,
    hold=0,
    phase=0,
    language="ru",
):
    frame = Frame(language)
    if not is_printing(job):
        stop = None
    else:
        feedback = None
    if keypad:
        if draining:
            prompt = "LIFT"
        elif checking:
            prompt = "CHECK"
        elif wrong:
            prompt = "WRONG"
        elif stop and stop.value:
            prompt = stop.name
        else:
            prompt = "PIN"
        frame.keypad(job, stop, count, prompt, feedback)
    else:
        frame.status(job, stop, unlocked, phase)
        if feedback and feedback.value:
            frame.tile("feedback-" + feedback.name, 240, 250, center=True)
    if stop:
        frame.stop_control(stop, hold, keypad or unlocked)
    return bytes(frame.pixels)
