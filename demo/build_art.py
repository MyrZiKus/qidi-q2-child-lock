"""Rebuild the 480x272 panel art with Python and Pillow (developer machine only).

Pass the unmodified Manrope[wght].ttf from google/fonts at
b31870aff700ab7a1d74fa0c6887d95beb9e0037, ofl/manrope. See Manrope-OFL.txt.
Only rendered labels and original interface graphics are distributed.
"""

import base64
import hashlib
import io
import sys
import zlib
from functools import lru_cache
from pathlib import Path

S = 4
ROOT = Path(__file__).resolve().parents[1]
FONT_SHA = "3ae11c49db0455a3cc33e37d380f20fdb8c7f8b41dc07625c177e3d87a9d6ae6"
BG, PANEL, EDGE = "#10151e", "#1c2532", "#2f3b4b"
TEXT, SUB, BLUE, GREEN, AMBER, RED = (
    "#f4f7fc",
    "#a9bacd",
    "#75bcff",
    "#61dfbd",
    "#ffba76",
    "#ff878a",
)
# Keep each pair together so the offline tests can check the catalog without Pillow.
CAPTIONS = {
    "STARTING": ("Запуск", "Starting"),
    "PRINTING": ("Идёт печать", "Printing"),
    "HEATING": ("Нагрев", "Heating"),
    "COOLING": ("Остывание", "Cooling"),
    "PAUSED": ("Пауза", "Paused"),
    "FINISHED": ("Готово", "Finished"),
    "BUSY": ("Занят", "Busy"),
    "STANDBY": ("Ожидание", "Standby"),
    "IDLE": ("Простой", "Idle"),
    "FAULT": ("Ошибка", "Error"),
    "UNAVAILABLE": ("Нет данных", "No data"),
    "empty-STARTING": ("Инициализация принтера…", "Initializing printer…"),
    "empty-IDLE": ("Принтер в простое", "Printer idle"),
    "empty-UNAVAILABLE": ("Нет данных о принтере", "No printer data"),
    "empty-FAULT": ("Ошибка принтера", "Printer error"),
    "title-PAUSED": ("Печать на паузе", "Print paused"),
    "nozzle": ("Сопло", "Nozzle"),
    "bed": ("Стол", "Bed"),
    "chamber": ("Камера", "Chamber"),
    "left": ("Осталось", "Time left"),
    "end": ("Завершение", "Finish time"),
    "layer": ("Слой", "Layer"),
    "header": ("Экран заблокирован", "Screen locked"),
    "open": ("Экран разблокирован", "Screen unlocked"),
    "hint": ("Для ввода PIN нажмите на замок", "Tap the lock to enter your PIN"),
    "keyC": ("Сброс", "Clear"),
    "PIN": ("Введите PIN", "Enter PIN"),
    "CHECK": ("Проверяем…", "Checking…"),
    "WRONG": ("Неверный PIN", "Incorrect PIN"),
    "LIFT": ("Уберите палец", "Lift your finger"),
    "stop": ("СТОП", "STOP"),
    "hold": ("Держать 2 с", "Hold for 2 s"),
    "SENDING": ("Отправляем…", "Sending…"),
    "FAILED": ("Нет ответа", "No response"),
    "ACK": ("Запрос принят", "Request accepted"),
    "DEMO": ("Имитация", "Simulation"),
}
LABELS = {
    "STARTING": BLUE,
    "PRINTING": BLUE,
    "HEATING": AMBER,
    "COOLING": BLUE,
    "PAUSED": AMBER,
    "FINISHED": GREEN,
    "BUSY": AMBER,
    "STANDBY": SUB,
    "IDLE": SUB,
    "FAULT": RED,
    "UNAVAILABLE": AMBER,
}
READINGS = ("nozzle", "bed", "chamber")
MESSAGES = {
    "PIN": TEXT,
    "CHECK": BLUE,
    "WRONG": RED,
    "LIFT": BLUE,
    "SENDING": SUB,
    "FAILED": RED,
    "ACK": GREEN,
    "DEMO": AMBER,
}
tiles = {}


@lru_cache(None)
def font(size, weight):
    f = ImageFont.truetype(io.BytesIO(font_data), round(size * S))
    f.set_variation_by_axes([weight])
    return f


def box(coords):
    return tuple(round(n * S) for n in coords)


