"""Original pixel keypad. The renderer never receives the PIN."""

import math
import struct
from dataclasses import dataclass
from enum import Enum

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
FONT = dict(
    zip(
        "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ<",
        """
0e11131519110e 040c040404040e 0e11010204081f 1e01010e01011e 02060a121f0202
1f10101e01011e 0e10101e11110e 1f010204080808 0e11110e11110e 0e11110f01010e
0e11111f111111 1e11111e11111e 0f10101010100f 1e11111111111e 1f10101e10101f
1f10101e101010 0f10101311110f 1111111f111111 0e04040404040e 0702020212120c
11121418141211 1010101010101f 111b1515111111 11191513111111 0e11111111110e
1e11111e101010 0e11111115120d 1e11111e141211 0f10100e01011e 1f040404040404
1111111111110e 11111111110a04 11111115151b11 11110a040a1111 11110a04040404
1f01020408101f 00020408100402
""".split(),
    )
)


FONT["%"] = "19190204081313"


class StopState(Enum):
    READY = ""
    SENDING = "SENDING"
    ACK = "ACCEPTED"
    FAILED = "NO ACK"
    DEMO = "SIMULATED"


class Notice(Enum):
    UNAVAILABLE = "NO DATA"
    FAULT = "FAULT"


@dataclass(frozen=True)
class JobView:
    """Display-only values. Deliberately separate from safety authorization."""

    state: str
    percent: int
    nozzle: int
    bed: int
    chamber: int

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
        if type(self.percent) is not int or not 0 <= self.percent <= 100:
            raise ValueError("Invalid progress")
        if not all(type(v) is int and 0 <= v <= 999 for v in (self.nozzle, self.bed, self.chamber)):
            raise ValueError("Invalid temperature")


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
    hold=0,
):
    bg, panel, accent, white = 0x101923, 0x263749, 0x23C2F3, 0xF5FAFF
    pixels = bytearray(struct.pack("<I", bg) * (W * H))

    def rect(x, y, w, h, color, r=0):
        line = struct.pack("<I", color) * w
        for j in range(h):
            dy = max(r - j - 0.5, j - (h - r) + 0.5, 0)
            cut = round(r - math.sqrt(r * r - dy * dy))
            start = ((y + j) * W + x + cut) * 4
            size = (w - 2 * cut) * 4
            pixels[start : start + size] = line[:size]

    def text(label, cx, y, color, scale=2):
        x = cx - (len(label) * 6 - 1) * scale // 2
        for char in label:
            if char != " ":
                for j, mask in enumerate(bytes.fromhex(FONT[char])):
                    for k in range(5):
                        if mask & (16 >> k):
                            rect(x + k * scale, y + j * scale, scale, scale, color)
            x += 6 * scale

    def lock(cx, top):
        rect(cx - 17, top, 34, 41, accent, 16)
        rect(cx - 11, top + 6, 22, 32, 0x182737, 11)
        rect(cx - 25, top + 21, 50, 37, accent, 6)
        rect(cx - 5, top + 31, 10, 10, bg, 5)
        rect(cx - 2, top + 36, 4, 12, bg)

    muted = 0x9DB1C3

    def stop_control():
        x, y, w, h = STOP
        rect(x, y, w, h, 0xB92938 if hold else 0x96303B, 8)
        for i in range(STOP_STEPS):
            angle = math.tau * i / STOP_STEPS
            dx, dy = round(16 * math.sin(angle)), round(16 * math.cos(angle))
            rect(x + 26 + dx, y + 22 - dy, 4, 4, white if i < hold else 0xD97D85, 2)
        rect(x + 22, y + 18, 12, 12, white, 2)
        text("STOP", x + 98, y + 7, white)
        text("HOLD 2S", x + 98, y + 26, white)
        if stop.value and not keypad:
            feedback = 0xFF897C if stop is StopState.FAILED else white
            text(stop.value, 313, 218, feedback)

    def progress(x, y, width, color):
        rect(x, y, width, 6, 0x354A5C, 3)
        filled = round(job.percent * width / 100)
        if filled:
            rect(x, y, filled, 6, color, min(3, filled // 2))

    notice = job if isinstance(job, Notice) else None
    if notice is not None:
        job = None
    if job is not None:
        color = {"PAUSED": 0xFFD072, "HEATING": 0xFFAB70, "COOLING": 0x7FCCFF}.get(
            job.state, accent
        )
        readings = (("NOZZLE", job.nozzle), ("BED", job.bed), ("CHAMBER", job.chamber))

    if not keypad:
        rect(12, 12, 456, 248, 0x182737, 12)
        if unlocked:
            text("UNLOCKED", 240, 125, white, 3)
            if stop:
                stop_control()
            return bytes(pixels)

        # The small outline shares a muted header with the model name.
        # Its full touch area lies outside all twelve keypad targets.
        x, y, w, h = OPEN_PIN
        cx, cy = x + w // 2, y + h // 2
        rect(cx - 6, cy - 11, 12, 14, muted, 6)
        rect(cx - 4, cy - 9, 8, 11, 0x182737, 4)
        rect(cx - 9, cy - 2, 18, 13, muted, 3)
        rect(cx - 7, cy, 14, 9, 0x182737, 2)
        rect(cx - 1, cy + 2, 2, 5, muted)
        text("QIDI Q2", 106, 33, muted)
        rect(36, 67, 408, 1, 0x354A5C)
        if job is None:
            text(notice.value if notice else "IDLE", 240, 139, 0xFF897C if notice else muted, 3)
        else:
            size = 3 if stop else 4
            top = 80 if stop else 94
            text(job.state, 36 + (6 * len(job.state) - 1) * size // 2, top, white, size)
            if job.state in ("PRINTING", "PAUSED", "FINISHED"):
                percent = f"{job.percent}%"
                text(percent, 444 - (6 * len(percent) - 1) * size // 2, top, white, size)
                progress(36, 114 if stop else 143, 408, color)
            for i, (name, value) in enumerate(readings):
                cx = 100 + 140 * i
                text(name, cx, 135 if stop else 181, muted)
                text(f"{value} C", cx, 159 if stop else 209, white, 3)
        if stop:
            stop_control()
        return bytes(pixels)

    rect(12, 12, 184, 248, 0x182737, 12)
    if job is None:
        lock(104, 30)
        text(notice.value if notice else "CHILD LOCK", 104, 103, 0xFF897C if notice else white)
    else:
        text(job.state, 104, 22 if stop else 27, color)
        if job.state in ("PRINTING", "PAUSED", "FINISHED"):
            text(f"{job.percent}%", 104, 42 if stop else 51, white, 3)
            progress(28, 69 if stop else 83, 152, color)
        for i, (name, value) in enumerate(readings):
            y = 83 + i * 20 if stop else 104 + i * 25
            text(name, 29 + 6 * len(name), y, muted)
            text(f"{value:3} C", 151, y, white)
    dots_y, prompt_y = (157, 207) if job is None else (196, 228)
    if stop:
        dots_y, prompt_y = 148, 175
        stop_control()
    for i in range(4):
        rect(57 + 26 * i, dots_y, 16, 16, accent if i < count else 0x50687C, 8)
    if draining:
        text("LIFT FINGERS", 104, prompt_y, accent)
    elif checking:
        text("CHECKING", 104, prompt_y, accent)
    elif wrong:
        text("WRONG PIN", 104, prompt_y, 0xFF897C)
    elif stop and stop.value:
        text(stop.value, 104, prompt_y, 0xFF897C if stop is StopState.FAILED else white)
    else:
        text("ENTER PIN", 104, prompt_y, accent)
    for key, (x, y, w, h) in KEYS.items():
        digit = key.isdigit()
        rect(x, y, w, h, panel if digit else 0x15384C, 9)
        if key == "<":
            rect(x + 23, y + 17, 35, 23, accent, 4)
            rect(x + 26, y + 20, 29, 17, 0x15384C, 2)
            text("X", x + 40, y + 21, accent)
        else:
            text(
                key if digit else "CLEAR",
                x + 40,
                y + (14 if digit else 21),
                white if digit else accent,
                4 if digit else 2,
            )
    return bytes(pixels)
