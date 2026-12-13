"""Original pixel keypad. The renderer never receives the PIN."""

import math
import struct
from dataclasses import dataclass

W, H = 480, 272
PIN_TIMEOUT = 15
OPEN_PIN = (246, 171, 184, 56)
DEMO_STOP = (26, 201, 156, 48)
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


@dataclass(frozen=True)
class JobView:
    """Display-only values. Deliberately separate from safety authorization."""

    state: str
    percent: int
    nozzle: int
    bed: int
    chamber: int

    def __post_init__(self):
        if self.state not in ("PRINTING", "PAUSED", "HEATING", "COOLING", "FINISHED"):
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


def hit(tap, matrix, *, keypad=True):
    a, b, c, d, e, f = matrix

    def key(point):
        x, y = point
        u, v = a * x + b * y + c, d * x + e * y + f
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
    demo=False,
    stopped=False,
    unlocked=False,
):
    if (stopped or unlocked) and not demo:
        raise ValueError("Simulated states require the desktop demo")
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

    rect(12, 12, 184, 248, 0x182737, 12)
    if job is None:
        if keypad and not stopped and not unlocked:
            lock(104, 30)
        else:
            text("QIDI Q2", 104, 56, white, 3)
        text("STOPPED" if stopped else ("IDLE" if demo else "CHILD LOCK"), 104, 103, white)
        dots_y, prompt_y = (135, 165) if demo else (157, 207)
    else:
        color = {"PAUSED": 0xFFD072, "HEATING": 0xFFAB70, "COOLING": 0x7FCCFF}.get(
            job.state, accent
        )
        text("STOPPED" if stopped else job.state, 104, 23, 0xFF897C if stopped else color)
        text(f"{job.percent}%", 104, 43, white, 3)
        rect(28, 71, 152, 5, 0x354A5C, 2)
        filled = round(job.percent * 1.52)
        if filled:
            rect(28, 71, filled, 5, color, min(2, filled // 2))
        for i, (name, value) in enumerate(
            (("NOZZLE", job.nozzle), ("BED", job.bed), ("CHAMBER", job.chamber))
        ):
            y = 86 + i * 20
            text(name, 29 + 6 * len(name), y, 0xA8BECE)
            text(f"{value:3} C", 151, y, white)
        dots_y, prompt_y = 151, 176
    if demo:
        # Only the simulator owns a STOP action. Never paint a dummy on hardware.
        x, y, w, h = DEMO_STOP
        rect(x, y, w, h, 0xFF897C, 8)
        rect(x + 2, y + 2, w - 4, h - 4, 0x182737, 6)
        rect(x + 39, y + 17, 14, 14, 0xFF897C, 2)
        text("STOP", 119, y + 17, white)
    if stopped or unlocked or not keypad:
        rect(208, 12, 260, 248, 0x182737, 12)
        if stopped:
            text("SIMULATED", 338, 99, white)
            text("STOPPED", 338, 133, 0xFF897C, 3)
        elif unlocked:
            text("UNLOCKED", 338, 123, accent, 3)
        else:
            lock(338, 49)
            text("LOCKED", 338, 125, white)
            rect(*OPEN_PIN, panel, 9)
            text("ENTER PIN", 338, 192, white)
        return bytes(pixels)
    for i in range(4):
        rect(57 + 26 * i, dots_y, 16, 16, accent if i < count else 0x50687C, 8)
    if draining:
        text("LIFT FINGERS", 104, prompt_y, accent)
    elif wrong:
        text("WRONG PIN", 104, prompt_y, 0xFF897C)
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