class Tile:
    def __init__(self, w, h, bg=BG):
        self.image = Image.new("RGB", (w * S, h * S), bg)
        self.pen = ImageDraw.Draw(self.image)
        self.w, self.h = w, h

    def rect(self, x, y, w, h, r, c, line=None):
        self.pen.rounded_rectangle(
            box((x, y, x + w - 0.25, y + h - 0.25)), r * S, fill=c, outline=line, width=S
        )

    def path(self, points, c, width=1.8):
        self.pen.line([box(pt) for pt in points], fill=c, width=round(width * S), joint="curve")

    def label(self, text, x, y, size, c=TEXT, weight=650, align="center"):
        f = font(size, weight)
        a, b, d, e = f.getbbox(text)
        x = round(x * S) - {"left": a, "center": (d + a) // 2, "right": d}[align]
        y = round(y * S) - (b + e) // 2
        if x + a < 0 or y + b < 0 or x + d > self.w * S or y + e > self.h * S:
            raise ValueError((text, self.w, self.h, x + a, y + b, x + d, y + e))
        self.pen.text((x, y), text, fill=c, font=f)

    def lock(self, cx, cy, color):
        self.pen.arc(box((cx - 6, cy - 11, cx + 6, cy + 3)), 180, 360, fill=color, width=2 * S)
        self.rect(cx - 9, cy - 3, 18, 14, 3, color)
        self.rect(cx - 1.5, cy + 1, 3, 6, 1.5, BG)

    def sensor(self, i, x, y):
        c = [AMBER, BLUE, GREEN][i]

        def path(points):
            self.path([(x + a, y + b) for a, b in points], c)

        if i == 0:
            self.rect(x - 5, y - 9, 10, 5, 1.4, c)
            self.rect(x - 8, y - 3, 16, 6, 1.4, c)
            path([(-5, 5), (0, 9), (5, 5), (-5, 5)])
        if i == 1:
            self.rect(x - 10, y + 5, 20, 2.5, 1, c)
            for a in [-6, 0, 6]:
                path([(a, 2), (a + 1, -1), (a - 1, -5), (a, -8)])
        if i == 2:
            self.rect(x - 9, y - 9, 18, 18, 3, None, c)
            self.path([(x - 7, y - 4), (x + 8, y - 4)], c, 1.5)
            self.rect(x - 4, y, 8, 5, 1, c)

    def save(self, name, lang=0):
        if lang:
            name = "en-" + name
        assert name not in tiles
        tiles[name] = self.image.resize((self.w, self.h), Image.Resampling.LANCZOS)


def keys(lang):
    for k in "C" if lang else "123456789C0<":
        t = Tile(80, 56)
        t.rect(
            0,
            0,
            80,
            56,
            11,
            "#2b394c" if k.isdigit() else "#1b2b3d",
            "#394b62" if k.isdigit() else "#273e56",
        )
        if k == "C":
            t.label(CAPTIONS["keyC"][lang], 40, 28, 16, BLUE)
        elif k == "<":
            t.path(
                [(24, 28), (33, 18), (54, 18), (56, 20), (56, 36), (54, 38), (33, 38), (24, 28)],
                BLUE,
                2.1,
            )
            t.path([(38, 24), (46, 32)], BLUE, 2)
            t.path([(38, 32), (46, 24)], BLUE, 2)
        else:
            t.label(k, 40, 28, 28, TEXT, 700)
        t.save("key" + k, lang)
    if lang:
        return
    for i in range(5):
        t = Tile(104, 18, PANEL)
        for j in range(4):
            t.rect(6 + 26 * j, 2, 14, 14, 7, BLUE if j < i else PANEL, None if j < i else "#768ca7")
        t.save("dots" + str(i))


def controls(lang):
    t = Tile(440, 46)
    t.rect(3, 3, 40, 40, 13, "#203044")
    t.lock(23, 23, BLUE)
    t.label("QIDI Q2", 54, 23, 20, TEXT, 750, "left")
    t.label(CAPTIONS["header"][lang], 434, 23, 15, SUB, 550, "right")
    t.save("header", lang)
    t = Tile(290, 35)
    t.label(CAPTIONS["open"][lang], 145, 17, 23, GREEN)
    t.save("open", lang)
    t = Tile(260, 30)
    t.label(CAPTIONS["hint"][lang], 130, 15, 15, SUB, 550)
    t.save("hint", lang)
    for name, c in MESSAGES.items():
        for compact in (True, False):
            t = Tile(162 if compact else 260, 26, PANEL if compact else BG)
            t.label(CAPTIONS[name][lang], t.w / 2, 13, 16 if compact else 17, c)
            t.save(("pin-" if compact else "feedback-") + name, lang)
    t = Tile(156, 48, BG)
    t.rect(0, 0, 156, 48, 11, "#49252e", "#99505a")
    t.label(CAPTIONS["stop"][lang], 99, 14, 16, "#ffabb0", 800)
    t.label(CAPTIONS["hold"][lang], 99, 33, 13, "#ffced0", 600)
    t.save("stop", lang)


def panels():
    t = Tile(184, 248)
    t.rect(0, 0, 184, 248, 14, PANEL)
    t.save("panel")
    t = Tile(58, 54, PANEL)
    t.rect(3, 1, 52, 52, 26, "#25364a")
    t.lock(29, 27, BLUE)
    t.save("lock")
    t = Tile(184, 181)
    t.rect(0, 0, 184, 181, 14, PANEL)
    t.save("short-panel")
    for i in range(33):
        t = Tile(40, 40, "#49252e")
        t.pen.ellipse(box((4, 4, 36, 36)), outline="#a45560", width=3 * S)
        if i:
            t.pen.arc(box((4, 4, 36, 36)), -90, -90 + 360 * i / 32, fill="#fff2ed", width=3 * S)
        t.rect(14, 14, 12, 12, 2, "#ff919a")
        t.save("ring" + str(i))


def readings(lang):
    for i, name in enumerate(READINGS):
        label = CAPTIONS[name][lang]
        t = Tile(136, 58)
        t.rect(0, 0, t.w, t.h, 11, PANEL)
        t.sensor(i, 21, 17)
        t.label(label, 38, 17, 14, SUB, 600, "left")
        t.save("card" + str(i), lang)
        t = Tile(96, 22, PANEL)
        t.sensor(i, 11, 11)
        t.label(label, 28, 11, 14, SUB, 600, "left")
        t.save("row" + str(i), lang)


def numbers():
    for face, size, w, h, bg in [
        ("temp", 21, 15, 24, PANEL),
        ("mini", 15, 10, 19, PANEL),
        ("large", 30, 20, 34, BG),
        ("tiny", 15, 10, 19, PANEL),
    ]:
        for c in "0123456789":
            t = Tile(w, h, bg)
            t.label(c, t.w / 2, h / 2, size, TEXT, 700)
            t.save(face + c)
        unit = "°C" if face in ("temp", "mini") else "%"
        t = Tile(round(size * (1.15 if unit == "°C" else 1.05)), h, bg)
        t.label(unit, t.w / 2, h / 2, size * 0.86 if unit == "°C" else size, TEXT, 700)
        t.save(face + unit)


def states(lang):
    for name, c in LABELS.items():
        label = CAPTIONS[name][lang]
        t = Tile(290, 38)
        t.rect(0, 3, 32, 32, 10, "#202d3f")
        if name == "PAUSED":
            for x in (11, 18):
                t.rect(x, 12, 4, 14, 1, c)
        elif name == "FINISHED":
            t.path([(8, 19), (14, 25), (24, 14)], c, 2.5)
        elif name in ("FAULT", "UNAVAILABLE"):
            t.rect(14.5, 10, 3, 11, 1, c)
            t.rect(14.5, 23, 3, 3, 1, c)
        else:
            t.path([(6, 15), (16, 10), (26, 15), (16, 20), (6, 15)], c)
            for y in (19, 23):
                t.path([(6, y), (16, y + 5), (26, y)], c)
        t.label(
            label,
            44,
            19,
            25,
            c if name in ("FAULT", "UNAVAILABLE", "PAUSED") else TEXT,
            730,
            "left",
        )
        t.save("status-" + name, lang)
        t = Tile(168, 25, PANEL)
        t.label(label, 84, 12.5, 18, c, 700)
        t.save("compact-" + name, lang)
    for name in ("STARTING", "IDLE", "UNAVAILABLE", "FAULT"):
        t = Tile(416, 42)
        t.label(CAPTIONS["empty-" + name][lang], 208, 21, 24, LABELS[name])
        t.save("empty-" + name, lang)


def job_details(lang):
    for name in ("PRINTING", "PAUSED"):
        t = Tile(324, 52)
        t.rect(3, 5, 40, 40, 13, "#203044")
        t.lock(23, 25, BLUE)
        label = CAPTIONS["title-PAUSED" if name == "PAUSED" else name][lang]
        t.label(label, 56, 14, 23, AMBER if name == "PAUSED" else TEXT, 750, "left")
        t.save("title-" + name, lang)
    for name in ("left", "end", "layer"):
        t = Tile(132, 20)
        t.label(CAPTIONS[name][lang], 0, 10, 14, SUB, 550, "left")
        t.save("metric-" + name, lang)
    t = Tile(72, 20, PANEL)
    t.label(CAPTIONS["left"][lang], 0, 10, 14, BLUE, 650, "left")
    t.save("compact-left", lang)
    for i, name in enumerate(READINGS):
        t = Tile(66, 20, PANEL)
        t.label(CAPTIONS[name][lang], 0, 10, 14, SUB, 600, "left")
        t.save("sensor-" + str(i), lang)


def glyphs():
    basic = "0123456789 /:—°Cчмин"
    latin = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    russian = "".join(chr(i) for i in range(ord("А"), ord("я") + 1)) + "ёЁ"
    for face, size, weight, color, bg, chars in [
        ("detail", 14, 550, SUB, BG, latin + russian + basic + ".,-_+()[]!?%#=…"),
        ("metric", 19, 700, TEXT, BG, basic),
        ("left", 19, 700, BLUE, BG, basic + "hmin"),
        ("heat", 18, 700, TEXT, PANEL, basic),
        ("small", 14, 650, TEXT, PANEL, basic + "hmin"),
    ]:
        f = font(size, weight)
        missing = bytes(f.getmask("\uffff"))
        for ch in sorted(set(chars)):
            if bytes(f.getmask(ch)) == missing:
                raise ValueError(f"Missing glyph: {ch!r}")
            a, _, b, _ = f.getbbox(ch, anchor="ls")
            t = Tile(max(1, round((b - a) / S)), size + 6, bg)
            t.pen.text((-a, (size + 1) * S), ch, font=f, fill=color, anchor="ls")
            t.save(face + str(ord(ch)))


def generate():
    panels()
    numbers()
    glyphs()
    for lang in (0, 1):
        keys(lang)
        controls(lang)
        readings(lang)
        states(lang)
        job_details(lang)
    # One indexed atlas keeps the offline installer small. Adjacent animation
    # frames compress well together. Restore flat colors exactly at tile edges.
    # Keep the original Russian palette stable when adding translated captions.
    extra = {face + str(ord(ch)) for face in ("left", "small") for ch in "hmin"}
    base = [t for name, t in tiles.items() if not name.startswith("en-") and name not in extra]
    width = max(tile.width for tile in base)
    atlas = Image.new("RGB", (width, sum(tile.height for tile in base)), BG)
    y = 0
    for tile in base:
        atlas.paste(tile, (0, y))
        y += tile.height
    palette = atlas.quantize(200, dither=Image.Dither.NONE)
    colors = palette.getpalette()[:600]
    for value in (
        BG,
        PANEL,
        EDGE,
        TEXT,
        SUB,
        BLUE,
        GREEN,
        AMBER,
        RED,
        "#49252e",
        "#2b394c",
        "#1b2b3d",
        "#25364a",
    ):
        colors += list(bytes.fromhex(value[1:]))
    palette.putpalette(colors)
    pixels = bytearray()
    target = ROOT / "src/qidi_child_lock/art.py"
    with target.open("w", encoding="utf-8", newline="\n") as out:
        out.write(
            '"""Generated by demo/build_art.py. Manrope credits in demo/Manrope-OFL.txt."""\n\n'
        )
        checksum = hashlib.sha256(repr(CAPTIONS).encode("utf-8")).hexdigest()
        out.write(f'CAPTIONS_SHA256 = "{checksum}"\n')
        out.write("TILES = {\n")
        for name, tile in tiles.items():
            out.write(f'    "{name}": ({tile.width}, {tile.height}, {len(pixels)}),\n')
            pixels.extend(tile.quantize(palette=palette, dither=Image.Dither.NONE).tobytes())
        out.write("}\n")
        for name, raw in [("PALETTE", bytes(colors).ljust(768, b"\0")), ("INDEX", pixels)]:
            data = base64.b64encode(zlib.compress(raw, 9)).decode("ascii")
            out.write(name + " = (\n")
            for start in range(0, len(data), 90):
                out.write('    b"' + data[start : start + 90] + '"\n')
            out.write(")\n")
    print(len(tiles), "tiles,", target.stat().st_size, "bytes")


if __name__ == "__main__":
    from PIL import Image, ImageDraw, ImageFont

    font_data = Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(font_data).hexdigest() != FONT_SHA:
        raise ValueError("Unexpected font file")
    generate()
