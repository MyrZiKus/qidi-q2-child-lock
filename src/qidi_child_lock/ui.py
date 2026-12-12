"""Original pixel keypad. The renderer never receives the PIN."""

import math
import struct

W, H = 480, 272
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


def hit(tap, matrix):
    a, b, c, d, e, f = matrix

    def key(point):
        x, y = point
        u, v = a * x + b * y + c, d * x + e * y + f
        for label, (left, top, w, h) in KEYS.items():
            if left <= u < left + w and top <= v < top + h:
                return label

    first, last = map(key, tap)
    return first if first == last else None


def render(count=0, wrong=False, draining=False):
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

    rect(12, 12, 184, 248, 0x182737, 12)
    rect(87, 43, 34, 41, accent, 16)
    rect(93, 49, 22, 32, 0x182737, 11)
    rect(79, 64, 50, 37, accent, 6)
    rect(99, 74, 10, 10, bg, 5)
    rect(102, 79, 4, 12, bg)
    text("CHILD LOCK", 104, 119, white)
    for i in range(4):
        rect(57 + 26 * i, 157, 16, 16, accent if i < count else 0x50687C, 8)
    if draining:
        text("LIFT FINGERS", 104, 207, accent)
    elif wrong:
        text("WRONG PIN", 104, 207, 0xFF897C)
    else:
        text("ENTER PIN", 104, 207, accent)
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
